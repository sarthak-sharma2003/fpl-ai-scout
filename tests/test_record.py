from __future__ import annotations

import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from fplscout import db
from fplscout.record import locked_advice, record_advice, record_player_odds

DEADLINE = "2026-12-26T11:00:00Z"
BEFORE = datetime(2026, 12, 26, 10, tzinfo=UTC)
AFTER = datetime(2026, 12, 26, 11, tzinfo=UTC)


def _save(record_dir, now, captain=1, con=None, chip="freehit"):
    dashboard = {
        "season": "2026-27", "gw": 17, "deadline": DEADLINE, "our_points": 57.7, "hits": 1,
        "captain_code": captain, "vice_captain_code": 2,
        "pitch": {"gk": [{"code": 3}], "def": [], "mid": [{"code": 1}], "fwd": [{"code": 2}]},
        "bench_order": [{"code": 5}, {"code": 4}],
    }
    transfers = {"moves": [{"out": {"code": 9}, "in": {"code": 1}}],
                 "free_transfers": 1, "bank": 9}
    chips = {"chips": [{"chip": "3xc", "advice": "used"}, {"chip": chip, "advice": "play"}]}
    ref = pd.DataFrame({
        "code": [2, 1, 8], "ev_points": [5.4, 5.5, None], "xi_ev": [5.4, 5.0, None],
        "q90_points": [10.1, 9.0, None], "ev_minutes": [80.0, 85.0, None],
        "price": [159, 117, 40], "model_version": ["v1", "v1", None],
    })
    return record_advice(record_dir, dashboard, transfers, chips, ref,
                         pd.Series({1: 30.0, 2: 28.0}), now=now, con=con)


def test_the_last_advice_before_the_deadline_is_what_stays(tmp_path):
    _save(tmp_path, BEFORE, captain=2)
    path = _save(tmp_path, BEFORE, captain=1)
    before = path.read_text()
    assert _save(tmp_path, AFTER, captain=2) is None
    assert path.read_text() == before
    assert [p.name for p in tmp_path.iterdir()] == ["fpl_2026-27_gw17.json"]

    saved = json.loads(before)
    assert (saved["captain"], saved["chip"], saved["hits"]) == (1, "freehit", 1)
    assert saved["starting_xi"] == [3, 1, 2] and saved["bench"] == [5, 4]
    assert saved["transfers"] == [[9, 1]]
    forecast = pd.DataFrame(saved["forecast"]["data"], columns=saved["forecast"]["columns"])
    assert forecast.set_index("code")["horizon_ev"].to_dict() == {1: 30.0, 2: 28.0}


def test_player_odds_cover_only_this_gameweek_and_freeze_at_the_deadline(tmp_path):
    def price(criterion, player, odds):
        return {"criterion": {"id": criterion},
                "outcomes": [{"participant": player, "line": 1000, "odds": odds},
                             {"participant": player, "line": 1000}]}  # suspended: no price

    feed = {
        "listView/football/england/premier_league.json": {"events": [
            {"event": {"id": 1, "name": "A - B", "start": "2026-12-26T15:00:00Z"}},
            {"event": {"id": 2, "name": "B - A", "start": "2026-12-29T19:30:00Z"}},
        ]},
        "betoffer/event/1.json": {"betOffers": [
            price(1001159886, "Haaland", 1600), price(999, "Haaland", 5000)]},
    }
    deadline = datetime(2026, 12, 26, 11, tzinfo=UTC)
    following = datetime(2026, 12, 29, 18, tzinfo=UTC)
    args = (tmp_path, "2026-27", 17, deadline, following)

    path = record_player_odds(*args, get=feed.__getitem__, now=BEFORE)
    assert json.loads(path.read_text())["data"] == [["A - B", "Haaland", "score", 1.0, 1.6]]
    empty = {"listView/football/england/premier_league.json": {"events": []}}
    assert record_player_odds(*args, get=empty.__getitem__, now=BEFORE) is None
    assert record_player_odds(*args, get=feed.__getitem__, now=AFTER) is None
    assert "Haaland" in path.read_text()


@pytest.fixture
def con():
    """GW17: the players _save names, two matches, and a predicted line-up."""
    con = db.connect(":memory:")
    db.init_schema(con)
    con.execute("INSERT INTO gameweeks (season, event, deadline_time) VALUES "
                "('2026-27', 17, '2026-12-26 11:00'), ('2026-27', 18, '2026-12-29 18:00')")
    for code in (1, 2, 3, 4, 5, 9):
        con.execute("INSERT INTO players (code, status) VALUES (?, 'a')", [code])
        con.execute("INSERT INTO player_season (season, element_id, code, team_id, value) "
                    "VALUES ('2026-27', ?, ?, 7, 50)", [code, code])
    for fixture in (161, 162):
        con.execute("INSERT INTO fixtures (season, fixture_id, event) VALUES "
                    "('2026-27', ?, 17)", [fixture])
    yield con
    con.close()


SAVED = datetime(2026, 12, 25, 18, tzinfo=UTC)  # 17 hours out
NIGHT = datetime(2026, 12, 26, 2, tzinfo=UTC)   # 9 hours out


def test_advice_is_final_for_the_last_twelve_hours_only(tmp_path, con):
    _save(tmp_path, SAVED, con=con)
    assert locked_advice(con, tmp_path, NIGHT)["captain"] == 1
    assert locked_advice(con, tmp_path, datetime(2026, 12, 25, 22, tzinfo=UTC)) is None
    assert locked_advice(con, tmp_path, AFTER) is None  # GW18 is next, a long way off


def test_advice_from_over_a_day_before_the_deadline_is_not_locked_in(tmp_path, con):
    _save(tmp_path, AFTER - timedelta(hours=25), con=con)
    assert locked_advice(con, tmp_path, NIGHT) is None


@pytest.mark.parametrize("news", [
    "UPDATE players SET status = 'd', chance_of_playing_next_round = 75 WHERE code = 3",
    "UPDATE player_season SET value = 51 WHERE code = 1",       # the player coming in
    "UPDATE fixtures SET event = NULL WHERE fixture_id = 162",  # a match called off
    "INSERT INTO fixtures (season, fixture_id, event, finished) "
    "VALUES ('2026-27', 160, 16, true)",                        # last week's final result
    "INSERT INTO lineup_snapshots (season, gw, source, code, team_id, level) "
    "VALUES ('2026-27', 17, 'rotowire', 2, 7, 0.0)",            # predicted to be left out
])
def test_news_about_the_advice_unlocks_it(tmp_path, con, news):
    _save(tmp_path, SAVED, con=con)
    con.execute(news)
    assert locked_advice(con, tmp_path, NIGHT) is None


@pytest.mark.parametrize("other", [
    "INSERT INTO players (code, status) VALUES (77, 'i')",
    "UPDATE player_season SET value = 51 WHERE code = 3",  # owned and staying
    "UPDATE players SET chance_of_playing_next_round = 100 WHERE code = 3",  # still fit
    "INSERT INTO lineup_snapshots (season, gw, source, code, team_id, level) "
    "VALUES ('2026-27', 17, 'rotowire', 2, 7, 0.8)",       # predicted to start, as advised
])
def test_other_news_does_not(tmp_path, con, other):
    _save(tmp_path, SAVED, con=con, chip="bboost")
    con.execute(other)
    assert locked_advice(con, tmp_path, NIGHT) is not None


def test_every_price_counts_when_the_whole_team_is_bought(tmp_path, con):
    _save(tmp_path, SAVED, con=con, chip="freehit")
    con.execute("UPDATE player_season SET value = 51 WHERE code = 3")
    assert locked_advice(con, tmp_path, NIGHT) is None


def test_the_published_files_come_back_only_from_the_same_run(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "advice_lock", Path(__file__).parents[1] / "scripts" / "advice_lock.py")
    lock = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lock)
    live, root = tmp_path / "live", tmp_path / "root"
    (live / "fpl" / "players").mkdir(parents=True)
    (live / "reports").mkdir()
    (live / "fpl" / "meta.json").write_text('{"model_version": "v1", "generated_at": "old"}')
    (live / "fpl" / "players" / "1.json").write_text("{}")
    (live / "reports" / "weekly_2026-27_gw17.md").write_text("sheet")

    assert not lock.restore(live, root, {"model_version": "v2"}, NIGHT)
    assert not root.exists()
    assert lock.restore(live, root, {"model_version": "v1"}, NIGHT)
    data = root / "site" / "public" / "data"
    assert (data / "players" / "1.json").exists()
    assert (root / "data" / "reports" / "weekly_2026-27_gw17.md").read_text() == "sheet"
    assert json.loads((data / "meta.json").read_text())["generated_at"].startswith("2026-12-26T02")
