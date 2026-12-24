"""Weekly "DO THIS" sheet (plan §8): the latest recommendation rendered as
human-readable markdown. Pure renderer — reads what project/optimize already
wrote; cli.py's `report` command chains the pipeline first."""

from __future__ import annotations

import json

import duckdb

from fplscout import pipeline
from fplscout.publish import chip_team

POSITION_ORDER = {"GKP": 0, "DEF": 1, "MID": 2, "FWD": 3}


CHIP_NAMES = {"wildcard": "Wildcard", "freehit": "Free Hit", "bboost": "Bench Boost",
              "3xc": "Triple Captain"}


def render_chips(chips: dict) -> list[str]:
    """What to do with each chip still in hand, checked on every run."""
    rows = [(CHIP_NAMES.get(c["chip"], c["chip"]), c) for c in chips.get("chips", [])]
    out = [f"- **{name}. {c['say']}**" if c["advice"] == "play" else f"- {name}. {c['say']}"
           for name, c in rows if c.get("advice") in ("play", "planned", "hold")]
    later = {c["start_gw"]: [n for n, o in rows if o.get("start_gw") == c["start_gw"]]
             for _, c in rows if c.get("advice") == "not_yet"}
    out += [f"- {', '.join(names)}: open in GW{gw}." for gw, names in later.items()]
    return ["", "## Chips", *out] if out else []


def render_weekly(con: duckdb.DuckDBPyConnection, season: str, gw: int,
                  chips: dict | None = None) -> str:
    rec = con.execute(
        "SELECT squad, starting_xi, captain_code, vice_captain_code, transfers, "
        "hits, chip, generated_at FROM recommendations "
        "WHERE season = ? AND gw = ? ORDER BY generated_at DESC LIMIT 1",
        [season, gw],
    ).fetchone()
    if rec is None:
        raise ValueError(f"no recommendation for {season} GW{gw} — run `fplscout optimize`")
    squad, xi, captain, vice, transfers, hits, chip, generated_at = rec
    squad, xi, transfers = json.loads(squad), set(json.loads(xi)), json.loads(transfers)
    if not (chips and chips.get("season") == season and chips.get("reference_gw") == gw):
        chips = None
    team = chip_team(chips)
    if team:
        squad, xi = team["squad"], set(team["starting_xi"])
        captain, vice = team["captain_code"], team["vice_captain_code"]
        transfers, hits, chip = [], 0, team["chip"]

    placeholders = ", ".join(["?"] * len(squad))
    players = {
        row[0]: row[1:]
        for row in con.execute(
            f"""
            SELECT p.code, p.web_name, ps.position, proj.ev_points,
                   p.status, p.news, p.penalties_order
            FROM players p
            LEFT JOIN (
                SELECT DISTINCT code, position FROM features WHERE season = ?
            ) ps ON ps.code = p.code
            LEFT JOIN projections proj
              ON proj.code = p.code AND proj.season = ? AND proj.gw = ?
            WHERE p.code IN ({placeholders})
            QUALIFY ROW_NUMBER() OVER (PARTITION BY p.code ORDER BY proj.generated_at DESC) = 1
            """,
            [season, season, gw, *squad],
        ).fetchall()
    }
    # the number the lineup is picked on, as on the site
    for code, share in pipeline.starts_multiplier(con, season, gw).items():
        if code in players and players[code][2] is not None:
            name, position, ev, *rest = players[code]
            players[code] = (name, position, ev * share, *rest)
    UNKNOWN = ("?", "?", None, None, None, None)

    def line(code: int) -> str:
        name, position, ev, status, news, pens = players.get(code, (f"code {code}", *UNKNOWN[1:]))
        ev_txt = f" {ev:.1f}" if ev is not None else ""
        # info flags for the human sanity-check: PK = first-choice penalty
        # taker (already priced into xG, shown for awareness); a non-'a'
        # status with its news is a "look at this before confirming" marker
        flags = ""
        if pens == 1:
            flags += " (penalties)"
        if status is not None and status != "a":
            flags += f" ⚠ {news or 'not fully fit'}"
        return f"{name} [{position}]{ev_txt}{flags}"

    def by_position(codes) -> list[int]:
        def key(c: int) -> int:
            return POSITION_ORDER.get(players.get(c, ("", "?", 0))[1], 9)

        return sorted(codes, key=key)

    def bench_order(codes) -> list[int]:
        """Outfield by EV, best first, then the keeper -- the order the site's
        dashboard shows (publish._dashboard_payload); FPL autosubs top-down."""
        def key(c: int):
            pos, ev = players.get(c, UNKNOWN)[1], players.get(c, UNKNOWN)[2]
            return (pos == "GKP", -(ev if ev is not None else -99.0))
        return sorted(codes, key=key)

    if team and chip == "wildcard":
        moves = ["- Rebuild to the 15 below with the Wildcard on. Every move is free."]
    elif team:
        moves = ["- None. Pick this team with the Free Hit on. "
                 "Your own squad and free transfers come back after the gameweek."]
    elif transfers:
        moves = [f"- {t}" for t in transfers]
        if hits:
            moves.append(f"- This costs {4 * hits} points, already counted.")
    else:
        moves = ["- None. Save the free transfer."]
    playing = [CHIP_NAMES.get(c["chip"], c["chip"]) for c in (chips or {}).get("chips", [])
               if c.get("advice") == "play"] or ([CHIP_NAMES.get(chip, chip)] if chip else [])
    out = [
        f"# DO THIS: {season} GW{gw}",
        "",
        f"**Chip:** {f'play the {playing[0]}' if playing else 'none this week'}",
        f"**Captain:** {line(captain)}",
        f"**Vice:** {line(vice) if vice is not None else '(none)'}",
        "",
        "## Transfers",
        *moves,
        "",
        "## Starting XI, with projected points",
        *[f"- {line(c)}" for c in by_position(xi)],
        "",
        "## Bench, in this order",
        *[f"{k}. {line(c)}" for k, c in enumerate(bench_order(set(squad) - xi), 1)],
    ]
    if chips:
        out += render_chips(chips)
    out += ["", f"_Made {generated_at:%a %d %b %H:%M} UTC._"]
    return "\n".join(out) + "\n"
