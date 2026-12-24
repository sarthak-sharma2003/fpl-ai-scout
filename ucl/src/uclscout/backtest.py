"""Replay finished seasons through the live forecast and squad picker.

Each matchday is rebuilt as it stood before its deadline and handed to the
code the site runs: `pipeline.project_matchday`, then `optimize.optimize`. The
picked XI and captain are scored on the points UEFA really gave.

What the archive has, per matchday: points, price, ownership, club, fixtures.
Minutes are not in it (UEFA only keeps season totals), so they come from
`data/minutes.csv`, built from match line-ups. Injury flags are not kept
anywhere, so every player is replayed as fit. Predicted line-ups cover part of
that gap where a saved copy exists (`lineup_data`).

Leak rule: a file for a finished season carries season-final totals and
statuses on every row. `context_at` blanks all of them and rebuilds points and
minutes from earlier matchdays only.
"""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

from . import feeds, knockout, pipeline, plan, squadfile, strength
from .optimize import Squad, optimize
from .project import Projection

MINUTES = Path(__file__).parents[2] / "data" / "minutes.csv"
# Announced team sheets appear about 75 minutes before kick-off. Advice has to
# be made before that, so line-ups are read as of this long before the deadline.
LINEUP_LEAD = timedelta(hours=2)

Forecast = Callable[[pipeline.Context, int], list[Projection]]


@dataclass(frozen=True)
class Season:
    tour: int
    fixtures: dict                              # the raw fixtures feed
    players: dict[int, list[feeds.Player]]      # matchday -> as listed then
    points: dict[int, dict[int, int]]           # matchday -> player -> real points
    minutes: dict[int, dict[int, int]]          # matchday -> player -> minutes
    previous: list[feeds.Player]                # last season, with its totals
    earlier: list[strength.Result]              # results of earlier seasons

    @property
    def matchdays(self) -> list[feeds.Matchday]:
        return feeds.parse_matchdays(self.fixtures)

    @property
    def teams(self) -> list[feeds.Team]:
        out = {}
        for md in self.fixtures["data"]["value"]:
            for m in md.get("match") or []:
                for s in ("ht", "at"):
                    pot = str(m.get(f"{s}PtName") or "Pot 3").removeprefix("Pot ")
                    out[int(m[f"{s}Id"])] = feeds.Team(
                        int(m[f"{s}Id"]), m[f"{s}CCode"], m[f"{s}Name"], int(pot))
        return list(out.values())


def load_season(raw: Path, tour: int, minutes: Path = MINUTES) -> Season:
    """Read one season from the files `archive.download` saves."""
    def read(name: str) -> dict:
        return json.loads((raw / f"{name}.json").read_text())

    players, points = {}, {}
    for f in raw.glob(f"players_{tour}_*.json"):
        md = int(f.stem.rsplit("_", 1)[1])
        payload = read(f.stem)
        players[md] = feeds.parse_players(payload, md)
        points[md] = {int(p["id"]): int(p.get("curGDPts") or 0)
                      for p in payload["data"]["value"]["playerList"]}
    played: dict[int, dict[int, int]] = defaultdict(dict)
    with minutes.open() as fh:
        for r in csv.DictReader(fh):
            if int(r["tour"]) == tour:
                played[int(r["matchday"])][int(r["player_id"])] = int(r["minutes"])
    earlier = [r for t in feeds.SEASONS if t < tour
               for r in strength.results_from_payload(
                   read(f"fixtures_{t}"), feeds.SEASONS[t])]
    return Season(tour, read(f"fixtures_{tour}"), players, points, dict(played),
                  feeds.parse_players(read(f"players_{tour - 10}_1"), 1), earlier)


def visible(matchdays: list[feeds.Matchday], md: int) -> list[feeds.Matchday]:
    """What was public before `md`'s deadline: results of earlier matchdays,
    and knockout pairings only for rounds already drawn."""
    drawn = {m for _, first, second in knockout.STAGES if first <= md
             for m in (first, second)}
    out = []
    for x in matchdays:
        if knockout.is_knockout(x.id) and x.id not in drawn:
            x = replace(x, matches=[])
        elif x.id >= md:
            x = replace(x, matches=[replace(m, home_goals=None, away_goals=None)
                                    for m in x.matches])
        out.append(x)
    return out


def context_at(s: Season, md: int, lineup_data: dict | None = None
               ) -> pipeline.Context:
    """The live pipeline's input as it stood before `md`'s deadline."""
    points, minutes = Counter(), Counter()
    for past in range(1, md):
        points.update(s.points.get(past, {}))
        minutes.update(s.minutes.get(past, {}))
    players = [replace(p, status="", total_points=points[p.id],
                       minutes=minutes[p.id], goals=0, assists=0,
                       clean_sheets=0, saves=0, recoveries=0, motm=0)
               for p in s.players[md]]
    teams, matchdays = s.teams, visible(s.matchdays, md)
    results = s.earlier + strength.results_from_payload(
        s.fixtures, feeds.SEASONS.get(s.tour, str(s.tour)), before_matchday=md)
    deadline = next(m for m in matchdays if m.id == md).transfer_deadline
    moved = pipeline.detect_transfers(players, previous=s.previous)
    ctx = pipeline.Context(
        s.tour,
        feeds.Constraints(md, knockout.FINAL_MD,
                          knockout.budget_for(md, knockout.BUDGET_LEAGUE, 1),
                          knockout.max_per_club(md), deadline),
        teams, matchdays, players,
        strength.fit_elo(sorted(results, key=lambda r: r.date),
                         {t.id: t.pot for t in teams}),
        moved, pipeline.prior_season_stats(players, s.previous, moved),
        now=deadline - LINEUP_LEAD)
    ctx.survival = pipeline.estimate_survival(ctx)
    if lineup_data:
        pipeline.attach_lineups(ctx, now=ctx.now, data=lineup_data)
    return ctx


def pick(ctx: pipeline.Context, projections: list[Projection], **kw) -> Squad:
    return optimize(projections, budget=ctx.constraints.budget,
                    max_per_club=ctx.constraints.max_per_club, **kw)


def score(squad: Squad, points: dict[int, int]) -> int:
    """Real points of the XI, with the captain counted twice."""
    return sum(points.get(p.player.id, 0) for p in [*squad.xi, squad.captain])


def replay(s: Season, forecast: Forecast = pipeline.project_matchday,
           lineup_data: dict[int, dict] | None = None, **kw) -> dict[int, int]:
    """Real points of the best team bought from scratch, each matchday from MD2.

    Every matchday is independent, so two forecasts compare as paired samples.
    MD1 is left out: no player has a record this season yet.
    """
    out = {}
    for md in sorted(m for m in s.players if m > 1):
        ctx = context_at(s, md, (lineup_data or {}).get(md))
        out[md] = score(pick(ctx, forecast(ctx, md), **kw), s.points[md])
    return out


def carry(s: Season, lineup_data: dict[int, dict] | None = None, **kw
          ) -> dict[int, tuple[int, plan.MatchdayAction]]:
    """One squad carried from MD2 to the last matchday, as the site would.

    Every matchday `build_plan` runs on what was known then, its first move is
    applied with the site's own `squadfile.advance`, and the XI and captain get
    their real points minus 4 a hit. `kw` goes to `build_plan`. Matchdays are
    not independent here, so compare several squads (data/reports/ucl_chips_*).
    """
    held, out = None, {}
    for md in sorted(m for m in s.players if m > 1):
        ctx = context_at(s, md, (lineup_data or {}).get(md))
        # nothing before a free rebuild depends on what comes after it
        kw["upto"] = next(end for end in (8, 10, knockout.FINAL_MD) if md <= end)
        opening = held is None
        p = pipeline.build_plan(ctx, **kw) if opening else pipeline.build_plan(
            ctx, current_squad=set(held.ids), bank=held.bank,
            free_transfers=held.free_transfers, wildcard_used=held.wildcard_used,
            limitless_used=held.limitless_used, **kw)
        a = p.actions[0]
        real = sum(s.points[md].get(x.player.id, 0) for x in [*a.xi, a.captain])
        out[md] = real - int(plan.HIT_COST) * a.hits, a
        if opening:         # an opening build banks no free transfer
            picks = p.opening_squad.picks
            held = squadfile.HeldSquad(
                frozenset(x.player.id for x in picks), md + 1,
                round(p.budget - sum(x.player.value for x in picks), 1))
            continue
        rows = {k: [{"id": x.player.id, "value": x.player.value,
                     "name": x.player.name} for x in getattr(a, k)]
                for k in ("buys", "sells")}
        held, _ = squadfile.advance(
            held, {"matchday": md, "generatedAt": "2026-01-01T00:00:00+00:00",
                   "deadline": "2026-01-02T00:00:00+00:00",
                   "actions": [{"matchday": md, "chip": a.chip, **rows}]},
            now=datetime.fromisoformat("2026-01-03T00:00:00+00:00"),
            next_matchday=md + 1)
    return out


def demo():
    """Self-check: nothing from the judged matchday or later reaches the
    forecast, and the replay rewards a forecast that is right."""
    pos = ["GK", "DEF", "DEF", "MID", "MID", "FWD"]
    n_md, clubs = 4, range(1, 13)

    def player(i: int, md: int) -> feeds.Player:
        return feeds.Player(
            id=i, name=f"P{i}", team_id=clubs[i % 12], team="", pos=pos[i // 12 % 6],
            value=4.0 + i % 5, status="E", selected_pct=1.0, total_points=999,
            minutes=999, goals=9, assists=9, clean_sheets=9, saves=9,
            recoveries=9, motm=9, as_of_matchday=md)

    fixtures = {"data": {"value": [
        {"mdId": md, "deadline": f"9/{md}/26 6:45:00 PM", "match": [
            {"mId": 100 * md + h, "dateTime": f"09/{md:02d}/2026 18:45:00",
             "htId": h, "atId": h + 1, "htCCode": f"T{h}", "atCCode": f"T{h + 1}",
             "htName": f"T{h}", "atName": f"T{h + 1}", "matchStatus": "2",
             "htScore": "1", "atScore": "0"} for h in range(1, 13, 2)]}
        for md in range(1, n_md + 1)]}}
    ids = range(144)
    s = Season(90, fixtures, {md: [player(i, md) for i in ids]
                              for md in range(1, n_md + 1)},
               {md: {i: 1 + i * 7 % 11 for i in ids} for md in range(1, n_md + 1)},
               {md: dict.fromkeys(ids, 90) for md in range(1, n_md + 1)}, [], [])

    ctx = context_at(s, 3)
    assert {(p.minutes, p.status) for p in ctx.players} == {(180, "")}
    assert all(p.total_points == 2 * s.points[1][p.id] for p in ctx.players)
    assert not any(m.home_goals is not None for x in ctx.matchdays if x.id >= 3
                   for m in x.matches), "a result was visible before kick-off"

    future = replace(s, points=s.points | {3: dict.fromkeys(ids, 50), 4: {}},
                     minutes=s.minutes | {3: {}, 4: {}})
    before = [(p.player.id, p.points) for p in pipeline.project_matchday(ctx, 3)]
    after = [(p.player.id, p.points) for p in
             pipeline.project_matchday(context_at(future, 3), 3)]
    assert before == after, "the forecast changed with the future"

    def upside_down(ctx, md):
        return [replace(p, points=10 - p.points)
                for p in pipeline.project_matchday(ctx, md)]

    good, bad = replay(s), replay(s, upside_down)
    assert sorted(good) == [2, 3, 4]
    assert all(good[md] > bad[md] for md in good), (good, bad)

    kept = carry(s, time_limit=20)
    assert sorted(kept) == [2, 3, 4]
    assert kept[3][1].free_available == 2, "the opening build banked a transfer"
    own = {p.player.id for p in kept[2][1].squad}
    for md in (3, 4):
        a = kept[md][1]
        own = (own - {p.player.id for p in a.sells}) | {p.player.id for p in a.buys}
        assert a.chip or own == {p.player.id for p in a.squad}, "the squad did not carry"
    print(f"backtest.py self-check OK — no leak; forecast {sum(good.values())} "
          f"> reversed {sum(bad.values())}")


if __name__ == "__main__":
    demo()
