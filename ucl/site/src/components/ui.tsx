import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { fit } from "../../../../site/src/lib/fit";

/** The name of the page, wall to wall. `lines` is where a phone may break it. */
export function Shout({ lines }: { lines: string[] }) {
  const ref = useRef<HTMLHeadingElement>(null);
  const text = lines.join("");
  useLayoutEffect(() => fit(ref.current!), [text]);
  return (
    <h1 ref={ref} className="shout">
      {lines.map((line) => (
        <span key={line}>{line}</span>
      ))}
    </h1>
  );
}

/** Every page but the first: its name, one line on what it is for, the rest. */
export function Page({ title, lead, children }: { title: string; lead: ReactNode; children: ReactNode }) {
  return (
    <div className="page">
      <Shout lines={[title]} />
      <p className="lead">{lead}</p>
      {children}
    </div>
  );
}

/** UEFA's own posed photo, by the same id we use, named by the year the season
 * ends. A few players only have last season's; without either there is an
 * outline. Photos are linked, not copied. */
const PHOTO_YEARS = [2027, 2026];

export function Cut({ id }: { id: number }) {
  const [failed, setFailed] = useState(0);
  const year = PHOTO_YEARS[failed];
  if (!year)
    return (
      <svg className="cut cut--none" viewBox="0 0 100 100" aria-hidden="true">
        <path d="M50 4c12 0 18 9 17 21-1 9-4 15-8 18v7c18 4 32 8 36 50H5c4-42 18-46 36-50v-7c-4-3-7-9-8-18C32 13 38 4 50 4Z" />
      </svg>
    );
  return (
    <img
      className="cut"
      src={`https://img.uefa.com/imgml/TP/players/1/${year}/cutoff/${id}.webp`}
      alt=""
      onError={() => setFailed(failed + 1)}
    />
  );
}
