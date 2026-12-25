import { useMemo, useState, type CSSProperties } from "react";
import { History } from "../components/History";
import { Cut, Page } from "../components/ui";
import { formatDay, formatMoney, surname } from "../lib/format";
import type { AllData, Player, Position } from "../types";

const PAGE = 50;
const SORTS = [
  { key: "points", label: "points", lead: "the more points we expect", show: (p: Player) => p.points.toFixed(1) },
  { key: "value", label: "price", lead: "the higher the price", show: (p: Player) => p.value.toFixed(1) },
  { key: "owned", label: "owned", lead: "the more teams have the player", show: (p: Player) => `${p.owned.toFixed(0)}%` },
  {
    key: "recoveriesPer90",
    label: "ball recoveries",
    lead: "the more ball recoveries a match; three are worth a point",
    show: (p: Player) => p.recoveriesPer90?.toFixed(1) ?? "–",
  },
] as const;
type SortKey = (typeof SORTS)[number]["key"];
const POSITIONS: { key: Position | "ALL"; label: string }[] = [
  { key: "ALL", label: "Everyone" },
  { key: "GK", label: "Keepers" },
  { key: "DEF", label: "Defenders" },
  { key: "MID", label: "Midfielders" },
  { key: "FWD", label: "Forwards" },
];

function Details({ p, clubs }: { p: Player; clubs: Map<number, string> }) {
  const facts: [string, string][] = [
    ["Plays", formatDay(p.day, "long") || "No match"],
    ["Minutes expected", String(p.minutes)],
    ["Owned by", `${p.owned.toFixed(0)}%`],
    ["Points so far", String(p.priorPoints)],
    ["Ball recoveries a match", p.recoveriesPer90?.toFixed(1) ?? "–"],
  ];
  return (
    <div className="block matches-block">
      <dl className="facts">
        {facts.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {!p.minutesTrusted && (
        <p className="note">
          * The minutes are a guess, because {p.name} has not played for {p.team} in this competition
          yet. Not picked as captain.
        </p>
      )}
      <div className="matches">
        <History id={p.id} clubs={clubs} />
      </div>
    </div>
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
  const by = SORTS.find((s) => s.key === sort)!;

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
  const best = rows[0]?.[sort] || 1;
  const again = () => {
    setShown(PAGE);
    setOpen(null);
  };

  return (
    <Page title="Players" lead={`The bigger the name, ${by.lead}.`}>
      <div className="trio" aria-hidden="true">
        {[rows[1], rows[2], rows[0]].map((p, i) => (p ? <Cut key={p.id} id={p.id} /> : <i key={i} />))}
      </div>
      <div className="pick" role="group" aria-label="Position">
        {POSITIONS.map((p) => (
          <button
            key={p.key}
            type="button"
            aria-pressed={pos === p.key}
            onClick={() => {
              setPos(p.key);
              again();
            }}
          >
            {p.label}
          </button>
        ))}
      </div>
      <div className="tools">
        <input
          type="search"
          className="field"
          value={query}
          placeholder="Search a player or club"
          aria-label="Search a player or club"
          onChange={(e) => {
            setQuery(e.target.value);
            again();
          }}
        />
        <select
          className="field"
          value={sort}
          aria-label="Sort by"
          onChange={(e) => {
            setSort(e.target.value as SortKey);
            again();
          }}
        >
          {SORTS.map((s) => (
            <option key={s.key} value={s.key}>
              Sort by {s.label}
            </option>
          ))}
        </select>
      </div>

      <ul className="names">
        {rows.slice(0, shown).map((p) => {
          const name = surname(p.name);
          return (
            <li key={p.id}>
              <button
                type="button"
                className="name"
                aria-expanded={open === p.id}
                onClick={() => setOpen(open === p.id ? null : p.id)}
                style={
                  { "--k": ((p[sort] ?? 0) / best).toFixed(3), "--n": name.length } as CSSProperties
                }
              >
                <span className="name__is">{name}</span>
                <span className="name__of">
                  <b>{p.team}</b>
                  <span className="hide-phone">
                    <br />
                    {formatMoney(p.value)}, owned by {p.owned.toFixed(0)}%
                  </span>
                </span>
                <span className="name__num">
                  {by.show(p)}
                  {sort === "points" && !p.minutesTrusted && "*"}
                </span>
              </button>
              {open === p.id && <Details p={p} clubs={clubs} />}
            </li>
          );
        })}
      </ul>
      {rows.length === 0 && <p className="lead">No player matches that.</p>}
      {rows.length > shown && (
        <button type="button" className="button more" onClick={() => setShown(shown + PAGE)}>
          Show {Math.min(PAGE, rows.length - shown)} more of {rows.length}
        </button>
      )}
    </Page>
  );
}
