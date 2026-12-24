"""The advice as it stood at each deadline, kept for good.

`publish` rebuilds everything from an empty checkout and `live-data` is
force-pushed, so until now nothing remembered what the site had told us, and no
gameweek's advice could be scored afterwards. One JSON file per gameweek,
committed by the deploy. Each run before the deadline replaces it, and nothing
touches it after, so what is left is the last advice anyone could act on."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import httpx
import pandas as pd

from fplscout.ingest import lineups

FORECAST_COLUMNS = ["code", "ev_points", "xi_ev", "horizon_ev", "q90_points",
                    "ev_minutes", "price"]

# Advice used to change up to the last run. In the ten gameweeks to GW16 the
# version from 12 hours out scored no worse than the final one (+0.8 a week,
# error 2.1), so from there on it stands unless what it rests on changes.
LOCK_BEFORE = timedelta(hours=12)
OLDEST_LOCKED = timedelta(hours=24)  # saved earlier than this, the runs have been failing

# Kambi's public price feed (no key). It keeps no history, so a week not saved
# here is gone. Nothing reads these yet: they are for testing whether player
# prices improve the forecast once enough weeks exist.
ODDS_URL = "https://eu-offering-api.kambicdn.com/offering/v2018/ub/"
ODDS_LIST = "listView/football/england/premier_league.json"
ODDS_MARKETS = {1001159886: "score", 1001264082: "assist", 1002035662: "shots_on_target"}


def record_advice(
    record_dir: Path, dashboard: dict, transfers: dict, chips: dict, ref: pd.DataFrame,
    horizon_ev: pd.Series | None = None, now: datetime | None = None,
    con: duckdb.DuckDBPyConnection | None = None,
) -> Path | None:
    """Write this gameweek's advice, or None once its deadline has passed."""
    now = now or datetime.now(UTC)
    deadline = dashboard.get("deadline")
    if not dashboard.get("captain_code") or deadline is None:
        return None
    if now >= datetime.fromisoformat(deadline):
        return None
    xi = [p["code"] for row in dashboard["pitch"].values() for p in row]
    bench = [p["code"] for p in dashboard["bench_order"]]
    forecast = ref.dropna(subset=["ev_points"]).assign(
        horizon_ev=lambda d: d["code"].map(horizon_ev) if horizon_ev is not None else None
    )[FORECAST_COLUMNS].sort_values("code")
    payload = {
        "game": "fpl", "season": dashboard["season"], "gw": dashboard["gw"],
        "deadline": deadline, "saved_at": now.isoformat(timespec="seconds"),
        "model_version": ref["model_version"].dropna().iloc[0],
        "starting_xi": xi, "bench": bench,
        "captain": dashboard["captain_code"], "vice": dashboard["vice_captain_code"],
        "transfers": [[m["out"]["code"], m["in"]["code"]] for m in transfers["moves"]],
        "free_transfers": transfers["free_transfers"], "bank": transfers["bank"],
        "hits": dashboard["hits"],
        "chip": next((c["chip"] for c in chips["chips"] if c.get("advice") == "play"), None),
        "expected_points": dashboard["our_points"],
        "forecast": json.loads(forecast.round(2).to_json(orient="split", index=False)),
    }
    if con is not None:
        payload["news"] = team_news(con, payload)
    record_dir.mkdir(parents=True, exist_ok=True)
    path = record_dir / f"fpl_{payload['season']}_gw{payload['gw']:02d}.json"
    path.write_text(json.dumps(payload, separators=(",", ":")) + "\n")
    return path


def team_news(con: duckdb.DuckDBPyConnection, advice: dict) -> dict:
    """What the advice rests on: the fitness of everyone named, whether the
    predicted line-ups leave out one of the eleven, the prices of the players
    changing hands, the matches of the gameweek, and the results so far."""
    season, gw, xi = advice["season"], advice["gw"], set(advice["starting_xi"])
    moved = {code for move in advice["transfers"] for code in move}
    named = moved | xi | set(advice["bench"])
    priced = named if advice["chip"] in ("wildcard", "freehit") else moved
    levels, complete = lineups.lineup_inputs(con, season, gw)
    rows = con.execute(
        # an available player's chance is blank or 100, and both mean the same
        "SELECT p.code, p.status, coalesce(p.chance_of_playing_next_round, "
        "if(p.status = 'a', 100, 0)), s.team_id, s.value "
        "FROM players p JOIN player_season s ON s.code = p.code AND s.season = ? "
        "WHERE p.code IN (SELECT unnest(?)) ORDER BY p.code", [season, list(named)],
    ).fetchall()
    matches = con.execute(
        "SELECT fixture_id FROM fixtures WHERE season = ? AND event = ? ORDER BY 1", [season, gw],
    ).fetchall()
    (results,) = con.execute(
        "SELECT count(*) FROM fixtures WHERE season = ? AND finished", [season]).fetchone()
    return {
        "results": results,
        "players": [
            [code, status, chance,
             code in xi and (levels[code] not in lineups.XI_LEVELS if code in levels
                             else team in complete),
             price if code in priced else None]
            for code, status, chance, team, price in rows
        ],
        "matches": [m for (m,) in matches],
    }


def locked_advice(
    con: duckdb.DuckDBPyConnection, record_dir: Path, now: datetime | None = None
) -> dict | None:
    """The saved advice if it is final: under 12 hours to its deadline, saved in
    the last day before it, and nothing it rests on has changed since."""
    now = now or datetime.now(UTC)
    upcoming = con.execute(
        "SELECT season, event, deadline_time FROM gameweeks WHERE deadline_time > ? "
        "ORDER BY deadline_time LIMIT 1", [now.replace(tzinfo=None)],
    ).fetchone()
    if upcoming is None:
        return None
    deadline = upcoming[2].replace(tzinfo=UTC)
    if deadline - now > LOCK_BEFORE:
        return None
    path = record_dir / f"fpl_{upcoming[0]}_gw{upcoming[1]:02d}.json"
    advice = json.loads(path.read_text()) if path.exists() else {}
    if "news" not in advice:
        return None
    if deadline - datetime.fromisoformat(advice["saved_at"]) > OLDEST_LOCKED:
        return None
    return advice if advice["news"] == team_news(con, advice) else None


def _get_odds(path: str) -> dict:
    params = {"lang": "en_GB", "market": "GB"}
    return httpx.get(ODDS_URL + path, params=params, timeout=20).raise_for_status().json()


def record_player_odds(
    record_dir: Path, season: str, gw: int, deadline: datetime,
    next_deadline: datetime | None = None, get=_get_odds, now: datetime | None = None,
) -> Path | None:
    """Save the scorer, assist and shots prices for the matches between this
    deadline and the next. None, and no file touched, once the deadline has
    passed or when the feed lists no prices."""
    now = now or datetime.now(UTC)
    if now >= deadline:
        return None
    rows = []
    for event in (e["event"] for e in get(ODDS_LIST)["events"]):
        start = datetime.fromisoformat(event["start"])
        if start < deadline or (next_deadline and start >= next_deadline):
            continue
        for offer in get(f"betoffer/event/{event['id']}.json").get("betOffers", []):
            market = ODDS_MARKETS.get(offer["criterion"]["id"])
            for o in offer["outcomes"] if market else []:
                if "odds" in o and "participant" in o:
                    rows.append([event["name"], o["participant"], market,
                                 o["line"] / 1000, o["odds"] / 1000])
    if not rows:
        return None
    record_dir.mkdir(parents=True, exist_ok=True)
    path = record_dir / f"odds_{season}_gw{gw:02d}.json"
    path.write_text(json.dumps({
        "season": season, "gw": gw, "saved_at": now.isoformat(timespec="seconds"),
        "columns": ["match", "player", "market", "line", "odds"], "data": sorted(rows),
    }, separators=(",", ":"), ensure_ascii=False) + "\n")
    return path
