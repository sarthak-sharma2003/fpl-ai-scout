/** The words wall to wall across the top: this week's one decision, split where
 * a phone breaks the line. Both sites use it. */
export function headline({
  over,
  chip,
  ins,
}: {
  over?: boolean;
  chip?: string | null;
  /** the players to bring in */
  ins: string[];
}): string[] {
  if (over) return ['Season ', 'over'];
  if (chip) return CHIP[chip] ?? [chip];
  if (ins.length === 0) return ['No ', 'transfers'];
  if (ins.length === 1) return [`${ins[0]} `, 'in'];
  return [`${ins.length} `, 'transfers'];
}

const CHIP: Record<string, string[]> = {
  wildcard: ['Wild', 'card'],
  freehit: ['Free ', 'Hit'],
  bboost: ['Bench ', 'Boost'],
  '3xc': ['Triple ', 'Captain'],
  limitless: ['Limit', 'less'],
};
