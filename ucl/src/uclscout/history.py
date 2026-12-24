"""Each player's matches this season, for the tap-to-open table on the site.

UEFA answers one player at a time and only lets its own site read the feed from
a browser, so every publish saves the lot. Nothing here feeds the forecast.
"""
from __future__ import annotations

import json
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .feeds import CURRENT_TOUR, FeedError, _req, _value, fetch

NOT_STARTED = "0"
# the publish must not wait on a feed that hangs
MAX_SECONDS = 90


def parse(payload: dict) -> list[dict]:
    """The player's club matches that have kicked off, newest first. The ones
    they missed are in, with 0 minutes."""
    ctx = "history"
    v = _value(payload, ctx)
    fixtures = {f["mId"]: f for f in _req(v, "fixtures", ctx)}
    points = {p["mId"]: _req(p, "tPoints", ctx) for p in _req(v, "points", ctx)}
    out = []
    for s in _req(v, "stats", ctx):
        f = fixtures.get(s["mId"])
        if f is None or _req(f, "matchStatus", ctx) == NOT_STARTED:
            continue
        home = str(_req(f, "htId", ctx)) == str(_req(f, "selfTId", ctx))
        out.append({
            "md": int(_req(s, "mdId", ctx)),
            "opp": int(f["atId"] if home else f["htId"]),
            "home": home,
            "min": int(_req(s, "oF", ctx)),
            "pts": int(points.get(s["mId"], 0)),
            "g": int(_req(s, "gS", ctx)),
            "a": int(_req(s, "gA", ctx)),
            "cs": bool(_req(s, "cS", ctx)),
            "rec": int(_req(s, "bR", ctx)),
        })
    return sorted(out, key=lambda m: -m["md"])


def write(ids: Iterable[int], path: Path, tour: int = CURRENT_TOUR) -> tuple[int, int]:
    """Refresh `path` for these players. One that cannot be read keeps the rows
    saved last time. Returns (read, asked for)."""
    stop = time.monotonic() + MAX_SECONDS

    def get(pid: int) -> list[dict] | None:
        if time.monotonic() > stop:
            return None
        try:
            return parse(fetch(f"popupstats/popupstats_{tour}_{pid}.json", timeout=10))
        except (OSError, ValueError, KeyError, TypeError, FeedError):
            return None

    ids = sorted(set(ids))
    with ThreadPoolExecutor(8) as pool:
        fresh = {str(i): h for i, h in zip(ids, pool.map(get, ids), strict=True)
                 if h is not None}
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    rows = sorted({**saved, **fresh}.items())
    # a line per player, so a commit shows only who played
    path.write_text("{\n" + ",\n".join(
        f'"{i}": {json.dumps(h, separators=(",", ":"))}' for i, h in rows) + "\n}\n",
        encoding="utf-8")
    return len(fresh), len(ids)
