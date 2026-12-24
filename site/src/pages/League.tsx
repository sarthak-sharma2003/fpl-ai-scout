import { useState } from 'react';
import { useJson } from '../lib/useJson';
import type { LeagueEntry, LeagueResponse, OwnershipRow, Position, SquadPlayer } from '../types';
import { PageHeader } from '../components/Layout';
import { Card, DataGate, Empty, Heading, PosBadge, Roundel } from '../components/ui';

const POS_TEXT: Record<Position, string> = {
  GKP: 'text-gkp',
  DEF: 'text-def',
  MID: 'text-mid',
  FWD: 'text-fwd',
};

const CHIP_ABBR: Record<string, string> = {
  wildcard: 'WC',
  freehit: 'FH',
  bboost: 'BB',
  '3xc': 'TC',
  triple_captain: 'TC',
  bench_boost: 'BB',
};

function Movement({ rank, last }: { rank: number; last: number }) {
  if (rank < last) return <span className="text-xs text-volt-deep">▲{last - rank}</span>;
  if (rank > last) return <span className="text-xs text-danger">▼{rank - last}</span>;
  return <span className="text-xs text-ink-500">–</span>;
}

function SquadGroup({ pos, players }: { pos: Position; players: SquadPlayer[] }) {
  if (players.length === 0) return null;
  const sorted = [...players].sort((a, b) => b.multiplier - a.multiplier || (b.ev ?? 0) - (a.ev ?? 0));
  return (
    <div>
      <p className={`mb-1.5 text-xs font-bold ${POS_TEXT[pos]}`}>
        {pos}
      </p>
      <ul className="flex flex-col gap-1">
        {sorted.map((p) => (
          <li
            key={p.code}
            className={`flex items-center justify-between gap-2 text-xs ${
              p.multiplier === 0 ? 'opacity-50' : ''
            }`}
          >
            <span className="flex min-w-0 items-center gap-1.5">
              <span className="truncate font-medium text-ink-100">{p.name}</span>
              {p.is_captain && <Roundel kind="C" />}
              {p.multiplier === 0 && (
                <span className="text-xs text-ink-500">bench</span>
              )}
            </span>
            <span className="text-xs text-ink-300 tabular-nums">
              {p.ev != null ? p.ev.toFixed(1) : '–'}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function StandingsTable({ data }: { data: LeagueResponse }) {
  const [open, setOpen] = useState<number | null>(null);
  const standings = data.standings ?? [];
  const evMax = Math.max(1, ...standings.map((e) => e.projected_next_ev ?? 0));

  const row = (e: LeagueEntry) => {
    const isOpen = open === e.entry_id;
    return (
      <tbody key={e.entry_id} className="group">
        <tr
          onClick={() => setOpen(isOpen ? null : e.entry_id)}
          className={`cursor-pointer border-b border-line/50 transition-colors hover:bg-ink-100/[0.02] ${
            e.is_us ? 'bg-volt/[0.05]' : ''
          }`}
        >
          <td className={`py-2.5 pl-3 pr-2 md:pl-4 ${e.is_us ? 'border-l-2 border-volt' : 'border-l-2 border-transparent'}`}>
            <div className="flex items-center gap-1.5">
              <span className="font-display text-lg font-bold leading-none text-ink-100 tabular-nums">
                {e.rank}
              </span>
              <Movement rank={e.rank} last={e.last_rank} />
            </div>
          </td>
          <td className="px-2 py-2.5">
            <p className="flex items-center gap-1.5 font-semibold leading-tight text-ink-100">
              {e.entry_name}
              {e.is_us && (
                <span className="rounded-sm bg-volt/15 px-1 py-px text-xs font-bold text-volt-deep">
                  you
                </span>
              )}
            </p>
            <p className="text-xs text-ink-500">
              {e.player_name}
            </p>
          </td>
          <td className="px-2 py-2.5 text-right font-display text-lg font-bold text-ink-100 tabular-nums">
            {e.total}
          </td>
          <td className="hidden px-2 py-2.5 text-right text-ink-300 tabular-nums sm:table-cell">
            {e.event_total}
          </td>
          <td className="hidden px-2 py-2.5 text-right text-xs text-ink-300 tabular-nums sm:table-cell">
            {e.team_value != null ? e.team_value.toFixed(1) : '–'}
            <span className="text-ink-500"> / {e.bank != null ? e.bank.toFixed(1) : '–'}</span>
          </td>
          <td className="hidden px-2 py-2.5 md:table-cell">
            <div className="flex flex-wrap gap-1">
              {e.chips_used.length === 0 ? (
                <span className="text-xs text-ink-500">–</span>
              ) : (
                e.chips_used.map((c, i) => (
                  <span
                    key={i}
                    className="rounded-sm bg-ink-100/5 px-1.5 py-px text-xs font-bold text-ink-300 ring-1 ring-line"
                  >
                    {CHIP_ABBR[c.chip] ?? c.chip}
                    {c.gw}
                  </span>
                ))
              )}
            </div>
          </td>
          <td className="px-2 py-2.5">
            <div className="flex items-center gap-2">
              <div className="hidden h-[5px] w-28 rounded-full bg-ink-100/[0.06] md:block">
                <div
                  className={`h-full rounded-full ${e.is_us ? 'bg-volt' : 'bg-ink-500/60'}`}
                  style={{ width: `${((e.projected_next_ev ?? 0) / evMax) * 100}%` }}
                />
              </div>
              <span className="text-xs font-bold text-ink-100 tabular-nums">
                {e.projected_next_ev != null ? e.projected_next_ev.toFixed(1) : '–'}
              </span>
            </div>
          </td>
          <td className="py-2.5 pl-1 pr-3 text-right">
            <span
              aria-hidden
              className={`inline-block text-xs text-ink-500 transition-transform ${isOpen ? 'rotate-90' : ''}`}
            >
              ▸
            </span>
          </td>
        </tr>
        {isOpen && (
          <tr className="border-b border-line/50 bg-pitch-900/50">
            <td colSpan={8} className="px-4 py-4">
              <div className="grid grid-cols-2 gap-x-6 gap-y-4 lg:grid-cols-4">
                {(['GKP', 'DEF', 'MID', 'FWD'] as Position[]).map((pos) => (
                  <SquadGroup
                    key={pos}
                    pos={pos}
                    players={e.squad.filter((p) => p.position === pos)}
                  />
                ))}
              </div>
              {e.captain && (
                <p className="mt-3 text-xs text-ink-500">
                  Captain {e.captain.name}. {e.projected_next_ev?.toFixed(1) ?? '–'} points expected.
                </p>
              )}
            </td>
          </tr>
        )}
      </tbody>
    );
  };

  return (
    <div>
      <Card className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-line text-left text-xs text-ink-500">
              <th className="py-2.5 pl-3 pr-2 font-bold md:pl-4">Rank</th>
              <th className="px-2 py-2.5 font-bold">Team</th>
              <th className="px-2 py-2.5 text-right font-bold">Total</th>
              <th className="hidden px-2 py-2.5 text-right font-bold sm:table-cell">GW</th>
              <th className="hidden px-2 py-2.5 text-right font-bold sm:table-cell">Value / bank</th>
              <th className="hidden px-2 py-2.5 font-bold md:table-cell">Chips</th>
              <th className="px-2 py-2.5 font-bold">Expected next</th>
              <th className="py-2.5 pl-1 pr-3" />
            </tr>
          </thead>
          {standings.map(row)}
        </table>
      </Card>
      <p className="mt-2 text-xs text-ink-500">
        Expected next is our forecast for GW{data.projection_gw ?? '?'} with the teams they had in GW
        {data.picks_gw ?? '?'}. A Free Hit team only lasts a week, so the one before it is used. Tap a
        team to see its players.
      </p>
    </div>
  );
}

function Dots({ n, max }: { n: number; max: number }) {
  return (
    <span className="hidden items-center gap-[3px] sm:flex">
      {Array.from({ length: max }, (_, i) => (
        <span
          key={i}
          className={`h-1.5 w-1.5 rounded-full ${i < n ? 'bg-volt' : 'bg-ink-100/10'}`}
        />
      ))}
    </span>
  );
}

function Coverage({ rows, rivals }: { rows: OwnershipRow[]; rivals: number }) {
  const sorted = [...rows].sort((a, b) => b.n_owned - a.n_owned || (b.ev ?? 0) - (a.ev ?? 0));
  return (
    <Card className="flex min-h-0 flex-col p-4">
      <Heading>Who your rivals own</Heading>
      <p className="mb-3 text-xs leading-relaxed text-ink-500">
        How many of the {rivals} rivals own each player, and how many made them captain (C).
      </p>
      <ul className="flex max-h-[430px] flex-col gap-1 overflow-y-auto pr-1">
        {sorted.map((r) => (
          <li key={r.code} className="flex items-center justify-between gap-2 rounded-sm px-1 py-1 text-xs">
            <span className="flex min-w-0 items-center gap-1.5">
              <PosBadge pos={r.position} />
              <span className="truncate font-medium text-ink-100">{r.name}</span>
              <span className="text-xs text-ink-500">{r.team}</span>
              {r.we_own && (
                <span title="In your squad" className="text-xs font-bold text-volt-deep">
                  yours
                </span>
              )}
            </span>
            <span className="flex shrink-0 items-center gap-2">
              {r.n_captained > 0 && (
                <span
                  title={`Captained by ${r.n_captained} rival${r.n_captained > 1 ? 's' : ''}`}
                  className="rounded-sm bg-armband/10 px-1 py-px text-xs font-bold text-armband"
                >
                  C×{r.n_captained}
                </span>
              )}
              <Dots n={r.n_owned} max={rivals} />
              <span className="w-6 text-right text-xs text-ink-300 tabular-nums">
                {r.n_owned}/{rivals}
              </span>
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Differentials({ data }: { data: NonNullable<LeagueResponse['differentials']> }) {
  const edges = [...data.our_edges].sort((a, b) => (b.ev ?? 0) - (a.ev ?? 0));
  const threats = [...data.threats].sort((a, b) => (b.ev ?? 0) - (a.ev ?? 0));
  return (
    <Card className="p-4">
      <Heading>Where you differ</Heading>
      <div className="grid gap-5 sm:grid-cols-2">
        <div>
          <p className="mb-2 text-xs font-bold text-volt-deep">
            Yours, and few rivals own them
          </p>
          <ul className="flex flex-col gap-1.5">
            {edges.map((p) => (
              <li
                key={p.code}
                className="flex items-center justify-between gap-2 rounded-md bg-volt/[0.04] px-2.5 py-1.5 ring-1 ring-volt/15"
              >
                <span className="flex min-w-0 items-center gap-1.5 text-xs">
                  <PosBadge pos={p.position} />
                  <span className="truncate font-medium text-ink-100">{p.name}</span>
                  <span className="text-xs text-ink-500">{p.team}</span>
                </span>
                <span className="flex shrink-0 items-baseline gap-2">
                  <span className="font-display text-base font-bold leading-none text-volt-deep tabular-nums">
                    {p.ev != null ? p.ev.toFixed(1) : '–'}
                  </span>
                  <span className="w-14 text-right text-xs text-ink-500">
                    {p.n_owned} rival{p.n_owned === 1 ? '' : 's'}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        </div>
        <div>
          <p className="mb-2 text-xs font-bold text-danger">
            Rivals own them, you do not
          </p>
          <ul className="flex flex-col gap-1.5">
            {threats.map((p) => (
              <li
                key={p.code}
                className="flex items-center justify-between gap-2 rounded-md bg-danger/[0.04] px-2.5 py-1.5 ring-1 ring-danger/15"
              >
                <span className="flex min-w-0 items-center gap-1.5 text-xs">
                  <PosBadge pos={p.position} />
                  <span className="truncate font-medium text-ink-100">{p.name}</span>
                  <span className="text-xs text-ink-500">{p.team}</span>
                </span>
                <span className="flex shrink-0 items-baseline gap-2">
                  <span className="font-display text-base font-bold leading-none text-ink-100 tabular-nums">
                    {p.ev != null ? p.ev.toFixed(1) : '–'}
                  </span>
                  <span className="text-xs text-danger">{p.n_owned} rivals</span>
                  {p.n_captained > 0 && (
                    <span className="text-xs font-bold text-armband">C×{p.n_captained}</span>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </div>
      </div>
      <p className="mt-3 border-t border-line/60 pt-2.5 text-xs text-ink-500">
        Pick the best players first. Use this to choose between two that are close.
      </p>
    </Card>
  );
}

export default function League() {
  const state = useJson<LeagueResponse>('league.json');

  return (
    <div>
      <PageHeader
        title="League"
        subtitle="Where everyone stands, who they own, and who we expect to score next."
      />
      <DataGate state={state}>
        {(l) =>
          l.configured ? (
            <div className="flex flex-col gap-5">
              {l.league && (
                <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
                  <span className="font-display text-2xl font-bold leading-none text-ink-100">
                    {l.league.name}
                  </span>
                  <span className="text-xs text-ink-500">
                    from {new Date(l.league.fetched_at).toLocaleString([], {
                      day: 'numeric',
                      month: 'short',
                      hour: '2-digit',
                      minute: '2-digit',
                    })}
                  </span>
                </div>
              )}
              <StandingsTable data={l} />
              <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
                {l.ownership && (
                  <Coverage rows={l.ownership} rivals={(l.standings ?? []).filter((e) => !e.is_us).length} />
                )}
                {l.differentials && <Differentials data={l.differentials} />}
              </div>
            </div>
          ) : (
            <Empty title="No league loaded">{l.note}</Empty>
          )
        }
      </DataGate>
    </div>
  );
}
