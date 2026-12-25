import { DataGate, Page } from '../components/ui';
import { useJson } from '../lib/useJson';
import type { FixtureTick, FixturesResponse } from '../types';

const DIFFICULTY = ['Easiest', 'Easy', 'Average', 'Hard', 'Hardest'];

function Match({ ticks }: { ticks: FixtureTick[] }) {
  const played = ticks.filter((t) => t.opponent);
  if (played.length === 0)
    return (
      <div className="shade">
        <small>No match</small>
      </div>
    );
  return played.map((t, i) => (
    <div
      key={i}
      className={`shade shade--${t.fdr ?? 3}`}
      title={`${t.opponent} ${t.was_home ? 'at home' : 'away'}, difficulty ${t.fdr ?? '–'} of 5`}
    >
      <span>
        {t.opponent} <small>{t.was_home ? 'H' : 'A'}</small>
      </span>
    </div>
  ));
}

/** The average difficulty of a run of matches; a club with none goes last. */
function run(ticker: FixtureTick[]): number {
  const fdr = ticker.map((t) => t.fdr).filter((v) => v != null);
  return fdr.length ? fdr.reduce((a, v) => a + v, 0) / fdr.length : 9;
}

export default function Fixtures() {
  const state = useJson<FixturesResponse>('fixtures.json');
  return (
    <Page title="Fixtures" lead="The next gameweeks for every club, easiest run first.">
      <DataGate state={state}>
        {(f) => {
          const gws = [...new Set(f.teams.flatMap((t) => t.ticker.map((k) => k.gw)))].sort((a, b) => a - b);
          const teams = [...f.teams].sort((a, b) => run(a.ticker) - run(b.ticker));
          return (
            <>
              {f.note && <p className="note">{f.note}</p>}
              <ul className="legend">
                {DIFFICULTY.map((label, i) => (
                  <li key={label}>
                    <span className={`shade shade--${i + 1}`} /> {label}
                  </li>
                ))}
                <li>H is home, A is away</li>
              </ul>
              <div className="scroll">
                <table className="table heat">
                  <thead>
                    <tr>
                      <th scope="col">Club</th>
                      {gws.map((gw) => (
                        <th key={gw} scope="col">
                          GW{gw}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {teams.map((team) => (
                      <tr key={team.code}>
                        <th scope="row">
                          <span className="hide-phone">{team.name}</span>
                          <span className="hide-wide">{team.short_name}</span>
                        </th>
                        {gws.map((gw) => (
                          <td key={gw}>
                            <Match ticks={team.ticker.filter((k) => k.gw === gw)} />
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          );
        }}
      </DataGate>
    </Page>
  );
}
