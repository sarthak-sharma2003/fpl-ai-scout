import { useLayoutEffect, useRef, type ReactNode } from 'react';
import { fit } from '../lib/fit';
import type { Loadable } from '../lib/useJson';
import type { AvailabilityFlag } from '../types';

export const CHIP_NAME: Record<string, string> = {
  wildcard: 'Wildcard',
  freehit: 'Free Hit',
  bboost: 'Bench Boost',
  '3xc': 'Triple Captain',
};

/** Points with a sign, as every gain on the site is written. */
export const signed = (v: number) => `${v < 0 ? '−' : '+'}${Math.abs(v).toFixed(1)}`;

/** The name of the page, wall to wall. `lines` is where a phone may break it. */
export function Shout({ lines }: { lines: string[] }) {
  const ref = useRef<HTMLHeadingElement>(null);
  const text = lines.join('');
  useLayoutEffect(() => fit(ref.current!), [text]);
  return (
    <h1 ref={ref} className="shout">
      {lines.map((line) => (
        <span key={line}>{line}</span>
      ))}
    </h1>
  );
}

/** Every page but the first: its name, one line on what it is for, the rest. */
export function Page({ title, lead, children }: { title: string; lead?: ReactNode; children: ReactNode }) {
  return (
    <div className="page">
      <Shout lines={[title]} />
      {lead && <p className="lead">{lead}</p>}
      {children}
    </div>
  );
}

/** Injury or suspension news: a triangle and the chance to play. */
export function FlagMark({ flag }: { flag: AvailabilityFlag }) {
  return (
    <span title={flag.news ?? `Status: ${flag.status}`} className="mark warn">
      <svg viewBox="0 0 24 24" role="img" aria-label="Injury or suspension news">
        <path fill="currentColor" d="M12 3.2 22.8 21H1.2L12 3.2Z" />
        <path d="M12 9.6v5" stroke="#0f1419" strokeWidth="2" strokeLinecap="round" />
        <circle cx="12" cy="17.6" r="1.15" fill="#0f1419" />
      </svg>
      {flag.chance != null && `${flag.chance}%`}
    </span>
  );
}

/** Penalty-taker mark: the little ball. */
export function PkMark() {
  return (
    <span title="Takes penalties" className="mark">
      <svg viewBox="0 0 24 24" role="img" aria-label="Takes penalties">
        <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeWidth="2" />
        <path fill="currentColor" d="M12 7.6 16.2 10.7 14.6 15.6H9.4L7.8 10.7Z" />
      </svg>
    </span>
  );
}

/** One choice out of a few words; the chosen one is printed in reverse. */
export function Pick<T extends string>({
  label,
  options,
  value,
  onPick,
}: {
  label: string;
  options: readonly { key: T; label: string }[];
  value: T;
  onPick: (key: T) => void;
}) {
  return (
    <div className="pick" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.key} type="button" aria-pressed={o.key === value} onClick={() => onPick(o.key)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export const POSITIONS = [
  { key: 'ALL', label: 'Everyone' },
  { key: 'GKP', label: 'Keepers' },
  { key: 'DEF', label: 'Defenders' },
  { key: 'MID', label: 'Midfielders' },
  { key: 'FWD', label: 'Forwards' },
] as const;

/** Nothing to show yet: say what will appear here and when. */
export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="part">
      <h2>{title}</h2>
      <div className="note">{children}</div>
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
  if (state.status === 'loading') return <p className="loading">Loading</p>;
  if (state.status === 'error')
    return (
      <p className="failed" role="alert">
        This page could not load its data ({state.error}). Reload it in a minute.
      </p>
    );
  return <>{children(state.data)}</>;
}
