from __future__ import annotations

import json

import pytest

from fplscout import db
from fplscout.report.weekly import render_weekly


def test_render_weekly_names_captain_and_sections():
    con = db.connect(":memory:")
    squad = list(range(1, 16))
    con.executemany(
        "INSERT INTO players (code, web_name) VALUES (?, ?)",
        [(c, f"Player{c}") for c in squad],
    )
    con.execute("UPDATE players SET penalties_order = 1 WHERE code = 8")
    con.execute("UPDATE players SET status = 'd', news = 'Knock - 75% chance' WHERE code = 13")
    con.executemany(
        "INSERT INTO features (season, code, fixture_id, gw, position) VALUES "
        "('2026-27', ?, ?, 1, ?)",
        [(c, 100 + c, "GKP" if c <= 2 else "DEF" if c <= 7 else "MID" if c <= 12 else "FWD")
         for c in squad],
    )
    con.execute(
        "INSERT INTO recommendations (season, gw, generated_at, squad, starting_xi, "
        "captain_code, vice_captain_code, transfers, hits, chip, confidence) VALUES "
        "('2026-27', 1, now(), ?, ?, 8, 9, '[]', 0, 'wildcard', NULL)",
        [json.dumps(squad), json.dumps([1, *range(3, 8), *range(8, 12), 13])],
    )

    sheet = render_weekly(con, "2026-27", 1)
    assert "**Captain:** Player8 [MID] (penalties)" in sheet
    assert "**Vice:** Player9 [MID]" in sheet
    assert "Player13 [FWD] ⚠ Knock - 75% chance" in sheet
    assert "## Starting XI" in sheet and "## Bench" in sheet
    assert "Player2 [GKP]" in sheet  # backup GK on the bench
    assert "**Chip:** play the Wildcard" in sheet
    assert "Save the free transfer" in sheet

    with pytest.raises(ValueError, match="no recommendation"):
        render_weekly(con, "2026-27", 2)
    con.close()


def test_the_bench_is_ordered_on_the_marked_down_points_the_site_shows():
    con = db.connect(":memory:")
    for code, starts, ev in [(1, 1, 5.0), (2, 0, 4.0), (3, 1, 3.9)]:
        con.execute("INSERT INTO players (code, web_name) VALUES (?, ?)", [code, f"P{code}"])
        con.execute("INSERT INTO player_gw_history (season, gw, code, element_id, fixture_id, "
                    "starts, source) VALUES ('2026-27', 1, ?, ?, 1, ?, 't')",
                    [code, code, starts])
        con.execute("INSERT INTO projections (season, gw, code, model_version, ev_points, "
                    "generated_at) VALUES ('2026-27', 2, ?, 'v1', ?, now())", [code, ev])
    con.execute("INSERT INTO recommendations (season, gw, generated_at, squad, starting_xi, "
                "captain_code, transfers, hits) VALUES "
                "('2026-27', 2, now(), '[1, 2, 3]', '[1]', 1, '[]', 0)")
    sheet = render_weekly(con, "2026-27", 2)
    assert "1. P3 [None] 3.9" in sheet and "2. P2 [None] 2.0" in sheet, sheet
    con.close()


def test_weekly_sheet_says_what_to_do_with_every_chip_in_hand():
    from fplscout.publish import chip_line
    from fplscout.report.weekly import render_chips

    chips = [
        {"chip": "3xc", "advice": "play", "this_week_ev": 9.2},
        {"chip": "wildcard", "advice": "hold", "this_week_ev": -1.6, "stop_gw": 19,
         "urgent": True},
        {"chip": "bboost", "advice": "planned", "this_week_ev": 9.0, "planned_gw": 11,
         "planned_ev": 16.3},
        {"chip": "freehit", "advice": "used", "used_gw": 5},
        {"chip": "wildcard", "advice": "not_yet", "start_gw": 20},
    ]
    text = "\n".join(render_chips(
        {"chips": [{"start_gw": 1, **c, "say": chip_line(c, 7)} for c in chips]}))
    assert "**Triple Captain. Play it this week: +9.2 points from the armband.**" in text
    assert ("Wildcard. Keep it. This week it adds nothing. "
            "Your squad does not need it yet. It is lost after GW19.") in text
    assert "Bench Boost. Keep it for GW11 (+16.3 points). This week it adds +9.0" in text
    assert "Free Hit" not in text
    assert "- Wildcard: open in GW20." in text
