import { useState } from "react";
import { formatDateTime } from "./lib/format";
import { useAllData } from "./lib/useData";
import { useHashRoute, type View } from "./lib/useHashRoute";
import type { Meta } from "./types";
import { NowView } from "./views/NowView";
import { PlanView } from "./views/PlanView";
import { PlayersView } from "./views/PlayersView";
import { TeamsView } from "./views/TeamsView";

const NAV: { view: View; label: string }[] = [
  { view: "now", label: "This matchday" },
  { view: "plan", label: "Plan" },
  { view: "players", label: "Players" },
  { view: "teams", label: "Clubs" },
];

/** The site is rebuilt at least three times a day, so data over a day old means
 * the updates are failing (the FPL site's Layout.tsx says the same). */
const STALE_HOURS = 24;

/** Day or night. index.html sets `data-theme` before the first paint. */
function ThemeButton() {
  const [dark, setDark] = useState(() => document.documentElement.dataset.theme === "dark");
  function flip() {
    const next = dark ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    const meta = document.querySelector<HTMLMetaElement>("meta[name=theme-color]");
    if (meta) meta.content = next === "dark" ? "#121110" : "#f4f0e6";
    try {
      localStorage.setItem("theme", next);
    } catch {
      /* private mode: the flip still holds for this visit */
    }
    setDark(!dark);
  }
  return (
    <button
      type="button"
      className="theme-button"
      onClick={flip}
      aria-label={dark ? "Switch to day colours" : "Switch to night colours"}
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        {dark ? (
          <path fill="currentColor" d="M20.2 14.6A8.6 8.6 0 0 1 9.4 3.8a8.6 8.6 0 1 0 10.8 10.8Z" />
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

function Tabs({ view, className }: { view: View; className: string }) {
  return (
    <nav className={className} aria-label="Pages">
      {NAV.map((n) => (
        <a key={n.view} href={`#${n.view}`} aria-current={view === n.view ? "page" : undefined}>
          {n.label}
        </a>
      ))}
    </nav>
  );
}

function Stale({ meta }: { meta: Meta }) {
  const hours = Math.floor((Date.now() - new Date(meta.generatedAt).getTime()) / 3_600_000);
  if (hours < STALE_HOURS || meta.seasonOver) return null;
  return (
    <p className="stale">
      This site has not updated for {hours} hours. Check injuries and deadlines on the UEFA site
      before you follow it.
    </p>
  );
}

export default function App() {
  const state = useAllData();
  const view = useHashRoute();
  const data = state.status === "ready" ? state.data : null;

  return (
    <div className="shell">
      <header className="top">
        <div className="top__row">
          <a className="brand" href="#now">
            Xabi's <span>Long-Xo</span>
          </a>
          <Tabs view={view} className="tabs" />
          <div className="top__end">
            <a className="other-site" href="/fpl-ai-scout/">
              Premier League
            </a>
            <ThemeButton />
          </div>
        </div>
      </header>
      {data && <Stale meta={data.meta} />}

      <main className="page">
        {state.status === "loading" && <p className="loading">Loading…</p>}
        {state.status === "error" && (
          <p className="failed" role="alert">
            This page could not load its data ({state.message}). Reload it in a minute.
          </p>
        )}
        {data && view === "now" && <NowView data={data} />}
        {data && view === "plan" && <PlanView plan={data.plan} />}
        {data && view === "players" && <PlayersView data={data} />}
        {data && view === "teams" && <TeamsView teams={data.teams} />}
      </main>

      {data && (
        <footer className="foot">
          <p>Updated {formatDateTime(data.meta.generatedAt)}</p>
        </footer>
      )}
      <Tabs view={view} className="tabs-phone" />
    </div>
  );
}
