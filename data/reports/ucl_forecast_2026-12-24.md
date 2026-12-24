# Champions League forecast test, 24 December 2026

## Verdict

- The live forecast stays as it is. Adding ownership failed the test.
- Predicted line-ups are what make the forecast good. They were worth
  +6.9 points a matchday in 2025-26 (error 2.9).
- They only work when they are fresh. The site now refreshes more often on
  Tuesday and Wednesday, and tells you to wait for the last 12 hours.
- The forecast is not proven better than the crowd. Buying the most-owned
  players who are likely to start scored about the same.

## How it was tested

Every matchday was rebuilt as it stood before its deadline and run through the
code the site uses. Each forecast then bought the best team from scratch within
the budget. The score is the real points of the XI, captain counted twice, from
matchday 2 to the final. The pass rules were written before any score was seen.

- Points, price and ownership come from UEFA's archive.
- Minutes per match come from ESPN line-ups. They match UEFA's season totals
  within 5% for 99% of players.
- 2025-26 uses the predicted line-ups as saved at least 2 hours before each
  deadline. No saved copies exist for 2024-25.
- Injury flags are not kept for past seasons, so every player counts as fit.
- Club choice, budget and squad picker are the same for every forecast. The
  most-owned team skips the minutes gate.

**Is the replay right?** It rebuilt matchdays 2 to 6 of this season and was
compared with what the site published. The forecasts correlate at 0.98 to 1.00.
It picked the same XI on three matchdays and 10 of 11 on the other two.

## Results

Average points a matchday:

| | live forecast | live + ownership | simple formula + ownership | most-owned team |
|---|---|---|---|---|
| 2024-25, no line-ups | 59.4 | 59.2 | 65.8 | 63.3 |
| 2025-26, no line-ups | 60.9 | 62.2 | 63.1 | 65.9 |
| 2025-26, with line-ups | **67.8** | 66.9 | 66.1 | 65.9 |
| 2026-27 MD2-6, with line-ups | 63.6 | 61.2 | 66.4 | 62.0 |

Gain over the live forecast, with one standard error:

| | live + ownership | simple formula + ownership |
|---|---|---|
| both seasons, no line-ups (32) | +0.6 +/- 0.7 | +4.3 +/- 3.0 |
| 2025-26, with line-ups (16) | -0.8 +/- 1.2 | -1.7 +/- 4.7 |
| 2026-27 MD2-6, replayed (5) | -2.4 +/- 1.4 | +2.8 +/- 4.5 |
| 2026-27 MD2-6, forecasts the site saved (5) | +0.2 +/- 0.2 | |

- **Live + ownership** fails three of its four rules. It lost in 2024-25, lost
  once line-ups were in, and scored 3.9 a matchday below the most-owned team
  over both seasons. It passed the check on this season's saved forecasts.
- **Simple formula + ownership** wins when nobody knows the line-ups and loses
  its lead once they are in, so it fails too.
- Ownership mostly told us who was going to play. The line-ups say that
  directly.
- With line-ups the live forecast is 1.9 a matchday above the most-owned team
  (error 3.9). That is a tie, not proof of an edge.
- Only one form of ownership was tried, a weight on its logarithm. More forms
  on the same 32 matchdays would find something by luck.

## The crowd, limited to likely starters

Looked at after the main result, so it decides nothing. This team buys the
most-owned players and applies the app's own minutes gate.

| | crowd's likely starters | live forecast | difference |
|---|---|---|---|
| 2024-25, no line-ups | 62.3 | 59.4 | +2.9 +/- 3.8 |
| 2025-26, no line-ups | 65.4 | 60.9 | +4.6 +/- 4.4 |
| 2025-26, with line-ups | 69.2 | 67.8 | +1.5 +/- 4.2 |
| 2026-27 MD2-6, with line-ups | 67.8 | 63.6 | +4.2 +/- 8.9 |

Every row is a tie, but all four lean the same way. So both teams are scored
again on matchdays 7 to 17, under these rules, fixed on 24 December:

- Both use the last `ucl/site/public/data/players.json` published before each
  deadline, and the app's own picker from scratch with its minutes gate. One
  ranks players on `points`, the other on `owned`.
- The crowd team replaces the forecast for this matchday's picks only if it is
  ahead on matchdays 7 to 17, and its average lead over those plus the 21
  matchdays with line-ups above is larger than one standard error.
- On a tie the forecast stays. Transfers and chips need points for later
  matchdays, and ownership cannot give those.
- Eleven matchdays carry an error of about 5 points a matchday, so a tie is the
  likely outcome.

## Line-up freshness

2025-26, 16 matchdays, compared with using no line-ups:

| Line-ups read | Points a matchday | Gain | Picked players who started |
|---|---|---|---|
| never | 60.9 | | 9.4 of 11 |
| 24 hours before the deadline | 60.8 | -0.1 +/- 1.7 | 9.3 |
| 14 hours before | 64.8 | +3.9 +/- 3.5 | 9.8 |
| 8 hours before | 67.2 | +6.4 +/- 2.7 | 10.3 |
| 2 hours before | 67.8 | +6.9 +/- 2.9 | 10.3 |

This table was made after the main result, so read it as a description. The
last column is the cause and the firmer evidence, because it does not depend on
luck with points. It is one season. At 14 and
24 hours the clubs that play on the second day were not covered yet.

The site was missing this. On 24 November and 8 December only one scheduled run
came before the deadline, about 10 hours ahead. Its line-ups had been saved 19
to 21 hours before the deadline, and it missed two later updates each time. The
afternoon run came too late or not at all, because GitHub delays scheduled jobs
by hours.

These gains are for a team bought from scratch. A real squad with two free
transfers gets less.

## Also measured

- A player in a predicted XI starts 85% of the time when the sources agree. The
  app assumes about 90%. Lowering it would push some predicted starters under
  the minutes gate, which was not tested, so it was left alone.
- One of the three line-up sources, Sportsgambler, last had every club on 20
  October. RotoWire alone gave +6.7 (error 2.7) in 2025-26, so the site is
  still covered.

## Repeat it

```
cd ucl
uclscout archive
uclscout backtest --season 2025-26
```

This prints the row without line-ups. The saved line-up copies come from a
repository without a licence and are not kept here.
