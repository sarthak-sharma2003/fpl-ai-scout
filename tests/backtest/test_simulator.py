"""Hand-worked weeks. The league: 20 clubs, one player per position slot each,
every price 50 (£5.0m) unless a test says otherwise, so a squad costs 750."""

from __future__ import annotations

from pathlib import Path

import httpx
import pandas as pd
import pytest
import respx

from fplscout import db
from fplscout.backtest import simulator as sim
from fplscout.decide.optimizer import OptimizationResult, _selling_price
from fplscout.features.build import write_features
from fplscout.ingest import vaastav

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures" / "vaastav"
SLOTS = ["GKP", "DEF", "MID", "FWD"]


def _code(club: int, position: str) -> int:
    return club * 10 + SLOTS.index(position)


POSITION = {_code(club, p): p for club in range(1, 21) for p in SLOTS}
# two keepers, five defenders, five midfielders, three forwards, no club over three
SQUAD = {
    *(_code(c, "GKP") for c in (1, 2)), *(_code(c, "DEF") for c in (3, 4, 5, 6, 7)),
    *(_code(c, "MID") for c in (8, 9, 10, 11, 12)), *(_code(c, "FWD") for c in (13, 14, 15)),
}
BENCH = [_code(7, "DEF"), _code(12, "MID"), _code(15, "FWD")]
CAPTAIN, VICE = _code(8, "MID"), _code(9, "MID")
LINEUP = OptimizationResult(
    status="Optimal", squad=SQUAD, starting_xi=SQUAD - {*BENCH, _code(2, "GKP")},
    bench_order=BENCH, bench_gk=_code(2, "GKP"), captain=CAPTAIN, vice_captain=VICE,
)


def _season(ev: dict[int, dict[int, float]], price=None) -> sim.PreparedSeason:
    """`ev[gw][code]`: this week's forecast (1.0 for everyone unnamed), known in
    advance. Real points equal the forecast, and everyone plays 90 minutes."""
    price = price or {}
    weeks = sorted(ev)
    points = pd.DataFrame(
        {gw: {c: ev[gw].get(c, 1.0) for c in POSITION} for gw in weeks}
    )
    return sim.PreparedSeason(
        season="2026-27",
        forecasts={gw: sim.Forecast(
            now=pd.DataFrame({"ev_points": points[gw], "q90_points": points[gw]}),
            ahead=points[[g for g in weeks if gw <= g < gw + sim.HORIZON]],
        ) for gw in weeks},
        universe={gw: pd.DataFrame([
            {"code": c, "position": p, "team_id": c // 10, "price": price.get((gw, c), 50)}
            for c, p in POSITION.items()
        ]) for gw in weeks},
        actual={gw: pd.DataFrame(
            {"code": points.index, "total_points": points[gw], "minutes": 90}
        ) for gw in weeks},
        position_by_code=POSITION,
    )


@pytest.fixture
def con():
    con = db.connect(":memory:")
    db.init_schema(con)
    yield con
    con.close()


def test_selling_price_profit_split_and_loss_passthrough():
    assert _selling_price(now_price=60, purchase_price=50) == 55  # +10 profit -> +5
    assert _selling_price(now_price=61, purchase_price=50) == 55  # +11 -> floor(11/2)=5
    assert _selling_price(now_price=45, purchase_price=50) == 45  # loss -> current value
    assert _selling_price(now_price=50, purchase_price=50) == 50  # flat


def _score(chip=None, **missing):
    points = dict.fromkeys(SQUAD, 2) | {CAPTAIN: 10, VICE: 6, BENCH[0]: 5}
    minutes = dict.fromkeys(SQUAD, 90) | dict.fromkeys(missing.get("out", ()), 0)
    points |= dict.fromkeys(missing.get("out", ()), 0)
    return sim.score_week(LINEUP, points, minutes, POSITION, chip)


def test_a_normal_week_doubles_the_captain():
    assert _score()[0] == 9 * 2 + 6 + 10 * 2


def test_triple_captain_and_bench_boost_scores():
    assert _score("3xc")[0] == 9 * 2 + 6 + 10 * 3
    # the bench adds a keeper on 2, the defender on 5, a midfielder and forward on 2
    assert _score("bboost")[0] == _score()[0] + 2 + 5 + 2 + 2


def test_an_absent_captain_hands_the_armband_and_his_place_on():
    score, xi, armband = _score(out=[CAPTAIN])
    assert armband == VICE and BENCH[0] in xi and CAPTAIN not in xi
    assert score == 9 * 2 + 6 * 2 + 5
    assert _score("3xc", out=[CAPTAIN])[0] == 9 * 2 + 6 * 3 + 5


def test_free_transfers_bank_to_five_and_a_move_spends_one(con):
    flat = {gw: {} for gw in range(1, 9)}
    held = sim.simulate_season(con, _season(flat), SQUAD, use_chips=False)
    assert [g.free_transfers for g in held.gw_results] == [1, 2, 3, 4, 5, 5, 5, 5]

    star = _code(16, "MID")
    flat[4] = flat[5] = {star: 9.0}
    moved = sim.simulate_season(con, _season(flat), SQUAD, use_chips=False)
    week = moved.gw_results[0]  # he is worth a hit nowhere, and a free move from GW2
    assert not week.transfers_in and week.gw_score == 12
    buy = next(g for g in moved.gw_results if star in g.transfers_in)
    before = moved.gw_results[buy.gw - 2].free_transfers
    assert buy.free_transfers == before - 1 + 1 and buy.hits == 0
    assert moved.gw_results[3].gw_score == 10 + 2 * 9


def test_a_sale_returns_half_the_profit(con):
    # GW2: a midfielder bought at 50 now costs 57, and the star he leaves for 60.
    star, riser = _code(16, "MID"), _code(12, "MID")
    ev = {1: {}, 2: {star: 9.0}, 3: {star: 9.0}}
    price = {(2, riser): 57, (3, riser): 57, (2, star): 60, (3, star): 60}
    season = _season({gw: {**w, riser: 0.0} for gw, w in ev.items()}, price)
    r = sim.simulate_season(con, season, SQUAD, use_chips=False)
    assert r.gw_results[0].bank == 1000 - 15 * 50
    assert r.gw_results[1].transfers_out == {riser}
    assert r.gw_results[1].bank == 250 + 53 - 60


def _only(monkeypatch, chip, start, stop):
    monkeypatch.setattr(sim, "CHIP_WINDOWS", [sim.chip_planner.ChipWindow(chip, start, stop)])


def test_a_free_hit_plays_one_week_and_reverts(con, monkeypatch):
    """Ten outsiders are worth 9 in GW3 and nothing after. The free hit fields
    them, then the old squad, bank and count of free transfers come back."""
    _only(monkeypatch, "freehit", 3, 3)
    outsiders = {_code(c, p) for p in ("DEF", "MID", "FWD") for c in (16, 17, 18)}
    ev = {gw: {} for gw in range(1, 6)}
    ev[3] = dict.fromkeys(outsiders, 9.0)
    for gw in (1, 2, 4, 5):
        ev[gw] = dict.fromkeys(outsiders, 0.0)
    season = _season(ev)
    for gw in (1, 2):  # seen only on the day, or a weekly transfer buys one early
        season.forecasts[gw].ahead.loc[list(outsiders)] = 0.0
    r = sim.simulate_season(con, season, SQUAD).gw_results
    assert [g.chip_used for g in r] == [None, None, "freehit", None, None]
    assert outsiders <= r[2].squad and r[2].hits == 0
    assert r[2].gw_score == 9 * 9 + 2 * 1 + 9  # nine outsiders, two others, armband
    assert r[3].squad == r[1].squad == SQUAD
    assert r[1].bank == r[2].bank == r[3].bank
    assert [g.free_transfers for g in r] == [1, 2, 2, 3, 4]


def test_a_free_hit_can_spend_the_money_in_players_whose_club_has_no_match(con, monkeypatch):
    """Eight of the squad blank in GW3. Their value still counts toward the free
    hit, and the blank must not hide the chip's best week."""
    _only(monkeypatch, "freehit", 2, 5)
    ev = {gw: {} for gw in range(1, 6)}
    season = _season(ev)
    blank = sorted(SQUAD)[:8]
    for gw, f in season.forecasts.items():
        if gw <= 3:
            f.ahead = f.ahead.astype(float)
            f.ahead.loc[blank, 3] = float("nan")
    season.forecasts[3].now.loc[blank] = 0.0
    season.actual[3].loc[season.actual[3]["code"].isin(blank), ["total_points", "minutes"]] = 0
    r = sim.simulate_season(con, season, SQUAD).gw_results
    assert [g.gw for g in r if g.chip_used] == [3]
    assert r[2].gw_score == 12 and not set(blank) & r[2].starting_xi
    assert r[3].squad == SQUAD


def test_a_wildcard_rebuilds_for_good_and_keeps_the_banked_transfers(con, monkeypatch):
    _only(monkeypatch, "wildcard", 3, 3)
    stars = {_code(c, p) for p in ("DEF", "MID", "FWD") for c in (16, 17, 18)}
    ev = {gw: dict.fromkeys(stars, 6.0 if gw >= 3 else 0.0) for gw in range(1, 7)}
    season = _season(ev)
    for gw in (1, 2):  # seen only on the day, or weekly transfers buy them early
        season.forecasts[gw].ahead.loc[list(stars)] = 0.0
    r = sim.simulate_season(con, season, SQUAD).gw_results
    assert [g.chip_used for g in r] == [None, None, "wildcard", None, None, None]
    assert stars <= r[2].squad == r[5].squad and r[2].hits == 0
    assert [g.free_transfers for g in r] == [1, 2, 2, 3, 4, 5]


def test_each_chip_is_played_once_per_half(con):
    # eight points for a captain clears Triple Captain's bar every single week
    ev = {gw: {CAPTAIN: 8.0} for gw in range(16, 24)}
    ev[1] = {}
    r = sim.simulate_season(con, _season(ev), SQUAD).gw_results
    used = [(g.chip_used, g.gw <= 19) for g in r if g.chip_used]
    assert used.count(("3xc", True)) == used.count(("3xc", False)) == 1
    assert len(used) == len(set(used))


def test_a_moved_match_stays_hidden_until_it_is_close():
    # match 65 belongs to GW7 and was played in GW25; match 281 to GW29, played in GW25
    fixtures = pd.DataFrame({"fixture_id": [65, 281, 250], "event": [25, 25, 25]})

    def week(gw):
        known = sim.schedule_as_known(fixtures, gw)
        return dict(zip(known["fixture_id"], known["event"], strict=True))

    assert week(1) == {65: 7, 281: 29, 250: 25}
    assert week(5) == {281: 29, 250: 25}  # GW7 is known to be off, no new date yet
    assert week(21) == {281: 29, 250: 25}
    assert week(22) == {65: 25, 281: 25, 250: 25}


def _mock_season(season: str) -> None:
    base = FIXTURES_DIR / season
    for name in ("teams.csv", "players_raw.csv", "fixtures.csv", "gws/merged_gw.csv"):
        respx.get(f"{vaastav.RAW_BASE}/{season}/{name}").mock(
            return_value=httpx.Response(200, content=(base / name).read_bytes())
        )


@pytest.fixture
def loaded_con(tmp_path):
    with respx.mock:
        _mock_season("2025-26")
        con = db.connect(":memory:")
        db.init_schema(con)
        vaastav.load_all_seasons(con, cache_dir=tmp_path / "raw", seasons=["2025-26"])
    yield con
    con.close()


def test_player_universe_forward_fills_blank_gameweeks(loaded_con):
    """Regression test for a real bug: a player whose team blanked (no fixture
    that gw) used to vanish entirely from that gw's universe instead of
    carrying forward with ~0 gw contribution — breaking squad continuity for
    the optimizer. This fixture's players all appear in GW1-3; verify every
    player present in gw1 also has a row in every later gw up to the fixture's
    max gw, even though not every player has a real merged_gw row every week."""
    universe = sim._player_universe_by_gw(loaded_con, "2025-26")
    gw1_codes = set(universe[1]["code"])
    max_gw = max(universe)
    for gw in range(1, max_gw + 1):
        codes_this_gw = set(universe[gw]["code"])
        # every player known by gw1 must still be present (forward-filled) in
        # every subsequent gw up to the fixture's horizon, not silently dropped
        assert gw1_codes <= codes_this_gw, f"players dropped from universe at gw {gw}"


def test_player_universe_has_no_nulls(loaded_con):
    universe = sim._player_universe_by_gw(loaded_con, "2025-26")
    for gw, df in universe.items():
        assert not df[["position", "team_id", "price"]].isna().any().any(), gw


def test_a_deadline_never_sees_a_result_from_its_own_week_or_later(loaded_con, monkeypatch):
    trained_on = {}

    def fit(rows, fixtures, teams):
        trained_on[len(trained_on) + 1] = (rows["gw"].max(), fixtures["event"].max())
        return None, None, None

    empty = pd.DataFrame(columns=["code", "ev_points", "q90_points"])
    monkeypatch.setattr(sim, "fit_models", fit)
    monkeypatch.setattr(sim, "project_gw", lambda *a: (empty, None))
    monkeypatch.setattr(sim.horizon, "build_horizon_ev", lambda *a, **k: empty)
    write_features(loaded_con)
    prepared = sim.prepare_season(loaded_con, "2025-26", [])
    assert sorted(prepared.forecasts) == sorted(trained_on) and len(trained_on) >= 3
    for gw, (last_row, last_match) in trained_on.items():
        if gw > 1:
            assert last_row == last_match == gw - 1


def test_starting_squads_follow_ownership_and_repeat(con):
    history = pd.DataFrame([
        {"season": "2024-25", "gw": 1, "fixture_id": c // 10, "code": c, "element_id": c,
         "team_id": c // 10, "position": p, "value": 50, "minutes": 90, "total_points": 2,
         "selected": 900_000 if c in SQUAD else 1_000 * (c % 7), "source": "test"}
        for c, p in POSITION.items()
    ])
    con.register("history", history)
    con.execute("INSERT INTO player_gw_history BY NAME SELECT * FROM history")
    squads = sim.starting_squads(con, "2024-25", 3)
    assert SQUAD - {_code(2, "GKP")} <= squads[0]  # a backup keeper is worth nothing
    assert squads == sim.starting_squads(con, "2024-25", 3)
