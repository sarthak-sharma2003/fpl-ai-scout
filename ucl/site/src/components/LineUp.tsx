import { useState, type CSSProperties } from "react";
import { formatDay, surname } from "../lib/format";
import type { Position, SquadPick } from "../types";
import { PlayerDialog } from "./History";
import { Cut } from "./ui";

const LINES: [Position, string][] = [
  ["GK", "Keeper"],
  ["DEF", "Defenders"],
  ["MID", "Midfielders"],
  ["FWD", "Forwards"],
];

function Mate({ p, opponent, onOpen }: { p: SquadPick; opponent?: string; onOpen: () => void }) {
  const name = surname(p.name);
  return (
    <li
      className={p.captain ? "mate mate--captain" : "mate"}
      style={{ "--n": name.length } as CSSProperties}
    >
      <button type="button" onClick={onOpen} aria-label={`${p.name}: recent matches`}>
        <span className="mate__photo">
          <Cut id={p.id} />
        </span>
        <span className="mate__label">
          <span className="mate__name">{name}</span>
          <span className="mate__match">
            {[opponent ?? p.team, formatDay(p.day)].filter(Boolean).join(", ")}
          </span>
          {p.captain && <span className="mate__match">Captain</span>}
          <span className="mate__points">
            {p.points.toFixed(1)}
            {!p.minutesTrusted && "*"}
          </span>
        </span>
      </button>
    </li>
  );
}

/** The team in formation: one row per position from the keeper down, with the
 * bench under it in substitution order. */
export function LineUp({
  picks,
  opponents,
  clubs,
}: {
  picks: SquadPick[];
  opponents: Map<number, string>;
  clubs: Map<number, string>;
}) {
  const [open, setOpen] = useState<SquadPick | null>(null);
  const lines = LINES.map(([pos, label]) => ({
    label,
    players: picks.filter((p) => p.starting && p.pos === pos),
  }));
  const bench = picks.filter((p) => !p.starting).sort((a, b) => b.points - a.points);
  // a phone fits the longest row, and every card takes that width
  const per = Math.max(4, bench.length, ...lines.map((l) => l.players.length));
  const row = (label: string, players: SquadPick[]) => (
    <ul
      key={label}
      aria-label={label}
      className={players.length === per ? "line-up line-up--full" : "line-up"}
      style={{ "--per": per } as CSSProperties}
    >
      {players.map((p) => (
        <Mate key={p.id} p={p} opponent={opponents.get(p.teamId)} onOpen={() => setOpen(p)} />
      ))}
    </ul>
  );
  return (
    <>
      {lines.map((l) => l.players.length > 0 && row(l.label, l.players))}
      <p className="team__bench">Bench, first in on the left</p>
      {row("Bench", bench)}
      <p className="team__key">
        Tap a player for recent matches.
        {picks.some((p) => !p.minutesTrusted) && " * The minutes are a guess."}
      </p>
      {open && (
        <PlayerDialog
          key={open.id}
          p={open}
          clubs={clubs}
          // the browser reports a close late, maybe after the next player's tap
          onClose={() => setOpen((now) => (now === open ? null : now))}
        />
      )}
    </>
  );
}
