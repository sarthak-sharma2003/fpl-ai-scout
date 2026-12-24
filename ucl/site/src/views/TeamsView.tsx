import type { Team, TeamsData } from "../types";

const ROUNDS = [
  { key: "r16", label: "Last 16" },
  { key: "qf", label: "Last 8" },
  { key: "sf", label: "Last 4" },
  { key: "final", label: "Final" },
] as const;

const chance = (v: number | undefined) =>
  v == null ? "–" : v > 0.995 ? "Yes" : v < 0.005 ? "No" : `${Math.round(v * 100)}%`;

export function TeamsView({ teams }: { teams: TeamsData }) {
  const last = (t: Team) => t.pAlive?.final ?? 0;
  const rows = [...teams.teams].sort(
    (a, b) => Number(a.eliminated) - Number(b.eliminated) || last(b) - last(a) || b.elo - a.elo,
  );
  return (
    <div>
      <header className="head">
        <h1>Clubs</h1>
        <p>
          How likely each club is to reach each round. A player whose club goes out scores nothing
          more, so buy from the top.
        </p>
      </header>
      <table className="clubs">
        <thead>
          <tr>
            <th scope="col">Club</th>
            {ROUNDS.map((r) => (
              <th key={r.key} scope="col">
                {r.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((t) => (
            <tr key={t.id} className={t.eliminated ? "out" : undefined}>
              <th scope="row">{t.name}</th>
              {t.eliminated ? (
                <td colSpan={ROUNDS.length}>Out</td>
              ) : (
                ROUNDS.map((r) => <td key={r.key}>{chance(t.pAlive?.[r.key])}</td>)
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
