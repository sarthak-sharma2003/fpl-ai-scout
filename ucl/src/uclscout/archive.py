"""Download finished seasons from UEFA's own feeds, for `backtest`.

UEFA still serves completed seasons (tourId steps by 10). Per matchday a player
file holds real points (curGDPts), price, ownership and fixture. Everything
else on the row (totPts, minsPlyd, goals, pStatus) is season-final and
identical in all 17 files, so `backtest.context_at` blanks it.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from .feeds import SEASONS, fetch
from .knockout import FINAL_MD


def download(out: Path, tours: list[int], *, pause: float = 0.4) -> int:
    """Save the raw files `backtest.load_season` reads for each season: its own
    matchdays, last season's totals and every earlier season's results."""
    names = {f"fixtures_{t}": f"fixtures/fixtures_{t}_en.json"
             for t in SEASONS if t <= max(tours)}
    for t in tours:
        for tour, md in [(t - 10, 1), *((t, m) for m in range(1, FINAL_MD + 1))]:
            names[f"players_{tour}_{md}"] = f"players/players_{tour}_en_{md}.json"
    out.mkdir(parents=True, exist_ok=True)
    for name, path in names.items():
        (out / f"{name}.json").write_text(json.dumps(fetch(path)))
        time.sleep(pause)
    return len(names)
