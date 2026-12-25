import { useState, type CSSProperties } from "react";
import { formatDay, surname } from "../lib/format";
import type { SquadPick } from "../types";
import { PlayerDialog } from "./History";
import { Cut } from "./ui";

const ORDER = ["GK", "DEF", "MID", "FWD"];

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

/** The team photo: keeper first, forwards last, with the bench under it in
 * substitution order. */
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
  const mates = (list: SquadPick[]) =>
    list.map((p) => (
      <Mate key={p.id} p={p} opponent={opponents.get(p.teamId)} onOpen={() => setOpen(p)} />
    ));
  const team = picks
    .filter((p) => p.starting)
    .sort((a, b) => ORDER.indexOf(a.pos) - ORDER.indexOf(b.pos));
  const bench = picks.filter((p) => !p.starting).sort((a, b) => b.points - a.points);
  return (
    <>
      <ul className="line-up">{mates(team)}</ul>
      <p className="team__bench">Bench, first in on the left</p>
      <ul className="line-up">{mates(bench)}</ul>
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
