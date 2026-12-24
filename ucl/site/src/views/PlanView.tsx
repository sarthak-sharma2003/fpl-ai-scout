import { roundName } from "../lib/format";
import type { PlanAction, PlanData } from "../types";

function what(a: PlanAction): string {
  if (a.chip) return `Play the ${a.chip[0].toUpperCase()}${a.chip.slice(1)}`;
  if (a.unlimited) return a.buys.length ? `Rebuild, ${a.buys.length} changes` : "No transfers";
  if (a.buys.length === 0) return "No transfers";
  return `${a.buys.length} transfer${a.buys.length === 1 ? "" : "s"}`;
}

function why(a: PlanAction): string {
  if (a.chip === "limitless") return "One matchday only, with no budget. Your own squad comes back after it.";
  if (a.unlimited) return "Every transfer is free before this matchday.";
  if (a.buys.length === 0) return `${a.freeAvailable} free, saved for later.`;
  const swaps = a.sells.map((s, i) => `${s.name} → ${a.buys[i]?.name}`).join(", ");
  return a.hits ? `${swaps}. Costs ${4 * a.hits} points.` : `${swaps}.`;
}

export function PlanView({ plan }: { plan: PlanData }) {
  const guess = plan.actions.findIndex((a) => a.generic);
  return (
    <div>
      <header className="head">
        <h1>Plan</h1>
        <p>
          {plan.seasonOver
            ? "The season is over."
            : "What to do on each matchday to the final, made again on every update."}
        </p>
      </header>
      <ol className="plan">
        {plan.actions.map((a, i) => (
          <li key={a.matchday} className={a.generic ? "plan__item plan__item--guess" : "plan__item"}>
            {i === guess && (
              <p className="plan__divider">
                From here on the matches are not drawn, so this is a guess. Do not act on it.
              </p>
            )}
            <div className="plan__md">
              <b>{a.matchday}</b>
              <span>{roundName(a.round, a.matchday)}</span>
            </div>
            <div className="plan__do">
              <p className="plan__what">{what(a)}</p>
              <p>{why(a)}</p>
              {a.captain && <p>Captain {a.captain.name}</p>}
            </div>
            <div className="plan__points">
              <b>{a.projected.toFixed(0)}</b> points
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}
