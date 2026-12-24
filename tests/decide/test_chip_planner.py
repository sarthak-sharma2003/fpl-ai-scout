from __future__ import annotations

import pandas as pd
import pytest

from fplscout.decide.chip_planner import (
    FREE_HIT_REALISED,
    ChipRecommendation,
    ChipWindow,
    bench_boost_ev,
    bgw_teams,
    chip_alert,
    chip_windows_from_bootstrap_chips,
    dgw_bgw_counts,
    evaluate_chip_windows,
    plan_chips,
    triple_captain_ev,
    wildcard_ev,
)
from fplscout.decide.optimizer import OptimizationResult, OptimizerInput


def test_dgw_bgw_counts_identifies_double_gameweek():
    fixtures = pd.DataFrame(
        {
            "season": ["2025-26"] * 3,
            "event": [10, 10, 10],
            "team_h": [1, 1, 3],
            "team_a": [2, 4, 4],
        }
    )
    counts = dgw_bgw_counts(fixtures)
    team1_row = counts[(counts["team_id"] == 1) & (counts["gw"] == 10)].iloc[0]
    assert team1_row["n_fixtures"] == 2
    assert team1_row["is_dgw"]
    team2_row = counts[(counts["team_id"] == 2) & (counts["gw"] == 10)].iloc[0]
    assert team2_row["n_fixtures"] == 1
    assert not team2_row["is_dgw"]


def test_bgw_teams_finds_teams_with_no_fixture():
    fixtures = pd.DataFrame(
        {"season": ["2025-26"] * 2, "event": [11, 11], "team_h": [1, 3], "team_a": [2, 4]}
    )
    result = bgw_teams(fixtures, "2025-26", 11, all_team_ids={1, 2, 3, 4, 5, 6})
    assert result == {5, 6}


def test_chip_windows_from_bootstrap_chips():
    class FakeChip:
        def __init__(self, name, start, stop):
            self.name = name
            self.start_event = start
            self.stop_event = stop

    chips = [FakeChip("wildcard", 2, 19), FakeChip("bboost", 1, 19)]
    windows = chip_windows_from_bootstrap_chips(chips)
    assert windows[0] == ChipWindow(chip="wildcard", start_gw=2, stop_gw=19)
    assert windows[1] == ChipWindow(chip="bboost", start_gw=1, stop_gw=19)


def test_bench_boost_ev_is_the_objective_gain_not_the_labelled_bench():
    boosted = OptimizationResult(status="Optimal", objective_value=70.0,
                                 bench_order=[10, 11, 12], bench_gk=13)
    normal = OptimizationResult(status="Optimal", objective_value=62.5)
    assert bench_boost_ev(boosted, normal) == pytest.approx(7.5)


def test_bench_boost_value_is_the_real_bench_not_a_solver_tie():
    """Owned squad, no transfers possible: the chip is worth the bench's EV
    minus the autosub credit the normal solve already gives it."""
    evs = {"GKP": [6, 2], "DEF": [6, 6, 6, 3, 1], "MID": [8, 8, 7, 7, 1.5],
           "FWD": [9, 8, 0.5]}
    rows, code = [], 0
    for pos, vals in evs.items():
        for ev in vals:
            code += 1
            rows.append({"code": code, "position": pos, "team_id": code,
                         "price": 50, "total_ev": float(ev)})
    frame = pd.DataFrame(rows)
    owned = set(frame["code"])
    base = OptimizerInput(projections=frame, current_squad=owned,
                          purchase_prices=dict.fromkeys(owned, 50), bank=0,
                          free_transfers=0, max_hits=0)
    ev = evaluate_chip_windows([ChipWindow("bboost", 1, 1)], {1: frame}, base)
    # The four weakest (2, 1.5, 1, 0.5 = 5.0) sit out. Boosting them gains
    # their 5.0 minus the autosub credit (at most a quarter) they already get.
    # The labelled-bench sum this replaced returned 11.0 here: it "benched" a
    # 7.0 midfielder, because XI and bench weigh the same under the chip.
    assert 5.0 * 0.75 <= ev[("bboost", 1)] <= 5.0


def test_triple_captain_ev_is_the_extra_multiple_not_total():
    result = OptimizationResult(status="Optimal", captain=42)
    ev_by_code = {42: 9.0}
    assert triple_captain_ev(result, ev_by_code) == pytest.approx(9.0)


def test_triple_captain_ev_zero_when_no_captain():
    result = OptimizationResult(status="Optimal", captain=None)
    assert triple_captain_ev(result, {}) == 0.0


def _two_squads(held_ev: float, other_ev: float) -> tuple[pd.DataFrame, set[int]]:
    """A held squad and an equally priced one, every player at the given EV."""
    rows = []
    for offset, ev in ((0, held_ev), (100, other_ev)):
        code = offset
        for pos, n in (("GKP", 2), ("DEF", 5), ("MID", 5), ("FWD", 3)):
            for _ in range(n):
                code += 1
                rows.append({"code": code, "position": pos, "team_id": code,
                             "price": 50, "total_ev": ev})
    return pd.DataFrame(rows), set(range(1, 16))


def test_free_hit_is_worth_the_share_of_its_forecast_gain_that_comes_true():
    frame, held = _two_squads(3.0, 4.0)
    base = OptimizerInput(projections=frame, current_squad=held,
                          purchase_prices=dict.fromkeys(held, 50), bank=0,
                          free_transfers=0, max_hits=0, transfer_penalty=1.5)
    ev = evaluate_chip_windows([ChipWindow("freehit", 2, 2)], {2: frame}, base)
    # 11 starters and the armband at +1 each. Charging 1.5 a swap, as the
    # weekly transfers do, called this squad-wide upgrade worthless.
    assert ev[("freehit", 2)] == pytest.approx(12.0 * FREE_HIT_REALISED)


def test_free_hit_is_worthless_on_the_best_squad():
    frame, held = _two_squads(4.0, 3.0)
    base = OptimizerInput(projections=frame, current_squad=held,
                          purchase_prices=dict.fromkeys(held, 50), bank=0,
                          free_transfers=0, max_hits=0)
    ev = evaluate_chip_windows([ChipWindow("freehit", 2, 2)], {2: frame}, base)
    assert ev[("freehit", 2)] == pytest.approx(0.0)


def test_an_expiring_free_hit_is_played_in_its_best_week_not_its_last():
    from fplscout.decide.chip_planner import chip_verdicts

    # GW17 2026-27: the window shuts at GW19 and GW19 is the weakest week.
    windows = [ChipWindow("freehit", 2, 19)]
    ev = {("freehit", 17): 3.3, ("freehit", 18): 3.6, ("freehit", 19): 1.5}
    v = chip_verdicts(17, windows, ev, plan_chips(windows, ev))[("freehit", 2, 19)]
    assert (v["advice"], v["planned_gw"]) == ("planned", 18)
    left = {k: x for k, x in ev.items() if k[1] >= 18}
    v = chip_verdicts(18, windows, left, plan_chips(windows, left))[("freehit", 2, 19)]
    assert v["advice"] == "play"


def test_free_hit_waits_for_a_blank_while_its_window_runs_past_the_forecast():
    from fplscout.decide.chip_planner import chip_verdicts

    windows = [ChipWindow("freehit", 20, 38)]
    ev = {("freehit", gw): 4.0 for gw in range(20, 28)} | {("freehit", 20): 4.5}
    v = chip_verdicts(20, windows, ev, plan_chips(windows, ev))[("freehit", 20, 38)]
    assert v["advice"] == "hold"


def test_wildcard_ev_is_the_delta():
    wc = OptimizationResult(status="Optimal", objective_value=100.0)
    normal = OptimizationResult(status="Optimal", objective_value=90.0)
    assert wildcard_ev(wc, normal) == pytest.approx(10.0)


def test_plan_chips_picks_best_gw_within_window():
    windows = [ChipWindow(chip="3xc", start_gw=1, stop_gw=5)]
    ev_lookup = {
        ("3xc", 1): 5.0,
        ("3xc", 2): 12.0,  # best
        ("3xc", 3): 8.0,
        ("3xc", 6): 99.0,  # outside window, must be ignored
    }
    recs = plan_chips(windows, ev_lookup)
    assert len(recs) == 1
    assert recs[0].chip == "3xc"
    assert recs[0].gw == 2
    assert recs[0].ev == 12.0


def test_plan_chips_skips_window_with_no_candidates():
    windows = [ChipWindow(chip="wildcard", start_gw=20, stop_gw=25)]
    recs = plan_chips(windows, {("wildcard", 5): 10.0})
    assert recs == []


def test_plan_chips_one_chip_per_gw_maximising_total():
    # The live GW6 bug: every chip's best week was GW8. FH keeps GW8 (biggest
    # loss if moved), WC takes its runner-up, TC its runner-up.
    windows = [
        ChipWindow(chip="3xc", start_gw=1, stop_gw=19),
        ChipWindow(chip="freehit", start_gw=2, stop_gw=19),
        ChipWindow(chip="wildcard", start_gw=2, stop_gw=19),
    ]
    ev_lookup = {
        ("3xc", 8): 7.6, ("3xc", 9): 7.0,
        ("freehit", 8): 20.5, ("freehit", 9): 10.0,
        ("wildcard", 8): 12.0, ("wildcard", 10): 11.0,
    }
    recs = {r.chip: r.gw for r in plan_chips(windows, ev_lookup)}
    assert recs == {"freehit": 8, "3xc": 9, "wildcard": 10}


def test_chip_alert_fires_at_planned_gw():
    planned = ChipRecommendation(chip="3xc", gw=12, ev=14.1)
    assert chip_alert(current_gw=12, current_week_ev=1.0, planned=planned) is True


def test_chip_alert_fires_early_when_current_week_beats_planned():
    planned = ChipRecommendation(chip="3xc", gw=12, ev=14.1)
    assert chip_alert(current_gw=8, current_week_ev=20.0, planned=planned) is True


def test_chip_alert_does_not_fire_when_current_week_is_worse():
    planned = ChipRecommendation(chip="3xc", gw=12, ev=14.1)
    assert chip_alert(current_gw=8, current_week_ev=5.0, planned=planned) is False


def test_chip_alert_false_after_window_missed():
    planned = ChipRecommendation(chip="3xc", gw=12, ev=14.1)
    assert chip_alert(current_gw=15, current_week_ev=999.0, planned=planned) is False


def _player(code, position, team_id, price, ev):
    return {
        "code": code, "position": position, "team_id": team_id,
        "price": price, "total_ev": ev,
    }


def test_evaluate_chip_windows_never_recommends_outside_valid_gw():
    squad = [
        _player(1, "GKP", 1, 40, 20), _player(2, "GKP", 2, 40, 50),
        _player(11, "DEF", 3, 40, 15), _player(12, "DEF", 4, 40, 15),
        _player(13, "DEF", 5, 40, 15), _player(14, "DEF", 6, 40, 15),
        _player(15, "DEF", 7, 40, 15),
        _player(21, "MID", 8, 40, 20), _player(22, "MID", 9, 40, 20),
        _player(23, "MID", 10, 40, 20), _player(24, "MID", 11, 40, 20),
        _player(25, "MID", 12, 40, 20),
        _player(31, "FWD", 13, 40, 25), _player(32, "FWD", 14, 40, 25),
        _player(33, "FWD", 15, 40, 25),
    ]
    universe = pd.DataFrame(squad)
    current_squad = {p["code"] for p in squad}
    base_input = OptimizerInput(
        projections=universe,
        current_squad=current_squad,
        purchase_prices={p["code"]: p["price"] for p in squad},
        bank=0,
        free_transfers=1,
    )
    windows = [ChipWindow(chip="bboost", start_gw=5, stop_gw=6)]
    # only gw 5 has projections available -> gw 6 must be skipped, not crash
    projections_by_gw = {5: universe}
    ev_by_chip_gw = evaluate_chip_windows(windows, projections_by_gw, base_input)
    assert all(gw == 5 for (_, gw) in ev_by_chip_gw)

    recs = plan_chips(windows, ev_by_chip_gw)
    assert len(recs) == 1
    assert recs[0].gw == 5


def _universe(owned_ev: float, pool_ev: float) -> tuple[pd.DataFrame, set[int]]:
    """15 owned players at `owned_ev` and 15 more at `pool_ev`, all one price,
    every player at his own club."""
    rows, owned, code = [], set(), 0
    for ev, own in ((owned_ev, True), (pool_ev, False)):
        for pos, n in (("GKP", 2), ("DEF", 5), ("MID", 5), ("FWD", 3)):
            for _ in range(n):
                code += 1
                rows.append(_player(code, pos, code, 40, ev))
                if own:
                    owned.add(code)
    return pd.DataFrame(rows), owned


def _wc_input(owned: set[int]) -> OptimizerInput:
    # the live decision's transfer rules (simulator.DECISION_HIT_COST etc.):
    # with free hits the no-wildcard path would rebuild in week one anyway
    return OptimizerInput(
        projections=None, current_squad=owned,
        purchase_prices=dict.fromkeys(owned, 40), bank=0, free_transfers=1,
        hit_cost=6, transfer_penalty=1.5, max_hits=1,
    )


def test_simulated_wildcard_beats_one_transfer_a_week_on_a_broken_squad():
    from fplscout.decide.chip_planner import simulate_wildcard_gains

    universe, owned = _universe(owned_ev=1.0, pool_ev=5.0)
    frames = {gw: universe for gw in (7, 8, 9)}
    gains = simulate_wildcard_gains(frames, _wc_input(owned), decay=1.0)
    assert set(gains) == {7, 8, 9}
    # rebuilding now beats rebuilding later, which beats never
    assert gains[7] > gains[8] > gains[9] > 0
    # the no-wildcard path still upgrades a player a week: the wildcard's
    # week-one edge is the 14 players it fixes early, not all 15 x 3 weeks
    assert gains[7] < 15 * 4.0 * 3


def test_no_wildcard_before_gw4_however_broken_the_squad_looks():
    universe, owned = _universe(owned_ev=1.0, pool_ev=5.0)
    ev = evaluate_chip_windows([ChipWindow("wildcard", 2, 19)],
                               {gw: universe for gw in (2, 3, 4, 5)}, _wc_input(owned))
    assert {gw for _, gw in ev} == {4, 5}


def test_simulated_wildcard_is_worthless_on_the_best_squad():
    from fplscout.decide.chip_planner import simulate_wildcard_gains

    universe, owned = _universe(owned_ev=5.0, pool_ev=1.0)
    gains = simulate_wildcard_gains({7: universe, 8: universe}, _wc_input(owned), decay=1.0)
    assert all(abs(g) < 1e-6 for g in gains.values())


def test_chip_verdicts_play_only_when_planned_now_and_over_the_bar():
    from fplscout.decide.chip_planner import chip_verdicts

    windows = [ChipWindow("3xc", 1, 19), ChipWindow("bboost", 1, 19),
               ChipWindow("3xc", 20, 38)]
    ev = {("3xc", 7): 9.0, ("3xc", 8): 5.0, ("bboost", 7): 10.0, ("bboost", 9): 16.0}
    plan = plan_chips(windows[:2], ev)
    v = chip_verdicts(7, windows, ev, plan, bars={"3xc": 8.0, "bboost": 15.0})
    assert v[("3xc", 1, 19)]["advice"] == "play"
    assert v[("bboost", 1, 19)]["advice"] == "planned"
    assert v[("bboost", 1, 19)]["planned_gw"] == 9
    assert v[("3xc", 20, 38)]["advice"] == "not_yet"
    # below the bar this week: hold, whatever the plan says
    v = chip_verdicts(7, windows, ev, plan, bars={"3xc": 10.0, "bboost": 15.0})
    assert v[("3xc", 1, 19)]["advice"] == "hold"


def test_chip_bar_is_zero_once_the_plan_sees_the_whole_window():
    from fplscout.decide.chip_planner import chip_verdicts

    # GW11 of 2026-27: four first-half chips, weeks 11-18 projected, window
    # ends GW19. Nothing clears a doubles-sized bar, and nothing better is
    # coming that the plan cannot already see -- so the plan is the advice.
    windows = [ChipWindow("3xc", 1, 19), ChipWindow("bboost", 1, 19)]
    ev = {("3xc", gw): 5.0 for gw in range(11, 19)} | {("3xc", 11): 6.6}
    ev |= {("bboost", gw): 12.0 for gw in range(11, 19)} | {("bboost", 14): 14.0}
    plan = plan_chips(windows, ev)
    v = chip_verdicts(11, windows, ev, plan, bars={"3xc": 8.0, "bboost": 15.0})
    assert v[("3xc", 1, 19)] | {"advice": "play", "bar": 0.0} == v[("3xc", 1, 19)]
    assert v[("bboost", 1, 19)]["advice"] == "planned"
    assert v[("bboost", 1, 19)]["planned_gw"] == 14


def test_a_noise_level_wildcard_does_not_take_a_week_or_get_played():
    from fplscout.decide.chip_planner import chip_verdicts

    # live 2026-11-10: wildcard +1.76 this week was planned for GW11 and pushed
    # Triple Captain off its best week onto a 5.5 one
    windows = [ChipWindow("3xc", 1, 19), ChipWindow("wildcard", 2, 19)]
    ev = {("3xc", gw): 5.5 for gw in range(11, 19)} | {("3xc", 11): 6.6}
    ev |= {("wildcard", gw): 0.5 for gw in range(11, 19)} | {("wildcard", 11): 1.76}
    plan = {r.chip: r for r in plan_chips(windows, ev)}
    assert plan["3xc"].gw == 11
    assert plan["wildcard"].gw == 18 and plan["wildcard"].ev == 0.5  # waits, true EV kept
    v = chip_verdicts(11, windows, ev, list(plan.values()))
    assert v[("3xc", 1, 19)]["advice"] == "play"
    assert v[("wildcard", 2, 19)]["advice"] == "hold"
    # a real wildcard (squad wrecked) still wins its week
    ev[("wildcard", 11)] = 20.0
    plan = {r.chip: r for r in plan_chips(windows, ev)}
    assert plan["wildcard"].gw == 11 and plan["3xc"].gw != 11
    v = chip_verdicts(11, windows, ev, list(plan.values()))
    assert v[("wildcard", 2, 19)]["advice"] == "play"


def test_chip_bars_fall_as_the_window_runs_out():
    from fplscout.decide.chip_planner import chip_verdicts

    windows = [ChipWindow("3xc", 1, 19), ChipWindow("bboost", 1, 19)]
    ev = {("3xc", 18): 3.0, ("bboost", 19): 4.0}
    plan = plan_chips(windows, ev)
    bars = {"3xc": 8.0, "bboost": 15.0}
    # two chips, two weeks left: no spare week, so no bar -- play them
    v = chip_verdicts(18, windows, ev, plan, bars=bars)
    assert v[("3xc", 1, 19)]["bar"] == 0.0
    assert v[("3xc", 1, 19)]["advice"] == "play"
    assert v[("bboost", 1, 19)]["advice"] == "planned"
    # plenty of weeks left, most of them not projected yet: the full bar applies
    early = {("3xc", 7): 3.0, ("bboost", 8): 4.0}
    v = chip_verdicts(7, windows, early, plan_chips(windows, early), bars=bars)
    assert v[("3xc", 1, 19)]["bar"] == 8.0


def test_wildcard_is_played_in_its_best_week_not_held_until_it_is_worthless():
    from fplscout.decide.chip_planner import chip_verdicts

    # live GW14 2026-27: the gain is gone by GW17 because the weekly free
    # transfers fix the same holes, and the chip dies at GW19. A 15.0 bar said
    # "hold" to +7.8 and would have played it at GW17+ for ~0.
    windows = [ChipWindow("wildcard", 2, 19), ChipWindow("freehit", 2, 19),
               ChipWindow("bboost", 1, 19)]
    ev = {("wildcard", 14): 7.8, ("wildcard", 15): 3.9, ("wildcard", 16): 1.9}
    ev |= {("wildcard", gw): 0.0 for gw in range(17, 22)}
    ev |= {("freehit", gw): 0.2 for gw in range(14, 22)}
    ev |= {("bboost", gw): 6.6 for gw in range(14, 22)} | {("bboost", 17): 6.9}
    plan = plan_chips(windows, ev)
    v = chip_verdicts(14, windows, ev, plan)
    assert v[("wildcard", 2, 19)]["advice"] == "play"
    assert v[("bboost", 1, 19)]["advice"] == "planned"
