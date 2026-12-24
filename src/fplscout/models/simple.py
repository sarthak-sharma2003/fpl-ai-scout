"""The simple forecast: one linear formula per position on ten inputs, applied to
every match a club has coming up.

A double gameweek is two matches and counts twice. A blank is no match and counts
zero. Form is frozen at the deadline; opponent, venue and the fading of an injury
are what change from week to week.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from fplscout.models import team_goals
from fplscout.models.horizon import (
    _dc_matchup_stats,
    _team_fixtures_long,
    pd_availability_factor,
)

PENALTY = 10.0
SEED = 0  # above 0: train on a resample of the rows, to measure the noise
ABILITY = {"ep": "ep_per_match", "price": "value", "minutes": "roll10_minutes",
           "starts": "roll5_started_share", "xgi": "roll10_xgi", "points": "roll10_points",
           # paid for since 2025-26 and blank before, so it also marks the rule change
           "defence": "roll10_defensive_contribution"}
MATCH = ["team_xg_for", "team_xg_against", "home"]


def with_ep_per_match(rows: pd.DataFrame) -> pd.DataFrame:
    """FPL's ep_next covers the whole gameweek: twice as high before a double,
    zero before a blank. Per match it means the same thing every week. A player
    without one keeps his last."""
    matches = rows.groupby(["season", "gw", "code"])["fixture_id"].transform("size")
    ep = rows["pd_ep_next"].where(rows["pd_ep_next"] >= 0) / matches
    return rows.assign(ep_per_match=ep.groupby([rows["season"], rows["code"]]).ffill())


def _inputs(rows: pd.DataFrame) -> np.ndarray:
    ability = rows[list(ABILITY.values())].fillna(0.0).to_numpy(float)
    chance = rows["chance"].to_numpy(float)[:, None]
    match = rows[MATCH].to_numpy(float)
    # every ability also counts multiplied by the chance of playing: a star who
    # is ruled out is worth nothing, which a plain sum cannot say
    return np.hstack([ability, chance, match, ability * chance])


def train(rows: pd.DataFrame) -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """position -> (mean, spread, weights). `rows`: one per player and match, with
    the team goals attached."""
    rows = rows[rows["pd_ep_next"] >= 0]
    rows = rows.assign(chance=pd_availability_factor(rows).to_numpy(),
                       home=rows["was_home"].astype(float))
    if SEED:
        rows = rows.sample(frac=1.0, replace=True, random_state=SEED)
    models = {}
    for position, d in rows.groupby("position", observed=True):
        x = _inputs(d)
        mean, spread = x.mean(axis=0), x.std(axis=0) + 1e-9
        x = np.column_stack([(x - mean) / spread, np.ones(len(x))])
        weights = np.linalg.solve(x.T @ x + PENALTY * np.eye(x.shape[1]),
                                  x.T @ d["total_points"].to_numpy(float))
        models[position] = (mean, spread, weights)
    return models


def forecast(
    models: dict, dc_model: team_goals.DixonColesModel, players: pd.DataFrame,
    fixtures: pd.DataFrame, teams: pd.DataFrame, gw: int, horizon: int,
) -> pd.DataFrame:
    """code x gameweek expected points from `gw`, undecayed, NaN where a club has
    no match. `players`: this deadline's rows."""
    players = players.drop_duplicates("code")
    availability = pd_availability_factor(players).to_numpy()
    players = players[["code", "team_id", "position", *ABILITY.values()]].assign(
        availability=availability)
    calendar = _team_fixtures_long(fixtures)
    calendar = calendar[calendar["gw"].between(gw, gw + horizon - 1)]
    rows = players.merge(calendar, on="team_id")
    # an injury fades over four weeks, as in the current forecast
    fade = ((rows["gw"] - gw) / 4).clip(upper=1.0)
    rows["chance"] = rows["availability"] + (1 - rows["availability"]) * fade
    rows["home"] = rows["was_home_target"].astype(float)
    goals = _dc_matchup_stats(
        dc_model, rows["team_id"], rows["opponent_team_id"], rows["was_home_target"],
        dict(zip(teams["team_id"], teams["code"], strict=True)))
    rows = rows.assign(team_xg_for=goals["team_xg_for"], team_xg_against=goals["team_xg_against"])
    rows["ev"] = 0.0
    for position, (mean, spread, weights) in models.items():
        at = rows["position"] == position
        x = (_inputs(rows[at]) - mean) / spread
        rows.loc[at, "ev"] = np.column_stack([x, np.ones(len(x))]) @ weights
    return rows.pivot_table(index="code", columns="gw", values="ev", aggfunc="sum")
