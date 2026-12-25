import { useEffect, useState, type ReactNode } from 'react';
import { NavLink } from 'react-router-dom';
import { Cut } from '../components/Cut';
import LineUp from '../components/LineUp';
import { DataGate, Shout } from '../components/ui';
import { headline } from '../lib/headline';
import { useJson } from '../lib/useJson';
import { useOpponents } from '../lib/useOpponents';
import type { Dashboard as DashboardData, PlayerCard, Transfers } from '../types';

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

function Deadline({ at }: { at: string }) {
  const left = new Date(at).getTime() - useNow();
  if (left <= 0)
    return <p>The deadline has passed. The next gameweek's plan arrives with the next update.</p>;
  return (
    <p>
      Deadline{' '}
      {new Date(at).toLocaleString([], {
        weekday: 'long',
        day: 'numeric',
        month: 'short',
        hour: 'numeric',
        minute: '2-digit',
      })}
      . You have <b>{span(left)}</b>.
      {/* the same 12 hours as LOCK_BEFORE in record.py */}
      {left <= 12 * HOUR && ' This is final unless there is team news.'}
    </p>
  );
}

/** Under the headline: what it is worth and what to do about it. */
function Why({ d, t, captain }: { d: DashboardData; t: Transfers; captain?: PlayerCard }) {
  const chip = t.chip_advice;
  const hits = d.hits ?? 0;
  const cost = hits > 0 && ` It costs ${4 * hits} points, already counted.`;
  if (chip) {
    const how: Record<string, ReactNode> = {
      freehit: 'Pick the team below. Your own squad and your free transfers come back after.',
      wildcard: 'Every transfer is free. The team below already has them in.',
      bboost: 'The bench scores too.',
      '3xc': `${captain?.name ?? 'Your captain'} counts three times.`,
    };
    return (
      <>
        <p>
          <strong>Play it in gameweek {d.gw}.</strong>
          {chip.ev != null && ` It adds ${chip.ev.toFixed(1)} points.`}
        </p>
        <p className="small">
          {how[chip.chip]}
          {chip.chip !== 'wildcard' && cost}
        </p>
      </>
    );
  }
  const free = t.free_transfers;
  return (
    <>
      {t.moves.length === 0 ? (
        free != null && free < 5 ? (
          <p>
            <strong>Save it.</strong> You have {free} free now and {free + 1} next week.
          </p>
        ) : (
          <p>
            <strong>Keep the team.</strong> No move improves it.
          </p>
        )
      ) : (
        <p>
          <strong>
            {t.moves.length === 1 ? `${t.moves[0].out.name} goes out.` : 'Make them before the deadline.'}
          </strong>{' '}
          The team below already has {t.moves.length === 1 ? 'the change' : 'them'} in.
          {cost}
        </p>
      )}
      <p className="small">
        No chip this week. <NavLink to="/chips">See when to play each one</NavLink>.
      </p>
    </>
  );
}

function Front({ d, t }: { d: DashboardData; t: Transfers | null }) {
  const xi = [...d.pitch.gk, ...d.pitch.def, ...d.pitch.mid, ...d.pitch.fwd];
  const captain = xi.find((p) => p.code === d.captain_code);
  const vice = xi.find((p) => p.code === d.vice_captain_code);
  const top = xi.reduce<PlayerCard | undefined>((a, p) => ((p.ev ?? 0) > (a?.ev ?? 0) ? p : a), undefined);
  const over = d.state === 'over';
  const chip = t?.chip_advice?.chip;
  const freeHit = chip === 'freehit';
  const moves = freeHit || !t ? [] : t.moves;
  // the headline and the photo are about the same player
  const star = !chip && moves.length === 1 ? moves[0].in : captain;
  const opponent = useOpponents(d.gw);

  return (
    <>
      <section className="hero">
        <Shout
          lines={
            t || over ? headline({ over, chip, ins: moves.map((m) => m.in.name) }) : ['Gameweek ', `${d.gw}`]
          }
        />
        {star && !over && <Cut key={star.code} player={star} />}
        <div className="hero__why">
          {over ? <p>There is nothing left to decide.</p> : t && <Why d={d} t={t} captain={captain} />}
        </div>
        {!over && (
          <div className="hero__who">
            {captain && <h2>{captain.name} is captain</h2>}
            <p>
              {vice && `${vice.name} is vice captain. `}
              {captain && top && top.code !== captain.code && (
                <>
                  {top.name} has the higher average, but {captain.name} has the better chance of a big
                  score.
                </>
              )}
            </p>
            {d.deadline && <Deadline at={d.deadline} />}
          </div>
        )}
      </section>

      {!over && moves.length > (chip ? 0 : 1) && (
        <section className="swaps">
          <h2>Who comes in</h2>
          <ul>
            {moves.map((m) => (
              <li key={m.out.code}>
                <b>{m.in.name}</b>for {m.out.name}
              </li>
            ))}
          </ul>
        </section>
      )}

      {xi.length > 0 ? (
        <section className="team">
          <header>
            <h2>Gameweek {d.gw} team</h2>
            <p>
              {!freeHit && `${d.insight.text} `}
              {!over && d.our_points != null && `We expect ${Math.round(d.our_points)} points. `}
              {!over && t?.bank != null && `£${(t.bank / 10).toFixed(1)}m in the bank.`}
            </p>
          </header>
          <LineUp
            team={xi}
            bench={d.bench_order}
            captain={d.captain_code}
            vice={d.vice_captain_code}
            opponent={opponent}
          />
        </section>
      ) : (
        <p className="page">{d.insight.text}</p>
      )}
    </>
  );
}

export default function Dashboard() {
  const dash = useJson<DashboardData>('dashboard.json');
  // the team still shows if this one fails to load
  const transfers = useJson<Transfers>('transfers.json');
  return (
    <DataGate state={transfers.status === 'loading' ? transfers : dash}>
      {(d) => <Front d={d} t={transfers.status === 'ready' ? transfers.data : null} />}
    </DataGate>
  );
}
