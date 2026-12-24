"""The average manager's score each gameweek, from FPL's own season-end data
(bootstrap `average_entry_score`, archived in Randdalf/fplcache). Context for a
replay, not a gate: those managers had their own season's chip rules, and in
2022-23 a free rebuild at the World Cup break."""

from __future__ import annotations

import duckdb

# fmt: off
AVERAGE_SCORES = {
    "2022-23": [57, 57, 48, 62, 62, 45, 0, 50, 68, 58, 46, 39, 51, 59, 53, 43, 72, 48, 49,
                59, 65, 48, 66, 44, 74, 43, 63, 33, 80, 54, 55, 42, 55, 82, 39, 65, 52, 40],
    "2023-24": [64, 44, 44, 72, 44, 68, 49, 44, 67, 66, 32, 64, 46, 54, 35, 40, 44, 36, 38,
                59, 47, 48, 57, 62, 73, 46, 63, 44, 12, 47, 46, 56, 58, 76, 52, 71, 83, 52],
    "2024-25": [57, 69, 64, 51, 58, 50, 46, 36, 54, 39, 49, 49, 60, 58, 50, 47, 60, 51, 66,
                60, 55, 46, 59, 87, 74, 62, 53, 52, 40, 44, 34, 56, 56, 47, 41, 43, 39, 46],
    "2025-26": [54, 51, 48, 63, 42, 46, 60, 56, 46, 65, 38, 39, 35, 58, 49, 60, 66, 44, 40,
                42, 48, 40, 44, 55, 58, 58, 45, 53, 54, 43, 38, 46, 66, 36, 50, 65, 53, 41],
}
# fmt: on


def average_scores(con: duckdb.DuckDBPyConnection, season: str) -> list[int]:
    """GW1 onward; the live season's played weeks come from the gameweeks table."""
    if season in AVERAGE_SCORES:
        return AVERAGE_SCORES[season]
    return [r[0] for r in con.execute(
        "SELECT average_entry_score FROM gameweeks WHERE season = ? AND finished ORDER BY event",
        [season],
    ).fetchall()]
