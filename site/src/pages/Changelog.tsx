import type { Meta } from '../types';
import { useJson } from '../lib/useJson';
import { PageHeader } from '../components/Layout';
import { Card, DataGate } from '../components/ui';

/** What is actually live: the commit this build came from and the last real
 * changes, straight from git at deploy time. If a change is not listed here,
 * it has not shipped. */
export default function Changelog() {
  const state = useJson<Meta>('meta.json');
  return (
    <div>
      <PageHeader
        title="What changed"
        subtitle="Every change to this site, newest first."
      />
      <DataGate state={state}>
        {(meta) => (
          <Card className="divide-y divide-line/60">
            <p className="px-4 py-3 text-xs text-ink-500">
              Data from {new Date(meta.generated_at).toLocaleString()}, version {meta.commit ?? 'unknown'}
            </p>
            {meta.changelog.map((c) => (
              <div key={c.sha} className="flex gap-4 px-4 py-2.5">
                <span className="w-20 shrink-0 text-xs text-ink-500">
                  {new Date(c.date).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}
                </span>
                <span className="text-sm text-ink-100">{c.subject}</span>
                <span className="ml-auto shrink-0 text-xs text-ink-500">{c.sha}</span>
              </div>
            ))}
          </Card>
        )}
      </DataGate>
    </div>
  );
}
