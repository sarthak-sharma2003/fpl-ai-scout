import { useState } from "react";
import { kitFor } from "../lib/clubColours";
import { formatDay } from "../lib/format";
import type { SquadPick } from "../types";

const ROWS = ["GK", "DEF", "MID", "FWD"] as const;

/** UEFA's own headshot, by the same id we use; 2027 is the year the season ends.
 * It is linked, not copied; without one the card keeps its plain look. */
const photoOf = (id: number) =>
  `https://img.uefa.com/imgml/TP/players/1/2027/324x324/${id}.jpg`;

function PitchCard({ p, opponent }: { p: SquadPick; opponent?: string }) {
  const kit = kitFor(p.teamId);
  const [noPhoto, setNoPhoto] = useState(false);
  const colours = `linear-gradient(100deg, ${kit.primary} 40%, ${kit.secondary} 60%)`;
  return (
    <li className={p.captain ? "card card--captain" : "card"}>
      {p.captain && (
        <span className="armband" title="Captain">
          C
        </span>
      )}
      {noPhoto ? (
        <span className="card__kit" style={{ background: colours }} />
      ) : (
        <span
          className="card__photo"
          style={{
            // the photo's own background is white, so white stays behind the face
            background: `radial-gradient(ellipse 55% 75% at 50% 55%, #fff 35%, transparent), ${colours}`,
          }}
        >
          <img src={photoOf(p.id)} alt="" onError={() => setNoPhoto(true)} />
        </span>
      )}
      <span className="card__name">{p.name.replace(/^\S\. /, "")}</span>
      <span className="card__match">{opponent ?? p.team}</span>
      <span className="card__points">
        <b className={p.minutesTrusted ? undefined : "guess"}>{p.points.toFixed(1)}</b>{" "}
        {formatDay(p.day)}
      </span>
    </li>
  );
}

/** The team on the pitch, goal at the top, with the bench below the touchline
 * in substitution order. Its colours are fixed: the turf is dark in both themes. */
export function Pitch({ picks, opponents }: { picks: SquadPick[]; opponents: Map<number, string> }) {
  const cards = (list: SquadPick[]) =>
    list.map((p) => <PitchCard key={p.id} p={p} opponent={opponents.get(p.teamId)} />);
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
        {picks.some((p) => !p.minutesTrusted) && " Amber means the minutes are a guess."}
      </p>
    </div>
  );
}
