from __future__ import annotations

import pandas as pd

from fplscout import db, pipeline
from fplscout.models.dataset import decision_rows


def test_chip_projection_frames_reshapes_per_gw_ev_for_the_optimizer():
    """chip_planner.evaluate_chip_windows needs one {code, position, team_id,
    price, total_ev} frame per candidate gw — this is the only thing that
    reshapes live_horizon_ev's per_gw=True output into that shape."""
    ref = pd.DataFrame({
        "code": [1, 2, 3],
        "position": ["GKP", "DEF", "MID"],
        "team_id": [10, 20, 30],
        "price": [45, 50, 80],
    })
    ev_by_gw = pd.DataFrame({5: {1: 2.0, 2: 3.0}, 6: {1: 2.5, 3: 4.0}})
    ev_by_gw.index.name = "code"

    frames = pipeline.chip_projection_frames(ref, ev_by_gw)

    assert set(frames) == {5, 6}
    gw5 = frames[5].set_index("code")
    assert set(gw5.index) == {1, 2}  # code 3 has no gw-5 EV, correctly dropped
    assert gw5.loc[1, "total_ev"] == 2.0
    assert gw5.loc[1, "position"] == "GKP" and gw5.loc[1, "price"] == 45


def test_chip_projection_frames_empty_gw_column_is_dropped():
    ref = pd.DataFrame({
        "code": [1], "position": ["GKP"], "team_id": [10], "price": [45],
    })
    ev_by_gw = pd.DataFrame({7: {99: 1.0}})  # code not in ref at all
    ev_by_gw.index.name = "code"
    assert pipeline.chip_projection_frames(ref, ev_by_gw) == {}


def test_live_availability_factor_prefers_chance_then_status():
    con = db.connect(":memory:")
    db.init_schema(con)
    con.execute(
        "INSERT INTO players (code, status, chance_of_playing_next_round) VALUES "
        "(1, 'a', NULL), "  # available, no chance published -> 1.0
        "(2, 'i', NULL), "  # injured, no chance published -> 0.0
        "(3, 'd', 75), "  # doubtful but chance published -> 0.75
        "(4, 'a', 0), "  # chance published even though status is 'a' -> 0.0
        "(5, NULL, NULL)"  # never synced -> no information -> 1.0, NOT ruled out
    )
    factor = pipeline.live_availability_factor(con)
    con.close()
    assert factor == {1: 1.0, 2: 0.0, 3: 0.75, 4: 0.0, 5: 1.0}


def _con_with_news(rows: list[tuple]) -> object:
    """rows: (code, status, news). Gameweek deadlines span a new year, since
    `news` gives a day and month with no year ("6 Sep") and the resolver has to
    pick the right one from the real calendar."""
    con = db.connect(":memory:")
    db.init_schema(con)
    for event, deadline in [
        (1, "2026-08-21"), (2, "2026-08-29"), (3, "2026-09-05"),
        (4, "2026-10-03"), (5, "2027-01-09"),
    ]:
        con.execute(
            "INSERT INTO gameweeks (season, event, deadline_time, finished) "
            "VALUES (?, ?, ?, false)",
            ["2026-27", event, deadline],
        )
    for code, status, news in rows:
        con.execute(
            "INSERT INTO players (code, status, news) VALUES (?, ?, ?)", [code, status, news]
        )
    return con


def test_availability_return_gw_reads_dates_fpl_already_published():
    """The horizon used to guess return dates that FPL prints in plain text, and
    faded departed players back to fully fit by 4 gameweeks out — a player who
    had left the league carried 4.16 EV across gameweeks 5-8."""
    con = _con_with_news([
        (1, "s", "Suspended until 29 Aug"),
        (2, "i", "Ankle injury - Expected back 3 Oct"),
        (3, "i", "Knee injury - Unknown return date"),
        (4, "u", "has departed the club as a free agent."),
        (5, "a", None),
        (6, "i", "Groin injury - Expected back 31 Feb"),  # not a real date
    ])
    out = pipeline.availability_return_gw(con, "2026-27")
    con.close()

    assert out[1] == 2  # first deadline on or after 29 Aug
    assert out[2] == 4
    # no date published means we genuinely don't know — omitted so the caller
    # keeps the linear fade rather than reading absence as "available now"
    assert 3 not in out and 5 not in out and 6 not in out
    assert out[4] >= 900  # departed: out for every gameweek in any horizon


def test_availability_return_gw_picks_the_year_that_lands_in_the_season():
    """A season straddles new year, and the news text carries no year at all."""
    con = _con_with_news([(1, "i", "Expected back 9 Jan")])
    out = pipeline.availability_return_gw(con, "2026-27")
    con.close()
    assert out[1] == 5  # the 2027-01-09 gameweek, not a 2026 one


def test_unpickable_blocks_only_players_with_no_way_back():
    """Zero EV and "cannot play" look identical to a MILP maximising points, and
    at the price floor that makes an unavailable player ideal-looking bench
    fodder. A season-long loanee reached the published GW1 bench exactly that
    way: valued correctly at ~0, then picked because of it."""
    con = _con_with_news([
        (1, "u", "Has joined KVC Westerlo on loan for the rest of the season."),
        (2, "i", "Groin injury - Unknown return date"),
        (3, "s", "Suspended until 29 Aug"),
        (4, "i", "Ankle injury - Expected back 9 Jan"),
        (5, "a", None),
    ])
    for code in (1, 2, 3, 4):
        con.execute("UPDATE players SET chance_of_playing_next_round = 0 WHERE code = ?", [code])

    blocked = pipeline.unpickable(con, "2026-27", decision_gw=1)
    con.close()

    assert 1 in blocked, "left the league — can never autosub, not cheap fodder"
    assert 2 in blocked, "out now with no published return date"
    # out now, but the news says he is back next gameweek: a real wildcard buy
    assert 3 not in blocked
    # back in GW5, beyond an 8-gameweek horizon from GW1? no — GW5 is inside it
    assert 4 not in blocked
    assert 5 not in blocked, "a fit player must never be filtered out"


def test_unpickable_blocks_a_return_beyond_the_horizon():
    con = _con_with_news([(1, "i", "Expected back 9 Jan")])
    con.execute("UPDATE players SET chance_of_playing_next_round = 0 WHERE code = 1")
    # deciding GW1 with an 8-gameweek horizon: a GW5 return is inside it, but
    # deciding from a gameweek far enough back it would not be.
    assert 1 not in pipeline.unpickable(con, "2026-27", decision_gw=1)
    con.close()


def test_xi_minutes_floor_lapses_once_real_gameweeks_exist():
    """The floor is a season-opening crutch. Once roll5_started_share measures
    this season's minutes directly the model needs no help, and a permanent bar
    on low-minutes players would just be a worse model."""
    con = _con_with_news([(1, "a", None), (2, "a", None)])
    con.execute(
        "INSERT INTO projections (season, gw, code, model_version, p_60_plus) VALUES "
        "('2026-27', 1, 1, 'v1', 0.51), ('2026-27', 1, 2, 'v1', 0.88)"
    )
    assert pipeline.xi_minutes_floor(con, "2026-27", 1, "v1") == {1}

    for gw in range(1, pipeline.MINUTES_FLOOR_GWS + 1):
        con.execute(
            "UPDATE gameweeks SET finished = true WHERE season = '2026-27' AND event = ?",
            [gw],
        )
    assert pipeline.xi_minutes_floor(con, "2026-27", 1, "v1") == set()
    con.close()


def test_xi_minutes_floor_ignores_projections_without_p60():
    """An older projections row must degrade to previous behaviour, not bar
    every player in the pool."""
    con = _con_with_news([(1, "a", None)])
    con.execute(
        "INSERT INTO projections (season, gw, code, model_version, p_60_plus) "
        "VALUES ('2026-27', 1, 1, 'v1', NULL)"
    )
    assert pipeline.xi_minutes_floor(con, "2026-27", 1, "v1") == set()
    con.close()


def test_lineup_watch_dissolves_once_the_player_actually_starts(tmp_path, monkeypatch):
    """A hand-entered 0.0 must stop applying once real minutes contradict it."""
    import duckdb

    from fplscout import pipeline

    read_watch = pipeline._lineup_watch_factor

    watch = tmp_path / "lineup_watch.csv"
    watch.write_text("code,player,start_prob,note\n1,Benched,0.0,guess\n2,Started,0.0,guess\n")
    monkeypatch.setattr(
        pipeline, "_lineup_watch_factor", lambda _p=watch: read_watch(_p)
    )

    con = duckdb.connect()
    con.execute(
        "CREATE TABLE players AS SELECT * FROM (VALUES (1, 'a', NULL), (2, 'a', NULL)) "
        "t(code, status, chance_of_playing_next_round)"
    )
    con.execute(
        "CREATE TABLE player_gw_history AS SELECT * FROM (VALUES "
        "('2026-27', 1, 1, 0), ('2026-27', 1, 2, 90)) t(season, gw, code, minutes)"
    )

    factor = pipeline.live_availability_factor(con)
    assert factor[1] == 0.0  # never started: the manual haircut still bites
    assert factor[2] == 1.0  # 90 real minutes: the stale guess is ignored


def test_xi_minutes_floor_exempts_players_who_have_actually_started():
    """p_60_plus is a guess; a start on the pitch is not. At GW3 the un-exempted
    floor barred 5 of our own 15 — no legal XI existed and the transfer solve
    went infeasible, which made a wildcard look mandatory."""
    con = _con_with_news([(1, "a", None), (2, "a", None)])
    con.execute(
        "INSERT INTO projections (season, gw, code, model_version, p_60_plus) VALUES "
        "('2026-27', 3, 1, 'v1', 0.61), ('2026-27', 3, 2, 'v1', 0.61)"
    )
    assert pipeline.xi_minutes_floor(con, "2026-27", 3, "v1") == {1, 2}

    con.execute(
        "INSERT INTO player_gw_history "
        "(season, gw, code, element_id, fixture_id, minutes, source) VALUES "
        "('2026-27', 1, 1, 1, 1, 90, 'live'), ('2026-27', 2, 1, 1, 2, 90, 'live'), "
        "('2026-27', 1, 2, 2, 1, 12, 'live')"
    )
    # code 1 has started; code 2's cameo leaves the cold-start bar in place
    assert pipeline.xi_minutes_floor(con, "2026-27", 3, "v1") == {2}
    con.close()


def test_lineup_watch_gw_row_survives_the_self_dissolve_but_only_for_that_gw(
    tmp_path, monkeypatch
):
    """A dated row is late team news about ONE gameweek, not a preseason guess.

    The self-dissolve exists to stop a stale hand-entered 0.0 making an in-form
    starter unbuyable — but an established starter being out for a single week
    is the normal case here, and FPL's `status` still reads available, so the
    dissolve must not silently discard it.
    """
    import duckdb

    from fplscout import pipeline

    read_watch = pipeline._lineup_watch_factor
    watch = tmp_path / "lineup_watch.csv"
    watch.write_text(
        "code,player,start_prob,note,gw\n"
        "1,Preseason,0.0,guess,\n"      # undated: self-dissolving
        "2,OutThisWeek,0.0,team news,5\n"  # dated: applies at gw 5 only
    )
    monkeypatch.setattr(pipeline, "_lineup_watch_factor", lambda _p=watch: read_watch(_p))

    con = duckdb.connect()
    con.execute(
        "CREATE TABLE players AS SELECT * FROM (VALUES (1, 'a', NULL), (2, 'a', NULL)) "
        "t(code, status, chance_of_playing_next_round)"
    )
    # BOTH players have started a real match, so the dissolve applies to both
    con.execute(
        "CREATE TABLE player_gw_history AS SELECT * FROM (VALUES "
        "('2026-27', 1, 1, 90), ('2026-27', 1, 2, 90)) t(season, gw, code, minutes)"
    )

    at_gw5 = pipeline.live_availability_factor(con, decision_gw=5)
    assert at_gw5[1] == 1.0  # undated guess dissolved, as before
    assert at_gw5[2] == 0.0  # dated row still bites at its own gameweek

    # ...and expires on its own once the gameweek moves on
    assert pipeline.live_availability_factor(con, decision_gw=6)[2] == 1.0
    # no gw given (callers that don't know it): dated rows simply don't apply
    assert pipeline.live_availability_factor(con)[2] == 1.0


def test_starts_multiplier_prefers_recent_starters():
    import duckdb

    from fplscout import db, pipeline

    con = duckdb.connect()
    db.init_schema(con)
    rows = []
    for gw in range(1, 7):
        rows.append(("2026-27", gw, 100 + gw, 1, 1, "x"))          # code 1 starts every week
        rows.append(("2026-27", gw, 100 + gw, 2, int(gw % 2), "x"))  # code 2 every other week
    con.executemany(
        "INSERT INTO player_gw_history (season, gw, fixture_id, code, element_id, starts, "
        "source) VALUES (?, ?, ?, ?, 0, ?, ?)", rows)
    con.executemany("INSERT INTO players (code, web_name) VALUES (?, ?)",
                    [(1, "a"), (2, "b"), (3, "new")])
    m = pipeline.starts_multiplier(con, "2026-27", 7, w=0.5)
    assert m[1] == 1.0
    assert abs(m[2] - (0.5 + 0.5 * 0.4)) < 1e-9     # GW2..6: started 2 of 5
    assert m[3] == 0.75                               # no history -> share 0.5
    assert pipeline.starts_multiplier(con, "2026-27", 7, w=0.0) == {}
    assert pipeline.starts_multiplier(con, "2026-27", 1, w=0.5) == {}


def test_a_club_with_no_match_keeps_its_players():
    """A blank gameweek must not make owned players vanish: the optimizer drops a
    player it cannot see for free, and values him at nothing beyond this week."""
    con = db.connect(":memory:")
    db.init_schema(con)
    con.execute("INSERT INTO players (code, web_name) VALUES (1, 'Plays'), (2, 'Blanks')")
    con.execute(
        "INSERT INTO player_season (season, element_id, code, team_id, position, value) VALUES "
        "('2026-27', 1, 1, 10, 'MID', 80), ('2026-27', 2, 2, 20, 'MID', 90)")
    con.execute(
        "INSERT INTO features (season, gw, fixture_id, code, team_id, position, value) VALUES "
        "('2026-27', 28, 271, 1, 10, 'MID', 80), ('2026-27', 28, 272, 2, 20, 'MID', 89), "
        "('2026-27', 29, 281, 1, 10, 'MID', 80), ('2026-27', 29, 282, 1, 10, 'MID', 80)")
    roster = pipeline.roster_snapshot(con, "2026-27", 29).set_index("web_name")
    assert roster["price"].to_dict() == {"Plays": 80, "Blanks": 90}

    con.execute(
        "INSERT INTO predeadline_signals (season, gw, code, status_risk, chance_playing) VALUES "
        "('2026-27', 29, 2, 1, 75)")
    rows = pd.DataFrame({
        "season": "2026-27", "gw": [28, 28, 29, 29], "code": [1, 2, 1, 1],
        "team_id": [10, 20, 10, 10], "roll5_points": [2.0, 5.0, 3.0, 3.0],
        "pd_status_risk": 0.0, "pd_chance": -1.0, "pd_has_news": 0.0, "pd_ep_next": 4.0,
    })
    now = decision_rows(con, rows, "2026-27", 29).set_index("code")
    assert now.loc[2, "roll5_points"] == 5.0 and now.loc[2, "pd_chance"] == 75.0
    assert now.loc[1, "roll5_points"].tolist() == [3.0, 3.0]


def test_a_player_with_no_match_is_forecast_zero_not_missing(monkeypatch):
    con = db.connect(":memory:")
    db.init_schema(con)
    con.execute(
        "INSERT INTO player_season (season, element_id, code, team_id, position, value) VALUES "
        "('2026-27', 1, 1, 10, 'MID', 80), ('2026-27', 2, 2, 20, 'MID', 90)")
    con.execute(
        "INSERT INTO features (season, gw, fixture_id, code, team_id, position, value) VALUES "
        "('2026-27', 29, 281, 1, 10, 'MID', 80)")
    preds = pd.DataFrame({"code": [1], "ev_points": 5.0, "q10_points": 1.0, "q90_points": 9.0})
    feat = pd.DataFrame({"expected_minutes": [80.0], "mins_p60_plus": 0.9, "mins_p0": 0.05,
                         "clean_sheet_prob": 0.3})
    monkeypatch.setattr(pipeline, "load_dataset", lambda *a, **k: pd.DataFrame({"gw": [29]}))
    monkeypatch.setattr(pipeline, "project_gw", lambda *a, **k: (preds, feat))
    models = pipeline.ProductionModels(None, None, {}, "v", [])
    pipeline.generate_projections(con, models, "2026-27", 29)
    stored = con.execute(
        "SELECT code, ev_points, q90_points, p_appearance FROM projections ORDER BY code"
    ).fetchall()
    assert stored == [(1, 5.0, 9.0, 0.95), (2, 0.0, 0.0, 0.0)]
