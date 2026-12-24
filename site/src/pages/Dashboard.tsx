import { useEffect, useState, type ReactNode } from 'react';
import { NavLink } from 'react-router-dom';
import { useJson } from '../lib/useJson';
import type {
  Dashboard as DashboardData,
  FixturesResponse,
  PlayerCard,
  Transfers,
} from '../types';
import { CHIP_NAME, DataGate, signed } from '../components/ui';
import Pitch from '../components/Pitch';

const HOUR = 3_600_000;

function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(id);
  }, []);
  return now;
}

/** "1 day 22 hours", "3 hours 20 minutes", "12 minutes" */
function span(ms: number): string {
  const d = Math.floor(ms / (24 * HOUR));
  const h = Math.floor((ms % (24 * HOUR)) / HOUR);
  const m = Math.floor((ms % HOUR) / 60_000);
  const n = (v: number, unit: string) => (v ? `${v} ${unit}${v === 1 ? '' : 's'}` : '');
  const parts = d ? [n(d, 'day'), n(h, 'hour')] : h ? [n(h, 'hour'), n(m, 'minute')] : [n(m || 1, 'minute')];
  return parts.filter(Boolean).join(' ');
}

function Deadline({ d }: { d: DashboardData }) {
  const now = useNow();
  if (!d.deadline || d.state === 'over') return null;
  const left = new Date(d.deadline).getTime() - now;
  if (left <= 0)
    return (
      <p className="text-[15px] text-ink-300">
        The deadline has passed. The next gameweek's plan arrives with the next update.
      </p>
    );
  return (
    <p className="text-[15px] text-ink-300">
      Deadline{' '}
      {new Date(d.deadline).toLocaleString([], {
        weekday: 'long',
        day: 'numeric',
        month: 'short',
        hour: 'numeric',
        minute: '2-digit',
      })}
      , in <span className="font-semibold text-ink-100">{span(left)}</span>.
      {/* the same 12 hours as LOCK_BEFORE in record.py */}
      {left <= 12 * HOUR && ' This is final unless there is team news.'}
    </p>
  );
}

/** One line of the team sheet: what it is about, what to do, why. */
function Row({ label, children, note }: { label: string; children: ReactNode; note?: ReactNode }) {
  return (
    <div className="border-t border-line py-4">
      <dt className="text-sm text-ink-500">{label}</dt>
      <dd className="mt-1 font-display text-[28px] font-semibold leading-[1.1] text-ink-100">
        {children}
      </dd>
      {note && <dd className="mt-1.5 text-sm leading-relaxed text-ink-300">{note}</dd>}
    </div>
  );
}

function TeamSheet({ d, t }: { d: DashboardData; t: Transfers }) {
  const xi = [...d.pitch.gk, ...d.pitch.def, ...d.pitch.mid, ...d.pitch.fwd];
  const captain = xi.find((p) => p.code === d.captain_code);
  const vice = xi.find((p) => p.code === d.vice_captain_code);
  const top = xi.reduce<PlayerCard | undefined>((a, p) => ((p.ev ?? 0) > (a?.ev ?? 0) ? p : a), undefined);
  const chip = t.chip_advice;
  const freeHit = chip?.chip === 'freehit';
  const wildcard = chip?.chip === 'wildcard';
  const hits = d.hits ?? 0;

  return (
    <dl>
      <Row
        label="Chip"
        note={
          chip ? (
            <>
              {chip.ev != null && `It adds ${signed(chip.ev)} points. `}
              {freeHit && 'Your own squad and free transfers come back after this gameweek.'}
            </>
          ) : (
            <NavLink to="/chips" className="underline underline-offset-2 hover:text-ink-100">
              See when to play each one
            </NavLink>
          )
        }
      >
        {chip ? `Play the ${CHIP_NAME[chip.chip] ?? chip.chip}` : 'None this week'}
      </Row>

      <Row
        label="Transfers"
        note={
          freeHit
            ? 'Pick the team shown here with the Free Hit on.'
            : t.moves.length === 0
              ? t.free_transfers != null && t.free_transfers < 5 && !wildcard
                ? `Save it. You have ${t.free_transfers} free now and ${t.free_transfers + 1} next week.`
                : 'No move improves the team.'
              : wildcard
                ? 'Every move is free with the Wildcard on.'
                : hits > 0
                  ? `This costs ${4 * hits} points, already counted.`
                  : 'The team shown here already has them in.'
        }
      >
        {freeHit || t.moves.length === 0 ? (
          'None'
        ) : (
          <ul className={`flex flex-col gap-1.5 ${t.moves.length > 5 ? 'text-xl' : ''}`}>
            {t.moves.map((m) => (
              <li key={m.out.code}>
                <span className="text-ink-500">{m.out.name}</span>
                <span className="px-2 text-ink-500" aria-label="out, in">
                  →
                </span>
                {m.in.name}
              </li>
            ))}
          </ul>
        )}
      </Row>

      <Row
        label="Captain"
        note={
          <>
            Vice captain {vice?.name ?? 'not set'}.
            {captain && top && top.code !== captain.code && (
              <>
                {' '}
                {top.name} has the higher average, but {captain.name} has the better chance of a big
                score.
              </>
            )}
          </>
        }
      >
        {captain?.name ?? 'Not set'}
      </Row>

      <div className="flex flex-wrap gap-x-6 gap-y-1 border-t border-line pt-4 text-sm text-ink-500">
        {d.our_points != null && (
          <span>
            <b className="font-semibold text-ink-100">{Math.round(d.our_points)}</b> points expected
          </span>
        )}
        {t.bank != null && (
          <span>
            <b className="font-semibold text-ink-100">£{(t.bank / 10).toFixed(1)}m</b> in the bank
          </span>
        )}
        {t.free_transfers != null && (
          <span>
            <b className="font-semibold text-ink-100">{t.free_transfers}</b> free transfer
            {t.free_transfers === 1 ? '' : 's'}
          </span>
        )}
      </div>
    </dl>
  );
}

export default function Dashboard() {
  const dash = useJson<DashboardData>('dashboard.json');
  // the pitch still shows if either of these fails to load
  const transfers = useJson<Transfers>('transfers.json');
  const fixtures = useJson<FixturesResponse>('fixtures.json');
  const t = transfers.status === 'ready' ? transfers.data : null;

  return (
    <DataGate state={dash}>
      {(d) => {
        const over = d.state === 'over';
        const opps =
          fixtures.status === 'ready'
            ? new Map(
                fixtures.data.teams.map((x) => [x.short_name, x.ticker.filter((k) => k.gw === d.gw)]),
              )
            : undefined;
        return (
          <div className="grid grid-cols-1 gap-x-10 gap-y-6 lg:grid-cols-[minmax(0,4fr)_minmax(0,7fr)]">
            <section>
              <h1 className="font-display text-5xl font-bold leading-none text-ink-100 md:text-6xl">
                {over ? 'Season over' : `Gameweek ${d.gw}`}
              </h1>
              <div className="mb-5 mt-3">
                <Deadline d={d} />
                {over && <p className="text-[15px] text-ink-300">There is nothing left to decide.</p>}
              </div>
              {t && !over && <TeamSheet d={d} t={t} />}
            </section>
            <section>
              <p className="mb-3 text-sm text-ink-500">{d.insight.text}</p>
              <Pitch
                rows={[d.pitch.gk, d.pitch.def, d.pitch.mid, d.pitch.fwd]}
                bench={d.bench_order}
                captain={d.captain_code}
                vice={d.vice_captain_code}
                opps={opps}
              />
            </section>
          </div>
        );
      }}
    </DataGate>
  );
}
