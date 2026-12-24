# Extra data, 24 December 2026

Question: does the app gain points from fresher team news, from what other managers own, or from minutes in cups and
Europe?

Answer: no. Each rule was written before its numbers were seen, and all three fail. Nothing shipped.

## Fresher predicted line-ups

The app reads RotoWire's predicted line-ups. GitHub starts the scheduled runs 2 to 8 hours late, so the last one before
a Saturday 11:00 UTC deadline is about 02:00. The test asks what a file fetched one hour before the deadline is worth.
Same squad each week, live transfers, line-up, captain and automatic substitutions. Three model seeds, five squads, no
chips. It needed +0.3 points a week.

| Season | Weeks | Weeks with a newer file | Gain a week | Error |
|---|---|---|---|---|
| 2025-26, GW5 to 38 | 34 | 28 | +0.08 | 0.11 |
| 2026-27, GW2 to 16 | 15 | 10 | 0.00 | 0.00 |
| Both | 49 | 38 | +0.06 | 0.08 |

- The newer file changed the eleven in 4% of team-weeks, and never the captain or the transfers.
- The file itself hardly improves. 84.6% of its predicted starters started when read 12 hours out and 85.2% at the
  deadline in 2025-26, 85.7% and 85.8% in 2026-27.
- FPL's injury flags: from our last run to 3 to 6 hours before the deadline, the average team has 0.02 to 0.05 players
  whose flag gets worse. The final hours are not measured.
- Approximated: points were scaled by expected minutes instead of rerun through the points model.
- Same approximation, not acted on: the whole line-up file is worth +0.14 a week (error 0.14).

## Ownership

Share of managers who own a player, known in time (7 to 9 hours before the deadline it matches the recorded figure,
correlation 0.999). Regular starters, 2022-23 to 2026-27, against the live forecast.

- First half of the rule, passed: with the forecast and position held fixed, ownership adds points in five of five
  seasons, at 11 times its error. It also does with week-old ownership.
- Second half, failed: a blend fitted on the other seasons had to rank players better in four of five seasons.

| Rank correlation inside a position | 2022-23 | 2023-24 | 2024-25 | 2025-26 | 2026-27 |
|---|---|---|---|---|---|
| Live forecast | 0.305 | 0.353 | 0.330 | 0.318 | 0.300 |
| Change with ownership | +0.0141 | -0.0034 | +0.0002 | -0.0033 | +0.0048 |
| Error | 0.0030 | 0.0039 | 0.0034 | 0.0034 | 0.0054 |

The effect is real and too small to re-rank players. Squared error falls by about 1% or less. The same test without splitting by
position gives two of five.

Looked at after the fail, so not evidence: the best 15 by position scored 0.10 to 0.17 more a pick in the four past
seasons, and 0.01 this season. It will be scored again on GW17 to 38.

## Minutes in cups and Europe

Clubs with a cup or European match in the 8 days before a league match, 28 gameweeks. The FA Cup of 2025-26 is missing
from the source. Two terms, played 60+ midweek and played none, on top of the app's chance of 60+ minutes with the
predicted line-up applied. They had to cut the log loss in both directions.

| Fitted on | Judged on | Log loss before | After | Cut | Error |
|---|---|---|---|---|---|
| 2025-26 | 2026-27 | 0.2356 | 0.2353 | +0.0001 | 0.0005 |
| 2026-27 | 2025-26 | 0.2326 | 0.2332 | -0.0012 | 0.0009 |

The app already gets these players right. It gives likely starters an 85 to 88% chance, and 84 to 88% of them play 60
minutes, whatever they played midweek.

## Still to test

Proven managers' squads and scorer odds. Both need more saved weeks.
