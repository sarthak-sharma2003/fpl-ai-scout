import { useState, type CSSProperties } from 'react';
import type { PlayerCard, Position } from '../types';
import { Cut } from './Cut';
import { PlayerDialog } from './RecentForm';
import { FlagMark, PkMark } from './ui';

const LINES: [Position, string][] = [
  ['GKP', 'Keeper'],
  ['DEF', 'Defenders'],
  ['MID', 'Midfielders'],
  ['FWD', 'Forwards'],
];

type Opponent = (team: string | null) => string;

function Mate({
  player,
  role,
  opponent,
  onOpen,
}: {
  player: PlayerCard;
  role?: 'captain' | 'vice';
  opponent: Opponent;
  onOpen: () => void;
}) {
  const points = player.xi_ev ?? player.ev;
  return (
    <li
      className={role === 'captain' ? 'mate mate--captain' : 'mate'}
      style={{ '--n': player.name.length } as CSSProperties}
    >
      <button type="button" onClick={onOpen} aria-label={`${player.name}: recent matches`}>
        <span className="mate__photo">
          <Cut player={player} />
        </span>
        <span className="mate__label">
          <span className="mate__name">{player.name}</span>
          <span className="mate__match">{opponent(player.team)}</span>
          {role && <span className="mate__match">{role === 'captain' ? 'Captain' : 'Vice captain'}</span>}
          <span className="mate__points">
            {points != null ? points.toFixed(1) : '–'}
            {player.xi_ev != null && '*'}
            {player.flag && <FlagMark flag={player.flag} />}
            {player.pk && <PkMark />}
          </span>
        </span>
      </button>
    </li>
  );
}

/** The team in formation: one row per position from the keeper down, with the
 * bench under it in substitution order. */
export default function LineUp({
  team,
  bench,
  captain,
  vice,
  opponent,
}: {
  team: PlayerCard[];
  bench: PlayerCard[];
  captain?: number | null;
  vice?: number | null;
  opponent: Opponent;
}) {
  const [open, setOpen] = useState<PlayerCard | null>(null);
  const lines = LINES.map(([position, label]) => ({
    label,
    players: team.filter((p) => p.position === position),
  }));
  // a phone fits the longest row, and every card takes that width
  const per = Math.max(4, bench.length, ...lines.map((l) => l.players.length));
  const row = (label: string, players: PlayerCard[]) => (
    <ul
      key={label}
      aria-label={label}
      className={players.length === per ? 'line-up line-up--full' : 'line-up'}
      style={{ '--per': per } as CSSProperties}
    >
      {players.map((p) => (
        <Mate
          key={p.code}
          player={p}
          role={p.code === captain ? 'captain' : p.code === vice ? 'vice' : undefined}
          opponent={opponent}
          onOpen={() => setOpen(p)}
        />
      ))}
    </ul>
  );
  return (
    <>
      {lines.map((l) => l.players.length > 0 && row(l.label, l.players))}
      {bench.length > 0 && (
        <>
          <p className="team__bench">Bench, first in on the left</p>
          {row('Bench', bench)}
        </>
      )}
      <p className="team__key">
        Tap a player for recent matches.
        {[...team, ...bench].some((p) => p.xi_ev != null) &&
          ' * Not a regular starter lately, so marked down.'}
      </p>
      {open && (
        <PlayerDialog
          key={open.code}
          player={open}
          // the browser reports a close late, maybe after the next player's tap
          onClose={() => setOpen((now) => (now === open ? null : now))}
        />
      )}
    </>
  );
}
