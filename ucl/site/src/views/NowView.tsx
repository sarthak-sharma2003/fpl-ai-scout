import { useEffect, useState } from "react";
import { headline } from "../../../../site/src/lib/headline";
import { LineUp } from "../components/LineUp";
import { Cut, Shout } from "../components/ui";
import { formatDateTime, formatDay, formatMoney, roundName, span, surname } from "../lib/format";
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

function Deadline({ at }: { at: string }) {
  const left = new Date(at).getTime() - useNow();
  if (left <= 0)
    return <p>The deadline has passed. The next matchday's plan arrives with the next update.</p>;
  return (
    <p>
      Deadline {formatDateTime(at)}. You have <b>{span(left)}</b>.
    </p>
  );
}

/** While a matchday is being played transfers are locked, but players who have
 * not kicked off can still be changed until the next day's first match. */
function LiveNote({ subs }: { subs: NonNullable<SquadData["subs"]> }) {
  return (
    <p className="live">
      <b>Matchday {subs.matchday} is being played.</b> You can still change {formatDay(subs.gameday, "long")}
      's players until {formatDateTime(subs.deadline)}, with up to {subs.manualSubs} substitutions.
      Below is the plan for the next matchday.
    </p>
  );
}

/** Under the headline: what every chip and transfer is for. */
function Why({ squad, unlimited }: { squad: SquadData; unlimited: boolean }) {
  const moves = squad.squad?.moves;
  const playing = moves?.chip;
  const swaps = moves?.sells ?? [];
  const chips = Object.entries(squad.chips ?? {});
  const say = (chip: string) => squad.chips?.[chip]?.say.replace(/^\w+\. /, "");
  return (
    <>
      {!squad.deadline && (
        <p>
          The matches have not been drawn, so everything here is a guess. UEFA sets the deadline after
          the draw.
        </p>
      )}
      {playing && <p>{say(playing) || "Play it this matchday."}</p>}
      {playing === "limitless" ? (
        <p className="small">
          Pick the 15 shown here. There is no budget, and your own squad comes back afterwards.
        </p>
      ) : swaps.length === 0 ? (
        <p>
          <strong>Keep your transfers.</strong> You have {moves?.freeAvailable ?? 0} free.
        </p>
      ) : (
        <p className={playing ? "small" : undefined}>
          {swaps.length === 1 && <strong>{surname(swaps[0].name)} goes out. </strong>}
          {playing === "wildcard" || unlimited
            ? "Every transfer is free this matchday."
            : moves!.hits > 0
              ? `This costs ${4 * moves!.hits} points, already counted.`
              : ""}{" "}
          The team below already has the {swaps.length === 1 ? "change" : "changes"} in.
        </p>
      )}
      {chips
        .filter(([chip]) => chip !== playing)
        .map(([chip, c]) => (
          <p key={chip} className="small">
            {c.say}
          </p>
        ))}
    </>
  );
}

export function NowView({ data }: { data: AllData }) {
  const { squad, plan, fixtures, teams } = data;
  if (squad.seasonOver)
    return (
      <section className="hero">
        <Shout lines={headline({ over: true, ins: [] })} />
        <div className="hero__why">
          <p>There is nothing left to decide.</p>
        </div>
      </section>
    );

  const short = new Map(teams.teams.map((t) => [t.id, t.short]));
  const opponents = new Map(
    (fixtures.matchdays.find((m) => m.matchday === squad.matchday)?.matches ?? []).flatMap((m) => [
      [m.home, `${short.get(m.away)} (H)`] as const,
      [m.away, `${short.get(m.home)} (A)`] as const,
    ]),
  );
  const s = squad.squad;
  const captain = s?.picks.find((p) => p.captain);
  const chip = s?.moves?.chip;
  const buys = s?.moves?.buys ?? [];
  const sells = s?.moves?.sells ?? [];
  // the headline and the photo are about the same player
  const star = !chip && squad.deadline && buys.length === 1 ? buys[0] : captain;

  return (
    <>
      {squad.subs && <LiveNote subs={squad.subs} />}
      {squad.planNote && <p className="live">Something is off with this plan: {squad.planNote}.</p>}
      <section className="hero">
        <Shout
          lines={
            !s
              ? ["Matchday ", `${squad.matchday}`]
              : squad.deadline
                ? headline({ chip, ins: buys.map((p) => surname(p.name)) })
                : ["Do nothing ", "yet"]
          }
        />
        {star && <Cut key={star.id} id={star.id} />}
        <div className="hero__why">
          {s && <Why squad={squad} unlimited={plan.actions[0]?.unlimited ?? false} />}
        </div>
        <div className="hero__who">
          {captain && <h2>{surname(captain.name)} is captain</h2>}
          {squad.deadline && <Deadline at={squad.deadline} />}
          {squad.wait && <p>{squad.wait}</p>}
        </div>
      </section>

      {!s ? (
        <p className="failed" role="alert">
          The last update could not pick a team. The next one will try again.
        </p>
      ) : (
        <>
          {sells.length > (chip ? 0 : 1) && (
            <section className="swaps">
              <h2>Who comes in</h2>
              <ul>
                {sells.map((out, i) => (
                  <li key={out.id}>
                    <b>{buys[i] && surname(buys[i].name)}</b>for {surname(out.name)}
                  </li>
                ))}
              </ul>
            </section>
          )}
          <section className="team">
            <header>
              <h2>Matchday {squad.matchday} team</h2>
              <p>
                {roundName(squad.round, squad.matchday)}. We expect{" "}
                {Math.round(s.xiPoints + (captain?.points ?? 0))} points.
                {s.bankAfter != null && chip !== "limitless" && ` ${formatMoney(s.bankAfter)} in the bank.`}
              </p>
            </header>
            <LineUp picks={s.picks} opponents={opponents} clubs={short} />
          </section>
          <section className="page">
            {squad.checklist.length > 0 && (
              <>
                <h2>During the matchday</h2>
                <ul className="tips">
                  {squad.checklist.map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              </>
            )}
            <p className="note">
              UEFA does not let this site read your team, so it assumes you made every move it advised
              before. If you did something else, <a href={SQUAD_FILE}>change the squad file</a>.
            </p>
          </section>
        </>
      )}
    </>
  );
}
