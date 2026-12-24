import type { ReactNode } from 'react';
import type { Loadable } from '../lib/useJson';
import type { AvailabilityFlag, Position } from '../types';

export const CHIP_NAME: Record<string, string> = {
  wildcard: 'Wildcard',
  freehit: 'Free Hit',
  bboost: 'Bench Boost',
  '3xc': 'Triple Captain',
};

/** Points with a sign, as every gain on the site is written. */
export const signed = (v: number) => `${v < 0 ? '−' : '+'}${Math.abs(v).toFixed(1)}`;

export function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <div className={`rounded-lg border border-line bg-pitch-850/70 ${className}`}>
      {children}
    </div>
  );
}

export function Heading({ children, note }: { children: ReactNode; note?: ReactNode }) {
  return (
    <div className="mb-3">
      <h2 className="font-display text-2xl font-semibold leading-none text-ink-100">{children}</h2>
      {note && <p className="mt-1.5 max-w-prose text-sm text-ink-500">{note}</p>}
    </div>
  );
}

const POS_CHIP: Record<Position, string> = {
  GKP: 'text-gkp bg-gkp/12 ring-gkp/30',
  DEF: 'text-def bg-def/12 ring-def/30',
  MID: 'text-mid bg-mid/12 ring-mid/30',
  FWD: 'text-fwd bg-fwd/12 ring-fwd/30',
};

export function PosBadge({ pos }: { pos: Position }) {
  return (
    <span
      className={`inline-flex w-9 shrink-0 items-center justify-center rounded-[3px] py-px text-[11px] font-semibold ring-1 ${POS_CHIP[pos]}`}
    >
      {pos}
    </span>
  );
}

/** Availability warning: amber triangle + chance%, news in the tooltip. */
export function FlagMark({ flag }: { flag: AvailabilityFlag }) {
  return (
    <span
      title={flag.news ?? `Status: ${flag.status}`}
      className="inline-flex items-center gap-0.5 text-armband"
    >
      <svg viewBox="0 0 24 24" className="h-3 w-3" aria-label="Injury or suspension news">
        <path fill="currentColor" d="M12 3.2 22.8 21H1.2L12 3.2Z" />
        <path d="M12 9.6v5" stroke="var(--color-pitch-950)" strokeWidth="2" strokeLinecap="round" />
        <circle cx="12" cy="17.6" r="1.15" fill="var(--color-pitch-950)" />
      </svg>
      {flag.chance != null && <span className="text-[11px] font-semibold">{flag.chance}%</span>}
    </span>
  );
}

/** Penalty-taker mark: the little ball. */
export function PkMark() {
  return (
    <span title="Takes penalties" className="inline-flex text-ink-300">
      <svg viewBox="0 0 24 24" className="h-3 w-3" aria-label="Takes penalties">
        <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeWidth="2" />
        <path fill="currentColor" d="M12 7.6 16.2 10.7 14.6 15.6H9.4L7.8 10.7Z" />
      </svg>
    </span>
  );
}

/** Armband: C solid (the captain), V outlined (the vice). */
export function Roundel({ kind }: { kind: 'C' | 'V' }) {
  return (
    <span
      title={kind === 'C' ? 'Captain' : 'Vice captain'}
      className={`grid h-5 w-5 place-items-center rounded-full text-[11px] font-bold ${
        kind === 'C' ? 'bg-[#ffd24a] text-[#121110]' : 'bg-[#121110] text-[#f3efe5] ring-1 ring-[#f3efe5]/70'
      }`}
    >
      {kind}
    </span>
  );
}

export function StatTile({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-xs text-ink-500">{label}</span>
      <span className="font-display text-2xl font-semibold leading-none text-ink-100">{value}</span>
    </div>
  );
}

/** Nothing to show yet: say what will appear here and when. */
export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-line px-5 py-5">
      <p className="mb-1 font-semibold text-ink-100">{title}</p>
      <div className="max-w-prose text-sm leading-relaxed text-ink-500">{children}</div>
    </div>
  );
}

/** Wraps a useJson() result, handling loading/error so pages only write the
 * ready-state view. */
export function DataGate<T>({
  state,
  children,
}: {
  state: Loadable<T>;
  children: (data: T) => ReactNode;
}) {
  if (state.status === 'loading') return <p className="py-16 text-center text-ink-500">Loading…</p>;
  if (state.status === 'error')
    return (
      <div className="rounded-lg border border-danger/30 bg-danger/10 px-4 py-3 text-sm text-danger">
        This page could not load its data ({state.error}). Reload it in a minute.
      </div>
    );
  return <>{children(state.data)}</>;
}
