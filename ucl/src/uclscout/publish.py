"""Emit the static JSON the site reads.

Every payload carries `generated_at` and `matchday` so the page can show
staleness instead of hiding it. fpl-ai-scout served nine-day-old data because a
failed nightly job left the last good file in place and nothing on the page
said so -- a human had to notice. Freshness is part of the contract here.
"""
from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import captaincy, knockout, lineups, pipeline
from . import plan as planning
from .optimize import Squad
from .project import Projection
from .squadfile import HeldSquad

SCHEMA = 1
WAIT = (f"Make your moves in the last {lineups.SETTLED_HOURS:.0f} hours. The predicted "
        "line-ups are only reliable by then, and this advice changes with them.")
_CHIPS = {"wildcard": "Wildcard", "limitless": "Limitless"}


def _say(chip: str, c: dict) -> str:
    """One chip's verdict as a sentence, for the site and the email."""
    gain = (f"It adds {c['gain']:.1f} points." if c.get("gain") else
            "It adds little, but it is worth even less later.")
    return f"{_CHIPS[chip]}. " + {
        "used": "Already used.",
        "play": f"Play it this matchday. {gain}",
        "planned": f"Play it on matchday {c.get('matchday')}. {gain}",
        "hold": f"Keep it. {c.get('reason', '').capitalize()}.",
    }[c["advice"]]


def _player(p: Projection) -> dict:
    return {
        "id": p.player.id,
        "name": p.player.name,
        "pos": p.player.pos,
        "team": p.player.team,
        "teamId": p.player.team_id,
        "value": p.player.value,
        "points": round(p.points, 2),
        "minutes": round(p.minutes.expected),
        "minutesSource": p.minutes.source.value,
        "minutesTrusted": p.minutes.trusted,
        "minutesNote": p.minutes.note,
        "pStart": (round(p.minutes.p_start, 2)
                   if p.minutes.p_start is not None else None),
        "canCaptain": p.can_captain,
        "opponentAdj": round(p.opponent_adj, 3),
        "owned": p.player.selected_pct,
        "recoveriesPer90": (round(p.player.recoveries_per90, 2)
                            if p.player.recoveries_per90 else None),
        "status": p.player.status,
        "day": p.kickoff_day,
        "priorPoints": p.player.total_points,
    }


def _squad(s: Squad) -> dict:
    xi = {p.player.id for p in s.xi}
    return {
        "cost": round(s.cost, 1),
        "xiPoints": round(s.xi_points, 1),
        "totalPoints": round(s.total_points, 1),
        "captainId": s.captain.player.id,
        "byDay": s.by_day(),
        "picks": [{**_player(p), "starting": p.player.id in xi,
                   "captain": p.player.id == s.captain.player.id}
                  for p in s.picks],
    }


def _held_squad(a: planning.MatchdayAction, held: HeldSquad,
                budget: float) -> dict:
    """The squad you will hold this matchday, after the recommended moves."""
    xi = {p.player.id for p in a.xi}
    cap = a.captain.player.id if a.captain else None
    cost = sum(p.player.value for p in a.squad)
    return {
        "cost": round(cost, 1),
        "xiPoints": round(sum(p.points for p in a.xi), 1),
        "totalPoints": round(a.xi_points, 1),
        "captainId": cap,
        "byDay": Squad(picks=a.squad, xi=a.xi, captain=a.captain or a.xi[0],
                       cost=cost, xi_points=0.0).by_day(),
        "picks": [{**_player(p), "starting": p.player.id in xi,
                   "captain": p.player.id == cap}
                  for p in sorted(a.squad, key=lambda p: (
                      p.player.id not in xi, -p.points))],
        "held": True,
        "budget": budget,
        "bankAfter": (None if a.chip == "limitless"
                      else round(budget - cost, 1)),
        "moves": {
            "buys": [_player(x) for x in a.buys],
            "sells": [_player(x) for x in a.sells],
            "hits": a.hits,
            "chip": a.chip,
            "freeAvailable": a.free_available,
            "summary": a.describe(),
        },
        "trackedSince": f"squad file as of MD{held.matchday}",
    }


def _apply_captain(squad: dict, switch: captaincy.CaptainSwitch,
                   plan_first: planning.MatchdayAction | None) -> None:
    """Make the published armband the switch-aware one, everywhere it shows.

    The planner captains on the mean; `captaincy` may prefer an earlier-day
    player because the one-way switch is an option on him. The page must
    show one captain, so the squad and this matchday's plan row agree with it.
    """
    cap = switch.captain
    squad["captainSwitch"] = switch.as_json()
    squad["captainId"] = cap.player.id
    squad["totalPoints"] = round(squad["xiPoints"] + cap.points, 1)
    for pick in squad["picks"]:
        pick["captain"] = pick["id"] == cap.player.id
    if plan_first is not None:
        plan_first.captain = cap


def _subs(ctx: pipeline.Context) -> dict | None:
    live = pipeline.live_matchday(ctx)
    if live is None:
        return None
    m, lock = live
    return {
        "matchday": m.id,
        "deadline": lock.isoformat(),
        "gameday": lock.date().isoformat(),
        "manualSubs": m.subs_allowed,
    }


def build(ctx: pipeline.Context, out_dir: Path, *,
          current_squad: set[int] | None = None,
          held: HeldSquad | None = None,
          time_limit: int = 120) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).isoformat()
    md = pipeline.next_open_matchday(ctx)
    over = md > ctx.constraints.last_matchday
    this_md = next((m for m in ctx.matchdays if m.id == md and m.matches), None)
    projections = pipeline.project_matchday(ctx, md)
    if held is not None:
        current_squad = set(held.ids)

    meta = {
        "schema": SCHEMA,
        "generatedAt": now,
        "season": "2026-27",
        "tour": ctx.tour,
        "matchday": min(md, ctx.constraints.last_matchday),
        "lastMatchday": ctx.constraints.last_matchday,
        # None until the round is drawn. The feed's own deadline still belongs
        # to the last matchday then, and `advance` would act on it.
        "deadline": this_md.transfer_deadline.isoformat() if this_md else None,
        "seasonOver": over,
        # Set while an earlier matchday is under way: transfers are locked but
        # players yet to kick off can still be subbed / armbanded until this.
        "subs": _subs(ctx),
        "budget": ctx.constraints.budget,
        "maxPerClub": (ctx.constraints.max_per_club
                       if md == ctx.constraints.matchday
                       else knockout.max_per_club(md)),
        "round": knockout.round_of(md),
        "gamedays": this_md.gamedays if this_md else [],
        "subsAllowed": this_md.subs_allowed if this_md else 0,
        "checklist": planning.matchday_checklist(
            md, this_md.gamedays if this_md else [],
            this_md.subs_allowed if this_md else 0),
        # which predicted line-ups fed this matchday, so a page (or a human)
        # can tell "no line-ups yet" from "line-ups used"
        "lineups": (ctx.lineup_report.as_json()
                    if ctx.lineup_report is not None else None),
    }

    meta["wait"] = WAIT if this_md and (
        this_md.transfer_deadline - datetime.now(UTC)
        > timedelta(hours=lineups.SETTLED_HOURS)) else ""

    the_plan = planning.Plan([], None, 0.0) if over else pipeline.build_plan(
        ctx, current_squad=current_squad,
        bank=held.bank if held else 0.0,
        wildcard_used=held.wildcard_used if held else False,
        limitless_used=held.limitless_used if held else False,
        free_transfers=held.free_transfers if held else 2,
        time_limit=time_limit)
    if held is not None and len(held.ids) != planning.SQUAD_SIZE:
        the_plan.note = "; ".join(filter(None, [
            f"the squad file lists {len(held.ids)} players, not 15", the_plan.note]))
    meta["budget"] = the_plan.budget    # held squad: its value + bank
    first = the_plan.actions[0] if the_plan.actions else None
    if the_plan.opening_squad:
        squad_payload = _squad(the_plan.opening_squad)
    elif held is not None and first is not None and first.xi:
        squad_payload = _held_squad(first, held, the_plan.budget)
    else:
        squad_payload = None
    if squad_payload is not None:
        xi = (the_plan.opening_squad.xi if the_plan.opening_squad
              else first.xi if first else [])
        switch = captaincy.plan_captaincy(xi)
        if switch is not None:
            _apply_captain(squad_payload, switch, plan_first=first)
            line = captaincy.checklist_line(switch)
            if line:
                meta["checklist"].insert(0, line)
    chips = {k: {**c, "say": _say(k, c)} for k, c in the_plan.chip_check.items()}
    plan_json = {
        **meta,
        "totalProjected": round(the_plan.total_points, 1),
        "planNote": the_plan.note,
        # every chip's verdict for this run, "hold" included (see
        # pipeline.build_plan): the page and the alert show it was checked
        "chips": chips,
        "actions": [
            {
                "matchday": a.matchday,
                "round": knockout.round_of(a.matchday),
                # projected before the draw: P(club still in) x a generic
                # opponent, so a direction rather than a fixture-level call
                "generic": a.generic,
                "unlimited": a.unlimited,
                "maxPerClub": knockout.max_per_club(a.matchday),
                "chip": a.chip,
                "banking": a.banking,
                "freeAvailable": a.free_available,
                "hits": a.hits,
                "projected": round(a.xi_points, 1),
                "captain": _player(a.captain) if a.captain else None,
                "buys": [_player(x) for x in a.buys],
                "sells": [_player(x) for x in a.sells],
                "summary": a.describe(),
                "xi": [x.player.id for x in a.xi],
            }
            for a in the_plan.actions
        ],
    }

    eliminated = ctx.eliminated
    files = {
        "meta.json": meta,
        "squad.json": {**meta, "squad": squad_payload,
                       "planNote": the_plan.note,
                       "chips": chips},
        "players.json": {**meta,
                         "players": [_player(x) for x in projections[:400]]},
        "plan.json": plan_json,
        "fixtures.json": {**meta, "matchdays": [
            {"matchday": m.id,
             "deadline": m.transfer_deadline.isoformat(),
             "subsAllowed": m.subs_allowed,
             "gamedays": m.gamedays,
             "matches": [{"home": m2.home_id, "away": m2.away_id,
                          "kickoff": m2.kickoff.isoformat(),
                          "lineupAnnounced": m2.lineup_announced}
                         for m2 in m.matches]}
            for m in ctx.matchdays]},
        "teams.json": {**meta,
                       "survivalNote": (ctx.survival.note
                                        if ctx.survival is not None else None),
                       "teams": [
            {**asdict(t), "elo": round(ctx.rating(t.id)),
             "eliminated": t.eliminated or t.id in eliminated,
             # P(reaching each knockout round), from knockout.simulate
             "pAlive": (ctx.survival.p_round(t.id)
                        if ctx.survival is not None else None)}
            for t in sorted(ctx.teams, key=lambda t: -ctx.rating(t.id))]},
    }

    written = {}
    for name, payload in files.items():
        path = out_dir / name
        path.write_text(json.dumps(payload, indent=1, default=str),
                        encoding="utf-8")
        written[name] = path
    return written
