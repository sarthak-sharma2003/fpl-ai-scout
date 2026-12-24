import { kitFor } from "../lib/clubColours";
import { formatDay } from "../lib/format";
import type { SquadPick } from "../types";

const ROWS = ["GK", "DEF", "MID", "FWD"] as const;

function PitchCard({ p, opponent }: { p: SquadPick; opponent?: string }) {
  const kit = kitFor(p.teamId);
  return (
    <li className="card">
      {p.captain && (
        <span className="armband" title="Captain">
          C
        </span>
      )}
      <span
        className="card__kit"
        style={{ background: `linear-gradient(90deg, ${kit.primary} 50%, ${kit.secondary} 50%)` }}
      />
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
