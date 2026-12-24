import { useEffect, useState, type ReactNode } from "react";
import { Pitch } from "../components/Pitch";
import { formatDateTime, formatDay, formatMoney, roundName, span } from "../lib/format";
import type { AllData, SquadData } from "../types";

const SQUAD_FILE =
  "https://github.com/sarthak-sharma2003/fpl-ai-scout/edit/main/ucl/config/squad.txt";

function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(id);
  }, []);
  return now;
}

function Deadline({ squad }: { squad: SquadData }) {
  const now = useNow();
  if (!squad.deadline)
    return (
      <p>
        Do nothing yet. The matches have not been drawn, so everything here is a guess. UEFA sets the
        deadline after the draw.
      </p>
    );
  const left = new Date(squad.deadline).getTime() - now;
  if (left <= 0)
    return <p>The deadline has passed. The next matchday's plan arrives with the next update.</p>;
  return (
    <p>
      Deadline {formatDateTime(squad.deadline)}, in <b>{span(left)}</b>. {squad.wait}
    </p>
  );
}

/** While a matchday is being played transfers are locked, but players who have
 * not kicked off can still be changed until the next day's first match. */
function LiveNote({ subs }: { subs: NonNullable<SquadData["subs"]> }) {
  return (
    <p className="note">
      <b>Matchday {subs.matchday} is being played.</b> You can still change {formatDay(subs.gameday, "long")}
      's players until {formatDateTime(subs.deadline)}, with up to {subs.manualSubs} substitutions.
      Below is the plan for the next matchday.
    </p>
  );
}

/** One line of the team sheet: what it is about, what to do, why. */
function Row({ label, children, note }: { label: string; children: ReactNode; note?: ReactNode }) {
  return (
    <div className="sheet__row">
      <dt>{label}</dt>
      <dd className="sheet__do">{children}</dd>
      {note && <dd className="sheet__note">{note}</dd>}
    </div>
  );
}

function TeamSheet({ squad, unlimited }: { squad: SquadData; unlimited: boolean }) {
  const s = squad.squad!;
  const moves = s.moves;
  const playing = moves?.chip;
  const limitless = playing === "limitless";
  const swaps = moves?.sells ?? [];
  const captain = s.picks.find((p) => p.captain);
  const free = moves?.freeAvailable ?? 0;

  return (
    <dl className="sheet">
      <Row
        label="Chip"
        note={Object.entries(squad.chips ?? {}).map(([k, c]) => (
          <p key={k}>{c.say}</p>
        ))}
      >
        {playing ? `Play the ${playing[0].toUpperCase()}${playing.slice(1)}` : "None this matchday"}
      </Row>

      <Row
        label={squad.deadline ? "Transfers" : "Transfers, as a guess"}
        note={
          limitless
            ? "Pick the 15 shown here with the Limitless on. There is no budget, and your own squad comes back afterwards."
            : swaps.length === 0
              ? `Keep them. You have ${free} free.`
              : playing === "wildcard"
                ? "Every move is free with the Wildcard on."
                : unlimited
                  ? "Every move is free before this matchday."
                  : moves!.hits > 0
                    ? `This costs ${4 * moves!.hits} points, already counted.`
                    : "The team shown here already has them in."
        }
      >
        {swaps.length === 0 ? (
          "None"
        ) : (
          <ul className={swaps.length > 5 ? "moves moves--long" : "moves"}>
            {swaps.map((out, i) => (
              <li key={out.id}>
                <span className="out">{out.name}</span> <span className="arrow">→</span>{" "}
                {moves!.buys[i]?.name}
              </li>
            ))}
          </ul>
        )}
      </Row>

      <Row label="Captain">{captain?.name ?? "Not set"}</Row>

      <div className="totals">
        <span>
          <b>{Math.round(s.xiPoints + (captain?.points ?? 0))}</b> points expected
        </span>
        {s.bankAfter != null && !limitless && (
          <span>
            <b>{formatMoney(s.bankAfter)}</b> in the bank
          </span>
        )}
      </div>
    </dl>
  );
}

export function NowView({ data }: { data: AllData }) {
  const { squad, plan, fixtures, teams } = data;
  if (squad.seasonOver)
    return (
      <header className="head">
        <h1>Season over</h1>
        <p>There is nothing left to decide.</p>
      </header>
    );

  const short = new Map(teams.teams.map((t) => [t.id, t.short]));
  const opponents = new Map(
    (fixtures.matchdays.find((m) => m.matchday === squad.matchday)?.matches ?? []).flatMap((m) => [
      [m.home, `${short.get(m.away)} (H)`] as const,
      [m.away, `${short.get(m.home)} (A)`] as const,
    ]),
  );

  return (
    <div className="now">
      <section>
        <header className="head">
          <p className="head__round">Champions League, {roundName(squad.round, squad.matchday).toLowerCase()}</p>
          <h1>Matchday {squad.matchday}</h1>
          <Deadline squad={squad} />
        </header>
        {squad.subs && <LiveNote subs={squad.subs} />}
        {squad.planNote && <p className="note">Something is off with this plan: {squad.planNote}.</p>}
        {squad.squad && (
          <TeamSheet squad={squad} unlimited={plan.actions[0]?.unlimited ?? false} />
        )}
      </section>

      {squad.squad ? (
        <section>
          <Pitch picks={squad.squad.picks} opponents={opponents} clubs={short} />
          {squad.checklist.length > 0 && (
            <>
              <h2>During the matchday</h2>
              <ol className="steps">
                {squad.checklist.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ol>
            </>
          )}
          <p className="assumes">
            UEFA does not let this site read your team, so it assumes you made every move it advised
            before. If you did something else, <a href={SQUAD_FILE}>change the squad file</a>.
          </p>
        </section>
      ) : (
        <p className="failed" role="alert">
          The last update could not pick a team. The next one will try again.
        </p>
      )}
    </div>
  );
}
