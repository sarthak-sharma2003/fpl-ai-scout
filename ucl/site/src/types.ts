// Mirrors the data contract emitted by src/uclscout (see site/public/data/*.json).
// The frontend only reads this shape — it never re-derives projections.

export type Position = "GK" | "DEF" | "MID" | "FWD";

export interface Meta {
  generatedAt: string;
  matchday: number;
  /** null until UEFA lists the round, which it does once it is drawn */
  deadline: string | null;
  /** the final has kicked off: no plan and no squad left to show */
  seasonOver: boolean;
  /** league | playoff | r16 | qf | sf | final */
  round: string;
  checklist: string[];
  /** why not to make the moves yet; empty in the last hours before a deadline */
  wait?: string;
  /** Set while an earlier matchday is under way: transfers are locked, but
   * players who have not kicked off yet can still be subbed / armbanded until
   * `deadline` (the next gameday's first kick-off). */
  subs?: { matchday: number; deadline: string; gameday: string; manualSubs: number } | null;
}

export interface Player {
  id: number;
  name: string;
  pos: Position;
  team: string;
  teamId: number;
  value: number;
  points: number;
  minutes: number;
  /** false: guessed, because the player has no matches for this club here */
  minutesTrusted: boolean;
  owned: number;
  recoveriesPer90: number | null;
  /** null when the club has no match this matchday */
  day: string | null;
  priorPoints: number;
}

export interface SquadPick extends Player {
  starting: boolean;
  captain: boolean;
}

/** One chip's verdict on every run; "Keep it" is an answer too. */
export interface ChipCheck {
  say: string;
}

export interface SquadData extends Meta {
  /** every chip, checked on every run (pipeline.build_plan) */
  chips?: Record<string, ChipCheck>;
  /** set when the planner had to cut a corner, e.g. a squad file short of 15 */
  planNote?: string;
  squad: {
    xiPoints: number;
    picks: SquadPick[];
    bankAfter?: number | null;
    /** the moves to make before this deadline from the squad on file */
    moves?: {
      buys: Player[];
      sells: Player[];
      hits: number;
      chip: string | null;
      freeAvailable: number;
    };
  } | null;
}

export interface PlanAction {
  matchday: number;
  round: string;
  /** projected before the knockout draw: P(club still in) x a generic opponent */
  generic?: boolean;
  /** a free rebuild (MD9, MD11): every transfer is free */
  unlimited?: boolean;
  chip: string | null;
  freeAvailable: number;
  hits: number;
  projected: number;
  captain: Player | null;
  buys: Player[];
  sells: Player[];
}

export interface PlanData extends Meta {
  actions: PlanAction[];
}

export interface PlayersData extends Meta {
  players: Player[];
}

export interface Team {
  id: number;
  short: string;
  name: string;
  eliminated: boolean;
  elo: number;
  /** chance of reaching each knockout round */
  pAlive: Partial<Record<"r16" | "qf" | "sf" | "final", number>> | null;
}

export interface TeamsData extends Meta {
  teams: Team[];
}

export interface FixtureMatch {
  home: number;
  away: number;
}

export interface FixtureMatchday {
  matchday: number;
  matches: FixtureMatch[];
}

export interface FixturesData extends Meta {
  matchdays: FixtureMatchday[];
}

/** One club match of a player this season; 0 minutes when they missed it. */
export interface HistoryMatch {
  md: number;
  opp: number;
  home: boolean;
  min: number;
  pts: number;
  g: number;
  a: number;
  cs: boolean;
  rec: number;
}

export interface AllData {
  meta: Meta;
  squad: SquadData;
  plan: PlanData;
  players: PlayersData;
  teams: TeamsData;
  fixtures: FixturesData;
}
