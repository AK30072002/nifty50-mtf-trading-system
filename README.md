# Why the trades went as they did

Notes on the test `week-1`, 29 Dec 09:19 to 01 Jan 15:31, India time. Paper money only. Written by a separate program that only reads what the test publishes; the test does not know of it.

**15 paper trades closed, 4 with a gain, together +₹5,249.** Beside them 1178 signals were followed to their end on price alone.

## What stands out so far

- 2 buys made −₹3,359, 13 sells made +₹8,608.
- Costs were a quarter of the stop or more: 4 losing trades (−₹5,031) and no winning one had this.
- The same side had just lost: 3 losing trades (−₹3,604) and no winning one had this.
- NIFTY made 11 large moves within a day. The system had a trade in the right direction in 5 of them, only a wrong one in 1 and none in 5. In 4 of them it did not see the trend.

15 trades are too few for a proof. Compare with the table of all signals below.

## What went wrong in the paper trades

| What happened | Trades | Result |
|---|---:|---:|
| Wrong direction | 6 | −₹12,301 |
| Closed because the trend changed | 2 | −₹1,492 |
| Right direction, but stopped out first | 1 | −₹1,211 |
| Too little movement, time ran out | 2 | −₹453 |
| Right: target reached | 4 | +₹20,707 |


### Each trade and its most likely cause

| In | Trade | Result | What happened | Most likely cause |
|---|---|---:|---|---|
| [01 Jan 13:50](notes/2027-01-01-nifty.md) | NIFTY, sell, Momentum | −₹1,740 | Wrong direction | Late: price had already run this way for half an hour; A turning point of the 4-hour chart in the way |
| [01 Jan 11:27](notes/2027-01-01-nifty.md) | NIFTY, sell, 15m setup, 5m entry | −₹1,528 | Wrong direction | The system itself saw no trend; A turning point of the 4-hour chart in the way |
| [01 Jan 10:40](notes/2027-01-01-nifty.md) | NIFTY, sell, 5m setup, 1m entry | −₹923 | Wrong direction | Against the move of the last hour; Most of the 50 stocks went the other way in the last 15 minutes |
| [31 Dec 13:24](notes/2026-12-31-nifty.md) | NIFTY, sell, 15m setup, 5m entry | −₹336 | Too little movement, time ran out | Target further than price normally goes in that time; The system itself saw no trend |
| [31 Dec 09:48](notes/2026-12-31-nifty.md) | NIFTY, sell, 15m setup, 5m entry | −₹2,735 | Wrong direction | Target further than price normally goes in that time; A headline in the hour before pointed the other way |
| [30 Dec 13:13](notes/2026-12-30-nifty.md) | NIFTY, sell, Day trend | −₹117 | Too little movement, time ran out | Target further than price normally goes in that time |
| [30 Dec 11:08](notes/2026-12-30-nifty.md) | NIFTY, sell, Momentum | +₹10,571 | Right: target reached |  |
| [30 Dec 10:57](notes/2026-12-30-stocks.md) | Shriram Finance, sell, Large orders in a stock | −₹1,211 | Right direction, but stopped out first | Stop closer than a normal 15-minute candle; Late: price had already run this way for half an hour |
| [30 Dec 10:12](notes/2026-12-30-nifty.md) | NIFTY, sell, 5m setup, 1m entry | +₹686 | Right: target reached |  |
| [30 Dec 09:27](notes/2026-12-30-stocks.md) | Trent, buy, Large orders in a stock | −₹1,030 | Closed because the trend changed | Late: price had already run this way for half an hour |
| [29 Dec 13:03](notes/2026-12-29-nifty.md) | NIFTY, sell, Day trend | −₹3,047 | Wrong direction | Bought near the top or sold near the bottom of the last 6 hours; Target further than price normally goes in that time |
| [29 Dec 10:57](notes/2026-12-29-nifty.md) | NIFTY, sell, Momentum | +₹6,524 | Right: target reached |  |
| [29 Dec 09:56](notes/2026-12-29-nifty.md) | NIFTY, sell, 15m setup, 5m entry | +₹2,926 | Right: target reached |  |
| [29 Dec 09:35](notes/2026-12-29-stocks.md) | Maruti Suzuki, sell, Large orders in a stock | −₹462 | Closed because the trend changed | More orders on the other side in the last 15 minutes |
| [29 Dec 09:32](notes/2026-12-29-stocks.md) | Eicher Motors, buy, Large orders in a stock | −₹2,328 | Wrong direction | Late: price had already run this way for half an hour; A turning point of the 4-hour chart in the way |


### What spoke against them at the entry

Known at that second, not afterwards. A warning that winners had just as often explains nothing, so both are counted.

| Warning | In losing trades | In winning trades | Result of trades with it |
|---|---:|---:|---:|
| Costs were a quarter of the stop or more | 4 of 11 | 0 of 4 | −₹5,031 |
| A headline in the hour before pointed the other way | 3 of 11 | 1 of 4 | −₹4,125 |
| The same side had just lost | 3 of 11 | 0 of 4 | −₹3,604 |
| Against the move of the last hour | 2 of 11 | 1 of 4 | −₹573 |
| On the wrong side of the day's average price | 3 of 11 | 1 of 4 | +₹138 |
| Against the move of the last 4 hours | 0 of 11 | 1 of 4 | +₹686 |
| The system itself saw no trend | 3 of 11 | 2 of 4 | +₹824 |
| More orders on the other side in the last 15 minutes | 2 of 11 | 1 of 4 | +₹1,540 |
| Most of the 50 stocks went the other way in the last 15 minutes | 1 of 11 | 1 of 4 | +₹2,003 |
| A price where much was traded yesterday just ahead | 0 of 11 | 1 of 4 | +₹2,926 |
| Only reason: the last candle's low or high was taken out | 0 of 11 | 2 of 4 | +₹3,611 |
| A turning point of the 4-hour chart in the way | 5 of 11 | 1 of 4 | +₹3,716 |
| Late: price had already run this way for half an hour | 4 of 11 | 1 of 4 | +₹4,262 |
| Target further than price normally goes in that time | 5 of 11 | 2 of 4 | +₹9,121 |
| Bought near the top or sold near the bottom of the last 6 hours | 5 of 11 | 2 of 4 | +₹9,362 |
| Stop closer than a normal 15-minute candle | 2 of 11 | 3 of 4 | +₹15,647 |


## Which warnings tell losers from winners

All followed signals of all setups. Results after costs, in units of the stop. This table decides what is worth a rule after the weekly report. With so many warnings tested at once, one of them looks good by luck now and then, so only "quite clear" counts.

| Warning | Signals with it | Won | Average | Without it | Won | Average | What it says |
|---|---:|---:|---:|---:|---:|---:|---|
| Costs were a quarter of the stop or more | 937 | 35% | -0.29 | 241 | 40% | -0.03 | could be luck |
| On the wrong side of the day's average price | 149 | 20% | -0.44 | 1029 | 38% | -0.21 | worse with it, needs more |
| Quiet market | 167 | 29% | -0.42 | 1011 | 37% | -0.21 | worse with it, needs more |
| More orders on the other side in the last 15 minutes | 262 | 33% | -0.33 | 916 | 37% | -0.21 | could be luck |
| Stop closer than a normal 15-minute candle | 564 | 36% | -0.29 | 614 | 36% | -0.19 | worse with it, needs more |
| Late: price had already run this way for half an hour | 224 | 33% | -0.27 | 954 | 37% | -0.23 | could be luck |
| Bought near the top or sold near the bottom of the last 6 hours | 627 | 36% | -0.25 | 551 | 36% | -0.23 | could be luck |
| A turning point of the 4-hour chart in the way | 212 | 33% | -0.24 | 966 | 37% | -0.24 | could be luck |
| Target further than price normally goes in that time | 317 | 35% | -0.22 | 861 | 37% | -0.25 | could be luck |
| The same side had just lost | 75 | 35% | -0.21 | 1103 | 36% | -0.24 | could be luck |
| The 15-minute candle pointed the other way | 35 | 43% | -0.10 | 1143 | 36% | -0.24 | could be luck |
| Most of the 50 stocks went the other way in the last 15 minutes | 15 | 40% | -0.03 | 1163 | 36% | -0.24 | too few yet |
| Only reason: the last candle's low or high was taken out | 11 | 36% | -0.03 | 580 | 36% | -0.28 | too few yet |
| Against the move of the last hour | 60 | 50% | +0.06 | 1118 | 35% | -0.26 | better with it, needs more |
| A price where much was traded yesterday just ahead | 233 | 46% | +0.01 | 945 | 34% | -0.30 | better with it, quite clear |
| A headline in the hour before pointed the other way | 85 | 41% | +0.09 | 1093 | 36% | -0.27 | could be luck |
| Against the move of the last 4 hours | 72 | 56% | +0.21 | 1106 | 35% | -0.27 | better with it, quite clear |
| The system itself saw no trend | 14 | 43% | +0.23 | 577 | 36% | -0.29 | too few yet |


## The video's own trade, tested live

Price returns to a price where much was traded the day before, a 3-minute candle closes back out of it, stop behind it, target twice the stop, closed by 3:20 PM. On paper, outside the account, on NIFTY and each of the 50 stocks. In units of the stop.

| Market | Trade | Finished | Open | Won | Before costs | After costs |
|---|---|---:|---:|---:|---:|---:|
| NIFTY 50 | The same trade at random prices of yesterday | 4 | 0 | 0% | -1.00 | -1.00 |
| 50 stocks | As in the video, in yesterday's direction | 45 | 0 | 40% | +0.23 | -0.25 |
| 50 stocks | At a busy price, but against yesterday's direction | 134 | 0 | 24% | -0.26 | -0.53 |
| 50 stocks | The same trade at random prices of yesterday | 313 | 0 | 30% | -0.09 | -0.40 |


**As in the video -0.25 after costs, at random prices -0.41. So far this does not pass.** It becomes part of the system only if it passes after the week: a gain after costs, and better than random prices.

Every one of these trades: [data/video-trades.csv](data/video-trades.csv)


## Two ideas from the videos of 29 December

All followed signals, after costs, in units of the stop. Only written down; the test does not use it.

**Prices where much was traded the day before.** The video expects price to turn there.

| The signal | Signals | Won | Average |
|---|---:|---:|---:|
| Left it in yesterday's direction, as in the video | 122 | 40% | -0.19 |
| Left it against yesterday's direction | 133 | 36% | -0.22 |
| Not near one | 923 | 36% | -0.25 |


**India VIX at the signal.** It says how far price may go, not which way.

| India VIX | Signals | Won | Average |
|---|---:|---:|---:|
| 12 to 15 | 1178 | 36% | -0.24 |


## Would the opposite trade have been better?

Every signal is compared with the opposite trade at the same second, with the same stop and target, after costs.

| Setup | Signals | Won | Average | Opposite trade | Most common way to lose |
|---|---:|---:|---:|---:|---|
| 15m setup, 5m entry | 19 | 37% | -0.04 | -0.34 | Wrong direction (9) |
| 5m setup, 1m entry | 7 | 29% | -0.43 | +0.10 | Wrong direction (2) |
| Small trade in a pullback | 2 | 0% | -1.00 | -0.08 | Wrong direction (1) |
| Day trend | 17 | 53% | +0.16 | -0.33 | Wrong direction (7) |
| Momentum | 15 | 47% | +0.95 | -0.13 | Wrong direction (8) |
| Large orders in a stock | 531 | 35% | -0.33 | -0.42 | Wrong direction (189) |
| Order flow | 42 | 52% | +0.31 | -0.27 | Wrong direction (12) |
| 1-hour setup confirmed on 5m | 19 | 37% | -0.10 | -0.50 | Wrong direction (6) |
| Failed breakout | 172 | 30% | -0.33 | -0.30 | Wrong direction (62) |
| Break of the value area | 192 | 41% | -0.13 | -0.31 | Wrong direction (65) |
| Opening range | 157 | 33% | -0.30 | +0.13 | Wrong direction (79) |
| Quick scalp | 2 | 50% | -0.50 | +0.45 | Wrong direction (1) |
| Closing auction | 3 | 33% | +0.20 | -0.08 | Too little movement, time ran out (2) |


| Market | Side | Signals | Won | Average |
|---|---|---:|---:|---:|
| NIFTY 50 | Buy | 44 | 39% | +0.00 |
| NIFTY 50 | Sell | 69 | 49% | +0.35 |
| Stocks | Buy | 481 | 33% | -0.33 |
| Stocks | Sell | 584 | 37% | -0.25 |


## Large moves, and what the system did

| Market | When | Move | The system | Why |
|---|---|---|---|---|
| NIFTY | 01 Jan 13:21 to 13:54 | 25,336.45 → 25,226.65 (-0.4%) | 1 trade with it, −₹1,740 | A signal in the right direction was refused: wait: the base does not agree, 1h sideways, 4h sideways. Beside the account, Order flow saw it at 13:46 at 25,265.25 |
| NIFTY | 01 Jan 09:37 to 13:21 | 25,174.05 → 25,336.45 (+0.6%) | 2 trades against it, −₹2,451 | A signal in the right direction was refused: wait: the base does not agree, 1h sideways, 4h sideways. In this time the system saw no up trend: 1h sideways, 4h sideways. Beside the account, Order flow saw it at 09:48 at 25,225.65 |
| NIFTY | 31 Dec 13:34 to 15:28, still going | 25,138.20 → 25,269.80 (+0.5%) | no trade | None of the main setups was confirmed in this direction. Beside the account, Order flow saw it at 14:15 at 25,176.60 |
| NIFTY | 31 Dec 13:13 to 13:34 | 25,242.60 → 25,138.20 (-0.4%) | 1 trade with it, −₹336 | In this time the system saw no down trend: 1h down, 4h sideways, but the last day of trading went nowhere. Beside the account, Order flow saw it at 13:33 at 25,141.45 |
| NIFTY | 31 Dec 12:32 to 13:13 | 25,061.15 → 25,242.60 (+0.7%) | no trade | A signal in the right direction was refused: another trade is open. A signal in the right direction was refused: wait: the base does not agree, 1h down, 4h sideways. In this time the system saw no up trend: 1h down, 4h sideways, but the last day of trading went nowhere. Beside the account, Order flow saw it at 12:44 at 25,099.05 |
| NIFTY | 30 Dec 15:08 to 15:30, still going | 25,030.30 → 25,149.35 (+0.5%) | no trade | None of the main setups was confirmed in this direction. Beside the account, Closing auction saw it at 15:25 at 25,119.05 |
| NIFTY | 30 Dec 11:50 to 13:55 | 25,296.80 → 25,061.55 (-0.9%) | 1 trade with it, −₹117 | A signal in the right direction was refused: another trade is open. Beside the account, Order flow saw it at 11:57 at 25,255.30 |
| NIFTY | 30 Dec 09:47 to 11:29 | 25,492.55 → 25,243.35 (-1.0%) | 2 trades with it, +₹11,257 | A signal in the right direction was refused: another trade is open. A signal in the right direction was refused: wait: the base does not agree, 1h sideways, 4h sideways. In this time the system saw no down trend: 1h sideways, 4h sideways. Beside the account, Order flow saw it at 10:16 at 25,422.15 |
| NIFTY | 30 Dec 09:16 to 09:47 | 25,359.40 → 25,492.55 (+0.5%) | no trade | A signal in the right direction was refused: wait: the base does not agree, 1h sideways, 4h up. Beside the account, Opening range saw it at 09:35 at 25,472.25 |
| NIFTY | 29 Dec 09:51 to 13:04 | 25,423.05 → 25,176.15 (-1.0%) | 3 trades with it, +₹6,403 | A signal in the right direction was refused: another trade is open. Beside the account, Order flow saw it at 10:03 at 25,375.25 |
| NIFTY | 29 Dec 09:26 to 09:51 | 25,297.75 → 25,423.05 (+0.5%) | no trade | None of the main setups was confirmed in this direction. Beside the account, Order flow saw it at 09:31 at 25,351.80 |


## News beside the test

The test itself uses only the announcements of the stock exchange and the central bank, and only to block a trade or make it smaller. Here the wider news is written down next to the price, so that the weekly report can say whether it would have helped.

All headlines with the price after each: [news.md](news.md)

## All notes

- [2027-01-01-stocks](notes/2027-01-01-stocks.md): 0 paper trades, 253 signals
- [2027-01-01-nifty](notes/2027-01-01-nifty.md): 3 paper trades, 30 signals
- [2026-12-31-stocks](notes/2026-12-31-stocks.md): 0 paper trades, 253 signals
- [2026-12-31-nifty](notes/2026-12-31-nifty.md): 2 paper trades, 25 signals
- [2026-12-30-stocks](notes/2026-12-30-stocks.md): 2 paper trades, 267 signals
- [2026-12-30-nifty](notes/2026-12-30-nifty.md): 3 paper trades, 27 signals
- [2026-12-29-stocks](notes/2026-12-29-stocks.md): 2 paper trades, 292 signals
- [2026-12-29-nifty](notes/2026-12-29-nifty.md): 3 paper trades, 31 signals

Every signal as a table: [data/signals.csv](data/signals.csv)

How a cause is decided: *wrong direction* if price never got as far as half the target or one stop distance before it was stopped; *turned round* if it did; *stopped out first* if price reached the target within four hours after the stop, before going another stop distance the wrong way. The limits of the warnings were fixed on 28 December, before the first trade, and stay the same all week. After the market has closed, what is known then decides.

Not read this time: Business Standard: HTTPError.
