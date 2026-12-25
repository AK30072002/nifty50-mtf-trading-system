# What the "30 quant projects" reel added

25 December 2026

The [reel](https://www.instagram.com/reel/DfqpjqMsu6n/) by quant.finance.institute is a list of 30 project names, from beginner to advanced. It shows no formulas, rules or results. The code is offered only by direct message, so everything here was built and tested from scratch.

**What came out of it:** one new setup, a better choice of option, honest starting odds and three checks against luck. On old prices the new setup made ₹369 a trade after charges, and ₹231 a trade in 2017 to 2023. That is not proof, and it wins only 36% to 39% of the time.

## The three findings that matter

**1. Video 2's odds were too confident.** The multipliers ×1.17, ×1.23 and ×1.18 claim 59% to 63%. On real NIFTY prices from 2011 to 2023 there were 57,000 such moments, and it was right in 51% to 52% of them. The system now starts from measured values:

| Evidence | Video 2 | Measured, 2017 to 2023 |
| --- | --- | --- |
| Momentum | ×1.17 | ×0.98 |
| Above VWAP | ×1.23 | ×1.04 |
| Volume behind it | ×1.18 | ×1.00 |
| Futures orders (estimated from candles) | not used | ×1.04 |
| 50 stocks agreeing | not used | ×1.06 |

Orders inside the 50 stocks cannot be measured from old candles. They start at ×1.00 and are learned live.

**2. The choice of option matters more than the signal.** The same signals, bought as the nearest expiry at the money, lost ₹41 a trade in 2017 to 2023. Choosing the strike and expiry by average value, and skipping trades when the option is dear, made ₹231.

**3. More wins means less money.** The day-trend signals with different targets, always buying the same kind of option, 2011 to 2023:

| Stop, target (in average 5-minute ranges) | Won | Average per trade |
| --- | --- | --- |
| 2, hold to 3:20 PM | 37% | +₹304 |
| 2, 6 | 38% | +₹263 |
| 3, 3 | 52% | +₹19 |
| 3, 1.5 | 69% | −₹69 |
| 4, 1 | 80% | −₹141 |
| 6, 0.9 | 82% | −₹186 |

A version that wins 80% of the time is easy to build. It loses money.

## The new setup: day trend

- **When:** between 9:50 AM and 2:15 PM, once a day. The NIFTY future is on one side of its VWAP by at least 0.15 of an average 5-minute range. At least two of the 5m, 15m and 1h trends agree and none disagrees. The move since the open is at least 8% of all the ground covered.
- **Trade:** one NIFTY option. Stop 2 average 5-minute ranges away, target 6, out by 3:20 PM.
- **Only if it is worth it:** the average result over all possible endings must be above zero after time decay, charges and the bid-ask gap.

| Period | Trades | Won | Average after charges | Likely range |
| --- | --- | --- | --- | --- |
| 2011 to 2016 | 769 | 39% | +₹482 | +₹231 to +₹734 |
| 2017 to 2023 | 633 | 36% | +₹231 | −₹30 to +₹504 |
| All | 1,402 | 38% | +₹369 | +₹194 to +₹551 |

- 12 of 13 years were ahead. 2017 was not.
- The chance that the whole result is not luck is 96%, after allowing for 50 ideas tried. For 2017 to 2023 alone it is only 27%.
- The largest 5% of trades made more than all of the profit. Missing a few big days removes it.
- The longest losing run was 13 trades. The best 50 trades in a row won 58%.
- If options lose value evenly over the session, instead of in step with the market's movement, the average falls to ₹278, and to ₹144 in 2017 to 2023.

**₹20,000 is thin for this.** Each trade risks up to ₹2,000. Drawing 100 trades at random from the 2017 to 2023 results:

| Capital | Chance the account halves at some point | Chance of ending lower |
| --- | --- | --- |
| ₹20,000 | 56% | 25% |
| ₹40,000 | 31% | 26% |
| ₹60,000 | 16% | 25% |
| ₹1,00,000 | 3% | 25% |

These are reasons to stay on paper money.

**Limits of the test.** Option prices come from a model that follows India VIX, not from recorded quotes. The data ends in February 2023. The forecast weights were fitted on all years; an early version fitted on 2011 to 2016 alone still made ₹150 to ₹203 a trade in 2017 to 2023.

## What each trade now goes through

1. **Forecast the movement** from the last 5 minutes, half hour, today, yesterday, the last week and India VIX. Its error over the next half hour is 29% lower than the average 5-minute range used before.
2. **Work out every ending:** stop, target or time. For 2,493 random moments with this stop and target, the older formula said 25% would reach the target. 13% did.
3. **Price the option at each ending**, on a clock that runs while the market trades. Against real option prices from five data sets, that clock stayed within about 2% over a day; the calendar clock drifted by 7%.
4. **Pick the strike and expiry** with the best average, from the next two NIFTY expiries.
5. **Size the bet.** One lot on this account, never risking more than ₹2,000. A larger account takes up to half of what Kelly's rule allows.
6. **Judge the results for luck.** With nine setups on trial the best one always looks good, so the scoreboard and the live lock correct for the number tried.

A fairly priced option with no signal behind it comes out at exactly minus its costs, which shows that the calculation does not invent profit.

## All 30 projects

| # | Project | Verdict |
| --- | --- | --- |
| 1 | Monte Carlo stock simulator | Used: every ending of a trade and its chance |
| 2 | Returns and volatility dashboard | Used: "Is the option worth its price?" panel |
| 3 | Moving-average backtest | Already there, as the trend reading |
| 4 | Black-Scholes pricer | Already there; now prices every ending |
| 5 | Efficient frontier | Left out: one position at a time, so no portfolio to balance |
| 6 | VaR calculator | Used: average loss in the worst 1 in 20 endings, shown on each trade |
| 7 | Kelly simulator | Used: bet size, and the capital a trade needs |
| 8 | Correlation heatmap | Used inside the order test: 40 stocks behave like about 14 separate ones |
| 9 | Beta and CAPM regression | Used: with NIFTY's share removed they behave like about 34, so live proof comes sooner |
| 10 | Mini market terminal | Already there: the dashboard |
| 11 | Pairs trading | Left out: two option legs cost about 0.30% |
| 12 | Momentum with costs | Used: the day-trend setup |
| 13 | GARCH volatility | Tested and beaten: error 0.267, against 0.218 for the forecast used |
| 14 | Implied volatility surface | Used in simple form: each strike's own volatility is read from its price |
| 15 | Binomial tree | Used: the price grid behind step 2 is a tree |
| 16 | Delta hedging | Left out: needs futures margin this account does not have |
| 17 | Fama-French factors | Left out: works over months, not hours |
| 18 | Yield curve PCA | Left out: about bonds |
| 19 | Regime detection (HMM) | Tested, left out: calm and wild markets are found, but the next move's direction stays 49% to 50% |
| 20 | Risk parity | Left out: one position at a time |
| 21 | Your own backtest engine | Already there |
| 22 | Purged cross-validation | Used in the tests: later years judged only on what earlier years taught |
| 23 | Deflated Sharpe | Used: "Chance it is real" on the scoreboard and in the live lock |
| 24 | PCA statistical arbitrage | Tested, left out: the effect is at most 0.06% over two hours, against costs of about 0.30% |
| 25 | Kalman hedge ratio | Left out with pairs trading |
| 26 | Heston calibration | Left out: matters for long-dated options, not for a few hours |
| 27 | Merton credit model | Left out: about company default |
| 28 | Market-making bot | Left out: needs exchange-grade speed and a seller's margin |
| 29 | Optimal execution | Left out: one lot does not move the market |
| 30 | Deep hedging | Left out: for desks hedging many options |

## Repeat the test

```
n50 backtest --minutes "path/20*/**/NIFTY.txt" --futures "path/20*/**/NIFTY_F1.txt" --vix "path/20*/**/INDIAVIX.txt"
```

The data is the first source in [backtest.md](backtest.md).
