from __future__ import annotations

import json
from datetime import UTC, datetime

import pandas as pd

from fplscout.record import record_advice, record_player_odds

DEADLINE = "2026-12-26T11:00:00Z"
BEFORE = datetime(2026, 12, 26, 10, tzinfo=UTC)
AFTER = datetime(2026, 12, 26, 11, tzinfo=UTC)


def _save(record_dir, now, captain=1):
    dashboard = {
        "season": "2026-27", "gw": 17, "deadline": DEADLINE, "our_points": 57.7, "hits": 1,
        "captain_code": captain, "vice_captain_code": 2,
        "pitch": {"gk": [{"code": 3}], "def": [], "mid": [{"code": 1}], "fwd": [{"code": 2}]},
        "bench_order": [{"code": 5}, {"code": 4}],
    }
    transfers = {"moves": [{"out": {"code": 9}, "in": {"code": 1}}],
                 "free_transfers": 1, "bank": 9}
    chips = {"chips": [{"chip": "3xc", "advice": "used"}, {"chip": "freehit", "advice": "play"}]}
    ref = pd.DataFrame({
        "code": [2, 1, 8], "ev_points": [5.4, 5.5, None], "xi_ev": [5.4, 5.0, None],
        "q90_points": [10.1, 9.0, None], "ev_minutes": [80.0, 85.0, None],
        "price": [159, 117, 40], "model_version": ["v1", "v1", None],
    })
    return record_advice(record_dir, dashboard, transfers, chips, ref,
                         pd.Series({1: 30.0, 2: 28.0}), now=now)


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
