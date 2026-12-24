import { useEffect, useState } from "react";

const VIEWS = ["now", "plan", "players", "teams"] as const;
export type View = (typeof VIEWS)[number];

function readHash(): View {
  const h = window.location.hash.replace(/^#\/?/, "");
  return VIEWS.find((v) => v === h) ?? "now";
}

/** The page is the URL hash, so links, back and reload all work without a router. */
export function useHashRoute(): View {
  const [view, setView] = useState<View>(readHash);
  useEffect(() => {
    const onChange = () => {
      setView(readHash());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return view;
}
