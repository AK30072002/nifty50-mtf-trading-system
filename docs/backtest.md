# Backtest on real NIFTY history

25 December 2026

This page is about the older chart setups. The day-trend setup has [its own page](reel.md).

**The chart setups as built would have lost money.** Over 12 years and 3,821 trades it won 37% of the time and lost ₹108 a trade after charges. Do not trade it with real money.

## Data

| Source | What was used |
| --- | --- |
| [aeron7/nifty-banknifty-intraday-data](https://github.com/aeron7/nifty-banknifty-intraday-data) | 1-minute NIFTY, NIFTY futures and India VIX, January 2011 to February 2023; stocks where the second source had none |
| [ShabbirHasan1/NSE-Data](https://github.com/ShabbirHasan1/nse-data) | 1-minute NIFTY 50 stocks, 2017 to 2020 |

- The two sources agree on NIFTY closing prices to within 0.06 basis points on average over 369,812 shared minutes. They stamp minutes differently, and the test allows for that.
- The data ends in February 2023, so the last 34 months are not covered.
- Five of today's 50 companies had no data.
- The data is not stored in this repository.

## Method

- The rules were finished before this data was seen, so the first table is a clean test.
- Prices are scaled to today's index level, with today's lot size, charges and ₹2,000 risk limit.
- Option prices come from a model that follows India VIX. Against real 1-minute option prices on four days, its price changes matched at 0.95 to 0.97, and winning moves came out about 10% too large. The results therefore lean slightly in the system's favour.

## NIFTY options

| Strategy | Trades | Won | Average result per trade | Likely range |
| --- | --- | --- | --- | --- |
| Failed breakout | 1,114 | 36% | −₹110 | −₹218 to −₹2 |
| Multi-timeframe | 100 | 31% | −₹141 | −₹464 to +₹190 |
| Opening range | 1,130 | 32% | −₹195 | −₹321 to −₹64 |
| Scalp | 967 | 46% | −₹8 | −₹88 to +₹73 |
| Value-area break | 510 | 38% | −₹94 | −₹259 to +₹77 |
| **All** | **3,821** | **37%** | **−₹108** | **−₹167 to −₹48** |

Before any costs the average trade made about ₹62. Charges took ₹77, and the bid-ask gap and slippage took ₹93.

**With the 50-stock check (2017 to 2023):** 543 trades, 40% won, +₹23 a trade, likely range −₹153 to +₹203. Without the check, the same years gave −₹83. The check helps, but this is not proof of a profit. It uses December 2026 index weights, because past weights were not available.

## Can it reach 90% winning trades?

No. The best run of 50 trades in 12 years won 60%. Of 3,812 runs of ten trades, 4 had nine or more winners.

Smaller targets do not fix it. The same 11,368 setups with different target sizes, after costs:

| Target, compared with the stop | Won | Average result, as a share of the amount risked |
| --- | --- | --- |
| 0.15 times | 72% | −11% |
| 0.25 times | 77% | −10% |
| 0.5 times | 65% | −9% |
| 1 times | 50% | −9% |
| 2 times | 39% | −6% |
| 3 times | 35% | −4% |

Every row loses. The highest win rate has one of the worst results.

## Stock options

45 stocks, 2017 to 2023. Across 169,202 setups, the signals were no better than a random direction: 41.1% won at 1:2 before costs, against 41.4% for random. With realistic costs the average trade lost ₹555, mostly from an assumed bid-ask gap and slippage of ₹547. Even with those at zero it lost ₹8. Most setups were refused anyway, because one lot was too big or no affordable option was available.

## What was tried to improve it

Strategy, exit and filter combinations were chosen on 2011 to 2018 and scored on 2019 to 2023.

| Idea | 2011 to 2018 | 2019 to 2023 | Verdict |
| --- | --- | --- | --- |
| Hold value-area trades to 3:20 PM | +₹205 | −₹185 | Failed |
| Hold scalps to 3:20 PM | +₹39 | −₹175 | Failed |
| Hold opening-range trades to 3:20 PM | +₹93 | +₹483 | Positive, but 10 of 1,270 trades made 86% of the profit, and capital fell ₹1.54 lakh on the way |
| Value-area break on very heavy futures volume | +2% of risk | +18% of risk | Worth testing with real order flow; found after trying 12 volume groups |

## Repeat it yourself

```
n50 backtest --minutes "path/to/nifty-banknifty-intraday-data/20*/**/NIFTY.txt" --vix "path/to/nifty-banknifty-intraday-data/20*/**/INDIAVIX.txt"
```

The first repository needs about 22 GB of disk space. This command starts in 2012, because 2011 is in a separate folder.

## Waiting, and momentum

27 December 2026. A price-only check on the same 1-minute NIFTY data, before any option costs. Stop 1.2 average 5-minute ranges, exit by 3:20 PM.

| Market when the trade began | Cases | With the move, target 3 stops | The opposite trade |
| --- | --- | --- | --- |
| Sideways, 2011 to 2016 | 11,570 | +0.00 stops | +0.05 |
| Sideways, 2017 to 2023 | 11,918 | +0.02 | +0.03 |
| Moving one way for an hour, 2011 to 2016 | 837 | +0.16 | −0.12 |
| Moving one way for an hour, 2017 to 2023 | 983 | +0.10 | −0.13 |

The first such move of a day, with the target 6 stops away, made 16 points a trade in 2011 to 2016 and 8 in 2017 to 2023, at today's level. It won 27% and 25% of the time. A round trip costs about 5 points, so the later years leave little. Closing when momentum faded cut that to 4 and 2 points, so the momentum setup has no early exit.

Price leaving its range fast was worth less (+0.03 and +0.05), so that start also needs the orders of the 50 stocks, which old candles cannot test.
