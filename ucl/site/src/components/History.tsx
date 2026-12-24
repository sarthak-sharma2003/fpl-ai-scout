import { useEffect, useRef, useState } from "react";
import { formatMoney } from "../lib/format";
import { loadHistory } from "../lib/useData";
import type { HistoryMatch, Player } from "../types";

/** A player's matches this season, newest first, fetched on the first tap. */
export function History({ id, clubs }: { id: number; clubs: Map<number, string> }) {
  const [matches, setMatches] = useState<HistoryMatch[] | null>();
  useEffect(() => {
    loadHistory().then(
      (all) => setMatches(all[id] ?? []),
      () => setMatches(null),
    );
  }, [id]);

  if (matches === undefined) return <p className="history__note">Loading matches…</p>;
  if (matches === null) return <p className="history__note">The matches did not load. Try again later.</p>;
  if (!matches.length) return <p className="history__note">No matches this season.</p>;
  const played = matches.filter((m) => m.min > 0);
  const sum = (key: "pts" | "min") => played.reduce((s, m) => s + m[key], 0);
  return (
    <>
      <p className="history__note">
        <b>{sum("pts")} points</b> in {played.length} {played.length === 1 ? "match" : "matches"}
        {played.length > 1 && ` (${(sum("pts") / played.length).toFixed(1)} a match)`}, {sum("min")}{" "}
        minutes.
      </p>
      <table className="history">
        <thead>
          <tr>
            <th title="Matchday">MD</th>
            <th>Opponent</th>
            <th title="Minutes">Min</th>
            <th title="Points">Pts</th>
            <th title="Goals">G</th>
            <th title="Assists">A</th>
            <th title="Clean sheet">CS</th>
            <th title="Ball recoveries">Rec</th>
          </tr>
        </thead>
        <tbody>
          {matches.map((m) => (
            <tr key={m.md}>
              <td>{m.md}</td>
              <td>
                {clubs.get(m.opp) ?? "–"} ({m.home ? "H" : "A"})
              </td>
              {m.min ? (
                <>
                  <td>{m.min}</td>
                  <td className={m.pts >= 6 ? "history__good" : "history__points"}>{m.pts}</td>
                  <td>{m.g || ""}</td>
                  <td>{m.a || ""}</td>
                  <td>{m.cs && "✓"}</td>
                  <td>{m.rec || ""}</td>
                </>
              ) : (
                <td colSpan={6}>No minutes</td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="history__note">Rec is ball recoveries. Three are worth a point.</p>
    </>
  );
}

/** What a tap on a card opens. */
export function PlayerDialog({
  p,
  clubs,
  onClose,
}: {
  p: Player;
  clubs: Map<number, string>;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => ref.current?.showModal(), []);
  const close = () => ref.current?.close();
  return (
    <dialog
      ref={ref}
      className="dialog"
      aria-label={p.name}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && close()}
    >
      <div className="dialog__body">
        <header>
          <h2>{p.name}</h2>
          <button type="button" onClick={close}>
            Close
          </button>
        </header>
        <p className="history__note">
          {p.team}, {formatMoney(p.value)}
        </p>
        <History id={p.id} clubs={clubs} />
      </div>
    </dialog>
  );
}
