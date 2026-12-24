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

- The newer file changed the eleven in 28 of 735 team-weeks, all in 2025-26, the transfers in 3 and the captain in none.
- The file itself hardly improves. 84.6% of its predicted starters started when read 12 hours out and 85.2% at the
  deadline in 2025-26, 85.7% and 85.8% in 2026-27.
- FPL's injury flags: from our last run to 3 to 6 hours before the deadline, the average team has 0.02 to 0.05 players
  whose flag gets worse. The final hours are not measured.
- Approximated: points were scaled by expected minutes instead of rerun through the points model. The minutes model was
  trained once per season, not every week as in the live app. The cup test below uses the same one.
- Same approximation, not acted on: the whole line-up file is worth +0.14 a week (error 0.14), and -0.21 this season
  (error 0.25).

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
seasons, and 0.01 this season.

Forward check, fixed now, on GW17 to 38 of 2026-27:

- Score = 0.765 x forecast + 0.338 x log10(share of managers who own him, at least 0.001). Weights from all five seasons.
- Players averaging 45 minutes or more over their club's last five gameweeks, without a 0% chance of playing.
- Each week take the best 2 goalkeepers, 5 defenders, 5 midfielders and 3 forwards by the score, and the same by the
  forecast alone. Compare real points a pick.
- Passes at +0.10 a pick or more and at least twice its error over weeks. A pass earns a test as a model input, not a
  place on the site.

## Minutes in cups and Europe

Clubs with a cup or European match in the 8 days before a league match, 28 gameweeks. The FA Cup of 2025-26 is missing
from the source. Two terms, played 60+ midweek and played none, on top of the app's chance of 60+ minutes with the
predicted line-up applied. They had to cut the log loss in both directions.

| Fitted on | Judged on | Log loss before | After | Cut | Error |
|---|---|---|---|---|---|
| 2025-26 | 2026-27 | 0.2356 | 0.2353 | +0.0001 | 0.0005 |
| 2026-27 | 2025-26 | 0.2326 | 0.2332 | -0.0012 | 0.0009 |

The app already gets these players right. It gives likely starters an 85 to 88% chance, and 84 to 88% of them play 60
minutes, whatever they played midweek. Whether they score fewer points when they do play was not tested.

## Still to test

Proven managers' squads and scorer odds. Both need more saved weeks.
