from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from fplscout import db
from fplscout.publish import (
    _confidence,
    _element_map,
    _fatigue_note,
    _player_card,
    build_chips,
    build_dashboard,
    build_league,
    build_player_projections,
    build_rules,
    build_transfers,
)
from fplscout.report.weekly import render_weekly


def test_confidence_decays_smoothly_not_floored_at_zero():
    # Real FPL quantile spreads routinely exceed EV itself (ev=6, q90-q10=10 is
    # a normal starter) — the naive "1 - spread" formula floored at 0 for every
    # player in practice; this checks the replacement formula differentiates.
    tight = pd.DataFrame(
        {"code": [1], "ev_points": [8.0], "q10_points": [6.0], "q90_points": [10.0]}
    )
    wide = pd.DataFrame(
        {"code": [1], "ev_points": [8.0], "q10_points": [1.0], "q90_points": [16.0]}
    )
    c_tight = _confidence(tight, {1})
    c_wide = _confidence(wide, {1})
    assert c_tight > c_wide
    assert 0 < c_wide < 100
    assert 0 < c_tight < 100


def test_confidence_empty_xi_is_zero():
    ref = pd.DataFrame({"code": [1], "ev_points": [8.0], "q10_points": [6.0], "q90_points": [10.0]})
    assert _confidence(ref, set()) == 0.0


def test_player_card_rounds_price_to_tenths_of_a_million():
    row = pd.Series(
        {"code": 123, "web_name": "Salah", "team_short": "LIV", "position": "MID",
         "price": 140, "ev_points": 6.2}
    )
    card = _player_card(row)
    assert card == {
        "code": 123, "name": "Salah", "team": "LIV", "position": "MID",
        "price": 14.0, "ev": 6.2,
    }


def test_player_card_handles_missing_ev(tmp_path):
    row = pd.Series(
        {"code": 1, "web_name": "X", "team_short": "AAA", "position": "GKP",
         "price": 40, "ev_points": float("nan")}
    )
    card = _player_card(row)
    assert card["ev"] is None


def test_fatigue_note_none_without_a_recent_european_fixture():
    """No euro_kickoff_time column at all (most rows) and an explicit NaT
    (outside the window, per _reference_frame's own filter) both mean nothing
    to show — neither should raise."""
    assert _fatigue_note(pd.Series({"code": 1})) is None
    assert _fatigue_note(pd.Series({"code": 1, "euro_kickoff_time": pd.NaT})) is None


def test_fatigue_note_reports_days_since_kickoff():
    kickoff = datetime.now(UTC) - timedelta(days=2)
    row = pd.Series({
        "euro_kickoff_time": pd.Timestamp(kickoff),
        "euro_competition": "UEL",
        "euro_opponent": "Lech Poznan",
    })
    note = _fatigue_note(row)
    assert note["competition"] == "UEL"
    assert note["opponent"] == "Lech Poznan"
    assert note["days_ago"] == pytest.approx(2.0, abs=0.05)


def test_player_card_surfaces_fatigue_note_when_present():
    row = pd.Series({
        "code": 1, "web_name": "X", "team_short": "CRY", "position": "FWD",
        "price": 70, "ev_points": 3.0,
        "euro_kickoff_time": pd.Timestamp(datetime.now(UTC) - timedelta(days=1)),
        "euro_competition": "UEL", "euro_opponent": "Real Sociedad",
    })
    card = _player_card(row)
    assert card["european_fatigue"]["opponent"] == "Real Sociedad"


def test_build_rules_reads_yaml_seed(tmp_path):
    rules_path = tmp_path / "rules.yaml"
    rules_path.write_text(
        "rules:\n"
        "  - id: r1\n"
        "    title: Title\n"
        "    body: \"  Some body text.  \"\n"
        "    enabled: false\n"
    )
    rules = build_rules(rules_path)
    assert rules == [{"id": "r1", "title": "Title", "body": "Some body text.", "enabled": False}]


def test_build_rules_empty_file(tmp_path):
    rules_path = tmp_path / "rules.yaml"
    rules_path.write_text("rules: []\n")
    assert build_rules(rules_path) == []


def test_player_projections_carry_horizon_ev_without_overwriting_ev_points():
    # The two EVs answer different questions (this week's XI vs a transfer held
    # for weeks) and are published side by side — a regression that dropped
    # horizon_ev would silently return the site to single-GW transfer ranking.
    ref = pd.DataFrame(
        [
            {
                "code": 7, "web_name": "A", "position": "MID", "team_short": "ARS",
                "price": 75, "ev_points": 4.0, "q10_points": 1.0, "q90_points": 9.0,
                "ev_minutes": 85.0, "p_appearance": 0.9, "p_60_plus": 0.8,
                "p_clean_sheet": 0.3, "model_version": "v1",
            },
            {
                "code": 8, "web_name": "B", "position": "FWD", "team_short": "CHE",
                "price": 60, "ev_points": 3.0, "q10_points": 0.0, "q90_points": 7.0,
                "ev_minutes": 70.0, "p_appearance": 0.8, "p_60_plus": 0.6,
                "p_clean_sheet": 0.2, "model_version": "v1",
            },
        ]
    )
    horizon = pd.Series({7: 18.5}, name="total_ev")
    out = build_player_projections(ref, horizon)

    assert out[7]["ev_points"] == 4.0
    assert out[7]["horizon_ev"] == 18.5
    # a player the horizon didn't cover still publishes, with a null horizon
    assert out[8]["horizon_ev"] is None
    # and with no horizon at all (pre-season), every player is still published
    assert build_player_projections(ref)[7]["horizon_ev"] is None


def test_element_map_scopes_to_season_and_keys_by_element_id():
    con = db.connect(":memory:")
    db.init_schema(con)
    con.execute(
        "INSERT INTO player_season (season, element_id, code) VALUES "
        "('2026-27', 501, 3), ('2025-26', 501, 3)"
    )
    assert _element_map(con, "2026-27") == {501: 3}


# --- build_league ----------------------------------------------------------

SEASON, PICKS_GW, PROJ_GW = "2026-27", 1, 2
US, R1, R2 = 100, 201, 202


@pytest.fixture
def league_con():
    con = db.connect(":memory:")
    db.init_schema(con)
    con.execute(
        "INSERT INTO teams (season, team_id, code, name, short_name) "
        "VALUES (?, 1, 901, 'Team A', 'AAA')",
        [SEASON],
    )
    for code in range(1, 13):
        con.execute(
            "INSERT INTO players (code, web_name) VALUES (?, ?)", [code, f"P{code}"]
        )
        con.execute(
            "INSERT INTO features (season, gw, fixture_id, code, team_id, position, value) "
            "VALUES (?, ?, ?, ?, 1, 'MID', 60)",
            [SEASON, PROJ_GW, 1000 + code, code],
        )
        con.execute(
            "INSERT INTO projections (season, gw, code, model_version, ev_points, "
            "generated_at) VALUES (?, ?, ?, 'v1', ?, now())",
            [SEASON, PROJ_GW, code, code / 2],
        )
    con.execute(
        "INSERT INTO league_standings (league_id, entry_id, league_name, entry_name, "
        "player_name, rank, last_rank, total, event_total, fetched_at) VALUES "
        "(9, ?, 'L', 'Us', 'Me', 2, 2, 60, 60, now()), "
        "(9, ?, 'L', 'Rival One', 'R1', 1, 1, 70, 70, now()), "
        "(9, ?, 'L', 'Rival Two', 'R2', 3, 3, 50, 50, now())",
        [US, R1, R2],
    )
    picks = {
        US: [(3, 1, False), (6, 1, False), (7, 2, True)],
        R1: [(1, 1, False), (2, 1, False), (3, 2, True), (4, 0, False)],
        R2: [(2, 2, True), (3, 1, False), (5, 1, False)],
    }
    for entry, entry_picks in picks.items():
        for i, (code, mult, is_cap) in enumerate(entry_picks):
            con.execute(
                "INSERT INTO rival_picks (season, gw, entry_id, element_id, code, "
                "pick_position, multiplier, is_captain, is_vice_captain) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, false)",
                [SEASON, PICKS_GW, entry, 500 + code, code, i + 1, mult, is_cap],
            )
        con.execute(
            "INSERT INTO rival_gw (season, gw, entry_id, points, total_points, bank, "
            "team_value, active_chip) VALUES (?, ?, ?, 60, 60, 15, 1002, ?)",
            [SEASON, PICKS_GW, entry, "wildcard" if entry == R1 else None],
        )
    yield con
    con.close()


def test_build_league_unconfigured_shell():
    con = db.connect(":memory:")
    db.init_schema(con)
    out = build_league(con, SEASON, PROJ_GW)
    con.close()
    assert out["configured"] is False
    assert "mini_league_id" in out["note"]


def test_build_league_standings_squads_and_ev(league_con):
    out = build_league(league_con, SEASON, PROJ_GW, our_entry_id=US)
    assert out["configured"] is True
    assert out["picks_gw"] == PICKS_GW and out["projection_gw"] == PROJ_GW

    by_name = {s["entry_name"]: s for s in out["standings"]}
    assert by_name["Us"]["is_us"] is True
    assert by_name["Rival One"]["chips_used"] == [{"chip": "wildcard", "gw": 1}]
    # R1 EV: 0.5 + 1.0 + captain 1.5*2 = 4.5; bench (mult 0) excluded
    assert by_name["Rival One"]["projected_next_ev"] == 4.5
    assert by_name["Rival One"]["captain"]["name"] == "P3"
    assert by_name["Rival One"]["bank"] == 1.5
    assert by_name["Rival One"]["team_value"] == 100.2


def test_build_league_ownership_and_differentials(league_con):
    out = build_league(league_con, SEASON, PROJ_GW, our_entry_id=US)
    own = {c["code"]: c for c in out["ownership"]}
    # codes 2 and 3 are owned by both rivals; 3 is also ours
    assert own[2]["n_owned"] == 2 and own[2]["we_own"] is False
    assert own[3]["n_owned"] == 2 and own[3]["we_own"] is True
    assert own[2]["n_captained"] == 1

    threats = [c["code"] for c in out["differentials"]["threats"]]
    assert threats == [2]  # both rivals own it, we don't; 5 is single-owned
    edges = [c["code"] for c in out["differentials"]["our_edges"]]
    # ours that <=1 rival owns, by EV desc: 7 (3.5), 6 (3.0); 3 excluded (2 rivals)
    assert edges == [7, 6]


# --- build_chips -----------------------------------------------------------


def test_build_chips_unconfigured_note():
    con = db.connect(":memory:")
    db.init_schema(con)
    out = build_chips(con, SEASON, 1)
    con.close()
    assert out["configured"] is False and out["chips"] == []


def test_build_chips_windows_usage_observables_and_radar(league_con):
    con = league_con
    con.executemany(
        "INSERT INTO chip_windows (season, chip_id, chip, number, start_event, "
        "stop_event, chip_type) VALUES (?, ?, ?, 1, ?, ?, 'team')",
        [
            (SEASON, 1, "wildcard", 2, 19),
            (SEASON, 2, "wildcard", 20, 38),
            (SEASON, 3, "bboost", 1, 19),
            (SEASON, 4, "3xc", 1, 19),
        ],
    )
    # our wildcard burned at GW1 (rival_gw seeded with active_chip for R1... use R1 as "us")
    con.execute(
        "INSERT INTO recommendations (season, gw, generated_at, squad, starting_xi, "
        "captain_code, vice_captain_code, transfers, hits, chip) VALUES "
        "(?, ?, now(), '[1,2,3,4]', '[1,2]', 3, 2, '[]', 0, NULL)",
        [SEASON, PROJ_GW],
    )
    # a double for team 1 in PROJ_GW+1: two fixtures same event
    con.executemany(
        "INSERT INTO fixtures (season, fixture_id, event, team_h, team_a, finished) "
        "VALUES (?, ?, ?, ?, ?, false)",
        [
            (SEASON, 1, PROJ_GW + 1, 1, 2),
            (SEASON, 2, PROJ_GW + 1, 2, 1),
        ],
    )
    con.execute(
        "INSERT INTO teams (season, team_id, code, name, short_name) "
        "VALUES (?, 2, 902, 'Team B', 'BBB')",
        [SEASON],
    )

    out = build_chips(con, SEASON, PROJ_GW, our_entry_id=R1)
    assert out["configured"] is True

    by_key = {(c["chip"], c["start_gw"]): c for c in out["chips"]}
    # R1's wildcard fired at GW1... GW1 predates the first WC window (starts 2) —
    # no window matches, so both wildcards stay available
    assert by_key[("wildcard", 2)]["available"] is True

    # bench = squad [1,2,3,4] minus XI [1,2] -> evs 1.5 + 2.0 = 3.5
    assert by_key[("bboost", 1)]["this_week"]["bench_ev"] == 3.5
    # captain code 3 -> ev 1.5
    tc = by_key[("3xc", 1)]["this_week"]
    assert tc["name"] == "P3" and tc["extra_ev"] == 1.5

    radar = {r["gw"]: r for r in out["dgw_bgw_radar"]}
    assert radar[PROJ_GW + 1]["dgw_teams"] == ["AAA", "BBB"]


def test_build_chips_marks_used_window(league_con):
    con = league_con
    con.execute(
        "INSERT INTO chip_windows (season, chip_id, chip, number, start_event, "
        "stop_event, chip_type) VALUES (?, 9, 'wildcard', 1, 1, 19, 'transfer')",
        [SEASON],
    )
    out = build_chips(con, SEASON, PROJ_GW, our_entry_id=R1)
    wc = out["chips"][0]
    assert wc["available"] is False and wc["used_gw"] == 1


def test_build_chips_plans_real_timing_for_an_unused_chip():
    """End-to-end through chip_planner's real MILP-backed timing (previously
    only exercised by the backtest, never by the live site) — a full 15-player
    squad across all four positions so the optimizer has a feasible XI, mirroring
    tests/decide/test_chip_planner.py's own minimal universe."""
    con = db.connect(":memory:")
    db.init_schema(con)
    season, gw, entry_id = SEASON, 2, 300
    squad = [
        (1, "GKP", 1, 40, 20.0), (2, "GKP", 2, 40, 50.0),
        (11, "DEF", 3, 40, 15.0), (12, "DEF", 4, 40, 15.0),
        (13, "DEF", 5, 40, 15.0), (14, "DEF", 6, 40, 15.0), (15, "DEF", 7, 40, 15.0),
        (21, "MID", 8, 40, 20.0), (22, "MID", 9, 40, 20.0), (23, "MID", 10, 40, 20.0),
        (24, "MID", 11, 40, 20.0), (25, "MID", 12, 40, 20.0),
        (31, "FWD", 13, 40, 25.0), (32, "FWD", 14, 40, 25.0), (33, "FWD", 15, 40, 25.0),
    ]
    for i, (code, position, team_id, price, _ev) in enumerate(squad):
        con.execute("INSERT INTO players (code, web_name) VALUES (?, ?)", [code, f"P{code}"])
        con.execute(
            "INSERT INTO features (season, gw, fixture_id, code, team_id, position, value) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [season, gw, 1000 + code, code, team_id, position, price],
        )
        con.execute(
            "INSERT INTO our_picks (gw, code, position, multiplier, is_captain, "
            "is_vice_captain) VALUES (?, ?, ?, 1, false, false)",
            [gw, code, i + 1],
        )
    con.execute(
        "INSERT INTO our_entry (entry_id, name, bank, free_transfers, last_synced_gw) "
        "VALUES (?, 'Us', 0, 1, ?)",
        [entry_id, gw],
    )
    # only gw 5 has coverage (mirrors evaluate_chip_windows' own "gw 6 missing,
    # must not crash" case) — window runs 1..5, so gws_remaining = 5-2 = 3,
    # exactly CHIP_URGENCY_GWS: exercises both planned_gw and the urgency flag.
    con.execute(
        "INSERT INTO chip_windows (season, chip_id, chip, number, start_event, "
        "stop_event, chip_type) VALUES (?, 10, 'bboost', 1, 1, 5, 'team')",
        [season],
    )
    ev_by_gw = pd.DataFrame({5: {code: ev for code, _, _, _, ev in squad}})
    ev_by_gw.index.name = "code"

    out = build_chips(con, season, gw, our_entry_id=entry_id, ev_by_gw=ev_by_gw)
    con.close()

    bboost = next(c for c in out["chips"] if c["chip"] == "bboost")
    assert bboost["planned_gw"] == 5
    assert bboost["planned_ev"] > 0
    assert bboost["gws_remaining"] == 3
    assert bboost["urgent"] is True


def test_a_free_hit_to_play_now_replaces_the_squad_and_its_transfers():
    """The verdict used to say "play it" beside the weekly transfers, which a
    free hit undoes, and named no team to play."""
    con = db.connect(":memory:")
    db.init_schema(con)
    season, gw, entry_id = SEASON, 3, 300
    shape = ["GKP"] * 2 + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3
    # codes 1-15 are owned at 3.0 each; 101-115 cost the same and score 5.0
    ev = {c: 3.0 for c in range(1, 16)} | {c: 5.0 for c in range(101, 116)}
    for code in ev:
        pos = shape[code % 100 - 1]
        con.execute("INSERT INTO players (code, web_name) VALUES (?, ?)", [code, f"P{code}"])
        con.execute(
            "INSERT INTO features (season, gw, fixture_id, code, team_id, position, value) "
            "VALUES (?, ?, ?, ?, ?, ?, 40)", [season, gw, code, code, code, pos])
        con.execute(
            "INSERT INTO projections (code, season, gw, generated_at, model_version, "
            "ev_points) VALUES (?, ?, ?, now(), 'm', ?)", [code, season, gw, ev[code]])
        if code <= 15:
            con.execute(
                "INSERT INTO our_picks (gw, code, position, multiplier, is_captain, "
                "is_vice_captain) VALUES (?, ?, ?, 1, false, false)", [gw - 1, code, code])
    con.execute(
        "INSERT INTO our_entry (entry_id, name, bank, free_transfers, last_synced_gw) "
        "VALUES (?, 'Us', 0, 1, ?)", [entry_id, gw - 1])
    con.execute(
        "INSERT INTO recommendations (season, gw, generated_at, squad, starting_xi, "
        "captain_code, vice_captain_code, transfers, hits, chip) "
        "VALUES (?, ?, now(), ?, ?, 101, 2, '[\"P1 -> P101\"]', 0, NULL)",
        [season, gw, json.dumps([101, *range(2, 16)]),
         json.dumps([101, 3, 4, 5, 8, 9, 10, 11, 13, 14, 15])])
    con.execute(
        "INSERT INTO chip_windows (season, chip_id, chip, number, start_event, "
        "stop_event, chip_type) VALUES (?, 11, 'freehit', 1, 2, ?, 'team')", [season, gw])
    ev_by_gw = pd.DataFrame({gw: ev})
    ev_by_gw.index.name = "code"

    chips = build_chips(con, season, gw, our_entry_id=entry_id, ev_by_gw=ev_by_gw)
    dash = build_dashboard(con, season, gw, chips=chips)
    transfers = build_transfers(con, season, gw, chips=chips)
    sheet = render_weekly(con, season, gw, chips=chips)
    con.close()

    shown = [p["code"] for row in dash["pitch"].values() for p in row]
    assert len(shown) == 11 and min(shown) > 100
    assert dash["captain_code"] > 100
    assert transfers["chip_advice"]["chip"] == "freehit" and transfers["moves"] == []
    assert "chip: **freehit**" in sheet and "P1 -> P101" not in sheet
    assert "**Captain:** P1" in sheet and "- P3 [DEF]" not in sheet


# --- build_dashboard: real synced squad takes priority over the recommendation


def test_build_dashboard_prefers_synced_picks_over_recommendation():
    """Once ingest/entry.py has synced real picks for a gw (only possible after
    that gw's deadline passes), the dashboard should show what's actually
    locked in, not a freshly re-optimized wildcard build — see publish.py's
    build_dashboard docstring/comment for why."""
    con = db.connect(":memory:")
    db.init_schema(con)
    season, gw = "2026-27", 1
    con.execute(
        "INSERT INTO teams (season, team_id, code, name, short_name) "
        "VALUES (?, 1, 900, 'Team', 'TTT')",
        [season],
    )
    con.execute(
        "INSERT INTO gameweeks (season, event, deadline_time, finished) "
        "VALUES (?, ?, now(), false)",
        [season, gw],
    )
    # real squad: codes 1 (captain, XI), 2 (vice, XI), 3 (bench)
    # recommendation squad: disjoint code 99 — must NOT show up if synced picks exist
    for code in (1, 2, 3, 99):
        con.execute("INSERT INTO players (code, web_name) VALUES (?, ?)", [code, f"P{code}"])
        con.execute(
            "INSERT INTO features (season, gw, fixture_id, code, team_id, position, value) "
            "VALUES (?, ?, ?, ?, 1, 'MID', 50)",
            [season, gw, code, code],
        )
        con.execute(
            "INSERT INTO projections (season, gw, code, model_version, ev_points, "
            "generated_at) VALUES (?, ?, ?, 'v1', 4.0, now())",
            [season, gw, code],
        )
    con.execute(
        "INSERT INTO our_entry (entry_id, name, bank, team_value, last_synced_gw, "
        "event_transfers_cost) VALUES (1, 'Us', 0, 1000, ?, 4)",
        [gw],
    )
    picks = [(1, 1, True, False), (2, 1, False, True), (3, 0, False, False)]
    for code, mult, is_cap, is_vice in picks:
        con.execute(
            "INSERT INTO our_picks (gw, code, position, multiplier, is_captain, "
            "is_vice_captain) VALUES (?, ?, ?, ?, ?, ?)",
            [gw, code, code, mult, is_cap, is_vice],
        )
    con.execute(
        "INSERT INTO recommendations (season, gw, generated_at, squad, starting_xi, "
        "captain_code, vice_captain_code, transfers, hits, chip) "
        "VALUES (?, ?, now(), '[99]', '[99]', 99, 99, '[]', 0, NULL)",
        [season, gw],
    )

    out = build_dashboard(con, season, gw)
    con.close()

    assert out["captain_code"] == 1
    assert out["vice_captain_code"] == 2
    assert "synced from FPL" in out["insight"]["text"]
    all_codes = {c["code"] for c in out["bench_order"]} | {
        c["code"] for zone in out["pitch"].values() for c in zone
    }
    assert all_codes == {1, 2, 3}
    assert out["insight"]["transfer_summary"] == "1 hit(s) taken"


def test_build_transfers_prices_alternatives_off_synced_squad_not_recommendation():
    """Same bug class as the dashboard: a stale wildcard `recommendations` row
    must not leak into "sell X" suggestions once a real squad is synced —
    reported live as "asking me to switch out [a player] not even on the
    squad"."""
    con = db.connect(":memory:")
    db.init_schema(con)
    season, gw = "2026-27", 1
    con.execute(
        "INSERT INTO teams (season, team_id, code, name, short_name) "
        "VALUES (?, 1, 900, 'Team', 'TTT')",
        [season],
    )
    con.execute(
        "INSERT INTO gameweeks (season, event, deadline_time, finished) "
        "VALUES (?, ?, now(), false)",
        [season, gw],
    )
    # codes 1, 2 are the real (owned) squad; code 3 is a same-position, much
    # better, same-priced candidate so a swap gets suggested; code 99 only
    # exists in the stale recommendation and must never appear as an "out".
    evs = {1: 3.0, 2: 3.0, 3: 8.0, 99: 3.0}
    for code, ev in evs.items():
        con.execute("INSERT INTO players (code, web_name) VALUES (?, ?)", [code, f"P{code}"])
        con.execute(
            "INSERT INTO features (season, gw, fixture_id, code, team_id, position, value) "
            "VALUES (?, ?, ?, ?, 1, 'MID', 50)",
            [season, gw, code, code],
        )
        con.execute(
            "INSERT INTO projections (season, gw, code, model_version, ev_points, "
            "generated_at) VALUES (?, ?, ?, 'v1', ?, now())",
            [season, gw, code, ev],
        )
    con.execute(
        "INSERT INTO our_entry (entry_id, name, bank, team_value, last_synced_gw, "
        "event_transfers_cost) VALUES (1, 'Us', 0, 1000, ?, 0)",
        [gw],
    )
    for code in (1, 2):
        con.execute(
            "INSERT INTO our_picks (gw, code, position, multiplier, is_captain, "
            "is_vice_captain) VALUES (?, ?, ?, 1, false, false)",
            [gw, code, code],
        )
    con.execute(
        "INSERT INTO recommendations (season, gw, generated_at, squad, starting_xi, "
        "captain_code, vice_captain_code, transfers, hits, chip) "
        "VALUES (?, ?, now(), '[99]', '[99]', 99, 99, '[]', 0, NULL)",
        [season, gw],
    )

    out = build_transfers(con, season, gw)
    con.close()

    assert out["bank"] == 0
    assert len(out["alternatives"]) > 0
    for alt in out["alternatives"]:
        assert alt["out"]["code"] in (1, 2)
        assert alt["out"]["code"] != 99


def test_build_transfers_surfaces_recommended_moves_as_a_squad_diff():
    """The real recommendation is the diff between the synced squad and what
    `optimize` decided — it must reach the Transfers page's "moves", not just
    the ranked alternatives."""
    con = db.connect(":memory:")
    db.init_schema(con)
    season, gw = "2026-27", 2
    con.execute(
        "INSERT INTO teams (season, team_id, code, name, short_name) "
        "VALUES (?, 1, 900, 'Team', 'TTT')",
        [season],
    )
    con.execute(
        "INSERT INTO gameweeks (season, event, deadline_time, finished) "
        "VALUES (?, ?, now(), false)",
        [season, gw],
    )
    for code, ev in {1: 2.0, 2: 5.0, 3: 9.0}.items():
        con.execute("INSERT INTO players (code, web_name) VALUES (?, ?)", [code, f"P{code}"])
        con.execute(
            "INSERT INTO features (season, gw, fixture_id, code, team_id, position, value) "
            "VALUES (?, ?, ?, ?, 1, 'MID', 50)",
            [season, gw, code, code],
        )
        con.execute(
            "INSERT INTO projections (season, gw, code, model_version, ev_points, "
            "generated_at) VALUES (?, ?, ?, 'v1', ?, now())",
            [season, gw, code, ev],
        )
    con.execute(
        "INSERT INTO our_entry (entry_id, name, bank, team_value, free_transfers, "
        "last_synced_gw, event_transfers_cost) VALUES (1, 'Us', 5, 1000, 2, ?, 0)",
        [gw],
    )
    # own 1 and 2; the optimizer says swap the weakest (1) for 3
    for code in (1, 2):
        con.execute(
            "INSERT INTO our_picks (gw, code, position, multiplier, is_captain, "
            "is_vice_captain) VALUES (?, ?, ?, 1, false, false)",
            [gw, code, code],
        )
    con.execute(
        "INSERT INTO recommendations (season, gw, generated_at, squad, starting_xi, "
        "captain_code, vice_captain_code, transfers, hits, chip) "
        "VALUES (?, ?, now(), '[2, 3]', '[2, 3]', 3, 2, '[\"P1 -> P3\"]', 0, NULL)",
        [season, gw],
    )

    out = build_transfers(con, season, gw)
    con.close()

    assert out["squad_source"] == "synced"
    assert out["free_transfers"] == 2
    assert out["bank"] == 5
    assert len(out["moves"]) == 1
    assert out["moves"][0]["out"]["code"] == 1
    assert out["moves"][0]["in"]["code"] == 3
    assert out["moves"][0]["net_ev"] == 7.0


def test_deadline_is_published_as_an_explicit_utc_instant():
    """A bare "2026-09-04T17:30:00" is read by the browser's `new Date()` as
    LOCAL time, so the Dashboard countdown was off by the viewer's own UTC
    offset — in the one place on the site where being wrong costs a gameweek."""
    from datetime import UTC, datetime, timedelta, timezone

    from fplscout.publish import _deadline_iso

    naive = datetime(2026, 9, 4, 17, 30)
    assert _deadline_iso([naive]) == "2026-09-04T17:30:00Z"
    # an aware value is normalised to the same instant, not re-labelled
    aware = datetime(2026, 9, 4, 11, 30, tzinfo=timezone(timedelta(hours=-6)))
    assert _deadline_iso([aware]) == "2026-09-04T17:30:00Z"
    assert _deadline_iso([datetime(2026, 9, 4, 17, 30, tzinfo=UTC)]) == "2026-09-04T17:30:00Z"
    assert _deadline_iso(None) is None
    assert _deadline_iso([None]) is None


def test_build_transfers_owns_the_last_synced_squad_before_the_deadline():
    """FPL publishes an entry's picks only AFTER that gameweek's deadline, so
    our_picks never holds a row for the upcoming gw while a transfer is still
    possible. Keying ownership on the upcoming gw therefore missed at exactly
    the moment it mattered: the live page reported "no owned squad to transfer
    from yet", blanked bank and free transfers, and ranked swaps against a
    squad nobody owns. Your GW(n-1) picks ARE your team until you transfer."""
    con = db.connect(":memory:")
    db.init_schema(con)
    season, synced_gw, gw = "2026-27", 2, 3
    con.execute(
        "INSERT INTO teams (season, team_id, code, name, short_name) "
        "VALUES (?, 1, 900, 'Team', 'TTT')",
        [season],
    )
    con.execute(
        "INSERT INTO gameweeks (season, event, deadline_time, finished) "
        "VALUES (?, ?, now(), false)",
        [season, gw],
    )
    for code, ev in {1: 3.0, 2: 3.0, 3: 8.0}.items():
        con.execute("INSERT INTO players (code, web_name) VALUES (?, ?)", [code, f"P{code}"])
        con.execute(
            "INSERT INTO features (season, gw, fixture_id, code, team_id, position, value) "
            "VALUES (?, ?, ?, ?, 1, 'MID', 50)",
            [season, gw, code, code],
        )
        con.execute(
            "INSERT INTO projections (season, gw, code, model_version, ev_points, "
            "generated_at) VALUES (?, ?, ?, 'v1', ?, now())",
            [season, gw, code, ev],
        )
    con.execute(
        "INSERT INTO our_entry (entry_id, name, bank, team_value, free_transfers, "
        "last_synced_gw, event_transfers_cost) VALUES (1, 'Us', 7, 1000, 2, ?, 0)",
        [synced_gw],
    )
    # picks exist for the SYNCED gw only — there is no row for the upcoming one
    for code in (1, 2):
        con.execute(
            "INSERT INTO our_picks (gw, code, position, multiplier, is_captain, "
            "is_vice_captain) VALUES (?, ?, ?, 1, false, false)",
            [synced_gw, code, code],
        )

    out = build_transfers(con, season, gw)
    con.close()

    assert out["squad_source"] == "synced"
    assert out["bank"] == 7
    assert out["free_transfers"] == 2
    assert len(out["alternatives"]) > 0
    for alt in out["alternatives"]:
        assert alt["out"]["code"] in (1, 2)


def test_wildcard_is_chip_advice_not_a_replacement_squad():
    """`optimize` used to swap the whole recommendation for the wildcard build
    once its gain cleared the bar, so the Dashboard showed fifteen players
    nobody owned. The gain is now stored beside a squad priced off the real
    team and surfaces here as advice."""
    con = db.connect(":memory:")
    db.init_schema(con)
    season, gw = "2026-27", 4
    con.execute(
        "INSERT INTO teams (season, team_id, code, name, short_name) "
        "VALUES (?, 1, 900, 'Team', 'TTT')",
        [season],
    )
    for code in (1, 2):
        con.execute("INSERT INTO players (code, web_name) VALUES (?, ?)", [code, f"P{code}"])
        con.execute(
            "INSERT INTO features (season, gw, fixture_id, code, team_id, position, value) "
            "VALUES (?, ?, ?, ?, 1, 'MID', 50)",
            [season, gw, code, code],
        )
    con.execute(
        "INSERT INTO recommendations (season, gw, generated_at, squad, starting_xi, "
        "captain_code, vice_captain_code, transfers, hits, chip, wildcard_gain) "
        "VALUES (?, ?, now(), '[1, 2]', '[1, 2]', 1, 2, '[]', 0, NULL, 45.6)",
        [season, gw],
    )

    out = build_transfers(con, season, gw)
    con.close()

    assert out["chip_advice"] == {"chip": "wildcard", "gw": gw, "ev": 45.6}
    assert out["rotations"] == []


def test_rotations_come_off_the_squad_after_recommended_moves():
    """We own 3; the recommendation sells him for 1. Pairing 3 would contradict
    the move shown right above it, so rotations use the post-move squad: 1,
    whose fixtures alternate with 2's."""
    con = db.connect(":memory:")
    db.init_schema(con)
    season, gw = "2026-27", 4
    for team in (1, 2, 3):
        con.execute(
            "INSERT INTO teams (season, team_id, code, name, short_name) "
            "VALUES (?, ?, ?, ?, ?)",
            [season, team, 900 + team, f"Team{team}", f"T{team}"],
        )
    for code in (1, 2, 3):
        con.execute("INSERT INTO players (code, web_name) VALUES (?, ?)", [code, f"P{code}"])
        con.execute(
            "INSERT INTO features (season, gw, fixture_id, code, team_id, position, value) "
            "VALUES (?, ?, ?, ?, ?, 'DEF', 45)",
            [season, gw, code, code, code],
        )
        con.execute(
            "INSERT INTO projections (season, gw, code, model_version, ev_points, "
            "generated_at) VALUES (?, ?, ?, 'v1', 3.0, now())",
            [season, gw, code],
        )
    con.execute(
        "INSERT INTO our_entry (entry_id, name, bank, team_value, free_transfers, "
        "last_synced_gw, event_transfers_cost) VALUES (1, 'Us', 0, 1000, 1, ?, 0)",
        [gw - 1],
    )
    con.execute(
        "INSERT INTO our_picks (gw, code, position, multiplier, is_captain, "
        "is_vice_captain) VALUES (?, 3, 1, 1, true, false)",
        [gw - 1],
    )
    con.execute(
        "INSERT INTO recommendations (season, gw, generated_at, squad, starting_xi, "
        "captain_code, vice_captain_code, transfers, hits, chip) "
        "VALUES (?, ?, now(), '[1]', '[1]', 1, 1, '[]', 0, NULL)",
        [season, gw],
    )
    ev_by_gw = pd.DataFrame(
        {1: [5, 1, 5, 1], 2: [1, 5, 1, 5], 3: [1, 1, 1, 1]}, index=[4, 5, 6, 7]
    ).T

    out = build_transfers(con, season, gw, ev_by_gw=ev_by_gw)
    con.close()

    assert [(r["owned"]["code"], r["partner"]["code"]) for r in out["rotations"]] == [(1, 2)]
    assert [w["start"] for w in out["rotations"][0]["weeks"]] == ["owned", "partner"] * 2


def test_dashboard_publishes_when_it_was_built():
    """Staleness is data age, not "has the deadline passed" — every gameweek
    spends two or three days with its deadline behind it while the matches are
    played, and that data is current. The page needs the build time to tell
    "gameweek in progress" apart from "the nightly deploy died". Shipped after
    the live site called a perfectly fresh GW3 stale 32 hours after kickoff."""
    import json as _json
    from datetime import UTC, datetime

    con = db.connect(":memory:")
    db.init_schema(con)
    season, gw = "2026-27", 3
    con.execute(
        "INSERT INTO teams (season, team_id, code, name, short_name) "
        "VALUES (?, 1, 900, 'Team', 'TTT')",
        [season],
    )
    con.execute(
        "INSERT INTO gameweeks (season, event, deadline_time, finished) "
        "VALUES (?, ?, TIMESTAMP '2026-09-04 17:30:00', false)",
        [season, gw],
    )
    for code in range(1, 16):
        pos = ["GKP", "DEF", "MID", "FWD"][min(code // 5, 3)]
        con.execute("INSERT INTO players (code, web_name) VALUES (?, ?)", [code, f"P{code}"])
        con.execute(
            "INSERT INTO features (season, gw, fixture_id, code, team_id, position, value) "
            "VALUES (?, ?, ?, ?, 1, ?, 50)",
            [season, gw, code, code, pos],
        )
        con.execute(
            "INSERT INTO projections (season, gw, code, model_version, ev_points, "
            "generated_at) VALUES (?, ?, ?, 'v1', 3.0, now())",
            [season, gw, code],
        )
    con.execute(
        "INSERT INTO recommendations (season, gw, generated_at, squad, starting_xi, "
        "captain_code, vice_captain_code, transfers, hits, chip) "
        "VALUES (?, ?, now(), ?, ?, 1, 2, '[]', 0, NULL)",
        [season, gw, _json.dumps(list(range(1, 16))), _json.dumps(list(range(1, 12)))],
    )

    out = build_dashboard(con, season, gw)
    con.close()

    assert out["deadline"] == "2026-09-04T17:30:00Z"
    assert out["generated_at"].endswith("Z")
    built = datetime.fromisoformat(out["generated_at"].replace("Z", "+00:00"))
    assert abs((datetime.now(UTC) - built).total_seconds()) < 60


def test_zero_free_transfers_is_not_silently_read_as_one():
    """`free_transfers or 1` read a legitimate 0 as one free transfer, so the
    week after you spend both of yours every swap was priced as free when it
    actually costs -4. Same squad, 1 FT vs 0 FT: the 0-FT swaps must be worth
    strictly less, because each one now carries a hit."""
    def build(free_transfers: int):
        con = db.connect(":memory:")
        db.init_schema(con)
        season, synced_gw, gw = "2026-27", 3, 4
        con.execute(
            "INSERT INTO teams (season, team_id, code, name, short_name) "
            "VALUES (?, 1, 900, 'Team', 'TTT')",
            [season],
        )
        for code, ev in {1: 2.0, 2: 2.0, 3: 9.0}.items():
            con.execute("INSERT INTO players (code, web_name) VALUES (?, ?)", [code, f"P{code}"])
            con.execute(
                "INSERT INTO features (season, gw, fixture_id, code, team_id, position, value) "
                "VALUES (?, ?, ?, ?, 1, 'MID', 50)",
                [season, gw, code, code],
            )
            con.execute(
                "INSERT INTO projections (season, gw, code, model_version, ev_points, "
                "generated_at) VALUES (?, ?, ?, 'v1', ?, now())",
                [season, gw, code, ev],
            )
        con.execute(
            "INSERT INTO our_entry (entry_id, name, bank, team_value, free_transfers, "
            "last_synced_gw, event_transfers_cost) VALUES (1, 'Us', 50, 1000, ?, ?, 0)",
            [free_transfers, synced_gw],
        )
        for code in (1, 2):
            con.execute(
                "INSERT INTO our_picks (gw, code, position, multiplier, is_captain, "
                "is_vice_captain) VALUES (?, ?, ?, 1, false, false)",
                [synced_gw, code, code],
            )
        out = build_transfers(con, season, gw)
        con.close()
        return out

    one, zero = build(1), build(0)
    assert one["free_transfers"] == 1 and zero["free_transfers"] == 0
    assert one["alternatives"] and zero["alternatives"]
    assert zero["alternatives"][0]["net_ev"] < one["alternatives"][0]["net_ev"], (
        "a swap with no free transfer left must be priced with its hit"
    )
