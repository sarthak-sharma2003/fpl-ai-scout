"""Replay one season under a grid of setups, from several starting squads.

    python scripts/backtest_grid.py --season 2024-25 \
        --prep '[{}, {"SEED": 1}]' \
        --grid '[{}, {"chips": []}, {"starts_w": 0.0}]' \
        --out data/reports/bt/2024-25.json

`--prep` entries change the forecast: a simulator constant (DECAY, HORIZON), the
model seed (SEED), the minutes model (MINUTES: {"params": {...}, "rounds": n}) or
the feature set (DROP_FEATURES: [...]). Each costs 38 trainings, so the result is
kept beside `--out` and reused. `--grid` entries are simulate_season arguments
and are cheap. The first of each is the live app, the one the others must beat.

Read the result with scripts/backtest_report.py. Setups being compared must come
from ONE run: LightGBM repeats bit for bit only on identical hardware, and a
0.001 change in one input moves a single season path by 60 points.
"""

from __future__ import annotations

import argparse
import json
import os
import pickle
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import duckdb

from fplscout.backtest import simulator as sim
from fplscout.backtest.averages import average_scores
from fplscout.models import dataset, minutes, points, simple

SEASONS = ["2021-22", "2022-23", "2023-24", "2024-25", "2025-26", "2026-27"]


def _apply_prep(prep: dict) -> None:
    """Change this process's modules for one prep; workers and preps start clean."""
    for k, v in prep.items():
        if k == "SEED":
            points.set_seed(int(v))
            simple.SEED = int(v)
        elif k == "DROP_FEATURES":  # in place: the models hold these very lists
            for cols in (dataset.FEATURE_COLUMNS, points.ALL_FEATURE_COLUMNS):
                cols[:] = [c for c in cols if c not in v]
        elif k == "MINUTES":
            minutes.LGB_PARAMS.update(v.get("params", {}))
            minutes.NUM_BOOST_ROUND = int(v.get("rounds", minutes.NUM_BOOST_ROUND))
        else:
            setattr(sim, k, v)


def prepare(db: str, season: str, prep: dict, path: Path) -> None:
    if path.exists():
        saved = getattr(pickle.loads(path.read_bytes()), "prep", prep)
        if saved != prep:
            raise SystemExit(f"{path} was prepared with {saved}, not {prep}")
        return
    _apply_prep(prep)
    t0 = time.time()
    con = duckdb.connect(db, read_only=True)
    prepared = sim.prepare_season(con, season, SEASONS[: SEASONS.index(season)])
    prepared.prep = prep  # so a rerun cannot pass these off as another prep's
    path.write_bytes(pickle.dumps(prepared))
    print(season, prep, f"prepared in {time.time() - t0:.0f}s", flush=True)


def replay(db: str, prep: dict, path: Path, cfg: dict, n: int, squad: set[int]) -> dict:
    _apply_prep(prep)
    prepared = pickle.loads(path.read_bytes())
    r = sim.simulate_season(duckdb.connect(db, read_only=True), prepared, squad, **cfg)
    points_by_gw = {gw: dict(zip(d["code"], d["total_points"], strict=True))
                    for gw, d in prepared.actual.items()}
    print(r.season, prep, cfg, "squad", n, r.total_points, flush=True)
    return {
        "prep": prep, "cfg": cfg, "squad": n,
        "gw_scores": [g.gw_score for g in r.gw_results],
        "hits": sum(g.hits for g in r.gw_results),
        "transfers": sum(len(g.transfers_in) for g in r.gw_results
                         if g.chip_used not in ("wildcard", "freehit")),
        "captain_points": sum(int(points_by_gw.get(g.gw, {}).get(g.captain, 0))
                              for g in r.gw_results),
        "chips": {f"{g.chip_used} GW{g.gw}": g.gw_score for g in r.gw_results if g.chip_used},
        "held": [g.gw for g in r.gw_results if g.held],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", required=True, choices=SEASONS[1:])
    ap.add_argument("--prep", default="[{}]")
    ap.add_argument("--grid", default="[{}]")
    ap.add_argument("--squads", type=int, default=5)
    ap.add_argument("--db", default="data/fpl.duckdb")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(a.db, read_only=True)
    squads = sim.starting_squads(con, a.season, a.squads)
    average = average_scores(con, a.season)
    con.close()

    preps = [(prep, a.out.with_name(f"{a.out.stem}_prep{i}.pkl"))
             for i, prep in enumerate(json.loads(a.prep))]
    # a fresh process per prep, so one prep's overrides never reach the next
    with ProcessPoolExecutor(1, max_tasks_per_child=1) as one:
        list(one.map(prepare, *zip(*[(a.db, a.season, *p) for p in preps], strict=True)))
    jobs = [(a.db, *p, cfg, n, s) for p in preps for cfg in json.loads(a.grid)
            for n, s in enumerate(squads)]
    with ProcessPoolExecutor(a.workers, max_tasks_per_child=1) as pool:
        results = list(pool.map(replay, *zip(*jobs, strict=True)))
    a.out.write_text(json.dumps(
        {"season": a.season, "average": average, "results": results}))


if __name__ == "__main__":
    main()
