"""The match history behind a tap on a player. No network calls."""
import json

from uclscout import history


def payload(started="2"):
    fixture = {"matchStatus": started, "htId": 50064, "atId": 52919, "selfTId": "52919"}
    line = {"oF": 90, "gS": 2, "gA": 0, "cS": 1, "bR": 4}
    return {"data": {"value": {
        "fixtures": [{**fixture, "mId": 1},
                     {**fixture, "mId": 2, "htId": 52919, "atId": 52747},
                     {**fixture, "mId": 3, "matchStatus": "0"}],
        "stats": [{**line, "mId": 1, "mdId": 1},
                  {"oF": 0, "gS": 0, "gA": 0, "cS": 0, "bR": 0, "mId": 2, "mdId": 2},
                  {**line, "mId": 3, "mdId": 3}],
        "points": [{"mId": 1, "tPoints": 12}, {"mId": 2, "tPoints": 0}],
    }}}


def test_newest_first_with_missed_matches_and_without_future_ones():
    rows = history.parse(payload())
    assert [r["md"] for r in rows] == [2, 1]
    assert rows[0] == {"md": 2, "opp": 52747, "home": True, "min": 0, "pts": 0,
                       "g": 0, "a": 0, "cs": False, "rec": 0}
    assert (rows[1]["opp"], rows[1]["home"], rows[1]["pts"]) == (50064, False, 12)


def test_a_player_who_cannot_be_read_keeps_the_saved_rows(tmp_path, monkeypatch):
    path = tmp_path / "history.json"
    path.write_text(json.dumps({"7": [{"md": 1}], "8": [{"md": 1}]}))

    def fetch(url, timeout):
        if url.endswith("_8.json"):
            raise OSError("down")
        return payload()

    monkeypatch.setattr(history, "fetch", fetch)
    assert history.write([7, 8, 7], path) == (1, 2)
    saved = json.loads(path.read_text())
    assert len(saved["7"]) == 2 and saved["8"] == [{"md": 1}]
