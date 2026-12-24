import { useJson } from '../lib/useJson';
import type { ChipInfo, ChipsResponse, RadarEntry } from '../types';
import { PageHeader } from '../components/Layout';
import { CHIP_NAME, Card, DataGate, Empty, Heading } from '../components/ui';

/** The season, one block a gameweek: chips already used, the ones planned, and
 * the gameweeks where clubs play twice or not at all. */
function Season({ chips, radar, gw }: { chips: ChipInfo[]; radar: RadarEntry[]; gw: number }) {
  const mark = (g: number) => {
    const used = chips.find((c) => c.used_gw === g);
    if (used) return { cls: 'bg-ink-500', say: `${CHIP_NAME[used.chip]} used` };
    const due = chips.find(
      (c) => (c.advice === 'play' && g === gw) || (c.advice === 'planned' && c.planned_gw === g),
    );
    if (due) return { cls: 'bg-volt', say: `${CHIP_NAME[due.chip]} ${g === gw ? 'now' : 'planned'}` };
    const r = radar.find((x) => x.gw === g);
    if (r)
      return {
        cls: 'bg-armband/60',
        say: r.dgw_teams.length ? 'clubs playing twice' : 'clubs without a match',
      };
    return { cls: g < gw ? 'bg-ink-100/15' : 'bg-ink-100/[0.07]', say: '' };
  };
  const items = Array.from({ length: 38 }, (_, i) => ({ g: i + 1, ...mark(i + 1) }));
  return (
    <div>
      <div className="flex gap-[2px] md:gap-1" aria-hidden>
        {items.map(({ g, cls, say }) => (
          <div key={g} className={`min-w-0 flex-1 ${g === 20 ? 'ml-1.5 md:ml-3' : ''}`} title={say ? `GW${g}: ${say}` : `GW${g}`}>
            <div className={`h-7 rounded-[2px] ${cls} ${g === gw ? 'ring-2 ring-ink-100' : ''}`} />
            <p className={`mt-1 text-center text-xs tabular-nums ${g === gw ? 'font-semibold text-ink-100' : 'text-ink-500'}`}>
              {g === gw || g === 1 || g === 38 || (g === 20 && Math.abs(gw - 20) > 2) ? g : ''}
            </p>
          </div>
        ))}
      </div>
      <p className="mt-2 text-sm text-ink-500">
        {items
          .filter((x) => x.say)
          .map((x) => `GW${x.g} ${x.say}`)
          .join(', ')}
        .
      </p>
    </div>
  );
}

function ChipRow({ chip }: { chip: ChipInfo }) {
  const play = chip.advice === 'play';
  return (
    <div className={`px-4 py-4 md:px-5 ${play ? 'bg-volt/10' : ''}`}>
      <h3 className="font-display text-2xl font-semibold leading-none text-ink-100">
        {CHIP_NAME[chip.chip] ?? chip.chip}
      </h3>
      {chip.say && chip.advice !== 'not_yet' && (
        <p className={`mt-1.5 text-[15px] leading-relaxed ${play ? 'font-semibold text-ink-100' : 'text-ink-300'}`}>
          {chip.say}
        </p>
      )}
      <p className="mt-1 max-w-prose text-sm leading-relaxed text-ink-500">{chip.guidance}</p>
    </div>
  );
}

export default function Chips() {
  const state = useJson<ChipsResponse>('chips.json');
  return (
    <div>
      <PageHeader
        title="Chips"
        subtitle="What to do with every chip you still hold. Each one is checked again at every update."
      />
      <DataGate state={state}>
        {(c) => {
          if (!c.configured) return <Empty title="No chips yet">{c.note}</Empty>;
          const left = c.chips.filter((x) => x.used_gw == null && x.advice);
          // one block per window: a chip is lost when its window closes
          const windows = [...new Set(left.map((x) => x.stop_gw))].sort((a, b) => a - b);
          return (
            <div className="flex flex-col gap-8">
              <Season chips={c.chips} radar={c.dgw_bgw_radar} gw={c.reference_gw} />
              {left.length === 0 && (
                <Empty title="No chips left to play">Every chip is used or its time has passed.</Empty>
              )}
              {windows.map((stop) => {
                const rows = left.filter((x) => x.stop_gw === stop);
                const waiting = rows.every((x) => x.advice === 'not_yet');
                return (
                  <section key={stop}>
                    <Heading>
                      {waiting
                        ? `GW${Math.min(...rows.map((x) => x.start_gw))} to GW${stop}`
                        : `Play by GW${stop} or lose it`}
                    </Heading>
                    <Card className="divide-y divide-line/60 overflow-hidden">
                      {rows.map((x) => (
                        <ChipRow key={x.chip_id} chip={x} />
                      ))}
                    </Card>
                  </section>
                );
              })}
              <section>
                <Heading note="Matches get moved during the season. A gameweek where clubs play twice, or not at all, is usually the best time for a chip.">
                  Double and blank gameweeks
                </Heading>
                {c.dgw_bgw_radar.length === 0 ? (
                  <p className="text-[15px] text-ink-300">None in the next 12 gameweeks so far.</p>
                ) : (
                  <Card className="divide-y divide-line/60">
                    {c.dgw_bgw_radar.map((r) => (
                      <div key={r.gw} className="flex gap-4 px-4 py-3 text-[15px]">
                        <span className="w-12 shrink-0 font-semibold text-ink-100">GW{r.gw}</span>
                        <div className="text-ink-300">
                          {r.dgw_teams.length > 0 && <p>Play twice: {r.dgw_teams.join(', ')}</p>}
                          {r.bgw_teams.length > 0 && <p>No match: {r.bgw_teams.join(', ')}</p>}
                        </div>
                      </div>
                    ))}
                  </Card>
                )}
              </section>
            </div>
          );
        }}
      </DataGate>
    </div>
  );
}
