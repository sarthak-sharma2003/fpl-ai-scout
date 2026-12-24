import { useMemo, useState } from "react";
import { History } from "../components/History";
import { formatDay, formatMoney } from "../lib/format";
import type { AllData, Player, Position } from "../types";

const PAGE = 50;
const SORTS = [
  { key: "points", label: "Points" },
  { key: "value", label: "Price" },
  { key: "owned", label: "Owned" },
  { key: "recoveriesPer90", label: "Recoveries" },
] as const;
type SortKey = (typeof SORTS)[number]["key"];
const POSITIONS: (Position | "ALL")[] = ["ALL", "GK", "DEF", "MID", "FWD"];
/** 3 recoveries are a point, so this many are 2 points before anything else */
const MANY_RECOVERIES = 6;

function Details({ p, clubs }: { p: Player; clubs: Map<number, string> }) {
  const facts: [string, string][] = [
    ["Plays", formatDay(p.day, "long") || "No match"],
    ["Minutes expected", String(p.minutes)],
    ["Owned by", `${p.owned.toFixed(0)}%`],
    ["Points so far", String(p.priorPoints)],
    ["Ball recoveries a match", p.recoveriesPer90?.toFixed(1) ?? "–"],
  ];
  return (
    <>
      <dl className="facts">
        {facts.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {!p.minutesTrusted && (
        <p className="facts__guess">
          The minutes are a guess, because {p.name} has not played for {p.team} in this competition
          yet. Not picked as captain.
        </p>
      )}
      <div className="facts__history">
        <History id={p.id} clubs={clubs} />
      </div>
    </>
  );
}

export function PlayersView({ data }: { data: AllData }) {
  const all = data.players.players;
  const clubs = new Map(data.teams.teams.map((t) => [t.id, t.short]));
  const [query, setQuery] = useState("");
  const [pos, setPos] = useState<Position | "ALL">("ALL");
  const [sort, setSort] = useState<SortKey>("points");
  const [shown, setShown] = useState(PAGE);
  const [open, setOpen] = useState<number | null>(null);

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return all
      .filter(
        (p) =>
          (pos === "ALL" || p.pos === pos) &&
          (!q || p.name.toLowerCase().includes(q) || p.team.toLowerCase().includes(q)),
      )
      .sort((a, b) => (b[sort] ?? -1) - (a[sort] ?? -1));
  }, [all, query, pos, sort]);

  return (
    <div>
      <header className="head">
        <h1>Players</h1>
        <p>
          The points we expect on matchday {data.meta.matchday}. Tap a player for the detail.
        </p>
      </header>

      <div className="controls">
        <input
          type="search"
          value={query}
          placeholder="Search a player or club"
          aria-label="Search a player or club"
          onChange={(e) => {
            setQuery(e.target.value);
            setShown(PAGE);
          }}
        />
        <div className="choice" role="group" aria-label="Position">
          {POSITIONS.map((p) => (
            <button key={p} type="button" aria-pressed={pos === p} onClick={() => setPos(p)}>
              {p === "ALL" ? "All" : p}
            </button>
          ))}
        </div>
        <div className="choice" role="group" aria-label="Sort by">
          {SORTS.map((s) => (
            <button key={s.key} type="button" aria-pressed={sort === s.key} onClick={() => setSort(s.key)}>
              {s.label}
            </button>
          ))}
        </div>
      </div>

      <ul className="rows">
        <li className="row row--head" aria-hidden="true">
          <span />
          <span>Player</span>
          <span className="row__wide">Recoveries</span>
          <span className="row__wide">Owned</span>
          <span>Price</span>
          <span>Points</span>
        </li>
        {rows.slice(0, shown).map((p) => (
          <li key={p.id}>
            <button
              type="button"
              className="row"
              aria-expanded={open === p.id}
              onClick={() => setOpen(open === p.id ? null : p.id)}
            >
              <span className={`pos pos--${p.pos}`}>{p.pos}</span>
              <span className="row__name">
                <b>{p.name}</b> {p.team}
              </span>
              <span className="row__wide">
                {(p.recoveriesPer90 ?? 0) >= MANY_RECOVERIES ? (
                  <b>{p.recoveriesPer90!.toFixed(1)}</b>
                ) : (
                  (p.recoveriesPer90?.toFixed(1) ?? "–")
                )}
              </span>
              <span className="row__wide">{p.owned.toFixed(0)}%</span>
              <span>{formatMoney(p.value)}</span>
              <span className={p.minutesTrusted ? "row__points" : "row__points guess"}>
                {p.points.toFixed(1)}
              </span>
            </button>
            {open === p.id && <Details p={p} clubs={clubs} />}
          </li>
        ))}
      </ul>
      {rows.length === 0 && <p className="empty">No player matches that.</p>}
      {rows.length > shown && (
        <button type="button" className="more" onClick={() => setShown(shown + PAGE)}>
          Show {Math.min(PAGE, rows.length - shown)} more of {rows.length}
        </button>
      )}
    </div>
  );
}
