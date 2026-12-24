"""Build data/minutes.csv: minutes per player per matchday, for `backtest`.

    uclscout archive --tours 70,80
    python scripts/minutes.py 70 80

UEFA only keeps season totals, so minutes come from ESPN's match line-ups and
substitutions, with names matched inside each club by `lineups.match_club`.
Prints how closely the result agrees with UEFA's own season totals. Two
players with one name at one club (Shakhtar's Pedrinhos) count as one.
"""
from __future__ import annotations

import csv
import json
import re
import sys
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from uclscout import backtest, feeds, lineups

ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.champions"
RAW = Path("data/archive")
# ESPN club names `lineups.map_clubs` cannot reach, -> UEFA short code
lineups.TEAM_ALIASES |= {
    "fc københavn": "CPH", "f c kobenhavn": "CPH", "internazionale": "INT",
    "red star belgrade": "ZVE", "atletico madrid": "ATM", "dinamo zagreb": "DZG",
    "union st gilloise": "USG"}


def get(path: str) -> dict:
    with urllib.request.urlopen(f"{ESPN}/{path}", timeout=30) as r:
        return json.loads(r.read())


def played(summary: dict) -> list[tuple[str, str, int]]:
    """(club, player, minutes) for everyone who got on the pitch."""
    extra = any(e.get("period", {}).get("number") in (3, 4)
                for e in summary.get("keyEvents", []))
    full, out = 120 if extra else 90, []
    for side in summary["rosters"]:
        for p in side.get("roster", []):
            def at(kind: str, p=p) -> list[int]:
                return [int(re.match(r"\d+", x["clock"]["displayValue"])[0])
                        for x in p.get("plays", []) if x.get(kind)]
            subs, red = at("substitution"), at("redCard")
            if p["starter"]:
                start, end = 0, subs[0] if p["subbedOut"] and subs else full
            elif p["subbedIn"]:
                start = subs[0] if subs else full - 15
                end = subs[1] if p["subbedOut"] and len(subs) > 1 else full
            else:
                continue
            minutes = max(1, min([end, *red]) - start)
            name = p["athlete"].get("fullName") or p["athlete"]["displayName"]
            out.append((side["team"]["displayName"], name, minutes))
    return out


def season(tour: int, pool: ThreadPoolExecutor) -> list[tuple[int, int, int, int]]:
    s = backtest.load_season(RAW, tour)
    done = [m for md in s.matchdays for m in md.matches if m.home_goals is not None]
    days = {(m.kickoff + timedelta(days=d)).strftime("%Y%m%d")
            for m in done for d in (-1, 0)}
    events = {e["id"]: e for board in pool.map(
        lambda d: get(f"scoreboard?dates={d}"), sorted(days))
        for e in board.get("events", [])}
    clubs = lineups.map_clubs(
        {c["team"]["displayName"] for e in events.values()
         for c in e["competitions"][0]["competitors"]}, s.teams)
    by_pair = defaultdict(list)
    for e in events.values():
        side = {c["homeAway"]: clubs.get(c["team"]["displayName"])
                for c in e["competitions"][0]["competitors"]}
        by_pair[side["home"], side["away"]].append(
            (datetime.fromisoformat(e["date"]), e["id"]))
    # the same two clubs can meet twice at one ground: take the nearest date
    ids = [min(by_pair[m.home_id, m.away_id], key=lambda x: abs(x[0] - m.kickoff))[1]
           for m in done]
    rows, unmatched = {}, 0
    for m, summary in zip(done, pool.map(lambda i: get(f"summary?event={i}"), ids),
                          strict=True):
        squads = defaultdict(list)
        for p in s.players[m.matchday]:
            squads[p.team_id].append(p)
        by_club = defaultdict(dict)
        for club, name, minutes in played(summary):
            by_club[clubs[club]][name] = minutes
        for tid, names in by_club.items():
            found = lineups.match_club(names, squads[tid])
            unmatched += len(names) - len(found)
            rows |= {(m.matchday, pid): names[n] for n, pid in found.items()}
    mine = Counter()
    for (_, pid), minutes in rows.items():
        mine[pid] += minutes
    uefa = {p.id: p.minutes for p in s.players[max(s.players)] if p.minutes}
    close = sum(abs(mine[i] - v) <= max(10, 0.05 * v) for i, v in uefa.items())
    print(f"{feeds.SEASONS[tour]}: {len(done)} matches, {len(rows)} appearances, "
          f"{unmatched} names unmatched; {close / len(uefa):.1%} of players within "
          "5% of UEFA's season total")
    return [(tour, md, pid, n) for (md, pid), n in sorted(rows.items())]


if __name__ == "__main__":
    with ThreadPoolExecutor(6) as pool:
        table = [r for t in sys.argv[1:] for r in season(int(t), pool)]
    with backtest.MINUTES.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["tour", "matchday", "player_id", "minutes"])
        w.writerows(table)
