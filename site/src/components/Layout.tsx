import { useState, type ReactNode } from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import { useJson } from '../lib/useJson';
import type { Meta } from '../types';

const NAV = [
  { to: '/', label: 'This week' },
  { to: '/chips', label: 'Chips' },
  { to: '/fixtures', label: 'Fixtures' },
  { to: '/players', label: 'Players' },
  { to: '/league', label: 'League' },
];

/** Day or night. index.html sets `data-theme` before the first paint (the
 * stored choice, else night), so this only flips it and remembers. */
function ThemeButton() {
  const [theme, setTheme] = useState(
    () => (document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light'),
  );
  const next = theme === 'dark' ? 'light' : 'dark';

  function flip() {
    document.documentElement.dataset.theme = next;
    const meta = document.querySelector<HTMLMetaElement>('meta[name=theme-color]');
    if (meta) meta.content = next === 'dark' ? '#121110' : '#f4f0e6';
    try {
      localStorage.setItem('theme', next);
    } catch {
      /* private mode: the flip still holds for this visit */
    }
    setTheme(next);
  }

  return (
    <button
      type="button"
      onClick={flip}
      aria-label={theme === 'dark' ? 'Switch to day colours' : 'Switch to night colours'}
      className="grid h-10 w-10 place-items-center rounded-md text-ink-500 transition-colors hover:bg-ink-100/5 hover:text-ink-100"
    >
      <svg viewBox="0 0 24 24" className="h-4 w-4" aria-hidden>
        {theme === 'dark' ? (
          <path
            fill="currentColor"
            d="M20.2 14.6A8.6 8.6 0 0 1 9.4 3.8a8.6 8.6 0 1 0 10.8 10.8Z"
          />
        ) : (
          <>
            <circle cx="12" cy="12" r="4.4" fill="currentColor" />
            <path
              d="M12 1.8v2.6M12 19.6v2.6M22.2 12h-2.6M4.4 12H1.8M19.2 4.8l-1.9 1.9M6.7 17.3l-1.9 1.9M19.2 19.2l-1.9-1.9M6.7 6.7 4.8 4.8"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
            />
          </>
        )}
      </svg>
    </button>
  );
}

/** The site is rebuilt at least three times a day, so data over a day old means
 * the updates are failing. Say so on every page (scripts/fresh.py emails too). */
const STALE_HOURS = 24;

export default function Layout() {
  const meta = useJson<Meta>('meta.json');
  const built = meta.status === 'ready' ? new Date(meta.data.generated_at) : null;
  const hours = built ? Math.floor((Date.now() - built.getTime()) / 36e5) : 0;
  return (
    <div className="flex min-h-screen flex-col pb-14 md:pb-0">
      <header className="border-b border-line">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 md:px-8">
          <NavLink
            to="/"
            className="shrink-0 py-3 font-display text-2xl font-bold italic leading-none text-ink-100"
          >
            Xabi's <span className="text-volt-deep">Long-Xo</span>
          </NavLink>
          <nav className="hidden items-stretch self-stretch md:flex" aria-label="Pages">
            {NAV.map(({ to, label }) => (
              <NavLink
                key={to}
                to={to}
                className={({ isActive }) =>
                  `flex items-center border-b-2 px-3.5 text-[15px] font-medium transition-colors ${
                    isActive
                      ? 'border-volt text-ink-100'
                      : 'border-transparent text-ink-500 hover:text-ink-100'
                  }`
                }
              >
                {label}
              </NavLink>
            ))}
          </nav>
          <div className="flex items-center gap-1">
            <a
              href="/fpl-ai-scout/ucl/"
              className="rounded-md px-2.5 py-2 text-sm font-medium text-ink-300 transition-colors hover:bg-ink-100/5 hover:text-ink-100"
            >
              Champions League
            </a>
            <ThemeButton />
          </div>
        </div>
      </header>

      {hours >= STALE_HOURS && (
        <p className="bg-danger/15 px-4 py-2.5 text-center text-sm font-medium text-danger">
          This site has not updated for {hours} hours. Check injuries and deadlines on the FPL site
          before you follow it.
        </p>
      )}

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 md:px-8 md:py-8">
        <Outlet />
      </main>

      <footer className="border-t border-line text-sm text-ink-500">
        <p className="mx-auto flex max-w-6xl flex-wrap gap-x-5 gap-y-1 px-4 py-4 md:px-8">
          {built && (
            <span>
              Updated{' '}
              {built.toLocaleString([], {
                weekday: 'short',
                day: 'numeric',
                month: 'short',
                hour: 'numeric',
                minute: '2-digit',
              })}
            </span>
          )}
          <NavLink to="/my-team" className="underline underline-offset-2 hover:text-ink-100">
            Check any team
          </NavLink>
          <NavLink to="/changelog" className="underline underline-offset-2 hover:text-ink-100">
            What changed on this site
          </NavLink>
        </p>
      </footer>

      {/* Phone: the five pages under the thumb, always in reach */}
      <nav
        aria-label="Pages"
        className="fixed inset-x-0 bottom-0 z-20 grid grid-cols-5 border-t border-line bg-pitch-900 pb-[env(safe-area-inset-bottom)] md:hidden"
      >
        {NAV.map(({ to, label }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              `-mt-px border-t-2 py-4 text-center text-[13px] font-medium leading-none ${
                isActive ? 'border-volt text-ink-100' : 'border-transparent text-ink-500'
              }`
            }
          >
            {label}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}

export function PageHeader({ title, subtitle }: { title: string; subtitle?: ReactNode }) {
  return (
    <div className="mb-6">
      <h1 className="font-display text-4xl font-bold leading-none text-ink-100 md:text-5xl">{title}</h1>
      {subtitle && <p className="mt-2 max-w-2xl text-[15px] leading-relaxed text-ink-500">{subtitle}</p>}
    </div>
  );
}
