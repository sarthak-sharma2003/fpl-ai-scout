import { useState } from 'react';
import { DataGate, Empty, Page } from '../components/ui';
import { useJson } from '../lib/useJson';
import type { LeagueEntry, LeagueResponse, OwnershipRow, PlayerCard, Position, SquadPlayer } from '../types';

const CHIP_ABBR: Record<string, string> = {
  wildcard: 'WC',
  freehit: 'FH',
  bboost: 'BB',
  '3xc': 'TC',
};
const GROUPS: { pos: Position; label: string }[] = [
  { pos: 'GKP', label: 'Keepers' },
  { pos: 'DEF', label: 'Defenders' },
  { pos: 'MID', label: 'Midfielders' },
  { pos: 'FWD', label: 'Forwards' },
];
const byPoints = (a: { ev: number | null }, b: { ev: number | null }) => (b.ev ?? 0) - (a.ev ?? 0);
const ev = (p: { ev: number | null }) => p.ev?.toFixed(1) ?? '–';

function moved({ rank, last_rank: last }: LeagueEntry): string {
  if (rank < last) return `Up ${last - rank}`;
  if (rank > last) return `Down ${rank - last}`;
  return 'Same';
}

function Squad({ squad }: { squad: SquadPlayer[] }) {
  return (
    <div className="block squad">
      {GROUPS.map(({ pos, label }) => (
        <div key={pos}>
          <h3>{label}</h3>
          <ul>
            {squad
              .filter((p) => p.position === pos)
              .sort((a, b) => b.multiplier - a.multiplier || byPoints(a, b))
              .map((p) => (
                <li key={p.code} className={p.is_captain ? 'squad__captain' : undefined}>
                  <span>
                    {p.name}
                    {p.is_captain ? ', captain' : p.multiplier === 0 ? ', bench' : ''}
                  </span>
                  <span>{ev(p)}</span>
                </li>
              ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

function Standings({ data }: { data: LeagueResponse }) {
  const [open, setOpen] = useState<number | null>(null);
  return (
    <>
      <div className="rank rank--head hide-phone" aria-hidden>
        <span />
        <span />
        <span>Last week</span>
        <span>Team value</span>
        <span>Chips used</span>
        <span>We expect next</span>
        <span>Total</span>
      </div>
      <ol>
        {(data.standings ?? []).map((e) => (
          <li key={e.entry_id}>
            <button
              type="button"
              className={e.is_us ? 'rank rank--us' : 'rank'}
              aria-expanded={open === e.entry_id}
              onClick={() => setOpen(open === e.entry_id ? null : e.entry_id)}
            >
              <span className="rank__no">
                {e.rank}
                <small>{moved(e)}</small>
              </span>
              <span className="rank__team">
                <b>{e.entry_name}</b>
                <span>
                  {e.player_name}
                  {e.projected_next_ev != null && (
                    <span className="hide-wide">, {e.projected_next_ev.toFixed(0)} expected next</span>
                  )}
                </span>
              </span>
              <span className="hide-phone">{e.event_total}</span>
              <span className="hide-phone">
                {e.team_value != null ? `£${e.team_value.toFixed(1)}m` : '–'}
              </span>
              <span className="hide-phone">
                {e.chips_used.map((c) => `${CHIP_ABBR[c.chip] ?? c.chip}${c.gw}`).join(' ') || 'None'}
              </span>
              <span className="hide-phone">{e.projected_next_ev?.toFixed(1) ?? '–'}</span>
              <span className="rank__total">{e.total}</span>
            </button>
            {open === e.entry_id && <Squad squad={e.squad} />}
          </li>
        ))}
      </ol>
      <p className="note">
        Tap a team to see its players. What we expect next is for GW{data.projection_gw ?? '?'}, with the
        teams they had in GW{data.picks_gw ?? '?'}. A Free Hit team only lasts a week, so the one before it
        is used.
      </p>
    </>
  );
}

function Owners({ rows, rivals }: { rows: OwnershipRow[]; rivals: number }) {
  const [all, setAll] = useState(false);
  const sorted = [...rows].sort((a, b) => b.n_owned - a.n_owned || byPoints(a, b));
  return (
    <section className="part">
      <h2>What your rivals own</h2>
      <table className="table table--plain">
        <thead>
          <tr>
            <th scope="col">Player</th>
            <th scope="col">Captain for</th>
            <th scope="col">Owned by</th>
          </tr>
        </thead>
        <tbody>
          {sorted.slice(0, all ? undefined : 12).map((r) => (
            <tr key={r.code}>
              <th scope="row">
                {r.name}{' '}
                <small>
                  {r.team}
                  {r.we_own && ', yours too'}
                </small>
              </th>
              <td>{r.n_captained || ''}</td>
              <td>
                {r.n_owned} of {rivals}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!all && sorted.length > 12 && (
        <button type="button" className="button more" onClick={() => setAll(true)}>
          Show all {sorted.length}
        </button>
      )}
    </section>
  );
}

function Only({ title, players }: { title: string; players: (PlayerCard & { n_owned: number })[] }) {
  return (
    <section className="part">
      <h2>{title}</h2>
      <table className="table table--plain">
        <thead>
          <tr>
            <th scope="col">Player</th>
            <th scope="col">Rivals</th>
            <th scope="col">Points</th>
          </tr>
        </thead>
        <tbody>
          {[...players].sort(byPoints).map((p) => (
            <tr key={p.code}>
              <th scope="row">
                {p.name} <small>{p.team}</small>
              </th>
              <td>{p.n_owned}</td>
              <td>{ev(p)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

export default function League() {
  const state = useJson<LeagueResponse>('league.json');
  return (
    <Page title="League" lead="Where everyone stands, who they own, and who we expect to score next.">
      <DataGate state={state}>
        {(l) =>
          l.configured ? (
            <>
              <Standings data={l} />
              <div className="halves">
                {l.ownership && (
                  <Owners rows={l.ownership} rivals={(l.standings ?? []).filter((e) => !e.is_us).length} />
                )}
                {l.differentials && (
                  <div>
                    <Only title="Your edge" players={l.differentials.our_edges} />
                    <Only title="Their edge" players={l.differentials.threats} />
                    <p className="note">
                      Pick the best players first. Use this to choose between two that are close.
                    </p>
                  </div>
                )}
              </div>
              {l.league && (
                <p className="note">
                  {l.league.name}, from{' '}
                  {new Date(l.league.fetched_at).toLocaleString([], {
                    day: 'numeric',
                    month: 'short',
                    hour: 'numeric',
                    minute: '2-digit',
                  })}
                  .
                </p>
              )}
            </>
          ) : (
            <Empty title="No league loaded">{l.note}</Empty>
          )
        }
      </DataGate>
    </Page>
  );
}
