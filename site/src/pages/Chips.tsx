import { CHIP_NAME, DataGate, Empty, Page } from '../components/ui';
import { useJson } from '../lib/useJson';
import type { ChipInfo, ChipsResponse, RadarEntry } from '../types';

/** The season, one bar a gameweek: chips already used, the ones planned, and
 * the gameweeks where clubs play twice or not at all. */
function Season({ chips, radar, gw }: { chips: ChipInfo[]; radar: RadarEntry[]; gw: number }) {
  const mark = (g: number) => {
    const used = chips.find((c) => c.used_gw === g);
    if (used) return { cls: 'used', say: `${CHIP_NAME[used.chip]} used` };
    const due = chips.find(
      (c) => (c.advice === 'play' && g === gw) || (c.advice === 'planned' && c.planned_gw === g),
    );
    if (due) return { cls: 'due', say: `${CHIP_NAME[due.chip]} ${g === gw ? 'now' : 'planned'}` };
    const r = radar.find((x) => x.gw === g);
    if (r) return { cls: 'odd', say: r.dgw_teams.length ? 'clubs playing twice' : 'clubs without a match' };
    return { cls: g < gw ? 'past' : '', say: '' };
  };
  const weeks = Array.from({ length: 38 }, (_, i) => ({ g: i + 1, ...mark(i + 1) }));
  return (
    <div className="season">
      <ol aria-hidden>
        {weeks.map(({ g, cls, say }) => (
          <li key={g} className={`${cls} ${g === gw ? 'now' : ''}`} title={say ? `GW${g}: ${say}` : `GW${g}`}>
            {g}
          </li>
        ))}
      </ol>
      <p className="note">
        {weeks
          .filter((x) => x.say)
          .map((x) => `GW${x.g} ${x.say}`)
          .join(', ')}
        .
      </p>
    </div>
  );
}

function Chip({ chip }: { chip: ChipInfo }) {
  const play = chip.advice === 'play';
  return (
    <li className={play ? 'chip chip--play' : 'chip'}>
      <h3>{CHIP_NAME[chip.chip] ?? chip.chip}</h3>
      <div>
        {chip.say && chip.advice !== 'not_yet' && <p className="chip__say">{chip.say}</p>}
        <p>{chip.guidance}</p>
      </div>
    </li>
  );
}

export default function Chips() {
  const state = useJson<ChipsResponse>('chips.json');
  return (
    <Page title="Chips" lead="What to do with every chip you still hold, checked again at every update.">
      <DataGate state={state}>
        {(c) => {
          if (!c.configured) return <Empty title="No chips yet">{c.note}</Empty>;
          const left = c.chips.filter((x) => x.used_gw == null && x.advice);
          // one block per window: a chip is lost when its window closes
          const windows = [...new Set(left.map((x) => x.stop_gw))].sort((a, b) => a - b);
          return (
            <>
              <Season chips={c.chips} radar={c.dgw_bgw_radar} gw={c.reference_gw} />
              {left.length === 0 && (
                <Empty title="No chips left">Every chip is used or its time has passed.</Empty>
              )}
              {windows.map((stop) => {
                const rows = left.filter((x) => x.stop_gw === stop);
                const waiting = rows.every((x) => x.advice === 'not_yet');
                return (
                  <section key={stop} className="part">
                    <h2>
                      {waiting
                        ? `GW${Math.min(...rows.map((x) => x.start_gw))} to GW${stop}`
                        : `Play by GW${stop} or lose it`}
                    </h2>
                    <ul>
                      {rows.map((x) => (
                        <Chip key={x.chip_id} chip={x} />
                      ))}
                    </ul>
                  </section>
                );
              })}
              <section className="part">
                <h2>Doubles and blanks</h2>
                <p className="note">
                  Matches get moved during the season. A gameweek where clubs play twice, or not at all,
                  is usually the best time for a chip.
                </p>
                {c.dgw_bgw_radar.length === 0 ? (
                  <p className="note">None in the next 12 gameweeks so far.</p>
                ) : (
                  <ul>
                    {c.dgw_bgw_radar.map((r) => (
                      <li key={r.gw} className="chip">
                        <h3>GW{r.gw}</h3>
                        <div>
                          {r.dgw_teams.length > 0 && <p>Play twice: {r.dgw_teams.join(', ')}</p>}
                          {r.bgw_teams.length > 0 && <p>No match: {r.bgw_teams.join(', ')}</p>}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </>
          );
        }}
      </DataGate>
    </Page>
  );
}
