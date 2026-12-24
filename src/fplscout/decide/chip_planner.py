"""Chip planner — plan §Phase5.

DGW/BGW detection (plan §6.7: "trivial — count fixtures per team per GW") plus four
chip EV estimators and a scheduler. Chip *windows* (which GWs each chip is valid in)
are read from the live API's `chips` array at call time, never hardcoded — the plan
explicitly warns rules can change again at the 26/27 reset (§0.2), and grounding
against the live 25/26 API on 2026-07-08 already showed bench boost/triple captain
are valid from GW1 while wildcard/free hit only from GW2, a distinction hardcoding
would have missed.

This module is split into two layers:
- Pure EV/scheduling functions (bench_boost_ev, triple_captain_ev, free_hit_ev,
  wildcard_ev, plan_chips, chip_alert) — no optimizer calls, fully unit-testable.
- evaluate_chip_windows(), which DOES drive the optimizer across every feasible
  candidate GW in a chip's window. That's the expensive part (one solve per
  candidate GW per chip) and is exercised for real by Phase 6's backtest, which
  already has the per-GW projection loop this needs to reuse.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

from fplscout.decide.optimizer import (
    XI_BOUNDS,
    XI_SIZE,
    OptimizationResult,
    OptimizerInput,
    _selling_price,
    optimize,
)

# FPL since 2024-25: free transfers bank up to five, and a wildcard or free hit
# keeps the ones you had banked.
MAX_BANKED_FT = 5
REAL_HIT_COST = 4.0

# The share of a free hit's forecast gain that comes true. A squad picked as the
# best of ~600 noisy forecasts is flattered by them. Replayed 2023-24 to 2025-26,
# a free hit every week over the squad then held (111 weeks): forecast +7.8, real
# +4.2 +- 1.3, so the share is 0.55 with a 90% range of 0.27 to 0.82. Charging each
# swap the weekly transfer penalty instead read +1.6.
FREE_HIT_REALISED = 0.55

# What a chip has to be worth before the weekly check says "play it now".
# Judgement calls, NOT swept constants (the replay has no chip decisions to tune
# them on): each sits at what a good-but-not-exceptional week for that chip is
# worth in this model's units, so the advice waits for a real opportunity
# instead of firing on the first legal week. The wildcard's matches
# cli.WILDCARD_MIN_GAIN. They drop to zero once the chips still unused need
# every remaining week of their window (see chip_verdicts), because an expired
# chip is worth nothing.
# 3xc was 8.0 until 2026-10-29: above every single-fixture EV the model made
# after GW2 (weekly top 6.7-7.7), so only a double gameweek could clear it, and
# 2024-25 to 2026-27 had no first-half doubles. 7.0 = a normal top-captain week.
# The wildcard's was 15.0 until 2026-12-05, which threw the chip away: its gain
# is gone within two weeks, because the free transfers you get anyway fix the
# same holes (GW14 2026-27: +7.8 now, +0.8..3.9 a week later, ~0 from GW17, in
# the live model and 3 retrains), and the chip dies at GW19. A fixed bar above
# every gain the squad ever offers meant waiting it out to ~0. Now it is one
# hit's cost, the noise floor plan_chips already applies to it: play in the
# plan's week once the gain beats a -4.
PLAY_BARS = {"wildcard": REAL_HIT_COST, "freehit": 12.0 * FREE_HIT_REALISED,
             "bboost": 15.0, "3xc": 7.0}

# Earliest gameweek the first wildcard may be recommended in. Not a tuned
# number: the one defensible early chip is the first wildcard around GW4-9, when
# your draft has genuinely broken. Two gameweeks is far too thin a
# sample to tell a broken squad from model churn: at 26/27 GW3 the solver
# wanted to sell the league's top scorer to buy a 0.1%-owned midfielder with 72
# minutes, and priced that rebuild at +41 horizon EV.
WILDCARD_EARLIEST_GW = 4


def dgw_bgw_counts(fixtures: pd.DataFrame) -> pd.DataFrame:
    """One row per (season, gw, team_id) with its fixture count that gameweek.
    is_dgw = count >= 2; is_bgw is NOT derivable from this table alone (a team
    with zero fixtures that GW has no row at all) — compute it by comparing
    against the full set of teams for that season instead (see bgw_teams())."""
    long = pd.concat(
        [
            fixtures[["season", "event", "team_h"]].rename(columns={"team_h": "team_id"}),
            fixtures[["season", "event", "team_a"]].rename(columns={"team_a": "team_id"}),
        ],
        ignore_index=True,
    ).rename(columns={"event": "gw"})
    counts = long.groupby(["season", "gw", "team_id"]).size().reset_index(name="n_fixtures")
    counts["is_dgw"] = counts["n_fixtures"] >= 2
    return counts


def bgw_teams(fixtures: pd.DataFrame, season: str, gw: int, all_team_ids: set[int]) -> set[int]:
    """Teams with zero fixtures in (season, gw)."""
    counts = dgw_bgw_counts(fixtures)
    playing = set(
        counts.loc[(counts["season"] == season) & (counts["gw"] == gw), "team_id"]
    )
    return all_team_ids - playing


@dataclass
class ChipWindow:
    chip: str  # "wildcard" | "freehit" | "bboost" | "3xc"
    start_gw: int
    stop_gw: int


def chip_windows_from_bootstrap_chips(chips: list) -> list[ChipWindow]:
    """chips: BootstrapStatic.chips (or any object with .name/.start_event/.stop_event).
    Read at call time from the live API, never hardcoded — see module docstring."""
    return [
        ChipWindow(chip=c.name, start_gw=c.start_event, stop_gw=c.stop_event) for c in chips
    ]


def bench_boost_ev(boosted_result: OptimizationResult,
                   normal_result: OptimizationResult) -> float:
    """EV = boosted objective minus normal objective, both solved off the same
    squad and transfer rules. NOT the sum of the boosted solve's "bench": with
    every bench weight at 1.0 the solver is indifferent to which four players it
    labels bench, so that sum was an arbitrary tie -- live GW13 2026-27 it
    benched Alisson, Palmer and Gross and read "PLAY, +18.4" for a real bench
    of 7.7. The objective difference does not depend on the labels."""
    return boosted_result.objective_value - normal_result.objective_value


def triple_captain_ev(result: OptimizationResult, ev_by_code: dict[int, float]) -> float:
    """EV = the *extra* uplift from 3x instead of the normal 2x captain multiplier
    (i.e. one more multiple of the captain's ev), not the captain's total score."""
    if result.captain is None:
        return 0.0
    return ev_by_code.get(result.captain, 0.0)


def free_hit_ev(free_hit_result: OptimizationResult, normal_result: OptimizationResult,
                gw_projections: pd.DataFrame) -> float:
    """EV = what the best one-week XI scores over our own XI that GW, hits
    included, scaled to what such gains have really paid (FREE_HIT_REALISED)."""
    gain = (week_points(gw_projections, free_hit_result.squad)
            - week_points(gw_projections, normal_result.squad)
            + REAL_HIT_COST * normal_result.hits)
    return FREE_HIT_REALISED * gain


def wildcard_ev(wildcard_result: OptimizationResult, normal_result: OptimizationResult) -> float:
    """EV = horizon value of a fully re-optimized squad minus the current squad's
    trajectory value, per plan §5."""
    return wildcard_result.objective_value - normal_result.objective_value


@dataclass
class ChipRecommendation:
    chip: str
    gw: int
    ev: float


# The wildcard is insurance: it is worth what an injury crisis makes it worth,
# which no plan can see coming. So a gain under one hit's cost is model noise,
# not a reason to take a week from a chip with a real edge (live 2026-11-10:
# wildcard +1.76 took GW11 from Triple Captain's best week), and it keeps its
# play bar until the window is nearly shut. The free hit was here too until
# 2026-12-23, which held it for GW19, the weakest of its last three weeks.
INSURANCE = ("wildcard",)
INSURANCE_NOISE = REAL_HIT_COST


def plan_chips(
    chip_windows: list[ChipWindow], ev_by_chip_gw: dict[tuple[str, int], float]
) -> list[ChipRecommendation]:
    """Assign each chip window a GW inside it, at most one chip per GW (FPL
    rule), maximising total EV: a max-weight matching of windows to GWs.
    Picking each chip's best week independently put TC, FH and WC all on GW8.
    Every window with a candidate gets a week, since first-half chips are lost
    at the GW19 deadline. `ev_by_chip_gw` is precomputed by the caller, so this
    is testable without the optimizer."""
    cands = [
        {gw: ev for (chip, gw), ev in ev_by_chip_gw.items()
         if chip == w.chip and w.start_gw <= gw <= w.stop_gw}
        for w in chip_windows
    ]
    rows = [i for i, c in enumerate(cands) if c]
    gws = sorted({gw for c in cands for gw in c})
    if not rows:
        return []
    invalid = -1e9
    score = np.full((len(rows), len(gws)), invalid)
    for r, i in enumerate(rows):
        insurance = chip_windows[i].chip in INSURANCE
        for gw, ev in cands[i].items():
            # noise-level insurance competes for nothing, and waits: later is better
            col = gws.index(gw)
            score[r, col] = 1e-6 * col if insurance and ev < INSURANCE_NOISE else ev
    return [
        ChipRecommendation(chip=chip_windows[rows[r]].chip, gw=gws[c],
                           ev=float(cands[rows[r]][gws[c]]))
        for r, c in zip(*linear_sum_assignment(score, maximize=True), strict=True)
        if score[r, c] > invalid
    ]


def chip_alert(current_gw: int, current_week_ev: float, planned: ChipRecommendation) -> bool:
    """Fire the chip THIS gameweek instead of waiting for its planned gameweek —
    true when we're already at the planned gw, or a better opportunity has shown
    up now than what's still projected for later (extreme fixture, unexpected
    DGW news, etc.)."""
    if current_gw == planned.gw:
        return True
    if current_gw > planned.gw:
        return False  # missed window, caller should re-plan
    return current_week_ev > planned.ev


def evaluate_chip_windows(
    chip_windows: list[ChipWindow],
    projections_by_gw: dict[int, pd.DataFrame],
    base_input: OptimizerInput,
    decay: float = 0.84,
    static: pd.DataFrame | None = None,
    lookahead: int | None = None,
) -> dict[tuple[str, int], float]:
    """Drives the optimizer across every feasible candidate GW in each chip's
    window. Expensive (one solve per candidate GW, some chips need two solves to
    get a delta) — this is what Phase 6's backtest calls once per GW using the
    projections it already has for that GW, not a full standalone horizon scan.
    """
    ev_by_chip_gw: dict[tuple[str, int], float] = {}
    wc_gains: dict[int, float] | None = None
    if static is None and projections_by_gw:
        static = pd.concat([f[_STATIC] for f in projections_by_gw.values()])
    normal: dict[int, OptimizationResult] = {}  # the no-chip week, shared by the chips
    for window in chip_windows:
        if not any(window.start_gw <= gw <= window.stop_gw for gw in projections_by_gw):
            continue  # opens beyond the projected weeks
        if window.chip == "wildcard":
            if wc_gains is None:
                wc_gains = simulate_wildcard_gains(projections_by_gw, base_input,
                                                   decay=decay, static=static,
                                                   lookahead=lookahead)
            for gw, gain in wc_gains.items():
                if max(window.start_gw, WILDCARD_EARLIEST_GW) <= gw <= window.stop_gw:
                    ev_by_chip_gw[("wildcard", gw)] = gain
            continue
        for gw in range(window.start_gw, window.stop_gw + 1):
            if gw not in projections_by_gw:
                continue
            # owned players whose club blanks that week stay in at zero EV: absent,
            # they would leave for free and take their sale value with them
            gw_projections = with_owned(projections_by_gw[gw], base_input.current_squad, static)
            ev_by_code = dict(
                zip(gw_projections["code"], gw_projections["total_ev"], strict=True)
            )
            # the caller's transfer rules (hit cost, penalty, hit cap) carry
            # through, so chip and no-chip weeks are judged the same way
            normal_input = replace(base_input, projections=gw_projections, chip_mode=None)
            if gw not in normal:
                normal[gw] = optimize(normal_input)
            normal_result = normal[gw]
            if normal_result.status != "Optimal":
                continue

            if window.chip == "bboost":
                boosted_input = OptimizerInput(
                    **{**vars(normal_input), "chip_mode": "bench_boost"}
                )
                boosted_result = optimize(boosted_input)
                if boosted_result.status != "Optimal":
                    continue
                ev = bench_boost_ev(boosted_result, normal_result)
            elif window.chip == "3xc":
                ev = triple_captain_ev(normal_result, ev_by_code)
            elif window.chip == "freehit":
                fh_result = optimize(replace(normal_input, chip_mode="free_hit"))
                if fh_result.status != "Optimal":
                    continue
                ev = free_hit_ev(fh_result, normal_result, gw_projections)
            else:
                continue
            ev_by_chip_gw[(window.chip, gw)] = ev
    return ev_by_chip_gw


# --------------------------------------------------------------------------
# The wildcard, priced by simulating both paths.
#
# The single-solve comparator (wildcard_ev against "N free transfers at once")
# is biased whichever N it uses: N = the horizon (as cli.optimize did) hands the
# no-wildcard path eight transfers in week one, each scoring for all eight
# weeks -- so a wildcard gained ~+2 on almost any squad -- while N = 4 over four
# weeks inflates it. Real free transfers arrive one a week, so the k-th one
# only scores for the weeks after it. Simulating both paths week by week (the
# same optimizer, one free transfer a week, real hit costs) is the comparison
# the decision is actually about.


_STATIC = ["code", "position", "team_id", "price"]


def with_owned(frame: pd.DataFrame, owned: set[int], static: pd.DataFrame) -> pd.DataFrame:
    """`frame` plus the owned players it has no projection for, at zero EV. A
    player absent from the MILP is dropped for free instead of being sold."""
    fill = static[static["code"].isin(owned - set(frame["code"]))].drop_duplicates("code")
    if fill.empty:
        return frame
    return pd.concat([frame, fill[_STATIC].assign(total_ev=0.0)], ignore_index=True)


def _decision_frame(projections_by_gw: dict[int, pd.DataFrame], gws: list[int],
                    k: int, decay: float, owned: set[int],
                    static: pd.DataFrame, lookahead: int | None = None) -> pd.DataFrame:
    """The optimizer's input at gws[k]: each player's EV over the next
    `lookahead` weeks of the path (all of them by default), decayed from that
    week -- what total_ev is for the live decision. Owned players with no
    projection are carried at zero EV, as cli.optimize does: a player absent
    from the MILP would be dropped for free instead of costing a transfer."""
    parts = []
    ahead = gws[k:] if lookahead is None else gws[k:k + lookahead]
    for j, g in enumerate(ahead):
        f = projections_by_gw[g][[*_STATIC, "total_ev"]].copy()
        f["total_ev"] = f["total_ev"] * decay**j
        parts.append(f)
    frame = (pd.concat(parts)
             .groupby(_STATIC, as_index=False)["total_ev"]
             .sum())
    return with_owned(frame, owned, static)


def week_points(frame: pd.DataFrame, squad: set[int]) -> float:
    """Best legal XI plus captain from `squad` on one week's EV. Greedy is exact
    here: each position's minimum from its best players, then the remaining
    places from the best of the rest under each maximum."""
    own = frame[frame["code"].isin(squad)].sort_values("total_ev", ascending=False)
    xi: list[float] = []
    count = dict.fromkeys(XI_BOUNDS, 0)
    taken: set[int] = set()
    for pos, (lo, _) in XI_BOUNDS.items():
        for row in own[own["position"] == pos].head(lo).itertuples():
            xi.append(row.total_ev)
            taken.add(row.code)
            count[pos] += 1
    for row in own.itertuples():
        if len(xi) >= XI_SIZE:
            break
        if row.code in taken or count[row.position] >= XI_BOUNDS[row.position][1]:
            continue
        xi.append(row.total_ev)
        taken.add(row.code)
        count[row.position] += 1
    return float(sum(xi) + (max(xi) if xi else 0.0))


@dataclass
class _PathState:
    squad: set[int]
    purchase_prices: dict[int, int]
    bank: int
    free_transfers: int


def _step(projections_by_gw, gws, k, state: _PathState, base_input: OptimizerInput,
          decay: float, chip_mode: str | None, static: pd.DataFrame,
          lookahead: int | None = None) -> tuple[float, _PathState] | None:
    frame = _decision_frame(projections_by_gw, gws, k, decay, state.squad, static,
                            lookahead)
    res = optimize(replace(
        base_input, projections=frame, current_squad=state.squad,
        purchase_prices=state.purchase_prices, bank=state.bank,
        free_transfers=state.free_transfers, chip_mode=chip_mode,
        penalize_chip_transfers=True,
    ))
    if res.status != "Optimal":
        return None
    # Every move, the wildcard's included, pays the weekly advice's per-transfer
    # penalty: a move is worth counting only if its edge clears model noise.
    pts = (week_points(projections_by_gw[gws[k]], res.squad) - REAL_HIT_COST * res.hits
           - base_input.transfer_penalty * len(res.transfers_in))
    price = dict(zip(frame["code"], frame["price"], strict=True))
    sale = sum(_selling_price(int(price[c]), int(state.purchase_prices.get(c, price[c])))
               for c in res.transfers_out if c in price)
    cost = sum(int(price[c]) for c in res.transfers_in)
    pp = {c: v for c, v in state.purchase_prices.items() if c not in res.transfers_out}
    pp.update({c: int(price[c]) for c in res.transfers_in})
    # a wildcard week carries the count over: none spent, none banked
    ft = (state.free_transfers if chip_mode == "wildcard" else
          min(MAX_BANKED_FT, max(0, state.free_transfers - len(res.transfers_in)) + 1))
    return pts, _PathState(set(res.squad), pp, int(state.bank + sale - cost), ft)


def simulate_wildcard_gains(
    projections_by_gw: dict[int, pd.DataFrame],
    base_input: OptimizerInput,
    decay: float = 0.84,
    max_start_weeks: int | None = None,
    static: pd.DataFrame | None = None,
    lookahead: int | None = None,
) -> dict[int, float]:
    """gw -> what playing the wildcard in that gw gains over not playing it,
    both paths then spending one free transfer a week through the end of the
    projected weeks. Decayed from the first week, like everything the
    optimizer compares. The no-wildcard path is simulated once; each candidate
    week branches off its state (n + n(n+1)/2 solves for n weeks).

    `static` ({code, position, team_id, price}) prices owned players that have
    no projection in some week; by default whatever the weekly frames hold.
    `lookahead` is how many weeks each simulated decision sees (the live
    optimizer's horizon); by default the rest of the path."""
    gws = sorted(projections_by_gw)
    if not gws or not base_input.current_squad:
        return {}
    if static is None:
        static = pd.concat([projections_by_gw[g][_STATIC] for g in gws])
    static = static[_STATIC].dropna()
    state = _PathState(set(base_input.current_squad), dict(base_input.purchase_prices),
                       int(base_input.bank), int(base_input.free_transfers))
    states, base_pts = [], []
    for k in range(len(gws)):
        states.append(state)
        r = _step(projections_by_gw, gws, k, state, base_input, decay, None, static,
                  lookahead)
        if r is None:
            break
        pts, state = r
        base_pts.append(pts)
    n = len(base_pts)
    starts = range(n if max_start_weeks is None else min(n, max_start_weeks))
    gains: dict[int, float] = {}
    for t in starts:
        st, total = states[t], 0.0
        for k in range(t, n):
            r = _step(projections_by_gw, gws, k, st, base_input, decay,
                      "wildcard" if k == t else None, static, lookahead)
            if r is None:
                total = None
                break
            pts, st = r
            total += decay**k * (pts - base_pts[k])
        if total is not None:
            gains[gws[t]] = float(total)
    return gains


# --------------------------------------------------------------------------
# The weekly verdict per chip: checked every run, published whatever it says.


def chip_verdicts(
    current_gw: int,
    windows: list[ChipWindow],
    ev_by_chip_gw: dict[tuple[str, int], float],
    plan: list[ChipRecommendation],
    bars: dict[str, float] | None = None,
) -> dict[tuple[str, int, int], dict]:
    """Play now, planned for later, or hold -- for each unused window, keyed
    (chip, start_gw, stop_gw). `windows` are the chips still unused.

    "play" needs both: this week is where plan_chips puts the chip (no better
    week for it in sight, one chip a week), and its value clears the chip's
    bar. The bar shrinks as the window runs out of spare weeks -- full while
    the weeks left are at least twice the unused chips that must fit into
    them, zero when there are no more weeks than chips -- because an expired
    chip is worth nothing, so a modest week then beats waiting.
    """
    bars = PLAY_BARS if bars is None else bars
    # The bar is the price of waiting for a better week nobody can see yet.
    # Once the projected weeks reach the end of a window (bar one), there is
    # no such week: the plan's week IS the best one, so play on the plan.
    # (Not the INSURANCE chips: what they wait for is not in any projection.)
    # Without this every first-half chip read "hold" through GW11 of 2026-27:
    # no doubles, so no single week ever cleared a bar built for doubles.
    seen_to = max((gw for _, gw in ev_by_chip_gw), default=current_gw)
    out: dict[tuple[str, int, int], dict] = {}
    for w in windows:
        if w.stop_gw < current_gw:
            continue
        cands = {gw: ev for (chip, gw), ev in ev_by_chip_gw.items()
                 if chip == w.chip and w.start_gw <= gw <= w.stop_gw}
        rec = next((r for r in plan if r.chip == w.chip
                    and w.start_gw <= r.gw <= w.stop_gw), None)
        weeks_left = w.stop_gw - max(current_gw, w.start_gw) + 1
        sharing = sum(1 for o in windows if o.stop_gw == w.stop_gw)
        spare = max(0.0, min(1.0, (weeks_left - sharing) / max(1, sharing)))
        if w.stop_gw - seen_to <= 1 and w.chip not in INSURANCE:
            spare = 0.0
        bar = round(bars.get(w.chip, 0.0) * spare, 1)
        best_gw = max(cands, key=cands.get) if cands else None
        v = {
            "this_week_ev": round(cands[current_gw], 1) if current_gw in cands else None,
            "best_gw": best_gw,
            "best_ev": round(cands[best_gw], 1) if best_gw is not None else None,
            "planned_gw": rec.gw if rec else None,
            "bar": bar,
            "weeks_left": weeks_left,
        }
        if current_gw < w.start_gw:
            v["advice"] = "not_yet"
        elif rec is not None and rec.gw == current_gw and rec.ev >= bar:
            v["advice"] = "play"
        elif rec is not None and rec.gw > current_gw and rec.ev >= bar:
            v["advice"] = "planned"
        else:
            v["advice"] = "hold"
        out[(w.chip, w.start_gw, w.stop_gw)] = v
    return out


def decide_chips(
    windows: list[ChipWindow],
    projections_by_gw: dict[int, pd.DataFrame],
    base_input: OptimizerInput,
    decay: float,
    static: pd.DataFrame,
    lookahead: int,
) -> tuple[list[ChipRecommendation], dict[tuple[str, int, int], dict]]:
    """(plan, this week's verdicts) for the unused `windows`. The site publishes
    this answer and the season replay plays it."""
    ev = evaluate_chip_windows(windows, projections_by_gw, base_input, decay=decay,
                               static=static, lookahead=lookahead)
    plan = plan_chips(windows, ev)
    if not projections_by_gw:
        return plan, {}
    return plan, chip_verdicts(min(projections_by_gw), windows, ev, plan)


def wildcard_team(frame: pd.DataFrame, base_input: OptimizerInput,
                  static: pd.DataFrame) -> OptimizationResult:
    """The squad to rebuild to; `frame` scores players as the weekly decision does."""
    return optimize(replace(
        base_input, chip_mode="wildcard",
        projections=with_owned(frame, base_input.current_squad, static).fillna(
            {"xi_ev": 0.0, "cap_ev": 0.0})))


def free_hit_team(week: pd.DataFrame, base_input: OptimizerInput,
                  static: pd.DataFrame) -> OptimizationResult:
    """The free hit's one-week team; `week`'s total_ev is the lineup score."""
    return optimize(replace(
        base_input, chip_mode="free_hit",
        projections=with_owned(week, base_input.current_squad, static)))
