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

import pandas as pd

FORECAST_COLUMNS = ["code", "ev_points", "xi_ev", "horizon_ev", "q90_points",
                    "ev_minutes", "price"]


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
