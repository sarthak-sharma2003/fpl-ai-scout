"""Pydantic models for the FPL API payloads, holding only the fields we read.

A field listed here is one the app cannot work without, so if FPL renames or
drops it the refresh fails loudly. Everything else FPL sends is ignored. Do not
add a field nothing reads: on 2026-10-20 FPL sent an empty `transfers_made`,
which no code used, and the site went three days without an update.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

# bootstrap-static/


class Chip(BaseModel):
    id: int
    name: str
    number: int
    start_event: int
    stop_event: int
    chip_type: str


class Team(BaseModel):
    id: int
    code: int
    name: str
    short_name: str
    strength: int | None = None  # null since 2026-27, see live_gw._team_strength
    strength_overall_home: int | None = None
    strength_overall_away: int | None = None
    strength_attack_home: int | None = None
    strength_attack_away: int | None = None
    strength_defence_home: int | None = None
    strength_defence_away: int | None = None


class Event(BaseModel):
    id: int
    deadline_time: datetime
    average_entry_score: int | None = None
    finished: bool
    is_next: bool


class Element(BaseModel):
    """A player."""

    id: int
    code: int
    first_name: str
    second_name: str
    web_name: str
    team: int
    element_type: int
    now_cost: int
    cost_change_start: int
    status: str
    news: str | None = ""
    chance_of_playing_next_round: int | None = None
    ep_next: str | None = None
    penalties_order: int | None = None


class BootstrapStatic(BaseModel):
    chips: list[Chip]
    events: list[Event]
    teams: list[Team]
    elements: list[Element]


# fixtures/


class Fixture(BaseModel):
    id: int
    event: int | None = None
    kickoff_time: datetime | None = None
    finished: bool
    finished_provisional: bool
    team_h: int
    team_a: int
    team_h_score: int | None = None
    team_a_score: int | None = None
    team_h_difficulty: int
    team_a_difficulty: int


# element-summary/{id}/


class ElementSummaryHistory(BaseModel):
    """One row per match played by this player, current season."""

    element: int
    fixture: int
    opponent_team: int
    round: int
    was_home: bool
    kickoff_time: datetime
    total_points: int
    minutes: int
    starts: int
    goals_scored: int
    assists: int
    clean_sheets: int
    goals_conceded: int
    own_goals: int
    penalties_saved: int
    penalties_missed: int
    yellow_cards: int
    red_cards: int
    saves: int
    bonus: int
    bps: int
    influence: str
    creativity: str
    threat: str
    ict_index: str
    expected_goals: str
    expected_assists: str
    expected_goal_involvements: str
    expected_goals_conceded: str
    defensive_contribution: int
    clearances_blocks_interceptions: int
    recoveries: int
    tackles: int
    value: int
    selected: int
    transfers_balance: int
    transfers_in: int
    transfers_out: int


class ElementSummary(BaseModel):
    history: list[ElementSummaryHistory]


# entry/{id}/ and below


class Entry(BaseModel):
    id: int
    name: str
    current_event: int | None = None


class EntryHistoryCurrent(BaseModel):
    event: int
    points: int
    total_points: int
    bank: int
    value: int
    event_transfers: int
    event_transfers_cost: int
    points_on_bench: int


class EntryHistoryChip(BaseModel):
    name: str
    event: int


class EntryHistory(BaseModel):
    current: list[EntryHistoryCurrent]
    chips: list[EntryHistoryChip]


class Pick(BaseModel):
    element: int
    position: int
    multiplier: int
    is_captain: bool
    is_vice_captain: bool


class EntryPicks(BaseModel):
    entry_history: EntryHistoryCurrent
    picks: list[Pick]


class Transfer(BaseModel):
    element_in: int
    element_in_cost: int
    element_out: int
    element_out_cost: int
    event: int
    time: datetime


# leagues-classic/{id}/standings/


class LeagueInfo(BaseModel):
    name: str


class LeagueStandingRow(BaseModel):
    entry: int
    entry_name: str
    player_name: str
    rank: int
    last_rank: int
    total: int
    event_total: int


class LeagueStandingsPage(BaseModel):
    results: list[LeagueStandingRow]


class LeagueStandings(BaseModel):
    league: LeagueInfo
    standings: LeagueStandingsPage
