import { useMemo, useState, type CSSProperties } from 'react';
import { Cut } from '../components/Cut';
import { RecentForm } from '../components/RecentForm';
import { DataGate, FlagMark, Page, Pick, PkMark, POSITIONS } from '../components/ui';
import { useJson } from '../lib/useJson';
import { useOpponents } from '../lib/useOpponents';
import type { PlayerProjection, Projections } from '../types';

const PAGE = 50;

const SORTS = [
  { key: 'ev', label: 'Points', lead: 'the more points we expect this gameweek' },
  { key: 'price', label: 'Price', lead: 'the higher the price' },
  { key: 'value', label: 'Value', lead: 'the more points for each £1m' },
  { key: 'ceiling', label: 'Best day', lead: 'the more points on a good day, one in ten' },
  { key: 'minutes', label: 'Minutes', lead: 'the more minutes we expect' },
] as const;
type SortKey = (typeof SORTS)[number]['key'];

const sortVal: Record<SortKey, (p: PlayerProjection) => number> = {
  ev: (p) => p.ev_points,
  price: (p) => p.price,
  value: (p) => (p.price > 0 ? p.ev_points / p.price : 0),
  ceiling: (p) => p.q90_points ?? 0,
  minutes: (p) => p.ev_minutes ?? 0,
};
const DECIMALS: Record<SortKey, number> = { ev: 1, price: 1, value: 2, ceiling: 1, minutes: 0 };

const pct = (v: number | null | undefined) => (v != null ? `${Math.round(v * 100)}%` : '–');

function Details({ p }: { p: PlayerProjection }) {
  const facts: [string, string][] = [
    ['Points expected', p.ev_points.toFixed(1)],
    ['On a bad day', p.q10_points?.toFixed(1) ?? '–'],
    ['On a good day', p.q90_points?.toFixed(1) ?? '–'],
    ['Points for each £1m', p.price > 0 ? (p.ev_points / p.price).toFixed(2) : '–'],
    ['Minutes expected', p.ev_minutes?.toFixed(0) ?? '–'],
    ['Chance to play', pct(p.p_appearance)],
    ['Chance of 60 minutes', pct(p.p_60_plus)],
    ...(p.position === 'GKP' || p.position === 'DEF'
      ? ([['Chance of a clean sheet', pct(p.p_clean_sheet)]] as [string, string][])
      : []),
  ];
  return (
    <div className="block matches-block">
      {p.flag?.news && <p className="warn">{p.flag.news}</p>}
      <dl className="facts">
        {facts.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <div className="matches">
        <RecentForm code={p.code} />
      </div>
    </div>
  );
}

function Explorer({ proj }: { proj: Projections }) {
  const [query, setQuery] = useState('');
  const [pos, setPos] = useState<(typeof POSITIONS)[number]['key']>('ALL');
  const [team, setTeam] = useState('ALL');
  const [sort, setSort] = useState<SortKey>('ev');
  const [shown, setShown] = useState(PAGE);
  const [open, setOpen] = useState<number | null>(null);
  const opponent = useOpponents(proj.gw);

  const teams = useMemo(
    () => [...new Set(proj.players.map((p) => p.team).filter((t): t is string => t != null))].sort(),
    [proj.players],
  );
  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return proj.players
      .filter(
        (p) =>
          (pos === 'ALL' || p.position === pos) &&
          (team === 'ALL' || p.team === team) &&
          (q === '' || p.name.toLowerCase().includes(q)),
      )
      .sort((a, b) => sortVal[sort](b) - sortVal[sort](a));
  }, [proj.players, query, pos, team, sort]);

  const best = rows.length ? sortVal[sort](rows[0]) : 1;
  const again = () => {
    setShown(PAGE);
    setOpen(null);
  };

  return (
    <>
      <div className="trio" aria-hidden>
        {[rows[1], rows[2], rows[0]].map((p, i) => (p ? <Cut key={p.code} player={p} /> : <i key={i} />))}
      </div>
      <p className="lead">The bigger the name, {SORTS.find((s) => s.key === sort)!.lead}.</p>
      <Pick
        label="Position"
        options={POSITIONS}
        value={pos}
        onPick={(key) => {
          setPos(key);
          again();
        }}
      />
      <div className="tools">
        <input
          type="search"
          className="field"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            again();
          }}
          placeholder="Search by name"
          aria-label="Search by name"
        />
        <select
          className="field"
          value={team}
          onChange={(e) => {
            setTeam(e.target.value);
            again();
          }}
          aria-label="Club"
        >
          <option value="ALL">Every club</option>
          {teams.map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
        <select
          className="field"
          value={sort}
          onChange={(e) => {
            setSort(e.target.value as SortKey);
            again();
          }}
          aria-label="Sort by"
        >
          {SORTS.map((s) => (
            <option key={s.key} value={s.key}>
              Sort by {s.label.toLowerCase()}
            </option>
          ))}
        </select>
      </div>

      <ul className="names">
        {rows.slice(0, shown).map((p) => (
          <li key={p.code}>
            <button
              type="button"
              className="name"
              aria-expanded={open === p.code}
              onClick={() => setOpen(open === p.code ? null : p.code)}
              style={
                {
                  '--k': best > 0 ? Math.max(0, sortVal[sort](p) / best).toFixed(3) : 0,
                  '--n': p.name.length,
                } as CSSProperties
              }
            >
              <span className="name__is">{p.name}</span>
              <span className="name__of">
                <b>{opponent(p.team)}</b> {p.pk && <PkMark />} {p.flag && <FlagMark flag={p.flag} />}
                <span className="hide-phone">
                  <br />
                  {p.team}, £{p.price.toFixed(1)}m
                </span>
              </span>
              <span className="name__num">{sortVal[sort](p).toFixed(DECIMALS[sort])}</span>
            </button>
            {open === p.code && <Details p={p} />}
          </li>
        ))}
      </ul>
      {rows.length === 0 && <p className="lead">No player matches that.</p>}
      {shown < rows.length && (
        <button type="button" className="button more" onClick={() => setShown(shown + PAGE)}>
          Show {Math.min(PAGE, rows.length - shown)} more of {rows.length}
        </button>
      )}
    </>
  );
}

export default function Players() {
  const state = useJson<Projections>('projections.json');
  return (
    <Page title="Players">
      <DataGate state={state}>{(proj) => <Explorer proj={proj} />}</DataGate>
    </Page>
  );
}
