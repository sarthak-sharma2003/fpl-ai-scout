import { useEffect, useRef, type CSSProperties } from 'react';
import type { PlayerCard, PlayerDetail, RecentMatch } from '../types';
import { longestWord } from '../lib/fit';
import { useJson } from '../lib/useJson';
import { Cut } from './Cut';

function RecentTable({ recent }: { recent: RecentMatch[] }) {
  const pts = recent.reduce((s, m) => s + m.points, 0);
  const mins = recent.reduce((s, m) => s + m.minutes, 0);
  return (
    <div>
      <p className="note">
        <b>{pts} points</b> in the last {recent.length} ({(pts / recent.length).toFixed(1)} a match),{' '}
        {mins} minutes.
      </p>
      <table className="table table--plain">
        <thead>
          <tr>
            <th title="Gameweek">GW</th>
            <th>Against</th>
            <th title="Minutes">Min</th>
            <th title="Points">Pts</th>
            <th title="Goals">G</th>
            <th title="Assists">A</th>
            <th title="Expected goals and assists">xGI</th>
            <th title="Clean sheet">CS</th>
            <th title="Bonus points">Bon</th>
          </tr>
        </thead>
        <tbody>
          {recent.map((m) => (
            <tr key={`${m.gw}-${m.opp}`}>
              <td>{m.gw}</td>
              <td>
                {m.opp ?? '–'} ({m.home ? 'H' : 'A'})
              </td>
              <td>{m.minutes}</td>
              <td className={m.points >= 6 ? 'good' : undefined}>{m.points}</td>
              <td>{m.goals || ''}</td>
              <td>{m.assists || ''}</td>
              <td>{m.xgi != null ? m.xgi.toFixed(2) : '–'}</td>
              <td>{m.cs ? '✓' : ''}</td>
              <td>{m.bonus || ''}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** A player's last few matches, fetched on demand from players/{code}.json. */
export function RecentForm({ code }: { code: number }) {
  const state = useJson<PlayerDetail>(`players/${code}.json`);
  if (state.status === 'loading') return <p className="note">Loading recent matches…</p>;
  if (state.status === 'error' || !state.data.recent?.length)
    return <p className="note">No matches this season.</p>;
  return <RecentTable recent={state.data.recent} />;
}

/** Recent matches in a native modal: what a tap on any player opens. */
export function PlayerDialog({ player, onClose }: { player: PlayerCard; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  const close = () => ref.current?.close();
  return (
    <dialog
      ref={ref}
      className="dialog"
      aria-label={player.name}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && close()}
    >
      <header>
        <h2 style={{ '--n': longestWord(player.name) } as CSSProperties}>{player.name}</h2>
        <p>
          {[player.team, player.price != null && `£${player.price.toFixed(1)}m`].filter(Boolean).join(', ')}
        </p>
        <Cut player={player} />
      </header>
      <div className="dialog__body">
        {player.flag?.news && <p className="warn">{player.flag.news}</p>}
        {player.xi_ev != null && player.ev != null && (
          <p className="note">
            {player.ev.toFixed(1)} points if in the starting line-up. Marked down to{' '}
            {player.xi_ev.toFixed(1)} for missing recent starts.
          </p>
        )}
        <RecentForm code={player.code} />
      </div>
      <button type="button" className="button dialog__close" onClick={close}>
        Close
      </button>
    </dialog>
  );
}
