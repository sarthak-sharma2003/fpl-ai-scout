const HOUR = 3_600_000;

/** "1 day 22 hours", "3 hours 20 minutes", "12 minutes" */
export function span(ms: number): string {
  const d = Math.floor(ms / (24 * HOUR));
  const h = Math.floor((ms % (24 * HOUR)) / HOUR);
  const m = Math.floor((ms % HOUR) / 60_000);
  const n = (v: number, unit: string) => (v ? `${v} ${unit}${v === 1 ? "" : "s"}` : "");
  const parts = d ? [n(d, "day"), n(h, "hour")] : h ? [n(h, "hour"), n(m, "minute")] : [n(m || 1, "minute")];
  return parts.filter(Boolean).join(" ");
}

/** "Tuesday, 19 Jan, 17:45" in the reader's own time zone and locale */
export const formatDateTime = (iso: string): string =>
  new Date(iso).toLocaleString([], {
    weekday: "long",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });

/** A match day such as "2027-01-19" as "Tue"; a player with no match has none. */
export const formatDay = (day: string | null, weekday: "short" | "long" = "short"): string =>
  day ? new Date(`${day}T12:00:00`).toLocaleDateString([], { weekday }) : "";

export const formatMoney = (v: number): string => `€${v.toFixed(1)}m`;

const ROUND: Record<string, string> = {
  league: "League phase",
  playoff: "Play-offs",
  r16: "Round of 16",
  qf: "Quarter-finals",
  sf: "Semi-finals",
  final: "Final",
};

/** "League phase", "Play-offs, first leg", "Final" */
export function roundName(round: string, matchday: number): string {
  const name = ROUND[round] ?? round;
  if (round === "league" || round === "final") return name;
  return `${name}, ${matchday % 2 ? "first" : "second"} leg`;
}

/** "K. Mbappé" as "Mbappé"; a full first name stays */
export const surname = (name: string): string => name.replace(/^\S\. /, "");
