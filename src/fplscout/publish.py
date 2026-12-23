"""Static JSON export — plan §8's API contract rendered to files under site/data/,
for the free-tier fully-static GitHub Pages deploy (see README's static-site
pivot). Every function here mirrors one §8 endpoint's response shape as closely
as the data supports, so swapping in a real FastAPI backend later is meant to be
a drop-in: same JSON shape, different transport (`serve` stays local-dev-only).

Pre-26/27-launch limitation, carried through every file here: there is no live
"next gameweek" yet, so everything is generated "as of" the latest available
reference point (2025-26 GW38, the last completed gameweek in the data) and
every file carries `"is_live": false`. Once 26/27 launches and `project`/
`optimize` run against a genuine live gameweek with future fixtures, `is_live`
flips to true automatically — see pipeline.py's total_ev_for_optimizer branch,
which is the thing that actually changes behavior; this module just reports it.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pandas as pd
import yaml

from fplscout import pipeline
from fplscout.decide import chip_planner
from fplscout.decide.optimizer import (
    DEFAULT_HIT_COST,
    OptimizerInput,
    optimize,
    top_alternative_moves,
)
from fplscout.decide.rotation import rotation_pairs
from fplscout.decide.squad_state import load_state
from fplscout.record import record_advice

# A midweek European tie this close to "now" is still fatigue-relevant for the
# next PL match — covers both the Tue/Wed UCL -> weekend gap and the Thu
# UEL/UECL -> weekend gap. Informational only: ingest/european.py's docstring
# is the reminder that this is NOT read by rest_days or any trained model.
EUROPEAN_FATIGUE_WINDOW_DAYS = 4


def _reference_frame(con: duckdb.DuckDBPyConnection, season: str, gw: int) -> pd.DataFrame:
    """One row per player with a projection at (season, gw): identity, price,
    team, and the latest model_version's EV/quantile/probability outputs."""
    # identity/price come from `features` (not player_gw_history) so this also
    # works for an UNPLAYED reference gameweek (upcoming-GW synthetic rows,
    # issue #5 / provisional 26/27); equivalent for played gameweeks since
    # features derive from history.
    ref = con.execute(
        f"""
        WITH latest AS (
            SELECT *, ROW_NUMBER() OVER (
                PARTITION BY code ORDER BY generated_at DESC
            ) AS rn
            FROM projections
            WHERE season = ? AND gw = ?
        ),
        recent_european AS (
            SELECT team_id, competition, opponent, kickoff_time, ROW_NUMBER() OVER (
                PARTITION BY team_id ORDER BY kickoff_time DESC
            ) AS rn
            FROM european_fixtures
            WHERE season = ? AND finished
              AND kickoff_time BETWEEN
                  CURRENT_TIMESTAMP - INTERVAL '{EUROPEAN_FATIGUE_WINDOW_DAYS} days'
                  AND CURRENT_TIMESTAMP
        )
        SELECT
            r.code, p.web_name, r.position, r.team_id, t.short_name AS team_short,
            r.price, l.ev_points, l.q10_points, l.q90_points, l.ev_minutes,
            l.p_appearance, l.p_60_plus, l.p_clean_sheet, l.model_version,
            p.status, p.news, p.chance_of_playing_next_round, p.penalties_order,
            e.competition AS euro_competition, e.opponent AS euro_opponent,
            e.kickoff_time AS euro_kickoff_time
        FROM (SELECT DISTINCT code, position, team_id, price FROM (
                SELECT f.code, f.position, f.team_id, f.value AS price,
                       ROW_NUMBER() OVER (PARTITION BY f.code ORDER BY f.fixture_id) AS rn2
                FROM features f WHERE f.season = ? AND f.gw = ?
              ) WHERE rn2 = 1) r
        JOIN players p ON p.code = r.code
        LEFT JOIN teams t ON t.season = ? AND t.team_id = r.team_id
        LEFT JOIN latest l ON l.code = r.code AND l.rn = 1
        LEFT JOIN recent_european e ON e.team_id = r.team_id AND e.rn = 1
        """,
        [season, gw, season, season, gw, season],
    ).df()
    # The score the lineup is actually picked on (cli.optimize: this week's EV
    # x the starts multiplier). Published next to the raw EV because a card
    # showing 4.1 on the bench under a 3.4 starter reads as a bug when it is
    # the model marking down a player with two DNPs in his last five.
    mult = pipeline.starts_multiplier(con, season, gw)
    ref["xi_ev"] = ref["ev_points"] * ref["code"].map(mult).fillna(1.0)
    return ref


def _round_or_none(value, digits: int) -> float | None:
    """round(value, digits) unless it's NaN/None — FPL projection frames carry
    NaN for players with no valid projection, and JSON has no NaN."""
    return round(float(value), digits) if pd.notna(value) else None


def _fatigue_note(row: pd.Series) -> dict | None:
    """European fixture note for this player's team, or None. `euro_kickoff_time`
    is already restricted to EUROPEAN_FATIGUE_WINDOW_DAYS by _reference_frame's
    query, so any non-null row here is worth surfacing."""
    kickoff = row.get("euro_kickoff_time")
    if pd.isna(kickoff):
        return None
    if kickoff.tzinfo is None:
        kickoff = kickoff.replace(tzinfo=UTC)
    days_ago = (datetime.now(UTC) - kickoff).total_seconds() / 86400
    return {
        "competition": row["euro_competition"],
        "opponent": row["euro_opponent"],
        "days_ago": round(days_ago, 1),
    }


def _player_card(row: pd.Series) -> dict:
    card = {
        "code": int(row["code"]),
        "name": row["web_name"],
        "team": row.get("team_short"),
        "position": row["position"],
        "price": round(row["price"] / 10, 1) if pd.notna(row["price"]) else None,
        "ev": round(row["ev_points"], 2) if pd.notna(row["ev_points"]) else None,
    }
    xi_ev = row.get("xi_ev")
    if pd.notna(xi_ev) and card["ev"] is not None and round(xi_ev, 2) < card["ev"]:
        card["xi_ev"] = round(xi_ev, 2)  # marked down for rotation risk
    # availability/penalty flags, only when noteworthy (keeps cards lean)
    status = row.get("status")
    if pd.notna(status) and status != "a":
        card["flag"] = {
            "status": status,
            "news": row["news"] if pd.notna(row.get("news")) else None,
            "chance": (
                int(row["chance_of_playing_next_round"])
                if pd.notna(row.get("chance_of_playing_next_round")) else None
            ),
        }
    if pd.notna(row.get("penalties_order")) and row.get("penalties_order") == 1:
        card["pk"] = True
    note = _fatigue_note(row)
    if note:
        card["european_fatigue"] = note
    return card


def _is_live(con: duckdb.DuckDBPyConnection, season: str, gw: int) -> bool:
    max_gw = con.execute(
        "SELECT MAX(event) FROM fixtures WHERE season = ?", [season]
    ).fetchone()[0]
    return max_gw is not None and max_gw > gw


def _season_state(con: duckdb.DuckDBPyConnection, season: str, gw: int) -> str:
    """'live' — future fixtures exist: a real season underway (zero played rows
    pre-GW1 is still live — the FPL game has launched and prices are real).
    'demo' — no future fixtures: idling on the last finished season.
    ('provisional' retired at 26/27 launch with scripts/provisional_2627.py.)"""
    return "live" if _is_live(con, season, gw) else "demo"


STATE_TEXT = {
    "live": "Live recommendation for the upcoming gameweek.",
}


def _confidence(ref: pd.DataFrame, starting_xi: set[int]) -> float:
    """0-100 display number, per plan §8's "document the formula, don't fake it".

    confidence = 100 / (1 + mean relative quantile spread across the starting
    XI), where relative spread = (q90 - q10) / max(ev, 1). Tighter quantile
    bands (the model is more sure) -> higher confidence; wide bands -> lower.
    A ratio-based decay, not a linear-then-clamp one: checked against real
    output first (relative spread ~1.0-1.5 is normal for FPL's high-variance
    scoring — a explosive haul and a blank are both plausible even for a
    good EV), so a naive `1 - spread` formula floored at 0 for every single
    player and never differentiated anything. This form stays in (0, 100]
    and produces a real spread across squads/gameweeks instead.
    """
    xi = ref[ref["code"].isin(starting_xi)].dropna(subset=["ev_points", "q10_points", "q90_points"])
    if len(xi) == 0:
        return 0.0
    spread = (xi["q90_points"] - xi["q10_points"]) / xi["ev_points"].clip(lower=1.0)
    return round(100.0 / (1.0 + spread.mean()), 1)


def _deadline_iso(deadline_row) -> str | None:
    """The deadline as an explicit UTC instant, e.g. "2026-09-04T17:30:00Z".

    `gameweeks.deadline_time` is a naive TIMESTAMP holding UTC. Emitting it
    bare handed the browser "2026-09-04T17:30:00", which `new Date()` reads as
    *local* time — so the Dashboard countdown was off by the viewer's own UTC
    offset, in the one place on this site where being wrong costs a gameweek.
    With the Z the browser gets the right instant and renders it in the
    viewer's own timezone by itself.
    """
    if not deadline_row or deadline_row[0] is None:
        return None
    value = deadline_row[0]
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def free_hit_team(chips: dict | None) -> dict | None:
    """The one-week team to field, when the verdict is to play the Free Hit now.
    It replaces the weekly squad and its transfers: a free hit undoes both."""
    return next((c["this_week"] for c in (chips or {}).get("chips", [])
                 if c["chip"] == "freehit" and c.get("advice") == "play"), None)


def build_dashboard(
    con: duckdb.DuckDBPyConnection, season: str, gw: int, chips: dict | None = None
) -> dict:
    ref = _reference_frame(con, season, gw)
    state = _season_state(con, season, gw)
    is_live = state == "live"

    avg_points = con.execute(
        "SELECT SUM(average_entry_score) FROM gameweeks WHERE season = ? AND event <= ?",
        [season, gw],
    ).fetchone()[0]
    deadline_row = con.execute(
        "SELECT deadline_time FROM gameweeks WHERE season = ? AND event = ?", [season, gw]
    ).fetchone()

    # ingest/entry.py only ever writes our_picks for a gw once that gw's
    # deadline has passed (the picks endpoint 404s before then) — so rows
    # existing here means there's a real, locked squad to show instead of a
    # freshly re-optimized one. Post-deadline, no transfer is possible until
    # the *next* gw's optimize/publish cycle, so re-running the wildcard
    # build every refresh just churns the displayed squad for no reason.
    picks = con.execute(
        "SELECT code, position, multiplier, is_captain, is_vice_captain "
        "FROM our_picks WHERE gw = ?",
        [gw],
    ).df()
    if len(picks):
        cost = con.execute(
            "SELECT event_transfers_cost FROM our_entry ORDER BY last_synced_gw DESC LIMIT 1"
        ).fetchone()
        squad = set(picks["code"])
        xi = set(picks.loc[picks["multiplier"] > 0, "code"])
        captain_rows = picks.loc[picks["is_captain"], "code"]
        vice_rows = picks.loc[picks["is_vice_captain"], "code"]
        return _dashboard_payload(
            season, gw, state, is_live, avg_points, deadline_row, ref,
            squad=squad, xi=xi,
            captain_code=captain_rows.iloc[0] if len(captain_rows) else None,
            vice_code=vice_rows.iloc[0] if len(vice_rows) else None,
            hits=(cost[0] or 0) // 4 if cost else 0,
            insight_text=f"Your actual GW{gw} squad, synced from FPL — deadline's "
            "passed, nothing left to decide until next gameweek.",
        )

    rec = con.execute(
        "SELECT * FROM recommendations WHERE season = ? AND gw = ? "
        "ORDER BY generated_at DESC LIMIT 1",
        [season, gw],
    ).df()

    team = free_hit_team(chips)
    if team:
        return _dashboard_payload(
            season, gw, state, is_live, avg_points, deadline_row, ref,
            squad=set(team["squad"]), xi=set(team["starting_xi"]),
            captain_code=team["captain_code"], vice_code=team["vice_captain_code"], hits=0,
            insight_text=f"Free Hit team for GW{gw} only. Your own squad comes back "
            "after it, with the free transfers you have now.",
        )

    if len(rec) == 0:
        return {
            "gw": gw, "season": season, "is_live": is_live, "state": state,
            "deadline": _deadline_iso(deadline_row),
            "avg_points": avg_points, "our_points": None, "overall_rank": None,
            "mini_league": None,
            "insight": {
                "text": "No recommendation generated yet — run `fplscout optimize`.",
                "transfer_summary": None, "captain": None,
            },
            "bench_order": [], "pitch": {"gk": [], "def": [], "mid": [], "fwd": []},
        }

    return _dashboard_payload(
        season, gw, state, is_live, avg_points, deadline_row, ref,
        squad=set(json.loads(rec["squad"][0])),
        xi=set(json.loads(rec["starting_xi"][0])),
        captain_code=rec["captain_code"][0],
        vice_code=rec["vice_captain_code"][0],
        hits=rec["hits"][0],
    )


def _dashboard_payload(
    season, gw, state, is_live, avg_points, deadline_row, ref,
    squad, xi, captain_code, vice_code, hits,
    insight_text=None,
) -> dict:
    """Render a resolved (squad, xi, captain) into the dashboard JSON shape."""
    ref_by_code = ref.set_index("code", drop=False)

    bench = ref_by_code[ref_by_code["code"].isin(squad - xi)]
    bench_gk = bench[bench["position"] == "GKP"]
    bench_outfield = bench[bench["position"] != "GKP"].sort_values(
        "xi_ev" if "xi_ev" in bench else "ev_points", ascending=False
    )
    bench_order = [
        _player_card(r)
        for _, r in pd.concat([bench_outfield, bench_gk]).iterrows()
        if pd.notna(r["ev_points"])
    ]

    pitch = {"gk": [], "def": [], "mid": [], "fwd": []}
    pos_key = {"GKP": "gk", "DEF": "def", "MID": "mid", "FWD": "fwd"}
    for _, r in ref_by_code[ref_by_code["code"].isin(xi)].iterrows():
        pitch[pos_key[r["position"]]].append(_player_card(r))

    captain_row = ref_by_code.loc[captain_code] if captain_code in ref_by_code.index else None
    our_points = ref_by_code[ref_by_code["code"].isin(xi)]["ev_points"].sum()
    if captain_row is not None and pd.notna(captain_row["ev_points"]):
        our_points += captain_row["ev_points"]  # captain's extra multiplier share

    return {
        "gw": gw, "season": season, "is_live": is_live, "state": state,
        "deadline": _deadline_iso(deadline_row),
        # When this payload was built. Staleness is about DATA AGE, never about
        # whether the deadline has passed: every gameweek spends two or three
        # days with its deadline in the past while the matches are actually
        # being played, and that data is perfectly current. Shipping the
        # timestamp lets the page tell "GW in progress" apart from "the nightly
        # deploy died again" instead of guessing from the deadline.
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "avg_points": avg_points,
        "our_points": round(float(our_points), 1) if pd.notna(our_points) else None,
        "overall_rank": None,
        "mini_league": None,
        "insight": {
            "text": insight_text or STATE_TEXT.get(
                state,
                f"Showing {season} GW{gw} (last completed gameweek) — 26/27 "
                "hasn't launched yet, so this is a demo projection, not a live entry.",
            ),
            "transfer_summary": f"{hits} hit(s) taken" if hits else "No hits taken",
            "captain": captain_row["web_name"] if captain_row is not None else None,
        },
        "hits": int(hits),
        "captain_code": int(captain_code) if pd.notna(captain_code) else None,
        "vice_captain_code": int(vice_code) if pd.notna(vice_code) else None,
        "bench_order": bench_order,
        "pitch": pitch,
    }


def _rotation_cards(
    con: duckdb.DuckDBPyConnection, season: str, gw: int, ref: pd.DataFrame,
    ev_by_gw: pd.DataFrame, squad: set[int],
) -> list[dict]:
    """rotation_pairs off the owned squad, dressed as cards carrying each week's
    opponent so the page reads like a fixture-swap schedule."""
    blocked = pipeline.unpickable(con, season, gw) - squad
    universe = ref.loc[~ref["code"].isin(blocked), ["code", "position", "team_id"]]
    pairs = rotation_pairs(
        ev_by_gw, universe, squad, decay=pipeline.DECAY, hit_cost=DEFAULT_HIT_COST
    )
    if not pairs:
        return []
    short = dict(con.execute(
        "SELECT team_id, short_name FROM teams WHERE season = ?", [season]
    ).fetchall())
    opponents: dict[tuple[int, int], list[str]] = {}
    for event, home, away in con.execute(
        "SELECT event, team_h, team_a FROM fixtures WHERE season = ?", [season]
    ).fetchall():
        opponents.setdefault((home, event), []).append(f"{short.get(away, '?')} (H)")
        opponents.setdefault((away, event), []).append(f"{short.get(home, '?')} (A)")
    by_code = ref.set_index("code", drop=False)

    def opp(code: int, event: int) -> str:
        return ", ".join(opponents.get((int(by_code.loc[code, "team_id"]), event), ["blank"]))

    return [
        {
            "owned": _player_card(by_code.loc[p["owned"]]),
            "partner": _player_card(by_code.loc[p["partner"]]),
            "net_gain": p["net_gain"],
            "weeks": [
                {**w, "owned_opp": opp(p["owned"], w["gw"]),
                 "partner_opp": opp(p["partner"], w["gw"])}
                for w in p["weeks"]
            ],
        }
        for p in pairs
    ]


def build_transfers(
    con: duckdb.DuckDBPyConnection, season: str, gw: int,
    ev_by_gw: pd.DataFrame | None = None,
    chips: dict | None = None,
) -> dict:
    ref = _reference_frame(con, season, gw)

    # Alternatives must be priced off what is actually OWNED, never off
    # recommendations.squad — that one is rebuilt from scratch every refresh
    # and can legitimately differ from the real team, which produced nonsense
    # like "sell a player who isn't even on your squad".
    #
    # Owned means the LAST SYNCED gameweek, not this one. FPL publishes an
    # entry's picks only after that gameweek's deadline, so our_picks never
    # has a row for the upcoming gw while a transfer decision is still
    # possible — querying `WHERE gw = <upcoming>` therefore missed every time
    # it mattered and the page fell back to "no owned squad to transfer from
    # yet", offering swaps against a squad nobody owns, with bank and free
    # transfers blank. Your GW(n-1) picks ARE your team until you transfer.
    # decide/squad_state.load_state resolves ownership the same way.
    # load_state, not a raw our_picks read: it also replays transfers already
    # confirmed for the upcoming gameweek (whose picks FPL has not published
    # yet) onto the squad, bank and free transfers. Reading the picks table
    # directly here would have this page and the optimizer disagree about what
    # you own the moment you act on a recommendation.
    entry_row = con.execute(
        "SELECT entry_id FROM our_entry ORDER BY last_synced_gw DESC LIMIT 1"
    ).fetchone()
    state = load_state(con, entry_row[0]) if entry_row else None
    synced_gw = state.last_synced_gw if state else None
    real_picks = (
        con.execute("SELECT code, multiplier FROM our_picks WHERE gw = ?", [synced_gw]).df()
        if synced_gw is not None
        else pd.DataFrame()
    )
    rec = con.execute(
        "SELECT * FROM recommendations WHERE season = ? AND gw = ? "
        "ORDER BY generated_at DESC LIMIT 1",
        [season, gw],
    ).df()
    bank = free_transfers = None
    chip = None
    squad_source = "recommended"
    if len(real_picks) and state:
        squad_source = "synced"
        squad = set(state.squad)
        # a player transferred out cannot still be in the XI
        xi = set(real_picks.loc[real_picks["multiplier"] > 0, "code"]) & squad
        bank, free_transfers = state.bank, state.free_transfers
        if len(rec):
            chip = rec["chip"][0]
    else:
        if len(rec) == 0:
            return {
                "gw": gw, "confidence": 0.0, "bank": None, "free_transfers": None,
                "chip_advice": None, "moves": [], "alternatives": [],
                "squad_source": squad_source,
            }
        squad = set(json.loads(rec["squad"][0]))
        xi = set(json.loads(rec["starting_xi"][0]))
        chip = rec["chip"][0]

    # The actual recommendation: what `optimize` decided to change about the
    # real squad. Diffing the two squads is more robust than re-parsing the
    # optimizer's own transfer list, and yields nothing (correctly) whenever
    # the recommendation IS the current squad — i.e. "no transfer beats
    # holding this week".
    moves = []
    if squad_source == "synced" and len(rec) and not free_hit_team(chips):
        rec_squad = set(json.loads(rec["squad"][0]))
        ref_by_code_all = ref.set_index("code", drop=False)
        outs, ins = squad - rec_squad, rec_squad - squad
        by_pos_out: dict[str, list] = {}
        by_pos_in: dict[str, list] = {}
        for code, bucket in [(c, by_pos_out) for c in outs] + [(c, by_pos_in) for c in ins]:
            if code in ref_by_code_all.index:
                bucket.setdefault(ref_by_code_all.loc[code, "position"], []).append(code)
        for pos, out_codes in by_pos_out.items():
            for out_code, in_code in zip(out_codes, by_pos_in.get(pos, []), strict=False):
                out_row, in_row = ref_by_code_all.loc[out_code], ref_by_code_all.loc[in_code]
                moves.append({
                    "out": _player_card(out_row),
                    "in": _player_card(in_row),
                    "compare": {
                        "position": pos,
                        "out_ev": _round_or_none(out_row["ev_points"], 2),
                        "in_ev": _round_or_none(in_row["ev_points"], 2),
                    },
                    "net_ev": _round_or_none(
                        (in_row["ev_points"] or 0) - (out_row["ev_points"] or 0), 2
                    ),
                })

    proj_for_optimizer = ref[["code", "position", "team_id", "price"]].copy()
    proj_for_optimizer["total_ev"] = ref["ev_points"]
    proj_for_optimizer = proj_for_optimizer.dropna(subset=["total_ev"])

    # "Alternatives" = the runner-up single swaps, ranked, shown alongside the
    # recommendation above so the call is inspectable rather than a black box.
    # Purchase prices for players from the initial draft aren't known (only
    # transferred-in players carry a recorded cost), so current price stands in
    # — it understates the selling-price haircut on a risen player.
    purchase_prices = {
        int(c): int(p)
        for c, p in zip(ref["code"], ref["price"], strict=True)
        if c in squad
    }
    alt_moves = top_alternative_moves(
        proj_for_optimizer, current_squad=squad, purchase_prices=purchase_prices,
        bank=bank if bank is not None else 0,
        # never `or 1`: zero free transfers is a real state, and it is the one
        # that decides whether these swaps cost 4 points each
        free_transfers=free_transfers if free_transfers is not None else 1,
        hit_cost=DEFAULT_HIT_COST, n=5,
    )
    ref_by_code = ref.set_index("code", drop=False)
    alternatives = []
    for m in alt_moves:
        out_row, in_row = ref_by_code.loc[m.out_code], ref_by_code.loc[m.in_code]
        alternatives.append({
            "out": _player_card(out_row),
            "in": _player_card(in_row),
            "compare": {
                "position": m.position,
                "out_ev": _round_or_none(out_row["ev_points"], 2),
                "in_ev": _round_or_none(in_row["ev_points"], 2),
            },
            "net_ev": round(m.net_ev, 2),
        })

    # A chip the recommendation plays wins; otherwise a wildcard `optimize`
    # priced but did not play (it never swaps out the owned squad) is advice.
    chip_advice = None
    playing = next((c for c in (chips or {}).get("chips", [])
                    if c.get("advice") == "play"), None)
    if chip:
        chip_advice = {"chip": chip, "gw": gw, "ev": None}
    elif playing is not None:
        # the weekly chip verdict (build_chips) says this is the week
        chip_advice = {"chip": playing["chip"], "gw": gw, "ev": playing.get("this_week_ev")}
    elif (len(rec) and pd.notna(rec["wildcard_gain"][0])
          # the weekly verdict sees every week; this gain sees only this one
          and not any(c.get("chip") == "wildcard" and c.get("advice") in ("planned", "hold")
                      for c in (chips or {}).get("chips", []))):
        chip_advice = {"chip": "wildcard", "gw": gw, "ev": float(rec["wildcard_gain"][0])}

    # Off the squad AFTER this week's recommended moves: pairing a player the
    # moves above are selling contradicts them.
    rotations = []
    if squad_source == "synced" and len(rec) and ev_by_gw is not None and len(ev_by_gw):
        rotations = _rotation_cards(
            con, season, gw, ref, ev_by_gw, set(json.loads(rec["squad"][0]))
        )

    return {
        "gw": gw,
        "confidence": _confidence(ref, xi),
        "bank": bank,
        "free_transfers": free_transfers,
        "chip_advice": chip_advice,
        "moves": moves,
        "alternatives": alternatives,
        "squad_source": squad_source,
        "rotations": rotations,
    }


def build_fixtures(con: duckdb.DuckDBPyConnection, season: str, gw: int, horizon: int = 8) -> dict:
    """Fixture ticker. With future fixtures (live season): the
    UPCOMING `horizon` gameweeks from `gw`. Finished season (demo): the
    trailing window instead, clearly flagged."""
    state = _season_state(con, season, gw)
    if state == "demo":
        start_gw, end_gw = max(1, gw - horizon + 1), gw
    else:
        max_gw = con.execute(
            "SELECT MAX(event) FROM fixtures WHERE season = ?", [season]
        ).fetchone()[0]
        start_gw, end_gw = gw, min(max_gw, gw + horizon - 1)
    fixtures = con.execute(
        "SELECT event AS gw, team_h, team_a, team_h_difficulty, team_a_difficulty "
        "FROM fixtures WHERE season = ? AND event BETWEEN ? AND ?",
        [season, start_gw, end_gw],
    ).df()
    teams = con.execute(
        "SELECT team_id, code, name, short_name FROM teams WHERE season = ?", [season]
    ).df()

    cols = ["gw", "team_id", "opponent_id", "fdr"]
    home = fixtures.rename(
        columns={"team_h": "team_id", "team_a": "opponent_id", "team_h_difficulty": "fdr"}
    )[cols].assign(was_home=True)
    away = fixtures.rename(
        columns={"team_a": "team_id", "team_h": "opponent_id", "team_a_difficulty": "fdr"}
    )[cols].assign(was_home=False)
    long = pd.concat([home, away], ignore_index=True)
    dgw_counts = long.groupby(["gw", "team_id"]).size().reset_index(name="n")
    long = long.merge(dgw_counts, on=["gw", "team_id"], how="left")
    short_by_id = dict(zip(teams["team_id"], teams["short_name"], strict=False))

    out = []
    for _, team in teams.iterrows():
        team_fixtures = long[long["team_id"] == team["team_id"]].sort_values("gw")
        ticker = []
        for g in range(start_gw, end_gw + 1):
            rows = team_fixtures[team_fixtures["gw"] == g]
            if len(rows) == 0:
                ticker.append({"gw": g, "is_bgw": True})
                continue
            for _, r in rows.iterrows():
                ticker.append({
                    "gw": g,
                    "opponent": short_by_id.get(r["opponent_id"], "?"),
                    "was_home": bool(r["was_home"]),
                    "fdr": int(r["fdr"]) if pd.notna(r["fdr"]) else None,
                    "is_dgw": bool(r["n"] >= 2),
                })
        out.append({
            "code": int(team["code"]), "name": team["name"], "short_name": team["short_name"],
            "ticker": ticker,
        })

    return {
        "reference_gw": gw, "horizon": horizon, "is_live": state == "live",
        "state": state,
        "note": {
            "demo": (
                "26/27 fixtures aren't loaded yet — showing the trailing "
                f"{horizon} gameweeks of {season} instead."
            ),
            "live": None,
        }[state],
        "teams": out,
    }


def build_signals(con: duckdb.DuckDBPyConnection, season: str, gw: int) -> dict:
    """Price-change risk and ownership swings from real historical transfer
    data at (season, gw). Injury-news deltas need our own live ep_next_archive
    accumulating over successive refreshes (see ingest/health.py) — there isn't
    enough history yet, so that section is empty with a note rather than faked.
    """
    rows = con.execute(
        """
        SELECT h.code, p.web_name, h.value AS price, h.transfers_in, h.transfers_out,
               h.transfers_balance, h.selected
        FROM player_gw_history h JOIN players p ON p.code = h.code
        WHERE h.season = ? AND h.gw = ?
        QUALIFY ROW_NUMBER() OVER (PARTITION BY h.code ORDER BY h.fixture_id) = 1
        """,
        [season, gw],
    ).df()
    rows = rows.dropna(subset=["transfers_balance"])
    risers = rows.sort_values("transfers_balance", ascending=False).head(10)
    fallers = rows.sort_values("transfers_balance", ascending=True).head(10)

    def _rows_to_cards(df: pd.DataFrame) -> list[dict]:
        return [
            {
                "code": int(r["code"]), "name": r["web_name"],
                "price": round(r["price"] / 10, 1) if pd.notna(r["price"]) else None,
                "transfers_balance": int(r["transfers_balance"]),
                "selected_by": int(r["selected"]) if pd.notna(r["selected"]) else None,
            }
            for _, r in df.iterrows()
        ]

    return {
        "gw": gw, "is_live": _season_state(con, season, gw) == "live",
        "price_risers": _rows_to_cards(risers),
        "price_fallers": _rows_to_cards(fallers),
        "injury_news": [],
        "injury_news_note": (
            "Injury-news deltas require our own accumulated ep_next_archive "
            "history (see ingest/health.py) — not enough refreshes have run yet."
        ),
    }


CHIP_GUIDANCE = {
    "wildcard": (
        "Rebuilds the whole squad; value scales with how many dead spots you have. "
        "Elite pattern: first wildcard GW4-9 once real form separates from summer "
        "prices, second around the season's fixture swings. Don't burn it to fix "
        "one player — that's what transfers are for."
    ),
    "freehit": (
        "One-week loan squad. Save it for the biggest blank gameweek if one falls "
        "before the chip expires. If none does, play it in its best week: over three "
        "replayed seasons an ordinary week was worth about 4 points."
    ),
    "bboost": (
        "Scores your bench for one week. Play it on a double gameweek where all "
        "four bench players have two fixtures — a well-set BB returns 15-25 pts. "
        "The optimizer's bench EV below is the honest this-week number; compare it "
        "against that 15+ bar before burning the chip."
    ),
    "3xc": (
        "One extra captain multiple. Best case: a premium captain with two friendly "
        "fixtures in a double gameweek (uplift = one full extra captain score). The "
        "this-week number below is exactly what you'd gain over a normal armband."
    ),
    "manager": (
        "Assistant-manager chip (if this season runs it): follow the API window; "
        "value hinges on that season's specific scoring rules — check before using."
    ),
}

# Chips don't roll over: an unused one expires at its window's stop_gw (plan
# §5 DoD), so flag it as urgent this close to closing rather than let it lapse
# silently.
CHIP_URGENCY_GWS = 3


def _chip_plan_by_id(
    con: duckdb.DuckDBPyConnection,
    windows: pd.DataFrame,
    used_by_window: dict[int, int],
    our_entry_id: int | None,
    ref: pd.DataFrame,
    ev_by_gw: pd.DataFrame | None,
) -> tuple[dict[int, chip_planner.ChipRecommendation], dict[int, dict], dict | None]:
    """Real EV-driven timing for every not-yet-used chip window, reusing
    chip_planner.evaluate_chip_windows/plan_chips (previously only exercised by
    the backtest) — this is what actually answers "when should I fire it",
    instead of the static CHIP_GUIDANCE text alone — plus each window's weekly
    verdict (chip_planner.chip_verdicts: play / planned / hold, against its
    bar), plus the free hit's team when the verdict is to play it. Needs a synced
    squad (skipped otherwise, same gate as the wildcard this-week numbers)."""
    if ev_by_gw is None or our_entry_id is None:
        return {}, {}, None
    window_by_id = {
        int(w["chip_id"]): chip_planner.ChipWindow(
            chip=w["chip"], start_gw=int(w["start_event"]), stop_gw=int(w["stop_event"])
        )
        for _, w in windows.iterrows()
        if int(w["chip_id"]) not in used_by_window
        and pd.notna(w["start_event"]) and pd.notna(w["stop_event"])
    }
    if not window_by_id:
        return {}, {}, None
    state = load_state(con, our_entry_id)
    if not state or not state.squad:
        return {}, {}, None
    from fplscout.backtest.simulator import (
        DECISION_HIT_COST,
        MAX_HITS_PER_GW,
        TRANSFER_PENALTY,
    )

    projections_by_gw = pipeline.chip_projection_frames(ref, ev_by_gw)
    # the live decision's own transfer rules, so the wildcard's simulated
    # no-chip path spends transfers the way the weekly advice would
    base_input = OptimizerInput(
        projections=pd.DataFrame(columns=["code", "position", "team_id", "price", "total_ev"]),
        current_squad=set(state.squad),
        purchase_prices=state.purchase_prices,
        bank=state.bank if state.bank is not None else 0,
        free_transfers=state.free_transfers if state.free_transfers is not None else 1,
        hit_cost=DECISION_HIT_COST,
        transfer_penalty=TRANSFER_PENALTY,
        max_hits=MAX_HITS_PER_GW,
    )
    candidate_windows = list(window_by_id.values())
    ev_by_chip_gw = chip_planner.evaluate_chip_windows(
        candidate_windows, projections_by_gw, base_input, decay=pipeline.DECAY,
        static=ref[["code", "position", "team_id", "price"]], lookahead=pipeline.HORIZON,
    )
    recs = chip_planner.plan_chips(candidate_windows, ev_by_chip_gw)
    current_gw = min(projections_by_gw) if projections_by_gw else None
    verdicts = (chip_planner.chip_verdicts(current_gw, candidate_windows, ev_by_chip_gw, recs)
                if current_gw is not None else {})
    plan_by_id, verdict_by_id = {}, {}
    for chip_id, window in window_by_id.items():
        for rec in recs:
            if rec.chip == window.chip and window.start_gw <= rec.gw <= window.stop_gw:
                plan_by_id[chip_id] = rec
                break
        v = verdicts.get((window.chip, window.start_gw, window.stop_gw))
        if v is not None:
            verdict_by_id[chip_id] = v

    team = None
    if any(chip == "freehit" and v["advice"] == "play"
           for (chip, *_), v in verdicts.items()):
        # picked on the lineup score, like the weekly XI
        week = projections_by_gw[current_gw].merge(ref[["code", "ev_points", "xi_ev"]], on="code")
        week["total_ev"] *= (week["xi_ev"] / week["ev_points"]).fillna(1.0)
        fh = optimize(replace(base_input, projections=week, chip_mode="free_hit"))
        team = {"squad": sorted(fh.squad), "starting_xi": sorted(fh.starting_xi),
                "captain_code": fh.captain, "vice_captain_code": fh.vice_captain}
    return plan_by_id, verdict_by_id, team


def build_chips(
    con: duckdb.DuckDBPyConnection,
    season: str,
    gw: int,
    our_entry_id: int | None = None,
    horizon: int = 12,
    ev_by_gw: pd.DataFrame | None = None,
) -> dict:
    """Chip windows (live from the API, never hardcoded), our usage state, the
    honest this-week observables per chip, and the DGW/BGW radar the timing
    decisions actually hinge on. Wildcard/free-hit deltas need an in-season
    prior squad (squad_state) — until then they're presented as guidance only.

    `ev_by_gw` (undecayed EV, code x gw — the same frame rotations already use)
    additionally unlocks a real `planned_gw`/`planned_ev` per not-yet-used chip
    window, not just guidance text; see _chip_plan_by_id."""
    windows = con.execute(
        "SELECT chip_id, chip, number, start_event, stop_event FROM chip_windows "
        "WHERE season = ? ORDER BY chip, start_event",
        [season],
    ).df()

    used_by_window: dict[int, int] = {}
    if our_entry_id is not None and len(windows):
        used = con.execute(
            "SELECT gw, active_chip FROM rival_gw "
            "WHERE season = ? AND entry_id = ? AND active_chip IS NOT NULL",
            [season, our_entry_id],
        ).fetchall()
        for used_gw, chip_name in used:
            match = windows[
                (windows["chip"] == chip_name)
                & (windows["start_event"] <= used_gw)
                & (windows["stop_event"] >= used_gw)
            ]
            if len(match):
                used_by_window[int(match["chip_id"].iloc[0])] = used_gw

    # this-week observables from the latest recommendation
    ref = _reference_frame(con, season, gw)
    ref_by_code = ref.set_index("code", drop=False)
    rec = con.execute(
        "SELECT squad, starting_xi, captain_code FROM recommendations "
        "WHERE season = ? AND gw = ? ORDER BY generated_at DESC LIMIT 1",
        [season, gw],
    ).fetchone()
    bench_ev = captain_card = None
    if rec is not None:
        squad, xi, captain = set(json.loads(rec[0])), set(json.loads(rec[1])), rec[2]
        bench = ref_by_code[ref_by_code["code"].isin(squad - xi)]
        if bench["ev_points"].notna().any():
            bench_ev = round(float(bench["ev_points"].sum(skipna=True)), 1)
        if captain is not None and captain in ref_by_code.index:
            cap = ref_by_code.loc[captain]
            captain_card = {
                "name": cap["web_name"],
                "extra_ev": _round_or_none(cap["ev_points"], 1),
                "q90": _round_or_none(cap["q90_points"], 1),
            }

    this_week = {
        "bboost": {"bench_ev": bench_ev},
        "3xc": captain_card,
        "wildcard": None,  # needs an in-season prior squad to price a delta
    }

    chip_plan_by_id, verdict_by_id, this_week["freehit"] = _chip_plan_by_id(
        con, windows, used_by_window, our_entry_id, ref, ev_by_gw
    )

    chips_out = []
    for _, w in windows.iterrows():
        chip_id = int(w["chip_id"])
        unused = chip_id not in used_by_window
        stop_gw = int(w["stop_event"]) if pd.notna(w["stop_event"]) else None
        gws_remaining = stop_gw - gw if unused and stop_gw is not None else None
        plan = chip_plan_by_id.get(chip_id)
        verdict = verdict_by_id.get(chip_id, {})
        if unused and not verdict and stop_gw is not None and stop_gw >= gw:
            start_gw = int(w["start_event"]) if pd.notna(w["start_event"]) else None
            if start_gw is not None and start_gw > gw:
                verdict = {"advice": "not_yet"}
        chips_out.append({
            "chip": w["chip"],
            "chip_id": chip_id,
            "start_gw": int(w["start_event"]) if pd.notna(w["start_event"]) else None,
            "stop_gw": stop_gw,
            "available": unused,
            "used_gw": used_by_window.get(chip_id),
            "active_now": (
                pd.notna(w["start_event"]) and pd.notna(w["stop_event"])
                and int(w["start_event"]) <= gw <= stop_gw
            ),
            "this_week": this_week.get(w["chip"]),
            "guidance": CHIP_GUIDANCE.get(w["chip"], ""),
            "planned_gw": plan.gw if plan else None,
            "planned_ev": round(plan.ev, 2) if plan else None,
            "gws_remaining": gws_remaining,
            "urgent": (
                gws_remaining is not None and gws_remaining <= CHIP_URGENCY_GWS
            ),
            # the weekly verdict (chip_planner.chip_verdicts): "play" this
            # week, "planned" for planned_gw, "hold", or "not_yet" (window
            # opens later); with this week's value and the bar it must clear
            "advice": "used" if not unused else verdict.get("advice"),
            "bar": verdict.get("bar"),
            "this_week_ev": verdict.get("this_week_ev"),
            "best_gw": verdict.get("best_gw"),
            "best_ev": verdict.get("best_ev"),
        })

    # DGW/BGW radar over the upcoming horizon — the thing chip timing hinges on
    all_teams = con.execute(
        "SELECT team_id, short_name FROM teams WHERE season = ?", [season]
    ).df()
    short_by_id = dict(zip(all_teams["team_id"], all_teams["short_name"], strict=False))
    counts = con.execute(
        """
        SELECT event AS gw, team_id, COUNT(*) AS n FROM (
            SELECT event, team_h AS team_id FROM fixtures WHERE season = ?
            UNION ALL
            SELECT event, team_a AS team_id FROM fixtures WHERE season = ?
        ) GROUP BY event, team_id
        """,
        [season, season],
    ).df()
    radar = []
    for g in range(gw, gw + horizon):
        gw_counts = counts[counts["gw"] == g]
        if len(gw_counts) == 0:
            continue  # beyond the loaded calendar
        dgw = sorted(
            short_by_id.get(t, str(t))
            for t in gw_counts.loc[gw_counts["n"] >= 2, "team_id"]
        )
        bgw = sorted(
            short_by_id.get(t, str(t))
            for t in set(short_by_id) - set(gw_counts["team_id"])
        )
        if dgw or bgw:
            radar.append({"gw": g, "dgw_teams": dgw, "bgw_teams": bgw})

    return {
        "season": season,
        "reference_gw": gw,
        "configured": bool(len(windows)),
        "note": (
            None if len(windows) else
            "Chip windows sync from the live API at refresh — populated once the "
            "season's bootstrap is ingested."
        ),
        "chips": chips_out,
        "dgw_bgw_radar": radar,
        "radar_note": (
            "Doubles/blanks emerge from postponements during the season — an empty "
            "radar early on is normal. Chip weeks are usually decided by this table."
        ),
    }


def build_league(
    con: duckdb.DuckDBPyConnection, season: str, gw: int, our_entry_id: int | None = None
) -> dict:
    """Mini-league rival intel: standings, each rival's squad scored with OUR
    model's EV for the upcoming reference gw, chip usage, and the coverage/
    differential picture vs. our squad. Approximation stated in-line: rival
    squads are their last post-deadline picks — their upcoming transfers are
    unknowable pre-deadline."""
    standings = con.execute(
        "SELECT * FROM league_standings ORDER BY rank"
    ).df()
    if len(standings) == 0:
        return {
            "configured": False,
            "note": (
                "No mini-league synced. Set mini_league_id in config/settings.yaml "
                "(the number in the league's FPL URL) and run `fplscout refresh`."
            ),
        }

    picks_gw_row = con.execute(
        "SELECT MAX(gw) FROM rival_picks WHERE season = ?", [season]
    ).fetchone()
    picks_gw = picks_gw_row[0] if picks_gw_row else None

    ev = con.execute(
        """
        WITH latest AS (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY code ORDER BY generated_at DESC) AS rn
            FROM projections WHERE season = ? AND gw = ?
        )
        SELECT l.code, l.ev_points, p.web_name, ps.position, ps.team_id, ps.value,
               t.short_name AS team_short
        FROM latest l
        JOIN players p ON p.code = l.code
        LEFT JOIN (
            SELECT DISTINCT code, position, team_id, value FROM (
                SELECT code, position, team_id, value,
                       ROW_NUMBER() OVER (PARTITION BY code ORDER BY fixture_id) AS rn2
                FROM features WHERE season = ? AND gw = ?
            ) WHERE rn2 = 1
        ) ps ON ps.code = l.code
        LEFT JOIN teams t ON t.season = ? AND t.team_id = ps.team_id
        WHERE l.rn = 1
        """,
        [season, gw, season, gw, season],
    ).df().set_index("code", drop=False)

    def card(code: int) -> dict:
        if code not in ev.index:
            return {"code": int(code) if pd.notna(code) else None, "name": None,
                    "team": None, "position": None, "price": None, "ev": None}
        r = ev.loc[code]
        return {
            "code": int(code), "name": r["web_name"], "team": r["team_short"],
            "position": r["position"],
            "price": round(r["value"] / 10, 1) if pd.notna(r["value"]) else None,
            "ev": _round_or_none(r["ev_points"], 2),
        }

    chips = con.execute(
        "SELECT entry_id, gw, active_chip FROM rival_gw "
        "WHERE season = ? AND active_chip IS NOT NULL ORDER BY gw",
        [season],
    ).df()
    latest_state = con.execute(
        "SELECT entry_id, bank, team_value FROM rival_gw WHERE season = ? AND gw = "
        "(SELECT MAX(gw) FROM rival_gw WHERE season = ?)",
        [season, season],
    ).df().set_index("entry_id") if picks_gw else pd.DataFrame()

    picks = con.execute(
        "SELECT entry_id, code, multiplier, is_captain FROM rival_picks "
        "WHERE season = ? AND gw = ?",
        [season, picks_gw],
    ).df() if picks_gw else pd.DataFrame(columns=["entry_id", "code", "multiplier", "is_captain"])

    # our squad: real synced picks when our entry is in the league; otherwise the
    # latest recommendation (pre-launch preview / not-yet-configured fallback)
    our_codes: set[int] = set()
    ours_source = None
    if our_entry_id is not None and picks_gw and (picks["entry_id"] == our_entry_id).any():
        our_codes = set(picks.loc[picks["entry_id"] == our_entry_id, "code"].dropna().astype(int))
        ours_source = "synced picks"
    else:
        rec = con.execute(
            "SELECT squad FROM recommendations WHERE season = ? AND gw = ? "
            "ORDER BY generated_at DESC LIMIT 1",
            [season, gw],
        ).fetchone()
        if rec:
            our_codes = set(json.loads(rec[0]))
            ours_source = "latest recommendation"

    out_standings = []
    for _, s in standings.iterrows():
        entry_id = int(s["entry_id"])
        entry_picks = picks[picks["entry_id"] == entry_id] if picks_gw else pd.DataFrame()
        squad_cards, captain_card, next_ev = [], None, None
        if len(entry_picks):
            next_ev = 0.0
            for _, p in entry_picks.iterrows():
                c = card(p["code"]) if pd.notna(p["code"]) else card(-1)
                c["multiplier"] = int(p["multiplier"])
                c["is_captain"] = bool(p["is_captain"])
                squad_cards.append(c)
                if p["is_captain"]:
                    captain_card = c
                if p["multiplier"] >= 1 and c["ev"] is not None:
                    next_ev += c["ev"] * (2 if p["is_captain"] else 1)
            next_ev = round(next_ev, 1)
        entry_chips = chips[chips["entry_id"] == entry_id]
        out_standings.append({
            "entry_id": entry_id,
            "entry_name": s["entry_name"],
            "player_name": s["player_name"],
            "rank": int(s["rank"]) if pd.notna(s["rank"]) else None,
            "last_rank": int(s["last_rank"]) if pd.notna(s["last_rank"]) else None,
            "total": int(s["total"]) if pd.notna(s["total"]) else None,
            "event_total": int(s["event_total"]) if pd.notna(s["event_total"]) else None,
            "is_us": our_entry_id is not None and entry_id == our_entry_id,
            "chips_used": [
                {"chip": c["active_chip"], "gw": int(c["gw"])} for _, c in entry_chips.iterrows()
            ],
            "bank": (
                round(latest_state.loc[entry_id, "bank"] / 10, 1)
                if len(latest_state) and entry_id in latest_state.index
                and pd.notna(latest_state.loc[entry_id, "bank"]) else None
            ),
            "team_value": (
                round(latest_state.loc[entry_id, "team_value"] / 10, 1)
                if len(latest_state) and entry_id in latest_state.index
                and pd.notna(latest_state.loc[entry_id, "team_value"]) else None
            ),
            "projected_next_ev": next_ev,
            "captain": captain_card,
            "squad": squad_cards,
        })

    ownership, differentials = [], {"our_edges": [], "threats": []}
    if picks_gw:
        rival_picks_only = picks[picks["entry_id"] != our_entry_id] if our_entry_id else picks
        n_rivals = rival_picks_only["entry_id"].nunique()
        name_by_entry = dict(
            zip(standings["entry_id"].astype(int), standings["entry_name"], strict=False)
        )
        grouped = rival_picks_only.dropna(subset=["code"]).groupby("code")
        for code, g in grouped:
            code = int(code)
            c = card(code)
            c.update({
                "owned_by": sorted(name_by_entry.get(int(e), str(e)) for e in g["entry_id"]),
                "n_owned": int(g["entry_id"].nunique()),
                "n_captained": int(g["is_captain"].sum()),
                "we_own": code in our_codes,
            })
            ownership.append(c)
        ownership.sort(key=lambda c: (-c["n_owned"], -(c["ev"] or 0)))

        owned_count = {c["code"]: c["n_owned"] for c in ownership}
        our_cards = [card(code) for code in our_codes]
        differentials["our_edges"] = sorted(
            [
                {**c, "n_owned": owned_count.get(c["code"], 0)}
                for c in our_cards
                if owned_count.get(c["code"], 0) <= max(1, n_rivals // 4)
            ],
            key=lambda c: -(c["ev"] or 0),
        )[:8]
        differentials["threats"] = [
            c for c in ownership
            if not c["we_own"] and c["n_owned"] >= 2
        ][:8]

    return {
        "configured": True,
        "note": (
            None if picks_gw else
            "League synced but no post-deadline picks exist yet — squads, ownership "
            "and differentials appear after GW1's deadline."
        ),
        "league": {
            "id": int(standings["league_id"].iloc[0]),
            "name": standings["league_name"].iloc[0],
            "fetched_at": str(standings["fetched_at"].iloc[0]),
        },
        "our_entry_id": our_entry_id,
        "our_squad_source": ours_source,
        "picks_gw": picks_gw,
        "projection_gw": gw,
        "standings": out_standings,
        "ownership": ownership[:60],
        "differentials": differentials,
    }


def build_rules(rules_path: Path) -> list[dict]:
    data = yaml.safe_load(rules_path.read_text()) or {"rules": []}
    out = []
    for r in data.get("rules", []):
        item = {
            "id": r["id"], "title": r["title"], "body": r["body"].strip(),
            "enabled": r.get("enabled", True),
        }
        for optional in ("source", "kind"):
            if r.get(optional):
                item[optional] = r[optional]
        out.append(item)
    return out


def build_analytics(reports_dir: Path, model_version: str | None) -> dict:
    def _load(name: str) -> dict | None:
        path = reports_dir / name
        if not path.exists():
            return None
        return json.loads(path.read_text())

    return {
        "model_version": model_version,
        "validation": _load("phase3_validation_latest.json"),
        "backtest": _load("phase6_backtest_latest.json"),
    }


def _element_map(con: duckdb.DuckDBPyConnection, season: str) -> dict[int, int]:
    """element_id -> code for this season, so the site can map FPL API picks
    (keyed by element_id) onto our published data (keyed by code)."""
    rows = con.execute(
        "SELECT element_id, code FROM player_season WHERE season = ?", [season]
    ).fetchall()
    return {int(element_id): int(code) for element_id, code in rows}


def build_player_projections(
    ref: pd.DataFrame, horizon_ev: pd.Series | None = None
) -> dict[int, dict]:
    """code -> per-GW EV breakdown, the static equivalent of
    GET /api/players/{id}/projection.

    `horizon_ev` is total_ev_for_optimizer's decay-summed 8-GW forecast — the
    SAME basis our own optimizer ranks transfers on. It ships alongside the
    single-gameweek ev_points because the two answer different questions and
    must not be swapped: ev_points picks this week's XI and captain (the
    armband pays now), horizon_ev decides transfers (a transfer you keep for
    weeks). Without it the site could only offer visitors the single-gameweek
    basis, which is the short-sighted one the horizon work measured as worth
    +76/+86 pts a season to replace.
    """
    out = {}
    for _, r in ref.iterrows():
        if pd.isna(r["ev_points"]):
            continue
        h_ev = None if horizon_ev is None else horizon_ev.get(int(r["code"]))
        entry = {
            "code": int(r["code"]), "name": r["web_name"], "position": r["position"],
            "team": r["team_short"],
            "price": round(r["price"] / 10, 1) if pd.notna(r["price"]) else None,
            "ev_points": round(r["ev_points"], 2),
            "horizon_ev": round(float(h_ev), 2) if h_ev is not None and pd.notna(h_ev) else None,
            "q10_points": round(r["q10_points"], 2) if pd.notna(r["q10_points"]) else None,
            "q90_points": round(r["q90_points"], 2) if pd.notna(r["q90_points"]) else None,
            "ev_minutes": round(r["ev_minutes"], 1) if pd.notna(r["ev_minutes"]) else None,
            "p_appearance": round(r["p_appearance"], 3) if pd.notna(r["p_appearance"]) else None,
            "p_60_plus": round(r["p_60_plus"], 3) if pd.notna(r["p_60_plus"]) else None,
            "p_clean_sheet": round(r["p_clean_sheet"], 3) if pd.notna(r["p_clean_sheet"]) else None,
            "model_version": r["model_version"],
        }
        if pd.notna(r.get("status")) and r["status"] != "a":
            entry["flag"] = {
                "status": r["status"],
                "news": r["news"] if pd.notna(r.get("news")) else None,
                "chance": (
                    int(r["chance_of_playing_next_round"])
                    if pd.notna(r.get("chance_of_playing_next_round")) else None
                ),
            }
        if pd.notna(r.get("penalties_order")) and r["penalties_order"] == 1:
            entry["pk"] = True
        note = _fatigue_note(r)
        if note:
            entry["european_fatigue"] = note
        out[int(r["code"])] = entry
    return out


def build_recent(con: duckdb.DuckDBPyConnection, season: str, n: int = 6) -> dict[int, list[dict]]:
    """code -> this season's last `n` matches, newest first: what the player
    actually did, next to what the model expects of him. Published per player
    (players/{code}.json), fetched when a card is opened."""
    rows = con.execute(
        """
        SELECT * FROM (
            SELECT h.code, h.gw, t.short_name AS opp, h.was_home, h.minutes,
                   h.total_points, h.goals_scored, h.assists, h.clean_sheets, h.bonus,
                   h.expected_goal_involvements AS xgi,
                   ROW_NUMBER() OVER (PARTITION BY h.code ORDER BY h.kickoff_time DESC) AS rn
            FROM player_gw_history h
            LEFT JOIN teams t ON t.season = h.season AND t.team_id = h.opponent_team_id
            WHERE h.season = ?
        ) WHERE rn <= ? ORDER BY code, rn
        """,
        [season, n],
    ).df()
    out: dict[int, list[dict]] = {}
    for r in rows.itertuples():
        out.setdefault(int(r.code), []).append({
            "gw": int(r.gw), "opp": r.opp, "home": bool(r.was_home),
            "minutes": int(r.minutes or 0), "points": int(r.total_points or 0),
            "goals": int(r.goals_scored or 0), "assists": int(r.assists or 0),
            "cs": int(r.clean_sheets or 0), "bonus": int(r.bonus or 0),
            "xgi": _round_or_none(r.xgi, 2),
        })
    return out


def build_meta(repo_dir: Path | None = None, n: int = 25) -> dict:
    """What is live: when this data was built, from which commit, and the last
    `n` real changes (the bot's data-only commits carry [skip ci] and are left
    out). The site shows it, so "did that change ship?" is answered by the
    site itself. No git (tests, a tarball) -> an empty changelog, not a crash."""
    try:
        log = subprocess.run(
            ["git", "log", "--no-merges", "-n", "600", "--format=%h%x09%cI%x09%s"],
            cwd=repo_dir, capture_output=True, text=True, check=True, timeout=30,
        ).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        log = []
    commits = [dict(zip(("sha", "date", "subject"), line.split("\t", 2), strict=True))
               for line in log if line.count("\t") >= 2]
    changes = [c for c in commits if "[skip ci]" not in c["subject"]]
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "commit": commits[0]["sha"] if commits else None,
        "changelog": changes[:n],
    }


def publish_all(
    con: duckdb.DuckDBPyConnection,
    site_data_dir: Path,
    reports_dir: Path,
    rules_path: Path,
    our_entry_id: int | None = None,
    models_dir: Path | None = None,
    record_dir: Path | None = None,
) -> dict[str, int]:
    """Writes every §8-shaped JSON file to site_data_dir. Returns a summary
    dict of {filename: bytes_written} for the CLI to echo.

    site_data_dir is gitignored and rebuilt from an empty checkout on every
    CI run (see .gitignore) — there is no "last known good" file left over
    from a previous deploy to fall back to, so every call here writes every
    file unconditionally. (An earlier version of this function tried to skip
    the recommendation files when preflight's only complaint was a passed
    deadline; that made the Dashboard page 404 in production instead of
    showing anything. cli.py's publish() gates whether this function gets
    called at all, not what it writes.)
    """
    season, gw = pipeline.latest_reference_point(con)
    ref = _reference_frame(con, season, gw)
    versions = ref["model_version"].dropna()
    model_version = versions.iloc[0] if len(versions) else None

    site_data_dir.mkdir(parents=True, exist_ok=True)
    players_dir = site_data_dir / "players"
    players_dir.mkdir(parents=True, exist_ok=True)

    # Rotation pairs need week-by-week EV, which only the trained models give
    # (projections holds the decision gameweek alone). No models_dir, as in
    # tests, just means no rotations section.
    ev_by_gw = None
    horizon_ev = None
    if models_dir is not None and model_version is not None:
        models = pipeline.load_production_models(models_dir, model_version)
        ev_by_gw = pipeline.live_horizon_ev(
            con, models, season, gw, per_gw=True, horizon_gws=pipeline.CHIP_HORIZON
        )
        # The optimizer's own transfer basis, published so the site can rank
        # visitors' transfers on it too (see build_player_projections). Same
        # function the CLI's `optimize` calls, rather than a re-derived decay
        # sum over ev_by_gw — the horizon's per-step weighting is not something
        # to reimplement in a second place and get subtly wrong.
        horizon_ev = pipeline.total_ev_for_optimizer(con, models, season, gw, ref)

    chips = build_chips(con, season, gw, our_entry_id=our_entry_id, ev_by_gw=ev_by_gw)
    files: dict[str, object] = {
        "dashboard.json": build_dashboard(con, season, gw, chips=chips),
        "transfers.json": build_transfers(con, season, gw, ev_by_gw=ev_by_gw, chips=chips),
        "fixtures.json": build_fixtures(con, season, gw),
        "signals.json": build_signals(con, season, gw),
        "chips.json": chips,
        "league.json": build_league(con, season, gw, our_entry_id=our_entry_id),
        "rules.json": build_rules(rules_path),
        "analytics.json": build_analytics(reports_dir, model_version),
        "meta.json": build_meta(),
    }

    written = {}
    for name, payload in files.items():
        path = site_data_dir / name
        text = json.dumps(payload, indent=2, default=str)
        path.write_text(text)
        written[name] = len(text)

    player_projections = build_player_projections(ref, horizon_ev)
    recent = build_recent(con, season)
    for code, payload in player_projections.items():
        text = json.dumps(payload | {"recent": recent.get(code, [])}, indent=2)
        (players_dir / f"{code}.json").write_text(text)
    written["players/*.json"] = len(player_projections)

    # the whole table in one file for the sortable player-explorer page
    table = sorted(
        player_projections.values(), key=lambda p: -(p["ev_points"] or 0)
    )
    text = json.dumps(
        {"season": season, "gw": gw, "players": table, "elements": _element_map(con, season)},
        indent=2,
    )
    (site_data_dir / "projections.json").write_text(text)
    written["projections.json"] = len(text)

    if record_dir is not None:
        saved = record_advice(record_dir, files["dashboard.json"], files["transfers.json"],
                              chips, ref, horizon_ev)
        if saved:
            written[saved.name] = saved.stat().st_size

    return written
