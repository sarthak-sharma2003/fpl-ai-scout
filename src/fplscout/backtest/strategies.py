"""The live app's preference for starters, as a rule for the backtest.

A rule is `rule(gw, universe) -> universe` and rescales the EV columns. Same
arithmetic as pipeline.starts_multiplier, so a replay picks the way the site
does. Reads only history rows with gw < the decision gw.
"""

from __future__ import annotations

import duckdb
import pandas as pd

STARTS_WINDOW = 5  # start share = started gameweeks / his last 5 club gameweeks


def load_history(con: duckdb.DuckDBPyConnection, season: str) -> pd.DataFrame:
    """One row per (gw, code), DGW fixtures summed."""
    return con.execute(
        "SELECT gw, code, SUM(starts) AS starts "
        "FROM player_gw_history WHERE season = ? GROUP BY gw, code",
        [season],
    ).df()


def make_rules(history: pd.DataFrame) -> dict[str, callable]:
    def starts_weight(w: float):
        """EV x ((1 - w) + w * start share): a player who starts every week
        beats one with a couple more expected minutes but a patchy record."""
        def rule(gw, uni):
            if gw == 1:
                return uni
            last = history[history["gw"] < gw].sort_values("gw").groupby("code")
            last = last.tail(STARTS_WINDOW)
            share = last.assign(s=last["starts"] > 0).groupby("code")["s"].mean()
            mult = (1 - w) + w * uni["code"].map(share).fillna(0.5)  # unknown is not nailed
            for col in {"total_ev", "cap_ev", "xi_ev"} & set(uni.columns):
                uni[col] = uni[col] * mult
            return uni
        return rule

    return {f"starts_w{round(w * 100)}": starts_weight(w) for w in (0.25, 0.5, 0.75, 1.0)}
