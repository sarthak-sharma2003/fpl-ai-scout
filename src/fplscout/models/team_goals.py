"""Team goals model: Dixon-Coles bivariate Poisson — plan §Phase3.2.

Keyed on team `code` (persistent across seasons), not `team_id` — grounding against
real data showed `team_id` resets every season (e.g. Newcastle: 14 in 2021-22, 15 in
2025-26; `code` stays 4 in both). Fitting on `team_id` would silently treat the same
club as a different, historyless team each season.

Promoted teams (plan §6.6): a team with zero fixtures in the training window gets no
fitted attack/defense parameter from the optimizer. `predict()` falls back to the
mean of the bottom-quartile teams by fitted attack strength (a "relegation-zone
average", proxying "newly promoted teams tend to be weaker than the current top
flight") rather than the league-average default an unfit parameter would silently
imply.

Time decay: match weight = exp(-xi * days_since_match), matches closer to the fit
cutoff matter more.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import minimize, root
from scipy.stats import poisson

XI = 0.0018  # time-decay rate (~1 season half-life ≈ 385 days)
# A club whose whole record in the fit window is "conceded nothing" (or "scored
# nothing") has an unbounded MLE: the likelihood keeps rising as its parameter
# runs to -inf. Two promoted clubs hit exactly that in 26/27 GW3 — Hull, 2
# games 0 conceded, fitted defense -12.1, i.e. every opponent shut out with
# certainty; Coventry, 2 games 0 scored, attack -8.9. Their players topped the
# EV table and the poisoned goal expectations leaked into every points
# prediction through the team_goals features. PARAM_BOUND caps the blow-up;
# MIN_FIXTURES_FOR_OWN_PARAMS is the real guard — below it a club keeps the
# relegation-zone fallback it already used before it had played at all.
PARAM_BOUND = 3.0  # exp(3) = 20x the league goal rate; no real club is near it
MIN_FIXTURES_FOR_OWN_PARAMS = 10


@dataclass
class DixonColesModel:
    attack: dict[int, float]
    defense: dict[int, float]
    home_advantage: float
    rho: float
    fallback_attack: float
    fallback_defense: float

    def _get(self, code: int) -> tuple[float, float]:
        if code in self.attack:
            return self.attack[code], self.defense[code]
        return self.fallback_attack, self.fallback_defense

    def expected_goals(self, home_code: int, away_code: int) -> tuple[float, float]:
        a_home, d_home = self._get(home_code)
        a_away, d_away = self._get(away_code)
        lam = float(np.exp(a_home + d_away + self.home_advantage))
        mu = float(np.exp(a_away + d_home))
        return lam, mu

    def clean_sheet_prob(self, home_code: int, away_code: int) -> tuple[float, float]:
        """Returns (P(home keeps CS), P(away keeps CS)) — i.e. opponent scores 0."""
        lam, mu = self.expected_goals(home_code, away_code)
        p_home_cs = float(poisson.pmf(0, mu))  # away scores 0
        p_away_cs = float(poisson.pmf(0, lam))  # home scores 0
        return p_home_cs, p_away_cs


def _neg_log_likelihood(
    params: np.ndarray,
    home_idx: np.ndarray,
    away_idx: np.ndarray,
    x: np.ndarray,
    y: np.ndarray,
    weights: np.ndarray,
) -> tuple[float, np.ndarray]:
    """Weighted Dixon-Coles likelihood of the scores x-y, and its exact gradient."""
    n = (len(params) - 2) // 2
    attack, defense, (home_adv, rho) = params[:n], params[n : 2 * n], params[2 * n :]
    log_lam = attack[home_idx] + defense[away_idx] + home_adv
    log_mu = attack[away_idx] + defense[home_idx]
    lam, mu = np.exp(log_lam), np.exp(log_mu)

    # Low-score correction tau = 1 + rho * k, with k set by the four low scores
    low = [(x == 0) & (y == 0), (x == 0) & (y == 1), (x == 1) & (y == 0), (x == 1) & (y == 1)]
    k = np.select(low, [-lam * mu, lam, mu, -1.0], 0.0)
    tau = np.maximum(1 + rho * k, 1e-10)
    ll = x * log_lam - lam + y * log_mu - mu + np.log(tau)

    d_lam = weights * (x - lam + (low[0] | low[1]) * rho * k / tau)
    d_mu = weights * (y - mu + (low[0] | low[2]) * rho * k / tau)
    gradient = np.concatenate([
        np.bincount(home_idx, d_lam, n) + np.bincount(away_idx, d_mu, n),
        np.bincount(away_idx, d_lam, n) + np.bincount(home_idx, d_mu, n),
        [d_lam.sum(), (weights * k / tau).sum()],
    ])
    return -float(ll @ weights), -gradient


def fit(
    fixtures: pd.DataFrame, teams: pd.DataFrame, as_of: pd.Timestamp | None = None
) -> DixonColesModel:
    """fixtures: season/fixture_id/kickoff_time/team_h/team_a/team_h_score/team_a_score
    (finished matches only). teams: season/team_id/code, used to map team_id -> code."""
    id_to_code = {(row.season, row.team_id): row.code for row in teams.itertuples()}
    df = fixtures.dropna(subset=["team_h_score", "team_a_score"]).copy()
    df["home_code"] = [
        id_to_code.get((s, t)) for s, t in zip(df["season"], df["team_h"], strict=True)
    ]
    df["away_code"] = [
        id_to_code.get((s, t)) for s, t in zip(df["season"], df["team_a"], strict=True)
    ]
    df = df.dropna(subset=["home_code", "away_code"])

    codes = sorted(set(df["home_code"]) | set(df["away_code"]))
    code_to_idx = {c: i for i, c in enumerate(codes)}
    home_idx = df["home_code"].map(code_to_idx).to_numpy()
    away_idx = df["away_code"].map(code_to_idx).to_numpy()
    home_goals = df["team_h_score"].to_numpy(dtype=float)
    away_goals = df["team_a_score"].to_numpy(dtype=float)

    if as_of is None:
        as_of = pd.to_datetime(df["kickoff_time"]).max()
    days_ago = (as_of - pd.to_datetime(df["kickoff_time"])).dt.total_seconds() / 86400
    weights = np.exp(-XI * np.clip(days_ago, 0, None).to_numpy())

    n = len(codes)
    x0 = np.concatenate([np.zeros(n), np.zeros(n), [0.3], [0.0]])
    bounds = [(-PARAM_BOUND, PARAM_BOUND)] * (2 * n) + [(-1.0, 1.0), (-0.2, 0.2)]
    args = (home_idx, away_idx, home_goals, away_goals, weights)
    params = minimize(
        _neg_log_likelihood, x0, args=args, method="L-BFGS-B", jac=True, bounds=bounds,
        options={"maxiter": 2000, "ftol": 1e-15, "gtol": 1e-9},
    ).x
    # That stops about 1e-7 short, where rounding hides any further gain in the
    # likelihood. Solving gradient = 0 from there removes the rest. A club held
    # at its bound has no such point and stays where it is.
    inside = np.abs(params) < [high for _, high in bounds]

    def slope(free: np.ndarray) -> np.ndarray:
        trial = params.copy()
        trial[inside] = free
        return _neg_log_likelihood(trial, *args)[1][inside]

    params[inside] = root(slope, params[inside], method="lm").x
    attack = dict(zip(codes, params[:n], strict=True))
    defense = dict(zip(codes, params[n : 2 * n], strict=True))

    # Too few matches to identify a club's own parameters: drop it so predict()
    # takes the fallback branch, and drop it before the fallback is computed so
    # a separated estimate can't drag the relegation-zone average with it.
    played = pd.Series(np.concatenate([df["home_code"], df["away_code"]])).value_counts()
    thin = [c for c in codes if played.get(c, 0) < MIN_FIXTURES_FOR_OWN_PARAMS]
    if len(thin) < len(codes):  # somebody has to be left to compute a fallback from
        for code in thin:
            attack.pop(code, None)
            defense.pop(code, None)

    # The points models magnify any difference in their inputs. When GitHub's
    # machines disagreed by 0.002 here, a player's forecast moved by up to 0.65
    # and the advice depended on which machine ran (2026-12-24). Rounding far
    # above the solver's error gives one answer everywhere. Attack + c with
    # defense - c is the same model, so fix c first.
    c = np.mean(list(attack.values()))
    attack = {code: round(float(a - c), 5) for code, a in attack.items()}
    defense = {code: round(float(d + c), 5) for code, d in defense.items()}

    bottom_quartile_cutoff = np.quantile(list(attack.values()), 0.25)
    bottom_codes = [code for code, a in attack.items() if a <= bottom_quartile_cutoff]

    return DixonColesModel(
        attack=attack,
        defense=defense,
        home_advantage=round(float(params[2 * n]), 5),
        rho=round(float(params[2 * n + 1]), 5),
        fallback_attack=float(np.mean([attack[code] for code in bottom_codes])),
        fallback_defense=float(np.mean([defense[code] for code in bottom_codes])),
    )
