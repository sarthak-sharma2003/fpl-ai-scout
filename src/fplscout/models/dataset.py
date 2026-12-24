"""Shared training-matrix assembly for minutes.py / points.py.

Not in the plan's literal file list for §3, but factors out season-filtering and
feature-column selection that both models need identically — avoids duplicating the
same DuckDB query/merge logic in two places.

`fpl_xp` (vaastav's `xP` column) is deliberately NOT loaded here. vaastav's own
README documents it as scraped from bootstrap-static's `ep_this` *after* each
gameweek ends, with an empirically observed same-GW correlation to actual points
the README itself flags as "unusually high for a genuinely pre-match feature" —
i.e. materially post-match-contaminated for historical data, not just occasionally
missing. An earlier pass here had a `_null_out_corrupted_xp_gameweeks` function
that treated this as a coverage/missing-data problem (nulling out all-zero
gameweeks); that was solving the wrong problem — the column needed removing
entirely for historical training, not partial cleanup. See models/points.py
docstring for the full history and models/train.py for what replaces it.
"""

from __future__ import annotations

import duckdb
import pandas as pd

PD_COLUMNS = ["pd_status_risk", "pd_chance", "pd_has_news", "pd_ep_next"]
# Realized match components. Never features (they ARE the outcome) -- only the
# xPts training target reads them (models/points.py::xpts_target).
COMPONENT_COLUMNS = [
    "goals_scored", "assists", "clean_sheets", "goals_conceded",
    "expected_goals", "expected_assists", "expected_goals_conceded",
]

FEATURE_COLUMNS = [
    "roll3_points", "roll5_points", "roll10_points",
    "roll3_minutes", "roll5_minutes", "roll10_minutes",
    "roll3_xg", "roll5_xg", "roll10_xg",
    "roll3_xa", "roll5_xa", "roll10_xa",
    "roll3_xgi", "roll5_xgi", "roll10_xgi",
    "roll3_xgc", "roll5_xgc", "roll10_xgc",
    "roll3_bps", "roll5_bps", "roll10_bps",
    "roll3_saves", "roll5_saves", "roll10_saves",
    "roll3_goals_conceded", "roll5_goals_conceded", "roll10_goals_conceded",
    "roll3_defensive_contribution", "roll5_defensive_contribution",
    "roll10_defensive_contribution",
    "roll3_cbit", "roll5_cbit", "roll10_cbit",
    "roll3_recoveries", "roll5_recoveries", "roll10_recoveries",
    "roll3_tackles", "roll5_tackles", "roll10_tackles",
    "roll5_xg_per90", "roll5_xa_per90", "roll5_xgi_per90", "roll5_bps_per90",
    "roll5_xg_share", "roll5_xa_share", "roll5_xgi_share",
    "fdr", "opponent_strength", "rest_days", "is_dgw",
    # No bookmaker odds: season replays -0.04 +- 0.84 pts/GW without them
    # (2026-10-13), and they arrived late, a gap the models never trained on.
    "team_roll5_goals_for", "team_roll5_goals_against",
    "roll5_started_share",
    "prev_season_minutes", "prev_season_points_per90", "prev_season_xgi_per90",
    "prev_season_starts_share", "played_prev_season",
    "value", "price_band", "promoted_team", "position",
    # pre-deadline availability + FPL's own ep_next (ingest/predeadline.py):
    # what the manager could see before the deadline, -1 where unknown
    *PD_COLUMNS,
]

CATEGORICAL_COLUMNS = ["position", "price_band"]

TARGET_COLUMNS = ["total_points", "minutes"]


def load_dataset(
    con: duckdb.DuckDBPyConnection, seasons: list[str], require_targets: bool = True
) -> pd.DataFrame:
    """features JOIN player_gw_history (for targets), restricted to `seasons`.

    require_targets=False LEFT JOINs instead, keeping upcoming-GW synthetic
    feature rows (issue #5) that have no played history row — prediction-only
    callers (the live pipeline) use this; training callers keep the inner join
    since they need targets."""
    placeholders = ", ".join(["?"] * len(seasons))
    join = "JOIN" if require_targets else "LEFT JOIN"
    component_sql = ", ".join(f"h.{c}" for c in COMPONENT_COLUMNS)
    df = con.execute(
        f"""
        SELECT f.*, h.total_points, h.minutes AS actual_minutes,
               {component_sql},
               COALESCE(p.status_risk, -1) AS pd_status_risk,
               COALESCE(p.chance_playing, -1) AS pd_chance,
               COALESCE(p.has_news, -1) AS pd_has_news,
               COALESCE(p.ep_next, -1) AS pd_ep_next
        FROM features f
        {join} player_gw_history h
          ON f.season = h.season AND f.code = h.code AND f.fixture_id = h.fixture_id
        -- one pre-deadline snapshot per GAMEWEEK: both fixtures of a double
        -- gameweek get the same pre-deadline view
        LEFT JOIN predeadline_signals p
          ON f.season = p.season AND f.gw = p.gw AND f.code = p.code
        WHERE f.season IN ({placeholders})
        -- A fixed row order is part of the model: DuckDB returns an unordered
        -- join in whatever order its threads finish, and LightGBM's seeded
        -- bagging picks rows BY POSITION. Unordered, two trainings on the same
        -- database disagreed by up to 0.61 EV on a player (129 of 672 moved
        -- by more than 0.1, measured 2026-11-10) and the transfer advice
        -- flipped between deploys 90 minutes apart.
        ORDER BY f.season, f.gw, f.fixture_id, f.code
        """,
        seasons,
    ).df()
    # Any INTEGER column that acquired NULLs (e.g. opponent_strength while FPL
    # hasn't seeded team strengths pre-season) comes back as a pandas masked
    # extension dtype, which LightGBM rejects. Flatten them all to float64+NaN.
    nullable = df.select_dtypes(
        include=["Int8", "Int16", "Int32", "Int64", "UInt8", "UInt16",
                 "UInt32", "UInt64", "Float32", "Float64"]
    ).columns
    df[nullable] = df[nullable].astype("float64")
    df["is_dgw"] = df["is_dgw"].astype(bool)
    df["promoted_team"] = df["promoted_team"].astype(bool)
    df["played_prev_season"] = df["played_prev_season"].astype(bool)
    for col in CATEGORICAL_COLUMNS:
        df[col] = df[col].astype("category")
    return df


def decision_rows(
    con: duckdb.DuckDBPyConnection, season_df: pd.DataFrame, season: str, gw: int
) -> pd.DataFrame:
    """The form each player takes into a decision at `gw`: this gameweek's rows,
    plus the latest earlier row of everyone whose club has no match this week.
    Those players have no row at `gw`, and without one a blank week reads as
    zero points for the whole horizon and sells them (Salah, 2024-25 GW29).
    Their availability is refreshed to this deadline's."""
    now = season_df[season_df["gw"] == gw]
    before = season_df[season_df["gw"] < gw]
    blank = before[~before["team_id"].isin(now["team_id"]) & ~before["code"].isin(now["code"])]
    blank = blank.drop_duplicates("code", keep="last")
    if blank.empty:
        return now
    signals = con.execute(
        "SELECT code, status_risk AS pd_status_risk, chance_playing AS pd_chance, "
        "has_news AS pd_has_news, ep_next AS pd_ep_next "
        "FROM predeadline_signals WHERE season = ? AND gw = ?",
        [season, gw],
    ).df().set_index("code").astype("float64").fillna(-1.0)
    fresh = signals.reindex(blank["code"]).set_axis(blank.index)
    blank[signals.columns] = fresh.fillna(blank[signals.columns])
    return pd.concat([now, blank], ignore_index=True)


def minutes_class(minutes: pd.Series) -> pd.Series:
    """0 = didn't play, 1 = played 1-59, 2 = played 60+."""
    return pd.cut(
        minutes, bins=[-1, 0, 59, 200], labels=[0, 1, 2], right=True
    ).astype(int)
