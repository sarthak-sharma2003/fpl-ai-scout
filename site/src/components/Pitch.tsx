import { useState } from 'react';
import posed from '../lib/posedPhotos.json';
import type { FixtureTick, PlayerCard } from '../types';
import { PlayerDialog } from './RecentForm';
import { FlagMark, PkMark, Roundel } from './ui';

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

/** UEFA's posed photo where the club is in the Champions League, else the Premier
 * League's headshot; without either the card shows an outline. Photos are linked,
 * not copied. Each has its own zoom, so that the heads come out the same size. */
function photosOf(p: PlayerCard) {
  const uefa = (posed as Record<string, Record<string, number>>)[p.team ?? '']?.[p.code];
  return [
    ...(uefa
      ? [{ src: `https://img.uefa.com/imgml/TP/players/1/2027/cutoff/${uefa}.webp`, zoom: 'scale(1.13)' }]
      : []),
    {
      src: `https://resources.premierleague.com/premierleague25/photos/players/110x140/${p.code}.png`,
      zoom: 'translateY(5%) scale(0.87)',
    },
  ];
}

const LIGHT = 'radial-gradient(circle at 50% 45%, #57538a, #262a3f 50%, #0e1518 85%)';
const GOLD_LIGHT = 'radial-gradient(circle at 50% 45%, #8f7230, #3a2f17 50%, #0e1518 85%)';
const OUTLINE =
  'radial-gradient(circle at 50% 25%, #5d5a86 13%, transparent 14%), radial-gradient(ellipse 36% 47% at 50% 100%, #5d5a86 98%, transparent)';
const FILL = 'linear-gradient(#0e1518, #0e1518) padding-box';
const EDGE = 'linear-gradient(160deg, #a29bd6, #3a3a52 45%, #2c3436) border-box';
const GOLD_EDGE = 'linear-gradient(160deg, #ffe9a3, #b8892b 45%, #ffe08a) border-box';

/** One player on the pitch. The colours are fixed because the turf is dark in
 * both themes. */
function PitchCard({ player, badge, opps }: { player: PlayerCard; badge?: 'C' | 'V'; opps?: Opponents }) {
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState(0);
  const photo = photosOf(player)[failed];
  const captain = badge === 'C';
  const light = captain ? GOLD_LIGHT : LIGHT;
  const points = player.ev != null ? (player.xi_ev ?? player.ev) : null;
  return (
    <div className="relative w-[19%] max-w-[124px]">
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
        style={{ background: `${FILL}, ${captain ? GOLD_EDGE : EDGE}` }}
        className={`block h-full w-full overflow-hidden rounded-[10px] border-[1.5px] border-transparent text-center transition hover:brightness-125 md:rounded-[14px] ${
          captain ? 'shadow-[0_0_24px_rgba(255,210,74,0.35)]' : ''
        }`}
      >
        <span
          className="block aspect-[0.82] w-full overflow-hidden [mask-image:linear-gradient(#000_74%,transparent_99%)]"
          style={{ background: photo ? light : `${OUTLINE}, ${light}` }}
        >
          {photo && (
            <img
              src={photo.src}
              alt=""
              onError={() => setFailed(failed + 1)}
              className="h-full w-full origin-top object-cover object-top"
              style={{ transform: photo.zoom }}
            />
          )}
        </span>
        <span className="relative -mt-2.5 block w-full pb-2">
          <span className="block truncate font-display text-[13px] font-semibold leading-tight text-[#edf5ef] [text-shadow:0_1px_4px_#0e1518] sm:text-[15px] md:text-[17px]">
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
        <div className="relative flex flex-col gap-3.5 px-2 pb-5 pt-5 md:gap-5 md:px-3">
          {rows.map((row, i) => (
            <div key={i} className="flex justify-center gap-1 md:gap-2">
              {row.map((p) => (
                <PitchCard key={p.code} player={p} badge={badge(p)} opps={opps} />
              ))}
            </div>
          ))}
        </div>
        {bench.length > 0 && (
          <div className="relative border-t border-white/20 bg-black/25 px-2 pb-4 pt-3 md:px-3">
            <p className="mb-2 text-center text-xs text-[#93ad9d]">Bench, first substitute on the left</p>
            <div className="flex justify-center gap-1 md:gap-2">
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
