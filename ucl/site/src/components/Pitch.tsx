import { useState } from "react";
import { formatDay } from "../lib/format";
import type { SquadPick } from "../types";
import { PlayerDialog } from "./History";

const ROWS = ["GK", "DEF", "MID", "FWD"] as const;

/** UEFA's own posed photo, by the same id we use, named by the year the season
 * ends. A few players only have last season's; without either the card shows an
 * outline. Photos are linked, not copied. */
const PHOTO_YEARS = [2027, 2026];
const photoOf = (id: number, year: number) =>
  `https://img.uefa.com/imgml/TP/players/1/${year}/cutoff/${id}.webp`;

function PitchCard({
  p,
  opponent,
  onOpen,
}: {
  p: SquadPick;
  opponent?: string;
  onOpen: () => void;
}) {
  const [failed, setFailed] = useState(0);
  const year = PHOTO_YEARS[failed];
  return (
    <li className={p.captain ? "card card--captain" : "card"}>
      {p.captain && (
        <span className="armband" title="Captain">
          C
        </span>
      )}
      <span className={year ? "card__photo" : "card__photo card__photo--none"}>
        {year && <img src={photoOf(p.id, year)} alt="" onError={() => setFailed(failed + 1)} />}
      </span>
      <span className="card__name">{p.name.replace(/^\S\. /, "")}</span>
      <span className="card__match">{opponent ?? p.team}</span>
      <span className="card__points">
        <b className={p.minutesTrusted ? undefined : "guess"}>{p.points.toFixed(1)}</b>{" "}
        {formatDay(p.day)}
      </span>
      <button
        type="button"
        className="card__tap"
        aria-label={`${p.name}: recent matches`}
        onClick={onOpen}
      />
    </li>
  );
}

/** The team on the pitch, goal at the top, with the bench below the touchline
 * in substitution order. Its colours are fixed: the turf is dark in both themes. */
export function Pitch({
  picks,
  opponents,
  clubs,
}: {
  picks: SquadPick[];
  opponents: Map<number, string>;
  clubs: Map<number, string>;
}) {
  const [open, setOpen] = useState<SquadPick | null>(null);
  const cards = (list: SquadPick[]) =>
    list.map((p) => (
      <PitchCard key={p.id} p={p} opponent={opponents.get(p.teamId)} onOpen={() => setOpen(p)} />
    ));
  const bench = picks.filter((p) => !p.starting).sort((a, b) => b.points - a.points);
  return (
    <div>
      <div className="pitch">
        <div className="pitch__box" aria-hidden="true" />
        <div className="pitch__box pitch__box--small" aria-hidden="true" />
        {ROWS.map((pos) => (
          <ul key={pos} className="pitch__row">
            {cards(picks.filter((p) => p.starting && p.pos === pos))}
          </ul>
        ))}
        <div className="pitch__bench">
          <p>Bench, first substitute on the left</p>
          <ul className="pitch__row">{cards(bench)}</ul>
        </div>
      </div>
      <p className="pitch__key">
        The number is the points we expect this matchday.
        {picks.some((p) => !p.minutesTrusted) && " Amber means the minutes are a guess."} Tap a
        player for recent matches.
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
    </div>
  );
}
