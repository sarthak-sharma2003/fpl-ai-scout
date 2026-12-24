"""The advice as it stood at each deadline, kept for good.

`publish` rebuilds everything from an empty checkout and `live-data` is
force-pushed, so until now nothing remembered what the site had told us, and no
gameweek's advice could be scored afterwards. One JSON file per gameweek,
committed by the deploy. Each run before the deadline replaces it, and nothing
touches it after, so what is left is the last advice anyone could act on."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pandas as pd

FORECAST_COLUMNS = ["code", "ev_points", "xi_ev", "horizon_ev", "q90_points",
                    "ev_minutes", "price"]

# Kambi's public price feed (no key). It keeps no history, so a week not saved
# here is gone. Nothing reads these yet: they are for testing whether player
# prices improve the forecast once enough weeks exist.
ODDS_URL = "https://eu-offering-api.kambicdn.com/offering/v2018/ub/"
ODDS_LIST = "listView/football/england/premier_league.json"
ODDS_MARKETS = {1001159886: "score", 1001264082: "assist", 1002035662: "shots_on_target"}


def record_advice(
    record_dir: Path, dashboard: dict, transfers: dict, chips: dict, ref: pd.DataFrame,
    horizon_ev: pd.Series | None = None, now: datetime | None = None,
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
    record_dir.mkdir(parents=True, exist_ok=True)
    path = record_dir / f"fpl_{payload['season']}_gw{payload['gw']:02d}.json"
    path.write_text(json.dumps(payload, separators=(",", ":")) + "\n")
    return path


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
