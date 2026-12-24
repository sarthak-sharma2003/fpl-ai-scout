"""The verdict on a backtest_grid.py run, as markdown.

    python scripts/backtest_report.py DIR

Every number is paired: same season, starting squad, model seed and machine,
setup minus the live app, in points a week. A setup ships only if it gains at
least SHIP_GAIN a week over the four judged seasons and is ahead in at least three.

A new seed changes nothing real, so how far the live app moves between seeds
gives the noise a gain has to beat.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from statistics import mean, variance

JUDGED = ["2022-23", "2023-24", "2024-25", "2025-26"]
SHIP_GAIN = 1.0


def _name(r: dict) -> str:
    merged = {k: v for k, v in {**r["prep"], **r["cfg"]}.items() if k != "SEED"}
    return ", ".join(f"{k}={v}" for k, v in merged.items()) or "live app"


def report(runs: list[dict]) -> str:
    seasons = sorted({r["season"] for r in runs})
    # setup -> season -> (squad, seed) -> points a week
    weekly: dict[str, dict[str, dict[tuple[int, int], float]]] = {}
    rows: dict[str, list[dict]] = {}
    average = {}
    for run in runs:
        for r in run["results"]:
            weeks = len(r["gw_scores"])
            average[run["season"]] = mean(run["average"][:weeks])
            weekly.setdefault(_name(r), {}).setdefault(run["season"], {})[
                r["squad"], r["prep"].get("SEED", 0)] = sum(r["gw_scores"]) / weeks
            rows.setdefault(_name(r), []).append(r)
    live = next(iter(weekly))

    out = [f"Points a week against `{live}`, same season, squad and seed.", "",
           "| setup | " + " | ".join(seasons) + " | judged gain | pairs ahead | verdict |",
           "|---|" + "---|" * (len(seasons) + 3)]
    for name, by_season in weekly.items():
        if name == live:
            continue
        gains = {s: [by_season[s][q] - weekly[live][s][q] for q in by_season[s]]
                 for s in seasons if s in by_season}
        judged = [mean(gains[s]) for s in JUDGED if s in gains]
        ahead = sum(g > 0 for s in JUDGED for g in gains.get(s, []))
        total = sum(len(gains.get(s, [])) for s in JUDGED)
        if len(judged) < len(JUDGED):
            verdict = "not judged, needs all four seasons"
        elif mean(judged) >= SHIP_GAIN and sum(g > 0 for g in judged) >= 3:
            verdict = "SHIP"
        else:
            verdict = "delete"
        cells = [f"{mean(gains[s]):+.2f}" if s in gains else "" for s in seasons]
        out.append(f"| {name} | " + " | ".join(cells)
                   + f" | {mean(judged) if judged else 0:+.2f} | {ahead}/{total} | {verdict} |")

    seeds = sorted({seed for by in weekly[live].values() for _, seed in by})
    if len(seeds) > 1:
        per_seed = [[mean(v for (_, s), v in by.items() if s == seed)
                     for seed in {s for _, s in by}] for by in weekly[live].values()]
        spread = mean(variance(x) for x in per_seed if len(x) > 1)
        noise = (2 * spread / len(per_seed) / len(seeds)) ** 0.5
        out += ["", f"Noise in a gain with these {len(seeds)} seeds a side: {noise:.2f} a week, "
                f"one standard deviation, from how far `{live}` moves between seeds."]

    out += ["", "Points a week over the average manager of that season.", "",
            "| setup | " + " | ".join(seasons) + " | spread between squads | hits | moves |",
            "|---|" + "---|" * (len(seasons) + 3)]
    for name, by_season in weekly.items():
        cells = [f"{mean(by_season[s].values()) - average[s]:+.1f}" if s in by_season else ""
                 for s in seasons]
        spread = mean(max(v) - min(v) for by in by_season.values() for seed in seeds
                      if (v := [x for (_, s), x in by.items() if s == seed]))
        n = len(rows[name])
        out.append(f"| {name} | " + " | ".join(cells) + f" | {spread:.1f} | "
                   f"{sum(r['hits'] for r in rows[name]) / n:.1f} | "
                   f"{sum(r['transfers'] for r in rows[name]) / n:.0f} |")

    held = sum(len(r["held"]) for rs in rows.values() for r in rs)
    if held:
        out += ["", f"{held} replayed weeks had no legal move and kept their team."]
    return "\n".join(out)


if __name__ == "__main__":
    runs = [json.loads(f.read_text()) for f in sorted(Path(sys.argv[1]).glob("**/*.json"))]
    print(report(runs))
