"""Season replay: the referee every change to the FPL app has to beat.

`prepare_season` stands at each deadline in turn and forecasts with what was
known then: models refitted on everything played so far (as the live app refits
on every run), this week's availability news, and the fixture list as it stood
(`schedule_as_known`). It is slow, and depends on nothing below it, so it is
done once and replayed many times.

`simulate_season` plays the season on those forecasts through the live app's
own decision code (the transfer optimizer, the starts preference, the chip
plan) and scores each week on what happened.

Every season is played under today's rules: two sets of chips and up to five
banked free transfers. The question is what to ship this season, and both sides
of a comparison get the same rules.

What a replay cannot see: predicted line-ups, return dates in injury news, and
the season-opening minutes floor. The live app has all three.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field, replace

import duckdb
import numpy as np
import pandas as pd

from fplscout import pipeline
from fplscout.backtest.autosub import apply_autosubs
from fplscout.decide import chip_planner
from fplscout.decide.optimizer import (
    CAPTAIN_Q90_WEIGHT,
    SQUAD_SIZE,
    OptimizationResult,
    OptimizerInput,
    _selling_price,
    optimize,
)
from fplscout.models import horizon, simple, team_goals
from fplscout.models.dataset import decision_rows, load_dataset
from fplscout.models.train import _team_goals_lookup, fit_models, project_gw

FORECAST = "live"  # or "simple"
HORIZON = pipeline.HORIZON
DECAY = pipeline.DECAY
INITIAL_BUDGET = 1000  # £100.0m

# Decision-time hit cost used when calling the optimizer — a fixed margin above
# the real -4 FPL rule, per the plan's own §7 wording ("only takes a -4 when EV
# gain over horizon > 4 + margin") and review guidance to keep this as "a tunable
# safety factor, not the load-bearing fix". ACTUAL scoring always deducts the
# real -4/hit — this constant only raises the bar the optimizer must clear to
# decide a transfer is worth a hit, damping single-gameweek EV noise into
# transfer churn. Not tuned against the backtest total; 6 = a fixed 50% buffer
# over the true cost, chosen once and left alone.
DECISION_HIT_COST = 6

# Over-trading controls (P0-A). The backtest was taking ~2 hits/week (73 and 65
# hits/season) chasing week-to-week EV noise. `TRANSFER_PENALTY` charges every
# transfer (free ones included) the option value of the banked free transfer it
# consumes; `MAX_HITS_PER_GW` hard-caps paid transfers per gameweek. The 2024-25
# sweep (data/reports/p0a_sweep.md) showed season totals are NOT sensitive to
# these within ±60pts of decision-path noise — so the values below are chosen on
# priors (published FT option-value estimates of ~1-2 pts; good managers take
# 5-10 hits/season, the cap lands us ~22-25), not on the sweep's noisy argmax.
TRANSFER_PENALTY = 1.5
MAX_HITS_PER_GW: int | None = 1

CHIPS = ("wildcard", "freehit", "bboost", "3xc")
# 2026-27's windows, from the API.
CHIP_WINDOWS = [
    chip_planner.ChipWindow(chip, max(start, first), stop)
    for start, stop in ((1, 19), (20, 38))
    for chip, first in zip(CHIPS, (2, 2, 1, 1), strict=True)
]

# How many gameweeks ahead a moved match shows up in its new week. A guess: cup
# clashes and their new dates are usually confirmed three to five weeks out.
ANNOUNCED_AHEAD = 4


@dataclass
class Forecast:
    """What the app believed at one deadline. A rival forecast only has to fill
    this in to be replayed."""

    now: pd.DataFrame  # by code: ev_points, q90_points this gameweek
    ahead: pd.DataFrame  # code x gameweek: undecayed EV, this gameweek included


@dataclass
class PreparedSeason:
    season: str
    forecasts: dict[int, Forecast]  # by decision gameweek
    universe: dict[int, pd.DataFrame]
    actual: dict[int, pd.DataFrame]
    position_by_code: dict[int, str]


@dataclass
class Team:
    squad: set[int] = field(default_factory=set)
    purchase_prices: dict[int, int] = field(default_factory=dict)
    bank: int = INITIAL_BUDGET
    free_transfers: int = 1


@dataclass
class SimGwResult:
    gw: int
    squad: set[int]  # the team that played, a free hit's included
    starting_xi: set[int]  # after substitutions
    captain: int | None  # who wore the armband, after the vice stepped in
    chip_used: str | None
    hits: int
    transfers_in: set[int]
    transfers_out: set[int]
    gw_score: int
    bank: int
    free_transfers: int
    held: bool  # no legal move existed, so the team was left alone


@dataclass
class SeasonResult:
    season: str
    gw_results: list[SimGwResult] = field(default_factory=list)

    @property
    def total_points(self) -> int:
        return sum(g.gw_score for g in self.gw_results)


def _actual_by_gw(con: duckdb.DuckDBPyConnection, season: str) -> dict[int, pd.DataFrame]:
    df = con.execute(
        "SELECT gw, code, SUM(total_points) AS total_points, SUM(minutes) AS minutes "
        "FROM player_gw_history WHERE season = ? GROUP BY gw, code",
        [season],
    ).df()
    return {gw: sub for gw, sub in df.groupby("gw")}


def _player_universe_by_gw(
    con: duckdb.DuckDBPyConnection, season: str
) -> dict[int, pd.DataFrame]:
    """One row per (gw, code) with position/team_id/price for every player who
    has DEBUTED by that gw — the pool the optimizer chooses from.

    Deliberately NOT restricted to players with an actual fixture that specific
    gw: a player on a blank-gameweek team (their club has no fixture, e.g. 6 of
    20 teams in 2025-26 GW34) still exists and is still ownable/sellable, they
    just contribute ~0 EV for that one gw. Forward-fills position/team/price
    from each player's last known row into gaps. Missing this was a real bug —
    a squad member whose team blanked would vanish from the optimizer's view
    entirely (not just "score 0", literally absent from its variable set),
    breaking the squad-continuity constraint and making that gw's solve
    infeasible outright. Caught because GW34 (14/20 teams played) scored
    exactly 0 with an empty starting_xi in the first backtest run.
    """
    df = con.execute(
        "SELECT gw, code, position, team_id, value AS price "
        "FROM player_gw_history WHERE season = ? "
        "GROUP BY gw, code, position, team_id, value",
        [season],
    ).df()
    max_gw = int(df["gw"].max())
    codes = df["code"].unique()
    full_index = pd.MultiIndex.from_product(
        [codes, range(1, max_gw + 1)], names=["code", "gw"]
    )
    full = (
        df.set_index(["code", "gw"])
        .reindex(full_index)
        .sort_index()
        .groupby(level=0)
        .ffill()
        .reset_index()
        .dropna(subset=["position", "team_id", "price"])
    )
    return {gw: sub.astype({"price": int}) for gw, sub in full.groupby("gw")}


def schedule_as_known(fixtures: pd.DataFrame, gw: int) -> pd.DataFrame:
    """The season's fixture list as a manager saw it at gameweek `gw`.

    The table holds each match where it was finally played, which hands every
    double gameweek to a replay from day one. FPL numbers matches in their
    original order, ten a week, so the original week is in the id. A moved match
    is shown in its new week from ANNOUNCED_AHEAD weeks out; until then it is
    still in its original week, or in none once that week is close enough for
    the postponement to be known."""
    original = (fixtures["fixture_id"] - 1) // 10 + 1
    far = gw + ANNOUNCED_AHEAD
    hidden = (fixtures["event"] != original) & (fixtures["event"] >= far)
    event = fixtures["event"].astype("float64").mask(hidden, original.where(original >= far))
    return fixtures.assign(event=event).dropna(subset=["event"]).astype({"event": int})


def prepare_season(
    con: duckdb.DuckDBPyConnection, season: str, train_seasons: list[str]
) -> PreparedSeason:
    rows = simple.with_ep_per_match(load_dataset(con, [*train_seasons, season]))
    target = rows[rows["season"] == season]
    fixtures = con.execute(
        "SELECT * FROM fixtures WHERE season IN (SELECT unnest(?)) ORDER BY season, fixture_id",
        [[*train_seasons, season]],
    ).df()
    calendar = fixtures[fixtures["season"] == season]
    teams = con.execute("SELECT season, team_id, code, strength FROM teams").df()
    own_teams = teams[teams["season"] == season]
    universe = _player_universe_by_gw(con, season)

    forecasts = {}
    for gw in universe:
        played = rows[(rows["season"] != season) | (rows["gw"] < gw)]
        results = fixtures[(fixtures["season"] != season) | (fixtures["event"] < gw)]
        if FORECAST == "simple":
            dc_model = team_goals.fit(results, teams)
            goals = _team_goals_lookup(dc_model, played, teams)
            ahead = simple.forecast(
                simple.train(played.merge(goals, on=["season", "fixture_id", "code"])),
                dc_model, decision_rows(con, target, season, gw),
                schedule_as_known(calendar, gw), own_teams, gw, HORIZON)
            this_week = ahead.get(gw, pd.Series(dtype=float)).dropna()
            forecasts[gw] = Forecast(
                pd.DataFrame({"ev_points": this_week, "q90_points": this_week}), ahead)
            continue
        minutes_model, dc_model, points_models = fit_models(played, results, teams)
        this_week = target[target["gw"] == gw]
        now = pd.DataFrame(columns=["code", "ev_points", "q90_points"])
        if len(this_week):  # 2022-23 GW7 was called off
            now, _ = project_gw(minutes_model, dc_model, points_models, this_week, teams)
        forecasts[gw] = Forecast(
            now=now.groupby("code")[["ev_points", "q90_points"]].sum(),
            ahead=horizon.build_horizon_ev(
                minutes_model, dc_model, points_models,
                decision_rows(con, target, season, gw),
                schedule_as_known(calendar, gw), own_teams,
                decision_gw=gw, horizon=HORIZON, decay=DECAY,
                max_gw=int(calendar["event"].max()), per_gw=True,
            ),
        )
    return PreparedSeason(
        season=season, forecasts=forecasts, universe=universe,
        actual=_actual_by_gw(con, season),
        position_by_code=dict(zip(target["code"], target["position"], strict=False)),
    )


def starting_squads(con: duckdb.DuckDBPyConnection, season: str, n: int = 5) -> list[set[int]]:
    """`n` GW1 teams for both sides of a comparison to start from: the most-owned
    £100m squad, then the same with ownership jittered. Never built from a
    forecast, or each side would start from its own."""
    pool = con.execute(
        "SELECT code, position, team_id, value AS price, MAX(selected) AS owned "
        "FROM player_gw_history WHERE season = ? AND gw = 1 GROUP BY ALL ORDER BY code",
        [season],
    ).df()
    squads = []
    for seed in range(n):
        jitter = np.random.default_rng(seed).normal(0, 0.3 if seed else 0, len(pool))
        pool["total_ev"] = pool["owned"] / 1e5 * np.exp(jitter)
        squads.append(optimize(OptimizerInput(
            projections=pool, current_squad=set(), purchase_prices={}, bank=INITIAL_BUDGET,
            free_transfers=1, chip_mode="wildcard",
        )).squad)
    return squads


def _decision_frame(
    universe: pd.DataFrame, forecast: Forecast, gw: int, starts: dict[int, float],
    captain_q90_weight: float,
) -> pd.DataFrame:
    """The optimizer's input, built the way cli.optimize builds it: transfers on
    the decayed horizon, lineup and armband on this gameweek alone."""
    ahead, now = forecast.ahead, forecast.now
    scores = {
        "total_ev": (ahead * [DECAY ** (g - gw) for g in ahead.columns]).sum(axis=1),
        "xi_ev": now["ev_points"],
        "cap_ev": (1 - captain_q90_weight) * now["ev_points"]
        + captain_q90_weight * now["q90_points"],
    }
    mult = universe["code"].map(starts).fillna(1.0)
    return universe.assign(
        **{name: universe["code"].map(ev).fillna(0.0) * mult for name, ev in scores.items()}
    )


def _transfer(team: Team, result: OptimizationResult, price: dict[int, int]) -> Team:
    paid = team.purchase_prices
    sales = sum(_selling_price(price[c], paid[c]) for c in result.transfers_out)
    spent = sum(price[c] for c in result.transfers_in)
    return replace(
        team, squad=set(result.squad), bank=team.bank + sales - spent,
        purchase_prices={c: paid.get(c, price[c]) for c in result.squad},
    )


def score_week(
    lineup: OptimizationResult, points: dict[int, int], minutes: dict[int, int],
    position_by_code: dict[int, str], chip: str | None = None,
) -> tuple[int, set[int], int | None]:
    """(points before hits, the XI after substitutions, who wore the armband)."""
    played = apply_autosubs(
        lineup.starting_xi, lineup.bench_order, lineup.bench_gk, lineup.captain,
        lineup.vice_captain, minutes, position_by_code,
    )
    captain = played.effective_captain
    scoring = lineup.squad if chip == "bboost" else played.final_xi
    extra = 2 if chip == "3xc" else 1
    total = sum(points.get(c, 0) for c in scoring) + extra * points.get(captain, 0)
    return int(total), played.final_xi, captain


def simulate_season(
    con: duckdb.DuckDBPyConnection,
    prepared: PreparedSeason,
    squad: set[int] | None = None,
    chips: Collection[str] = CHIPS,
    starts_w: float = pipeline.STARTS_PREFERENCE_W,
    transfer_penalty: float = TRANSFER_PENALTY,
    max_hits: int | None = MAX_HITS_PER_GW,
    captain_q90_weight: float = CAPTAIN_Q90_WEIGHT,
    hit_cost: float = DECISION_HIT_COST,
) -> SeasonResult:
    """One season from `squad` at GW1 (or the app's own draft), every later
    decision taken by the live code."""
    result = SeasonResult(season=prepared.season)
    team = Team()
    unused = [w for w in CHIP_WINDOWS if w.chip in chips]

    for gw, forecast in sorted(prepared.forecasts.items()):
        universe = prepared.universe[gw]
        price = dict(zip(universe["code"], universe["price"], strict=True))
        starts = pipeline.starts_multiplier(con, prepared.season, gw, starts_w)
        if gw == 1 and squad:
            bought = {c: price[c] for c in squad}
            team = Team(set(squad), bought, INITIAL_BUDGET - sum(bought.values()), 0)
        drafting = not team.squad
        decision = OptimizerInput(
            projections=_decision_frame(universe, forecast, gw, starts, captain_q90_weight),
            current_squad=team.squad, purchase_prices=team.purchase_prices,
            bank=team.bank, free_transfers=team.free_transfers,
            chip_mode="wildcard" if drafting else None,
            hit_cost=hit_cost, transfer_penalty=transfer_penalty,
            max_hits=0 if gw == 1 else max_hits,
        )

        chip = None
        unused = [w for w in unused if w.stop_gw >= gw]
        static = universe[["code", "position", "team_id", "price"]]
        weeks = pipeline.chip_projection_frames(static, forecast.ahead)
        if unused and gw > 1 and gw in weeks:
            _, verdicts = chip_planner.decide_chips(
                unused, weeks, decision, decay=DECAY, static=static, lookahead=HORIZON
            )
            play = [w for w in unused
                    if verdicts[(w.chip, w.start_gw, w.stop_gw)]["advice"] == "play"]
            if play:
                chip = play[0].chip
                unused.remove(play[0])

        if chip == "freehit":
            week = weeks[gw]
            week["total_ev"] *= week["code"].map(starts).fillna(1.0)
            moves = chip_planner.free_hit_team(week, decision, static)
        else:
            moves = optimize(replace(decision, chip_mode="wildcard")
                             if chip == "wildcard" else decision)
        held = moves.status != "Optimal"
        if held:
            # e.g. a real transfer left four from one club: FPL lets that team
            # stand until its next move, so hold it
            moves = optimize(replace(
                decision, free_transfers=0, max_hits=0, max_per_club=SQUAD_SIZE))
            if moves.status != "Optimal":
                raise RuntimeError(f"{prepared.season} GW{gw}: no legal lineup ({moves.status})")

        if chip != "freehit":  # a free hit's squad, prices and bank all revert
            team = _transfer(team, moves, price)
        if gw == 1:
            team.free_transfers = 1
        elif chip not in ("wildcard", "freehit"):  # those weeks carry the count over
            left = max(0, team.free_transfers - len(moves.transfers_in))
            team.free_transfers = min(chip_planner.MAX_BANKED_FT, left + 1)

        actual = prepared.actual.get(gw, pd.DataFrame(columns=["code", "total_points", "minutes"]))
        points, xi, captain = score_week(
            moves, dict(zip(actual["code"], actual["total_points"], strict=True)),
            dict(zip(actual["code"], actual["minutes"], strict=True)),
            prepared.position_by_code, chip,
        )
        hits = 0 if drafting else moves.hits
        result.gw_results.append(SimGwResult(
            gw=gw, squad=set(moves.squad), starting_xi=xi, captain=captain, chip_used=chip,
            hits=hits, transfers_in=set(moves.transfers_in),
            transfers_out=set(moves.transfers_out), gw_score=points - 4 * hits,
            bank=team.bank, free_transfers=team.free_transfers, held=held,
        ))
    return result
