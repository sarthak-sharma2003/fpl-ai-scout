import type { FormEvent } from 'react';
import { useMemo, useState } from 'react';
import { combine, useJson } from '../lib/useJson';
import { PROXY_URL } from '../lib/proxy';
import { bestXI, transferSuggestions } from '../lib/suggest';
import type { SquadPlayer } from '../lib/suggest';
import type { Dashboard, PlayerProjection, Position, Projections } from '../types';
import { DataGate, Page, Pick, POSITIONS, Shout, signed } from '../components/ui';
import LineUp from '../components/LineUp';
import { useOpponents } from '../lib/useOpponents';

const STORAGE_KEY = 'myteam_squad';
const BUDGET = 100.0;
const SQUAD_SHAPE: Record<Position, number> = { GKP: 2, DEF: 5, MID: 5, FWD: 3 };
const WAYS = [
  { key: 'import', label: 'By team ID' },
  { key: 'manual', label: 'By hand' },
] as const;

interface SavedSquad {
  codes: number[];
  /** £m */
  bank: number;
  source: 'import' | 'manual';
  entryName?: string;
}

function loadSaved(): SavedSquad | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? (JSON.parse(raw) as SavedSquad) : null;
  } catch {
    return null;
  }
}

/** Accepts a bare team ID or a pasted fantasy.premierleague.com/entry/NNNN/... URL. */
function extractTeamId(input: string): number | null {
  const trimmed = input.trim();
  const fromUrl = trimmed.match(/entry\/(\d+)/);
  if (fromUrl) return Number(fromUrl[1]);
  return /^\d+$/.test(trimmed) ? Number(trimmed) : null;
}

function toSquadPlayer(p: PlayerProjection): SquadPlayer {
  return {
    code: p.code, name: p.name, team: p.team, position: p.position,
    price: p.price, ev: p.ev_points, flag: p.flag, pk: p.pk,
  };
}

// Only the fields this page reads from the FPL API responses.
interface FplEntry {
  name?: string;
  last_deadline_bank?: number;
}
interface FplPicksResponse {
  picks?: { element: number }[];
  entry_history?: { bank?: number };
  active_chip?: string | null;
}

function ImportForm({
  proj,
  gw,
  onImported,
}: {
  proj: Projections;
  gw: number;
  onImported: (s: SavedSquad) => void;
}) {
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function doImport(e: FormEvent) {
    e.preventDefault();
    const id = extractTeamId(input);
    if (!id) {
      setError('That is not a team ID. Copy the number from the address of the team page on the FPL site.');
      return;
    }
    if (!PROXY_URL) {
      setError('Loading by ID is not available. Pick the players by hand instead.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const entryRes = await fetch(`${PROXY_URL}/fpl/entry/${id}/`);
      if (!entryRes.ok) {
        throw new Error(entryRes.status === 404 ? 'No team with that ID.' : `The FPL site is not answering (${entryRes.status})`);
      }
      const entry = (await entryRes.json()) as FplEntry;

      // Current-GW picks only go public once the deadline passes, so a 404
      // before the deadline is normal — the team as it stands IS last GW's
      // squad, so fall back one gameweek before giving up.
      const fetchPicks = (g: number) => fetch(`${PROXY_URL}/fpl/entry/${id}/event/${g}/picks/`);
      let from = gw;
      let picksRes = await fetchPicks(from);
      if (picksRes.status === 404 && gw > 1) picksRes = await fetchPicks(--from);
      if (!picksRes.ok) {
        throw new Error(
          picksRes.status === 404
            ? 'FPL has no picks for this team yet. Pick the players by hand instead.'
            : `The FPL site is not answering (${picksRes.status})`,
        );
      }
      let picksData = (await picksRes.json()) as FplPicksResponse;
      // a Free Hit squad is borrowed: the team you own is the week before's
      if (picksData.active_chip === 'freehit') {
        picksData = (await (await fetchPicks(from - 1)).json()) as FplPicksResponse;
      }
      const picks = picksData.picks ?? [];
      // elements can be missing on a cached pre-upgrade projections.json
      const codes = picks
        .map((pk) => (proj.elements ?? {})[pk.element])
        .filter((c): c is number => c != null);
      if (codes.length !== 15) {
        throw new Error("Some of these players are not in our data. Pick the players by hand instead.");
      }

      // entry_history.bank is the bank as of the fetched gw; last_deadline_bank
      // is the fallback for older API shapes. Neither exists pre-season, in
      // which case bank is just 0 — close enough for a squad with no transfer
      // history yet, and better than blocking the import over it.
      const bankTenths = picksData.entry_history?.bank ?? entry.last_deadline_bank ?? 0;
      onImported({ codes, bank: bankTenths / 10, source: 'import', entryName: entry.name });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={doImport}>
      <div className="tools">
        <input
          className="field field--wide"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="fantasy.premierleague.com/entry/…"
          aria-label="Team ID, or the address of the team page"
        />
        <button type="submit" disabled={busy} className="button">
          {busy ? 'Loading…' : 'Load team'}
        </button>
      </div>
      <p className="note">The team ID, or the address of the team page on the FPL site.</p>
      {error && (
        <p className="warn" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}

function ManualPicker({ proj, onSaved }: { proj: Projections; onSaved: (s: SavedSquad) => void }) {
  const [query, setQuery] = useState('');
  const [pos, setPos] = useState<(typeof POSITIONS)[number]['key']>('ALL');
  const [codes, setCodes] = useState<number[]>([]);

  const byCode = useMemo(() => new Map(proj.players.map((p) => [p.code, p])), [proj.players]);
  const squad = useMemo(
    () => codes.map((c) => byCode.get(c)).filter((p): p is PlayerProjection => p != null),
    [codes, byCode],
  );

  const counts: Record<Position, number> = { GKP: 0, DEF: 0, MID: 0, FWD: 0 };
  const clubCounts = new Map<string, number>();
  for (const p of squad) {
    counts[p.position]++;
    if (p.team) clubCounts.set(p.team, (clubCounts.get(p.team) ?? 0) + 1);
  }
  const spent = squad.reduce((s, p) => s + p.price, 0);
  const remaining = BUDGET - spent;
  const complete = codes.length === 15 && Object.entries(SQUAD_SHAPE).every(([p, n]) => counts[p as Position] === n);

  function toggle(p: PlayerProjection) {
    if (codes.includes(p.code)) {
      setCodes(codes.filter((c) => c !== p.code));
      return;
    }
    if (counts[p.position] >= SQUAD_SHAPE[p.position]) return;
    if ((clubCounts.get(p.team ?? '') ?? 0) >= 3) return;
    if (p.price > remaining + 1e-9) return;
    setCodes([...codes, p.code]);
  }

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return proj.players
      .filter((p) => (pos === 'ALL' || p.position === pos) && (q === '' || p.name.toLowerCase().includes(q)))
      .sort((a, b) => b.ev_points - a.ev_points)
      .slice(0, 100);
  }, [proj.players, query, pos]);

  return (
    <>
      <dl className="facts">
        <div>
          <dt>Picked</dt>
          <dd>{codes.length} of 15</dd>
        </div>
        {POSITIONS.slice(1).map(({ key, label }) => (
          <div key={key}>
            <dt>{label}</dt>
            <dd>
              {counts[key as Position]} of {SQUAD_SHAPE[key as Position]}
            </dd>
          </div>
        ))}
        <div>
          <dt>Money left</dt>
          <dd>£{remaining.toFixed(1)}m</dd>
        </div>
      </dl>
      {squad.length > 0 && (
        <div className="picked">
          {squad.map((p) => (
            <button key={p.code} type="button" onClick={() => toggle(p)} aria-label={`Remove ${p.name}`}>
              {p.name} <span aria-hidden>×</span>
            </button>
          ))}
        </div>
      )}
      <button
        type="button"
        disabled={!complete}
        onClick={() => onSaved({ codes, bank: remaining, source: 'manual' })}
        className="button more"
      >
        Save squad
      </button>

      <Pick label="Position" options={POSITIONS} value={pos} onPick={setPos} />
      <div className="tools">
        <input
          type="search"
          className="field"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search by name"
          aria-label="Search by name"
        />
      </div>
      <table className="table table--plain">
        <thead>
          <tr>
            <th scope="col">Player</th>
            <th scope="col">Price</th>
            <th scope="col">Points</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {filtered.map((p) => {
            const owned = codes.includes(p.code);
            const blocked =
              !owned &&
              (counts[p.position] >= SQUAD_SHAPE[p.position] ||
                (clubCounts.get(p.team ?? '') ?? 0) >= 3 ||
                p.price > remaining + 1e-9);
            return (
              <tr key={p.code}>
                <th scope="row">
                  {p.name} <small>{p.team}</small>
                </th>
                <td>£{p.price.toFixed(1)}m</td>
                <td>{p.ev_points.toFixed(1)}</td>
                <td>
                  <button type="button" className="add" onClick={() => toggle(p)} disabled={blocked}>
                    {owned ? 'Remove' : 'Add'}
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </>
  );
}

function Results({
  saved,
  proj,
  onReset,
}: {
  saved: SavedSquad;
  proj: Projections;
  onReset: () => void;
}) {
  const byCode = useMemo(() => new Map(proj.players.map((p) => [p.code, p])), [proj.players]);
  const squad: SquadPlayer[] = useMemo(
    () =>
      saved.codes
        .map((c) => byCode.get(c))
        .filter((p): p is PlayerProjection => p != null)
        .map(toSquadPlayer),
    [saved.codes, byCode],
  );

  const opponent = useOpponents(proj.gw);
  const { xi, bench, formation, captain, vice } = useMemo(() => bestXI(squad), [squad]);
  const transfers = useMemo(
    () => transferSuggestions(squad, saved.bank, proj.players),
    [squad, saved.bank, proj.players],
  );

  return (
    <>
      <div className="page">
        <Shout lines={['Check any team']} />
        <p className="lead">
          {saved.source === 'import' ? (saved.entryName ?? 'Loaded team') : 'Picked by hand'}, with £
          {saved.bank.toFixed(1)}m in the bank.
        </p>
        <button type="button" onClick={onReset} className="button">
          Load another team
        </button>
      </div>

      {xi.length === 0 ? (
        <p className="page lead">There are not enough players here for a legal team.</p>
      ) : (
        <>
          <section className="team">
            <header>
              <h2>Best team, {formation}</h2>
            </header>
            <LineUp team={xi} bench={bench} captain={captain?.code} vice={vice?.code} opponent={opponent} />
          </section>
          <section className="swaps">
            <h2>Best transfers</h2>
            <p className="note">
              {transfers.length === 0
                ? 'No single swap beats keeping this team.'
                : 'The points each swap adds to your best eleven over the next eight gameweeks.'}
            </p>
            <ul>
              {transfers.map((t) => (
                <li key={`${t.out.code}-${t.in.code}`}>
                  <b>{t.in.name}</b>for {t.out.name}, {signed(t.gain)}
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </>
  );
}

export default function MyTeam() {
  const proj = useJson<Projections>('projections.json');
  const dash = useJson<Dashboard>('dashboard.json');
  const [saved, setSaved] = useState<SavedSquad | null>(() => loadSaved());
  // land on the tab that actually works: import needs the proxy deployed
  const [mode, setMode] = useState<'import' | 'manual'>(PROXY_URL ? 'import' : 'manual');

  function save(s: SavedSquad) {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(s));
    setSaved(s);
    window.scrollTo(0, 0);
  }
  function reset() {
    localStorage.removeItem(STORAGE_KEY);
    setSaved(null);
  }

  return (
    <DataGate state={combine(proj, dash)}>
      {([p, d]) =>
        saved ? (
          <Results saved={saved} proj={p} onReset={reset} />
        ) : (
          <Page
            title="Check any team"
            lead="Load a team by its ID, or pick one by hand, to see its best line-up, captain and transfers."
          >
            <Pick label="How to load it" options={WAYS} value={mode} onPick={setMode} />
            {mode === 'import' ? (
              <ImportForm proj={p} gw={d.gw} onImported={save} />
            ) : (
              <ManualPicker proj={p} onSaved={save} />
            )}
          </Page>
        )
      }
    </DataGate>
  );
}
