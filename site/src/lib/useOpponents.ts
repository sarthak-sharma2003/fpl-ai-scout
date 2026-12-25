import type { FixturesResponse } from '../types';
import { useJson } from './useJson';

/** A club's matches in a gameweek as "BOU (H)": two in a double, "No match" in
 * a blank, and the club itself while the fixtures are not there. */
export function useOpponents(gw: number | undefined): (team: string | null) => string {
  const fixtures = useJson<FixturesResponse>('fixtures.json');
  return (team) => {
    const club =
      fixtures.status === 'ready' && gw != null
        ? fixtures.data.teams.find((t) => t.short_name === team)
        : undefined;
    if (!club) return team ?? '';
    const played = club.ticker.filter((t) => t.gw === gw && t.opponent);
    return played.map((t) => `${t.opponent} (${t.was_home ? 'H' : 'A'})`).join(' ') || 'No match';
  };
}
