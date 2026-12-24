import { useEffect, useState } from "react";
import type { AllData, HistoryMatch } from "../types";

const FILES = ["meta", "squad", "plan", "players", "fixtures", "teams"] as const;

export type DataState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; data: AllData };

async function load(name: string): Promise<unknown> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/${name}.json`);
  if (!res.ok) throw new Error(`${name}.json: HTTP ${res.status}`);
  return res.json();
}

type History = Record<number, HistoryMatch[]>;
let history: Promise<History> | undefined;

/** Every player's matches, by player id: fetched on the first tap, then kept. */
export function loadHistory(): Promise<History> {
  history ??= load("history").then(
    (all) => all as History,
    (e: unknown) => {
      history = undefined; // so the next tap tries again
      throw e;
    },
  );
  return history;
}

/** The JSON files every page needs, fetched once. */
export function useAllData(): DataState {
  const [state, setState] = useState<DataState>({ status: "loading" });
  useEffect(() => {
    Promise.all(FILES.map(load)).then(
      (parts) =>
        setState({
          status: "ready",
          data: Object.fromEntries(FILES.map((f, i) => [f, parts[i]])) as unknown as AllData,
        }),
      (e: unknown) =>
        setState({ status: "error", message: e instanceof Error ? e.message : String(e) }),
    );
  }, []);
  return state;
}
