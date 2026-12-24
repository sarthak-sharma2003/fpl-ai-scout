import { useState } from 'react';
import { kitFor } from '../lib/clubColours';
import type { FixtureTick, PlayerCard } from '../types';
import { PlayerDialog } from './RecentForm';
import { FlagMark, PkMark, Roundel } from './ui';

const POS_STRIPE: Record<string, string> = {
  GKP: 'bg-gkp',
  DEF: 'bg-def',
  MID: 'bg-mid',
  FWD: 'bg-fwd',
};

/** club -> its matches this gameweek, "BOU (H)"; two in a double, none in a blank */
export type Opponents = Map<string, FixtureTick[]>;

function opponent(p: PlayerCard, opps?: Opponents): string {
  const ticks = p.team ? opps?.get(p.team) : undefined;
  if (!ticks) return p.team ?? '';
  const played = ticks.filter((t) => t.opponent);
  return played.length
    ? played.map((t) => `${t.opponent} (${t.was_home ? 'H' : 'A'})`).join(' ')
    : 'No match';
}

/** The Premier League's own headshot, by the same code we use. It is linked, not
 * copied; without one the card keeps its plain look. */
const photoOf = (code: number) =>
  `https://resources.premierleague.com/premierleague25/photos/players/110x140/${code}.png`;

/** One player on the pitch. The colours are fixed because the turf is dark in
 * both themes. */
function PitchCard({ player, badge, opps }: { player: PlayerCard; badge?: 'C' | 'V'; opps?: Opponents }) {
  const [open, setOpen] = useState(false);
  const [noPhoto, setNoPhoto] = useState(false);
  const [primary, secondary] = kitFor(player.team);
  const points = player.ev != null ? (player.xi_ev ?? player.ev) : null;
  return (
    <div className="relative w-[19%] max-w-[112px]">
      {open && <PlayerDialog player={player} onClose={() => setOpen(false)} />}
      {badge && (
        <div className="pointer-events-none absolute -right-1.5 -top-1.5 z-10">
          <Roundel kind={badge} />
        </div>
      )}
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label={`${player.name}: recent matches`}
        className={`flex h-full w-full flex-col overflow-hidden rounded-md bg-[rgba(7,20,16,0.85)] text-center transition-colors hover:bg-[rgba(16,38,29,0.95)] ${
          badge === 'C'
            ? 'shadow-[0_0_20px_rgba(255,210,74,0.45)] ring-2 ring-[#ffd24a]'
            : 'ring-1 ring-white/10'
        }`}
      >
        <span className={`block h-[3px] w-full ${POS_STRIPE[player.position] ?? 'bg-ink-500'}`} />
        {!noPhoto && (
          <span
            className="block h-[62px] w-full overflow-hidden md:h-[92px]"
            style={{
              background: `radial-gradient(ellipse 55% 75% at 50% 55%, #fff 35%, transparent), linear-gradient(100deg, ${primary} 40%, ${secondary} 60%)`,
            }}
          >
            <img
              src={photoOf(player.code)}
              alt=""
              onError={() => setNoPhoto(true)}
              className="h-full w-full origin-top scale-[1.15] object-cover object-top"
            />
          </span>
        )}
        <span className="my-auto block w-full px-0.5 pb-1.5 pt-1.5">
          <span className="block truncate font-display text-[13px] font-semibold leading-tight sm:text-[15px] text-[#edf5ef] md:text-[17px]">
            {player.name}
          </span>
          <span className="mt-0.5 block truncate text-[11px] leading-tight text-[#93ad9d]">
            {opponent(player, opps)}
          </span>
          <span className="mt-1 flex items-center justify-center gap-1">
            <span
              className={`font-display text-xl font-semibold leading-none ${
                player.xi_ev != null ? 'text-[#e0a63f]' : 'text-[#edf5ef]'
              }`}
            >
              {points != null ? points.toFixed(1) : '–'}
            </span>
            {player.flag && <FlagMark flag={player.flag} />}
            {player.pk && <PkMark />}
          </span>
        </span>
      </button>
    </div>
  );
}

/** The team on the pitch, goal at the top, with the bench below the touchline
 * in substitution order. */
export default function Pitch({
  rows,
  bench,
  captain,
  vice,
  opps,
}: {
  rows: PlayerCard[][];
  bench: PlayerCard[];
  captain?: number | null;
  vice?: number | null;
  opps?: Opponents;
}) {
  const badge = (p: PlayerCard) => (p.code === captain ? 'C' : p.code === vice ? 'V' : undefined);
  const marked = [...rows.flat(), ...bench].some((p) => p.xi_ev != null);
  return (
    <div>
      <div
        className="relative overflow-hidden rounded-lg ring-1 ring-line"
        style={{
          background:
            'repeating-linear-gradient(0deg, rgba(255,255,255,0.022) 0 44px, rgba(255,255,255,0) 44px 88px), linear-gradient(180deg, #132a1c 0%, #0b1d13 100%)',
        }}
      >
        <div aria-hidden className="pointer-events-none absolute inset-0 opacity-40">
          <div className="absolute left-1/2 top-0 h-[16%] w-[56%] -translate-x-1/2 border border-t-0 border-white/25" />
          <div className="absolute left-1/2 top-0 h-[7%] w-[26%] -translate-x-1/2 border border-t-0 border-white/25" />
        </div>
        <div className="relative flex flex-col gap-3.5 px-2 pb-5 pt-5 md:gap-5 md:px-6">
          {rows.map((row, i) => (
            <div key={i} className="flex justify-center gap-1 md:gap-3">
              {row.map((p) => (
                <PitchCard key={p.code} player={p} badge={badge(p)} opps={opps} />
              ))}
            </div>
          ))}
        </div>
        {bench.length > 0 && (
          <div className="relative border-t border-white/20 bg-black/25 px-2 pb-4 pt-3 md:px-6">
            <p className="mb-2 text-center text-xs text-[#93ad9d]">Bench, first substitute on the left</p>
            <div className="flex justify-center gap-1 md:gap-3">
              {bench.map((p) => (
                <PitchCard key={p.code} player={p} opps={opps} />
              ))}
            </div>
          </div>
        )}
      </div>
      <p className="mt-2 text-xs text-ink-500">
        The number is the points we expect this gameweek.
        {marked && ' Amber means not a regular starter lately, so marked down.'} Tap a player for
        recent matches.
      </p>
    </div>
  );
}
