import { useEffect } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import { useJson } from '../lib/useJson';
import type { Meta } from '../types';

const NAV = [
  { to: '/', label: 'This week' },
  { to: '/chips', label: 'Chips' },
  { to: '/fixtures', label: 'Fixtures' },
  { to: '/players', label: 'Players' },
  { to: '/league', label: 'League' },
];

/** The site is rebuilt at least three times a day, so data over a day old means
 * the updates are failing. Say so on every page (scripts/fresh.py emails too). */
const STALE_HOURS = 24;

const links = NAV.map(({ to, label }) => (
  <NavLink key={to} to={to}>
    {label}
  </NavLink>
));

export default function Layout() {
  const meta = useJson<Meta>('meta.json');
  const built = meta.status === 'ready' ? new Date(meta.data.generated_at) : null;
  const hours = built ? Math.floor((Date.now() - built.getTime()) / 36e5) : 0;
  const { pathname } = useLocation();
  // braces: scrollTo returns a promise in newer Chrome, and React would call it as the clean-up
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  return (
    <div className="shell">
      <header className="top">
        <NavLink to="/" className="top__name">
          Xabi's Long-Xo
        </NavLink>
        <nav aria-label="Pages">{links}</nav>
        <a href="/fpl-ai-scout/ucl/">Champions League</a>
      </header>

      {hours >= STALE_HOURS && (
        <p className="stale">
          This site has not updated for {hours} hours. Check injuries and deadlines on the FPL site
          before you follow it.
        </p>
      )}

      <main>
        <Outlet />
      </main>

      <footer className="foot">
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
        <NavLink to="/my-team">Check any team</NavLink>
        <NavLink to="/changelog">What changed on this site</NavLink>
      </footer>

      {/* Phone: the five pages under the thumb, always in reach */}
      <nav aria-label="Pages" className="tabs">
        {links}
      </nav>
    </div>
  );
}
