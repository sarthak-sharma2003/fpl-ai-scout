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

const links = (view: View) =>
  NAV.map((n) => (
    <a key={n.view} href={`#${n.view}`} aria-current={view === n.view ? "page" : undefined}>
      {n.label}
    </a>
  ));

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
        <a className="top__name" href="#now">
          Xabi's Long-Xo
        </a>
        <nav aria-label="Pages">{links(view)}</nav>
        <a href="/fpl-ai-scout/">Premier League</a>
      </header>
      {data && <Stale meta={data.meta} />}

      <main>
        {state.status === "loading" && <p className="loading">Loading</p>}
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
          <span>Updated {formatDateTime(data.meta.generatedAt)}</span>
        </footer>
      )}
      <nav className="tabs" aria-label="Pages">
        {links(view)}
      </nav>
    </div>
  );
}
