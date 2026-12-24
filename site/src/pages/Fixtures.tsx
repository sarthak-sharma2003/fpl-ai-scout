import { useJson } from '../lib/useJson';
import type { FixtureTick, FixturesResponse } from '../types';
import { PageHeader } from '../components/Layout';
import { Card, DataGate } from '../components/ui';

/** 5-step heat ramp built from theme tokens (not literal colours) so it
 * follows the site palette automatically: accent = comfortable, neutral =
 * par, warning/danger = hostile. */
const FDR_CLS: Record<number, string> = {
  1: 'bg-volt/20 text-volt-deep',
  2: 'bg-volt/10 text-volt-deep',
  3: 'bg-ink-100/5 text-ink-300',
  4: 'bg-armband/15 text-armband',
  5: 'bg-danger/15 text-danger',
};
const FDR_LABEL: Record<number, string> = {
  1: 'Easiest',
  2: 'Easy',
  3: 'Average',
  4: 'Hard',
  5: 'Hardest',
};

function OppCell({ ticks }: { ticks: FixtureTick[] }) {
  if (ticks.length === 0 || ticks.every((t) => t.is_bgw)) {
    return (
      <div className="grid h-11 place-items-center rounded-[4px] bg-pitch-950/70 ring-1 ring-line/40">
        <span className="text-xs text-ink-500/70">
          Blank
        </span>
      </div>
    );
  }
  const isDgw = ticks.length > 1 || ticks.some((t) => t.is_dgw);
  return (
    <div className="relative flex h-11 flex-col gap-px">
      {isDgw && (
        <span className="absolute -right-1 -top-1 z-10 grid h-3.5 w-3.5 place-items-center rounded-sm bg-volt text-xs font-bold text-accent-ink">
          2
        </span>
      )}
      {ticks.map((t, i) => (
        <div
          key={i}
          className={`flex flex-1 items-center justify-center gap-1 rounded-[4px] ${FDR_CLS[t.fdr ?? 3] ?? FDR_CLS[3]}`}
          title={`${t.opponent ?? '?'} (${t.was_home ? 'home' : 'away'}) · difficulty ${t.fdr ?? '–'} of 5`}
        >
          <span className="text-xs font-bold">{t.opponent ?? '?'}</span>
          <span className="text-xs opacity-60">{t.was_home ? 'H' : 'A'}</span>
        </div>
      ))}
    </div>
  );
}

export default function Fixtures() {
  const state = useJson<FixturesResponse>('fixtures.json');

  return (
    <div>
      <PageHeader
        title="Fixtures"
        subtitle="The next gameweeks for every club, easiest run first."
      />
      <DataGate state={state}>
        {(f) => {
          // group each team's ticker by GW so DGWs (two ticks, one GW) stack
          const gws = Array.from(new Set(f.teams.flatMap((t) => t.ticker.map((tk) => tk.gw)))).sort(
            (a, b) => a - b,
          );
          const byGw = (ticker: FixtureTick[]) => {
            const m = new Map<number, FixtureTick[]>();
            for (const tk of ticker) {
              const arr = m.get(tk.gw) ?? [];
              arr.push(tk);
              m.set(tk.gw, arr);
            }
            return m;
          };
          const run = (ticker: FixtureTick[]) => {
            const fdr = ticker.map((t) => t.fdr).filter((v): v is number => v != null);
            return fdr.length ? fdr.reduce((a, v) => a + v, 0) / fdr.length : 9;
          };
          const teams = [...f.teams].sort((a, b) => run(a.ticker) - run(b.ticker));
          return (
            <div className="flex flex-col gap-4">
              {f.note && (
                <div className="flex flex-wrap items-center gap-3 rounded-lg border border-armband/25 bg-armband/[0.07] px-4 py-3">
                  <p className="text-sm text-armband/90">{f.note}</p>
                </div>
              )}

              {/* Legend */}
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                {[1, 2, 3, 4, 5].map((n) => (
                  <span key={n} className="flex items-center gap-1.5">
                    <span
                      className={`grid h-5 w-5 place-items-center rounded-[4px] text-xs font-bold ${FDR_CLS[n]}`}
                    >
                      {n}
                    </span>
                    <span className="text-xs text-ink-500">
                      {FDR_LABEL[n]}
                    </span>
                  </span>
                ))}
                <span className="text-xs text-ink-500">
                  H is home, A is away
                </span>
              </div>

              <Card className="overflow-x-auto">
                <table className="w-full min-w-[720px] border-separate border-spacing-0 text-sm">
                  <thead>
                    <tr className="text-left text-xs text-ink-500">
                      <th className="sticky left-0 z-10 border-b border-line bg-pitch-850 py-2.5 pl-3 pr-2 font-bold md:pl-4">
                        Team
                      </th>
                      {gws.map((gw) => (
                        <th key={gw} className="border-b border-line px-1 py-2.5 text-center font-bold">
                          GW{gw}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {teams.map((team) => {
                      const m = byGw(team.ticker);
                      return (
                        <tr key={team.code}>
                          <td className="sticky left-0 z-10 border-b border-line/50 bg-pitch-850 py-1.5 pl-3 pr-3 md:pl-4">
                            <span className="text-xs font-bold text-ink-100">
                              {team.short_name}
                            </span>
                          </td>
                          {gws.map((gw) => (
                            <td key={gw} className="min-w-[64px] border-b border-line/50 p-1">
                              <OppCell ticks={m.get(gw) ?? []} />
                            </td>
                          ))}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </Card>
            </div>
          );
        }}
      </DataGate>
    </div>
  );
}
