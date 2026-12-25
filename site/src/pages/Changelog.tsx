import { DataGate, Page } from '../components/ui';
import { useJson } from '../lib/useJson';
import type { Meta } from '../types';

/** What is actually live: the commit this build came from and the last real
 * changes, straight from git at deploy time. If a change is not listed here,
 * it has not shipped. */
export default function Changelog() {
  const state = useJson<Meta>('meta.json');
  return (
    <Page title="What changed" lead="Every change to this site, newest first.">
      <DataGate state={state}>
        {(meta) => (
          <>
            <table className="table table--plain changes">
              <tbody>
                {meta.changelog.map((c) => (
                  <tr key={c.sha}>
                    <td>{new Date(c.date).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}</td>
                    <td>{c.subject}</td>
                    <td className="hide-phone">{c.sha}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="note">
              Data from {new Date(meta.generated_at).toLocaleString()}, version {meta.commit ?? 'unknown'}.
            </p>
          </>
        )}
      </DataGate>
    </Page>
  );
}
