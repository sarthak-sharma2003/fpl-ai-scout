"""MILP optimizer — plan §7 formulation, §Phase4.

Solves ONE gameweek's squad/XI/captain/transfer decision per call, using
horizon-collapsed EV (`total_ev[p] = sum_t decay^t * ev[p][t]` for t=1..horizon,
computed by the caller before calling optimize()) rather than true multi-period
time-indexed variables — this is the plan's own sanctioned fallback ("solve GW+1
transfers exactly with horizon EVs as terminal values... standard approach, plenty
good") for keeping the solve fast and debuggable. Chip timing across future GWs is
chip_planner.py's job (Phase 5); this module decides the single upcoming GW given a
chip_mode flag, per plan §7's "solver re-runs with mode flags, not extra binaries".

Bench has 4 slots, not the plan's literal 3 (`bench_k[p][t] bench slot k in {1,2,3}`,
weights `[0.25, 0.15, 0.05]`): 15-11 = 4 players sit out, and one of those four must
be the backup goalkeeper (FPL only auto-subs a GK for a GK). The backup GK isn't
competing for autosub priority with the 3 outfield bench spots — a real second
keeper only plays if the starter is unexpectedly out, not by bench-order — so it
gets weight ~0 in the objective while the 3 outfield slots keep the plan's exact
weights.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd
import pulp

POSITIONS = ["GKP", "DEF", "MID", "FWD"]
SQUAD_COUNTS = {"GKP": 2, "DEF": 5, "MID": 5, "FWD": 3}
XI_BOUNDS = {"GKP": (1, 1), "DEF": (3, 5), "MID": (2, 5), "FWD": (1, 3)}
XI_SIZE = 11
SQUAD_SIZE = 15
BENCH_WEIGHTS = (0.25, 0.15, 0.05)  # 3 outfield bench slots, per plan §7
# Tie-breakers. At zero, "sell Ederson" and "sell the £4.0m backup" scored the
# same and the solver version chose. Between equal teams, keep more money (per
# £0.1m), then the backup keeper likelier to play. Too small to change a real
# decision: £10m left over is worth 0.1 points.
MONEY_WEIGHT = 0.001
BENCH_GK_WEIGHT = 0.0001
DEFAULT_HIT_COST = 4
DEFAULT_MAX_PER_CLUB = 3
# q90 blend weight for the captain score (issue #4): cap_ev = (1-w)*mean + w*q90,
# current-GW only. Swept on 2024-25 (see data/reports/p1_captaincy_sweep.md),
# validated once on 2025-26.
CAPTAIN_Q90_WEIGHT = 0.5

CHIP_MODES = {None, "wildcard", "free_hit", "bench_boost", "triple_captain"}


@dataclass
class OptimizerInput:
    projections: pd.DataFrame  # columns: code, position, team_id, price, total_ev
    current_squad: set[int]
    purchase_prices: dict[int, int]  # code -> price paid (same units as `price`)
    bank: int  # tenths of a million, e.g. 1000 == £100.0m
    free_transfers: int
    chip_mode: str | None = None
    hit_cost: int = DEFAULT_HIT_COST
    # EV charge per transfer made (free ones included): a banked free transfer
    # has option value next week, so even a "free" move isn't free. 0 = old
    # behavior. Ignored under wildcard/free_hit (those don't consume FTs)...
    transfer_penalty: float = 0.0
    # ...unless this is set: when VALUING a wildcard (chip_planner),
    # every move must still clear the penalty as a noise threshold. Otherwise a
    # rebuild of 13 players on ~1-point edges each -- all inside model noise --
    # reads as a +18 "gain" on a squad that is not broken.
    penalize_chip_transfers: bool = False
    # hard cap on hits taken in one gameweek (None = uncapped, old behavior)
    max_hits: int | None = None
    max_per_club: int = DEFAULT_MAX_PER_CLUB
    bench_weights: tuple[float, float, float] = BENCH_WEIGHTS
    # Codes barred from the STARTING XI while still buyable for the bench. Used
    # for the season-opening minutes floor (pipeline.xi_minutes_floor): a
    # rotation risk is a bad starter but a perfectly good cheap bench body, and
    # an EV tilt cannot express that difference — it scales both the same way,
    # and on a ~0 EV bench player it scales nothing at all.
    xi_excluded: set[int] = field(default_factory=set)
    time_limit_seconds: float = 30.0


@dataclass
class OptimizationResult:
    status: str
    squad: set[int] = field(default_factory=set)
    starting_xi: set[int] = field(default_factory=set)
    bench_order: list[int] = field(default_factory=list)  # 3 outfield, best-first
    bench_gk: int | None = None
    captain: int | None = None
    vice_captain: int | None = None
    transfers_in: set[int] = field(default_factory=set)
    transfers_out: set[int] = field(default_factory=set)
    hits: int = 0
    objective_value: float = 0.0


def _selling_price(now_price: int, purchase_price: int) -> int:
    """FPL sell-on rule: 50% of profit, rounded down to nearest 0.1m; a loss is
    sold at current (lower) value, no further penalty."""
    if now_price <= purchase_price:
        return now_price
    profit = now_price - purchase_price
    return purchase_price + profit // 2


def _drop_dominated(inp: OptimizerInput) -> pd.DataFrame:
    """The projections without players no best squad needs: the same score solves
    about three times faster.

    A player goes when eight other clubs each have someone in his position who is
    no dearer and no worse on every score. The other 14 picks can rule out seven
    of those clubs at most (three clubs at the cap of three, four team-mates in
    his position), so there is always someone at least as good to take instead."""
    df = inp.projections.reset_index(drop=True)
    if inp.xi_excluded:
        return df
    keep = df["code"].isin(inp.current_squad).to_numpy(copy=True)
    for _, d in df.groupby("position"):
        scores = d[[c for c in ("total_ev", "cap_ev") if c in d]].to_numpy()
        price, order = d["price"].to_numpy(), np.arange(len(d))
        # [q, p]: q at least as good as p; of two equals only the later one can go
        beats = (scores[:, None] >= scores[None]).all(axis=2) & (price[:, None] <= price[None])
        beats &= ~beats.T | (order[:, None] < order[None])
        clubs = pd.get_dummies(d["team_id"]).to_numpy(dtype=int)
        keep[d.index] |= ((beats.T.astype(int) @ clubs) > 0).sum(axis=1) < 8
    return df[keep]


def optimize(inp: OptimizerInput) -> OptimizationResult:
    if inp.chip_mode not in CHIP_MODES:
        raise ValueError(f"unknown chip_mode {inp.chip_mode!r}")

    df = _drop_dominated(inp).set_index("code", drop=False)
    codes = list(df.index)
    ev = df["total_ev"].to_dict()
    # Captain score (issue #4): the armband pays out THIS gameweek only, so its
    # marginal value is a current-GW number (optionally q90-blended for ceiling),
    # not the horizon-collapsed total_ev. Optional column; absent -> old behavior.
    cap_score = df["cap_ev"].to_dict() if "cap_ev" in df.columns else ev
    price = df["price"].to_dict()
    position = df["position"].to_dict()
    team = df["team_id"].to_dict()

    prob = pulp.LpProblem("fplscout_optimize", pulp.LpMaximize)

    squad = pulp.LpVariable.dicts("squad", codes, cat="Binary")
    xi = pulp.LpVariable.dicts("xi", codes, cat="Binary")
    cap = pulp.LpVariable.dicts("cap", codes, cat="Binary")
    vice = pulp.LpVariable.dicts("vice", codes, cat="Binary")
    bench1 = pulp.LpVariable.dicts("bench1", codes, cat="Binary")
    bench2 = pulp.LpVariable.dicts("bench2", codes, cat="Binary")
    bench3 = pulp.LpVariable.dicts("bench3", codes, cat="Binary")
    buy = pulp.LpVariable.dicts("buy", codes, cat="Binary")
    sell = pulp.LpVariable.dicts("sell", codes, cat="Binary")
    hits = pulp.LpVariable("hits", lowBound=0, cat="Integer")

    cap_multiplier = 3 if inp.chip_mode == "triple_captain" else 2
    # captain term below is ev*(xi+cap), i.e. 1x for playing + cap_multiplier-1x
    # extra for captaincy, so total captain contribution = cap_multiplier * ev.
    cap_extra = cap_multiplier - 1

    if inp.chip_mode == "bench_boost":
        bench_weights = (1.0, 1.0, 1.0)
        bench_gk_weight = 1.0
    else:
        bench_weights = inp.bench_weights
        bench_gk_weight = BENCH_GK_WEIGHT

    bench_gk = {c: squad[c] - xi[c] - bench1[c] - bench2[c] - bench3[c] for c in codes}

    was_owned = {c: 1 if c in inp.current_squad else 0 for c in codes}
    sale_value = pulp.lpSum(
        _selling_price(price[c], inp.purchase_prices.get(c, price[c])) * sell[c]
        for c in codes
        if was_owned[c] == 1
    )
    buy_cost = pulp.lpSum(price[c] * buy[c] for c in codes if was_owned[c] == 0)

    # vice term: small weight so the vice is the NEXT-best captain candidate
    # rather than solver-arbitrary (it had no objective term at all before —
    # and autosub promotes the vice when the captain blanks, so arbitrary was
    # a real cost). 0.1 ~ rough P(captain plays 0 minutes); small enough to
    # never distort squad/XI choice.
    VICE_WEIGHT = 0.1
    prob += (
        pulp.lpSum(
            ev[c] * xi[c]
            + cap_extra * cap_score[c] * cap[c]
            + VICE_WEIGHT * cap_score[c] * vice[c]
            for c in codes
        )
        + pulp.lpSum(
            bench_weights[0] * ev[c] * bench1[c]
            + bench_weights[1] * ev[c] * bench2[c]
            + bench_weights[2] * ev[c] * bench3[c]
            for c in codes
        )
        + pulp.lpSum(bench_gk_weight * ev[c] * bench_gk[c] for c in codes)
        + MONEY_WEIGHT * (sale_value - buy_cost)
        - inp.hit_cost * hits
        - (
            0.0
            if inp.chip_mode in ("wildcard", "free_hit") and not inp.penalize_chip_transfers
            else inp.transfer_penalty
        )
        * pulp.lpSum(buy[c] for c in codes)
    )

    # squad composition
    prob += pulp.lpSum(squad[c] for c in codes) == SQUAD_SIZE
    for pos, count in SQUAD_COUNTS.items():
        prob += pulp.lpSum(squad[c] for c in codes if position[c] == pos) == count

    # XI: subset of squad, formation-legal
    prob += pulp.lpSum(xi[c] for c in codes) == XI_SIZE
    for c in codes:
        if c in inp.xi_excluded:
            prob += xi[c] == 0
    for c in codes:
        prob += xi[c] <= squad[c]
    for pos, (lo, hi) in XI_BOUNDS.items():
        pos_xi = pulp.lpSum(xi[c] for c in codes if position[c] == pos)
        prob += pos_xi >= lo
        prob += pos_xi <= hi

    # bench slots: distinct, subset of squad minus xi, each player at most one slot
    # The three autosub slots are outfield: FPL only subs a keeper for a keeper,
    # so the backup GK is always the bench_gk leftover. Without this the
    # backup GK took bench1 and earned 0.25 of his EV as autosub credit.
    for c in codes:
        prob += bench1[c] + bench2[c] + bench3[c] <= squad[c] - xi[c]
        if position[c] == "GKP":
            prob += bench1[c] + bench2[c] + bench3[c] == 0
    prob += pulp.lpSum(bench1[c] for c in codes) == 1
    prob += pulp.lpSum(bench2[c] for c in codes) == 1
    prob += pulp.lpSum(bench3[c] for c in codes) == 1
    for c in codes:
        prob += bench_gk[c] >= 0
        prob += bench_gk[c] <= 1

    # captain / vice: both in XI, distinct
    prob += pulp.lpSum(cap[c] for c in codes) == 1
    prob += pulp.lpSum(vice[c] for c in codes) == 1
    for c in codes:
        prob += cap[c] <= xi[c]
        prob += vice[c] <= xi[c]
        prob += cap[c] + vice[c] <= 1

    # club cap
    clubs = set(team.values())
    for club in clubs:
        prob += (
            pulp.lpSum(squad[c] for c in codes if team[c] == club) <= inp.max_per_club
        )

    # transfer flow: squad[c] - was_owned[c] == buy[c] - sell[c]
    for c in codes:
        prob += squad[c] - was_owned[c] == buy[c] - sell[c]
        if was_owned[c] == 0:
            prob += sell[c] == 0
        else:
            prob += buy[c] == 0

    total_buys = pulp.lpSum(buy[c] for c in codes)
    if inp.chip_mode in ("wildcard", "free_hit"):
        prob += hits == 0
    else:
        prob += hits >= total_buys - inp.free_transfers
        if inp.max_hits is not None:
            prob += hits <= inp.max_hits

    # budget: cost of squad <= bank + proceeds from sold players + value already
    # tied up in retained players (retained players' current price counts as
    # already "spent", so budget constraint is: new spend on bought players <=
    # bank + selling proceeds of departed players).
    prob += buy_cost <= inp.bank + sale_value

    solver = pulp.HiGHS(msg=False, timeLimit=inp.time_limit_seconds, gapRel=0)
    prob.solve(solver)
    status = pulp.LpStatus[prob.status]

    if status != "Optimal":
        return OptimizationResult(status=status)

    def _on(var_dict: dict) -> set[int]:
        return {c for c in codes if var_dict[c].value() and var_dict[c].value() > 0.5}

    squad_set = _on(squad)
    xi_set = _on(xi)
    bench1_set = _on(bench1)
    bench2_set = _on(bench2)
    bench3_set = _on(bench3)
    bench_gk_set = {c for c in codes if bench_gk[c].value() and bench_gk[c].value() > 0.5}

    result = OptimizationResult(
        status=status,
        squad=squad_set,
        starting_xi=xi_set,
        bench_order=[
            next(iter(bench1_set), None),
            next(iter(bench2_set), None),
            next(iter(bench3_set), None),
        ],
        bench_gk=next(iter(bench_gk_set), None),
        captain=next(iter(_on(cap)), None),
        vice_captain=next(iter(_on(vice)), None),
        transfers_in=_on(buy),
        transfers_out=_on(sell),
        hits=int(round(hits.value() or 0)),
        objective_value=pulp.value(prob.objective) or 0.0,
    )
    # The XI, bench order and armband pay out THIS gameweek only, but total_ev
    # is the horizon sum: picking the lineup on it benched Anderson (4.1 this
    # week) for McAtee (3.7) because McAtee's next month looked kinder. Optional
    # `xi_ev` column (this gameweek's EV) re-picks the lineup from the squad
    # just chosen; the squad and objective_value are untouched, so transfer and
    # chip decisions don't move. Absent -> old behavior.
    if "xi_ev" in df.columns:
        mine = inp.projections[inp.projections["code"].isin(squad_set)]
        lineup = optimize(
            replace(
                inp,
                projections=mine.assign(total_ev=mine["xi_ev"]).drop(columns="xi_ev"),
                current_squad=squad_set, free_transfers=0, max_hits=0, bank=0,
            )
        )
        if lineup.status == "Optimal":
            result = replace(
                result,
                starting_xi=lineup.starting_xi, bench_order=lineup.bench_order,
                bench_gk=lineup.bench_gk, captain=lineup.captain,
                vice_captain=lineup.vice_captain,
            )
    return result


@dataclass
class AlternativeMove:
    out_code: int
    in_code: int
    position: str
    net_ev: float  # ev gain minus hit cost if this swap would need one
    would_need_hit: bool


def top_alternative_moves(
    projections: pd.DataFrame,
    current_squad: set[int],
    purchase_prices: dict[int, int],
    bank: int,
    free_transfers: int,
    hit_cost: int = DEFAULT_HIT_COST,
    n: int = 5,
) -> list[AlternativeMove]:
    """Single-swap suggestions ranked by net EV — "Palmer IN +8.4" per plan §7,
    the human-readable margin on top of the optimizer's actual (possibly
    multi-swap) recommendation. Deliberately simple enumeration, not another
    MILP solve: for each (owned player, same-position replacement) pair that
    fits the budget, net_ev = ev gain, minus a hit cost if this single swap
    would exceed the free transfers available. This ranks *individual* swaps in
    isolation (their combination is what optimize() actually solves for), which
    is what the UI mock's per-move EV delta shows.
    """
    df = projections.set_index("code", drop=False)
    owned = df.loc[df.index.isin(current_squad)]
    candidates = df.loc[~df.index.isin(current_squad)]

    moves: list[AlternativeMove] = []
    for out_code, out_row in owned.iterrows():
        position = out_row["position"]
        purchase_price = purchase_prices.get(out_code, out_row["price"])
        sale_value = _selling_price(int(out_row["price"]), int(purchase_price))
        available_budget = bank + sale_value
        same_position = candidates[candidates["position"] == position]
        affordable = same_position[same_position["price"] <= available_budget]
        for in_code, in_row in affordable.iterrows():
            ev_gain = float(in_row["total_ev"] - out_row["total_ev"])
            would_need_hit = free_transfers < 1
            net_ev = ev_gain - (hit_cost if would_need_hit else 0)
            moves.append(
                AlternativeMove(
                    out_code=out_code,
                    in_code=in_code,
                    position=position,
                    net_ev=net_ev,
                    would_need_hit=would_need_hit,
                )
            )
    moves.sort(key=lambda m: m.net_ev, reverse=True)
    return moves[:n]
