import numpy as np
import pandas as pd
import pytest

from fplscout.models import simple
from fplscout.models.team_goals import DixonColesModel


def _rows(**over):
    row = {"season": "s", "gw": 5, "fixture_id": 1, "code": 1, "team_id": 1, "position": "MID",
           "value": 80, "roll10_minutes": 90.0, "roll5_started_share": 1.0, "roll10_xgi": 0.5,
           "roll10_points": 5.0, "roll10_defensive_contribution": 8.0,
           "pd_ep_next": 4.0, "pd_chance": 100.0, "pd_status_risk": 0.0}
    return pd.DataFrame([{**row, **o} for o in over["rows"]])


def test_fpls_number_is_split_over_a_double_and_kept_through_a_blank():
    rows = simple.with_ep_per_match(_rows(rows=[
        {"gw": 4, "pd_ep_next": 4.0},
        {"gw": 5, "fixture_id": 2, "pd_ep_next": 8.0},
        {"gw": 5, "fixture_id": 3, "pd_ep_next": 8.0},
        {"gw": 7, "fixture_id": 4, "pd_ep_next": -1.0},
        {"gw": 7, "fixture_id": 5, "code": 2, "pd_ep_next": -1.0},
    ]))
    assert rows["ep_per_match"].tolist()[:4] == [4.0, 4.0, 4.0, 4.0]
    assert np.isnan(rows["ep_per_match"].iloc[4])  # never had one


@pytest.fixture
def league():
    """Clubs 1-4. Club 1 plays twice in GW6 and not at all in GW7."""
    matches = [(5, 1, 2), (6, 1, 2), (6, 3, 1), (7, 2, 3), (8, 1, 2)]
    fixtures = pd.DataFrame([
        {"season": "s", "event": e, "fixture_id": i, "team_h": h, "team_a": a,
         "kickoff_time": pd.Timestamp("2026-01-01") + pd.Timedelta(days=3 * i),
         "team_h_difficulty": 3, "team_a_difficulty": 3} for i, (e, h, a) in enumerate(matches)])
    teams = pd.DataFrame({"team_id": [1, 2, 3, 4], "code": [1, 2, 3, 4]})
    even = dict.fromkeys(range(1, 5), 0.0)
    goals = DixonColesModel(attack=even, defense=even, home_advantage=0.0, rho=0.0,
                            fallback_attack=0.0, fallback_defense=0.0)
    return fixtures, teams, goals


def _only(column):
    """A model that returns one input as it is: points = that input."""
    names = [*simple.ABILITY, "chance", *simple.MATCH, *(f"{a} x chance" for a in simple.ABILITY)]
    weights = np.zeros(len(names) + 1)
    weights[names.index(column)] = 1.0
    return {"MID": (np.zeros(len(names)), np.ones(len(names)), weights)}


def test_a_double_counts_twice_and_a_blank_not_at_all(league):
    fixtures, teams, goals = league
    player = simple.with_ep_per_match(_rows(rows=[{}]))
    ahead = simple.forecast(_only("ep"), goals, player, fixtures, teams, gw=5, horizon=3)
    assert ahead.loc[1, 5] == 4.0 and ahead.loc[1, 6] == 8.0
    assert 7 not in ahead or np.isnan(ahead.loc[1, 7])
    assert 8 not in ahead  # beyond the horizon


def test_an_injury_fades_over_four_weeks(league):
    fixtures, teams, goals = league
    out = simple.with_ep_per_match(_rows(rows=[{"pd_chance": 0.0}]))
    ahead = simple.forecast(_only("chance"), goals, out, fixtures, teams, gw=5, horizon=4)
    assert ahead.loc[1, 5] == 0.0 and ahead.loc[1, 8] == 0.75


def test_training_recovers_a_known_formula():
    rng = np.random.default_rng(0)
    n = 4000
    rows = simple.with_ep_per_match(_rows(rows=[{"fixture_id": i, "code": i} for i in range(n)]))
    rows["ep_per_match"], rows["roll10_xgi"] = rng.uniform(0, 8, n), rng.uniform(0, 1, n)
    rows["was_home"], rows["team_xg_for"] = rng.random(n) < 0.5, rng.uniform(0.5, 3, n)
    rows["team_xg_against"] = 1.0
    rows["total_points"] = (0.5 * rows["ep_per_match"] + 3 * rows["roll10_xgi"]
                            + 0.7 * rows["team_xg_for"] + 1)
    mean, spread, w = simple.train(rows)["MID"]
    x = simple._inputs(rows.assign(chance=1.0, home=rows["was_home"].astype(float)))
    fitted = np.column_stack([(x - mean) / spread, np.ones(n)]) @ w
    assert np.abs(fitted - rows["total_points"]).max() < 0.05
