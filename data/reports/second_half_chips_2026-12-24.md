# Second-half chips, 24 December 2026

Question: can the second set of chips (GW20 to 38) be played in better weeks than the live planner picks?

Answer: nothing tried passed the test written beforehand, so the live rules stay. The closest idea was a
Wildcard the week before a big double gameweek with the Bench Boost in it.

## How it was measured

- Replays of 2022-23 to 2025-26 on the live app's own forecasts, two model seeds and five starting squads each: 40 paths. The first half keeps the live chips, and every path then splits at GW20.
- Each chip was played alone in every week from GW20, on the same path, against playing no chip. Free Hit is that week's gain only. The Wildcard is its gain to the end of the season.
- The forecasts come from before the team goals fix of the same day. Both sides of every comparison use the same ones.
- Pass mark, set before any result: at least 1 point a week over the 19 weeks, ahead in three of four seasons, and not beaten by a fixed calendar.
- Errors below are from the four season results, so they are wide.

## The live planner works

| Second-half chips, points per half | 2022-23 | 2023-24 | 2024-25 | 2025-26 | Mean | Error |
|---|---|---|---|---|---|---|
| Live planner over no chips | 36 | 4 | 73 | 57 | +42 | 15 |
| Fixed calendar over no chips, weeks chosen from the other three seasons | -8 | 31 | 35 | -2 | +14 | |
| Live planner over the calendar | +44 | -28 | +38 | +59 | +28 | 19 |

| Chip | Live week | Average week |
|---|---|---|
| Free Hit | 15.6 | 8.5 |
| Triple Captain | 14.6 | 7.3 |
| Bench Boost | 6.6 | 6.6 |
| Wildcard | 4.8 | 2.7 |

Only the Triple Captain's edge is clearly larger than its error (+7.2, error 2.8).

## What was tried

| Idea | Gain a week over the live rule | Verdict |
|---|---|---|
| Wildcard in one better week, chosen from the other seasons | 0.03 | No |
| Wildcard one week before the Bench Boost, building a bench for it | -0.15, error 1.4 | No |
| Wildcard the week before a double, Bench Boost in it, when at least N clubs play twice. N chosen from the other seasons | -0.47, error 1.6, ahead in 2 seasons | No |
| Bench Boost week whose own transfers count the bench in full | -0.05 | No |
| Higher Wildcard bar (now 4). Best of seven bars, picked with hindsight | 0.43 | No |

None was sent to the final test on fresh forecasts.

## Doubles, in detail

Gain over the live Wildcard and Bench Boost, in points per half. These add up single chips and ignore clashes with
the Free Hit and Triple Captain, which are common in 2023-24 and 2025-26.

| Rule | 2022-23 | 2023-24 | 2024-25 | 2025-26 | A week | Error |
|---|---|---|---|---|---|---|
| The biggest double, known only with hindsight | -35 | +92 | +7 | +16 | +1.07 | 1.4 |
| First double of 2 or more clubs | +24 | +61 | -78 | +14 | +0.28 | 1.6 |
| First double of 3 or 4 or more | -29 | +61 | +7 | +16 | +0.72 | 1.0 |
| First double of 5 or 6 or more | -35 | +92 | 0 | +16 | +0.97 | 1.4 |

A 0 means the rule never fires that season and the live chips stay.

The averages lean on 2023-24, and the best N changes with the season left out. This is not proof that doubles do not
matter. Four seasons are too few to tell.

## Worth knowing

- The app overrates the second Wildcard. It forecasts +9.3 and gets +2.8. The real gain in one path swings by 40 points either way.
- The Free Hit does not crowd out the other chips. In its week a Triple Captain would score 6.5 less than in its own live week (error 2.4), and a Bench Boost 2.6 less (error 2.6).
- 2023-24 is the one season where the live planner gained almost nothing. Its GW20 Wildcard cost 18 points there.
- Not tested: whether a full Free Hit rebuild beats two or three swaps. It was +0.5 a week, error 1.0, in the earlier test.

## Fresh baseline

The live app replayed again after the team goals fix, all chips, four seeds and five squads. Runs 51536206636 and 51536210692.

| Points a week | 2022-23 | 2023-24 | 2024-25 | 2025-26 | Mean |
|---|---|---|---|---|---|
| Over the average manager, new fit | +1.6 | +7.8 | +13.3 | +4.7 | +6.9 |
| Over the average manager, old fit | +2.7 | +6.6 | +11.2 | +6.8 | +6.8 |
| Change | -1.1 | +1.3 | +2.1 | -2.1 | 0.0 |

Only the team goals fit differs between the two (8409b7b3 against b2ac670a). It moves single forecasts, by up to 0.65
points, in no expected direction. So the change row shows what a change with no real value can do to a replay.

- Measured from the four season changes, the error of the mean is about 1.0 a week.
- Worked out from the spread between seeds alone (about 1.5 a week for one seed in one season), it would be about 0.5.
- The truth is somewhere in that range, and the +1 pass mark is at the top of it. A single season ahead says little.
