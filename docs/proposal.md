# NIFTY 50 trading system: requirements and architecture

25 December 2026

This is a proposal. Nothing beyond the repository setup is built until you confirm it.

## Decisions needed from you

The build can start once you approve the design and answer these. Each has a default I will use if you have no preference.

| Decision | Default | Why it matters |
| --- | --- | --- |
| What to trade first | Buying NIFTY 50 options | Loss is limited to the premium. Charges on futures scalps are heavy, and option selling can come later with a hedge |
| How far to automate | Signals, then paper trading, then live orders you approve one by one | Real orders start only after the tests below are passed |
| Capital and risk | ₹2,00,000, 1% risk per trade, 2% per day | Sets the number of lots; these are placeholders, so please give your real figures |
| Order-flow data | Estimate it from Groww, no extra cost | A true footprint needs a paid tick-by-tick data source |
| Earlier code | Start fresh | Your account already has nifty_predicting_agent and trading. I have not opened them, and can reuse parts if you want |

## What your archive asks for

The archive holds 21 videos and 3 images, with no code or written specification. Together they ask for a smart-money price model, confirmed on smaller timeframes, checked with options data and statistics.

| File | What it shows | What the system takes from it |
| --- | --- | --- |
| Image 1 | Nine trading windows, from 9:15 momentum to news after hours | A time-of-day filter; 12:00 to 1:00 PM is marked low volume, so fewer trades |
| Image 2 | Delta, gamma, vega, theta, rho and vanna with formulas | The Greeks engine |
| Image 3 | Six ways to price an option, cross-checked | Pricing tests; two methods disagreeing means a bug |
| Video 1 | Papers on sentiment-driven portfolios, strategy discovery and multi-agent trading | News scoring, separate analyst and risk roles |
| Video 2 | 500 possible paths; momentum, VWAP and volume move the odds from 50% to 63% | Probabilities instead of predictions, and average value per trade in units of risk |
| Video 3 | Opening-range breakout with 11 helper roles and 10,000 simulated sessions | Chance of target first, stop first or neither for each idea; paper orders first |
| Video 4 | 1-hour sweep, 15-minute confirmation, 5-minute order block, 1:2 | The core entry model |
| Video 5 | Candle shapes as numbers; recognising a pattern is not predicting | Candle-shape features; time-ordered tests against a baseline, after costs |
| Video 6 | NIFTY footprint short: 285 lots bought at the high, price rejected | Trapped-buyer reversal, as an estimate only |
| Video 7 | Market Lab dashboard: every F&O stock since 9:15, sector map, order blocks, gaps, sweeps | Dashboard layout and pattern list |
| Video 8 | Open interest: 26,000 and 25,700 as breakout levels | Option walls, and a watch for fast moves when one breaks |
| Video 9 | Sensex put rising from 11 to 268 in the closing auction | A risk warning, not a strategy (see the next section) |
| Video 10 | How market makers earn: spread, time decay, and volatility sold above what occurs | Implied against actual volatility; option selling only when implied is higher |
| Video 11 | Put-call parity | A live check that option quotes are consistent |
| Video 12 | Gold: absorption, aggressive sellers, breakdown candle, previous day’s value-area high lost, 1:2 | The same five-step order for shorts; value-area levels |
| Video 13 | Finding strategies on Google Scholar and SSRN | Published evidence on option buying and selling before adding a rule |
| Video 14 | 14 option ideas, from implied volatility to tail-risk hedging | Checklist for the options engine, including event premium and gamma exposure |
| Video 15 | Fincept Terminal, awesome-quant, Machine Learning for Trading | Library shortlist |
| Video 16 | 12 testing ideas, from walk-forward to multiple testing | The test plan |
| Video 17 | Zydus: large orders, order block confirmed, entry above it, exit when momentum faded | Stock card fields; exit on lost momentum |
| Video 18 | A wick through a high is only a clue | The sweep confirmation rule |
| Video 19 | Rank 212 stocks, then focus on the top three each side | Ranked stock list, long and short |
| Video 20 | Squared moves add up to elapsed time | Volatility measured from small time steps |
| Video 21 | NSE’s free data service; sectors ranked by distance from 52-week high | Daily sector ranking and a second source for daily prices |

Automatic transcription was unreliable for videos 6, 12 and 21, which appear to be in Tamil. Their rows rest on the charts and on-screen text. Profit figures shown in the videos were not checked and are not used.

## Where the references conflict

| Conflict | Decision |
| --- | --- |
| Video 4 accepts a sweep once the candle closes back inside; video 18 also wants a fair value gap to fail or structure to break | Both apply. Video 4’s rule marks the 1-hour setup, and video 18’s check is added at the confirmation step |
| Videos 4, 12, 17 and 18 treat a pattern as a trade; videos 2 and 5 say it only shifts the odds | Patterns propose trades. Tested probability after costs decides |
| Videos 6 and 12 need the volume bought and sold at each price; Groww does not document it | Built as a labelled estimate with no influence until it proves useful |
| Video 9 trades the closing auction | Left out as too risky, and the rules have changed. Since 7 December 2026, expiring contracts [settle on the 3:00 to 3:30 PM average](https://zerodha.com/z-connect/updates/changes-to-closing-auction-session-cas-from-december-7-2026), not on the auction price |
| Videos 7, 17 and 19 track the whole F&O list (212 stocks in video 19); your brief names the NIFTY 50 | The 50 constituents. The list can be widened later |
| Image 1 offers setups all day; video 4 needs a finished 1-hour candle | Early trades use the previous session’s 1-hour setup |

## What the Groww API allows

Groww covers live prices, candles back to 2020, the option chain and orders. Its documented live feed carries no traded volume, so the footprint charts in videos 6 and 12 can only be approximated.

| Need | What Groww gives | What the design does |
| --- | --- | --- |
| Live prices | [Feed](https://groww.in/trade-api/docs/python-sdk/feed) for up to 1,000 instruments; each update is a price and a time | Index, 50 stocks, futures and options all stream |
| Order book | Best 5 buy and sell levels on the same feed | Used for spread checks and the order-flow estimate |
| Live volume and open interest | Only in the [quote call](https://groww.in/trade-api/docs/python-sdk/live-data), one instrument at a time | Polled on a fixed budget (below) |
| Candles | [1 minute to 1 month, from 2020](https://groww.in/trade-api/docs/python-sdk/backtesting); 30 days per request for 1 to 5 minutes | About 4,300 requests load 1-minute history for the index and 50 stocks |
| Options | Chain with open interest, volume and Greeks | Cross-checked against our own Black-Scholes values |
| Orders | [10 a second, 250 a minute](https://groww.in/trade-api/docs/python-sdk) | Capped at 5 a second, half of SEBI’s 10-a-second registration line |
| Target and stop together | [OCO orders](https://groww.in/trade-api/docs/python-sdk/smart-orders): cash with MIS, F&O with NRML, only after a position exists | Our own watcher covers the gap between fill and OCO, and closes NRML trades before the session ends |
| Login | API key with daily approval, or TOTP | TOTP, so the system can start unattended |

The live-data limit is 300 calls a minute, shared by all live-data requests. I assume the option chain counts towards it. The plan uses 222:

- NIFTY futures every second: 60
- 50 stock futures (volume and open interest) twice a minute: 100
- Option chain, nearest expiry every 5 seconds and next expiry every 30: 14
- Four active option contracts every 5 seconds: 48

Groww’s SDK 1.5.0 also defines message fields for volume and open interest, plus a detailed price topic that no public method uses. Groww support would have to confirm that it may be used, so nothing here depends on it.

**Access you need:** live and historical data need the [₹499 a month API plan](https://groww.in/pricing/futures-and-options). Orders need a [static IP registered with Groww](https://groww.in/blog/static-ip-api-trading-setup).

## System at a glance

```mermaid
flowchart TD
    feed["Groww live feed<br/>prices, 5-level order book"] --> rec
    rest["Groww requests<br/>candles, volume, option chain"] --> rec
    rec["Recorder and session clock<br/>every tick saved with its arrival time"] --> candles
    candles["Candle engine<br/>10 timeframes, index and 50 stocks, closed candles only"] --> out
    out["Independent output per timeframe<br/>trend, setup status, levels, confidence, reasons"] --> conf
    conf["Confirmation and filters<br/>1-hour setup, 15-minute confirmation, 5-minute entry<br/>then 50-stock agreement, options and news"] --> risk
    risk["Risk gate<br/>value after costs, position size, daily loss limit"] --> trade
    trade["Trade: entry, target, stop-loss<br/>dashboard, then paper orders, then Groww orders"]
    news["News and calendar<br/>filings, RBI, publishers"] -->|can block, never open| conf
    rec -->|ticks| watch["Live tick watcher<br/>fill, stop, target, cancel"]
    watch --> trade
```

The main column is the slow, careful path that approves trades. The live tick watcher is the fast path, which can only fill an approved entry, cancel it or close the trade.

**Language and tools**

- **Python 3.12 or newer for the whole engine.** Groww’s official SDK is Python, and one codebase means backtest and live run the same logic.
- **Speed is not the limit.** In a stripped-down test here, plain Python updated 51 instruments across 10 timeframes at about 370,000 ticks a second. Groww allows 10 requests a second.
- **Rust stays an option.** The candle engine sits behind a narrow interface, so it can be rewritten if live measurements show a need.
- **Dashboard in TypeScript**, fed live by the engine: market breadth since 9:15, the timeframe grid, stock cards and the open trade.
- **Storage:** Parquet files with DuckDB for market data, SQLite for signals, orders and the trade journal.

**Broker layer:** strategy code talks to one broker interface with three versions behind it: replay, paper and Groww. Rate limits, login, retries and duplicate-order protection live only there. Credentials come from environment variables and never enter the repository.

## Running candles and closed candles

A running candle can take us out of a trade or hold us back. Only a closed candle can approve an entry.

| Event | Running candle or live tick | Closed candle |
| --- | --- | --- |
| Stop-loss or target reached | Acts at once | Not waited for |
| Waiting setup becomes invalid | Cancels at once | Also cancels |
| Entry on a setup that is already confirmed | Fills when price reaches the zone | Not needed |
| New sweep, fair value gap, order block or structure shift | Shown as provisional only | Becomes a signal |
| Timeframe trend and confidence | Preview only | Official value |

Running and closed candles are separate types in the code. A pattern detector refuses a running candle, so this rule cannot be broken by accident.

**Worst-case rules when the order of events inside a candle is unknown**

- Stop and target inside the same 1-minute candle count as a stop.
- Entry and stop inside the same candle count as a loss.
- A gap through the stop fills at the first traded price, not at the stop.
- Every backtest and paper fill pays spread, slippage and full charges. Paper trading runs on live ticks, so it knows whether the stop or the target came first.

**No lookahead, no repainting**

- A small timeframe sees only the last closed candle of a larger one. From 9:15 to 10:15 the 1-hour reading comes from the previous session.
- A swing high exists only after the candles to its right have closed.
- Signals are written once and never edited. A later change is a new entry with its own time.
- An automatic test cuts each day at every minute and reruns it. Any earlier signal that changes fails the build.

**Session details**

- The 375-minute cash session does not divide evenly, so the last 30-minute, 1-hour and 4-hour candles are short. They are marked and never used as full candles.
- Since [7 December 2026](https://www.kotakneo.com/news/regulations/nse-new-closing-auction-and-f-and-o-trading-rules-from-7-december/) the closing auction runs 3:30 to 3:40 PM and F&O trades to 3:45 PM. Expiring index contracts stop at 3:30 PM. The daily candle therefore closes after the auction.
- Groww history stops at 1-minute detail. The system records its own ticks from day one, so running candles can later be replayed exactly.

## Timeframes

Ten timeframes run side by side: 1, 3, 5, 10, 15 and 30 minutes, 1 hour, 4 hours, daily and weekly. Each one publishes its own result whether or not the others agree.

**What every timeframe outputs**

| Field | Values |
| --- | --- |
| Trend | Up, down or sideways |
| Setup status | None, provisional, confirmed, invalidated or expired |
| Levels | Entry zone, stop-loss, target, nearest support and resistance |
| Confidence | Measured hit rate of similar past signals; reads “not yet calibrated” until there is enough data |
| Reasons | The rules that fired, such as “previous low swept, closed back inside” |
| Candle state and time | Running or closed, and the last candle used |

**How small timeframes confirm large ones**

This follows the 1-hour, 15-minute, 5-minute model in video 4, with the stricter sweep check from video 18. The long side is shown; shorts mirror it.

1. **Direction (weekly, daily, 4-hour).** A confirmed downtrend on the daily or 4-hour blocks longs.
2. **Setup (1-hour, then 30-minute).** A closed candle takes out the previous candle’s low and closes back inside its range. The unswept high becomes the target.
3. **Confirmation (15-minute, then 10-minute).** The same sweep-and-close-inside appears. A candle body then closes above the last bearish fair value gap or, if the fall left none, above the last swing high.
4. **Trigger (5-minute).** An order block or bullish fair value gap forms in the trade direction. Its edge is the entry.
5. **Final check (3-minute and 1-minute).** The latest closed candle on both agrees with the trade when price reaches the zone.

A trade is valid only when all five steps pass in that order. The waiting setup is cancelled if price reaches the stop or target first, or if no trigger appears within four 15-minute candles. That limit of four is a starting value, to be tuned in testing.

Before 10:15 the 1-hour step can only use yesterday’s candles. Trades in the 9:15 to 9:45 momentum window therefore need a setup carried over from the previous session.

## Index, 50 stocks and news

An index trade needs the stocks underneath it to agree. The index and all 50 companies run through the same candle and timeframe engine.

**Turning 50 stocks into one reading**

- **Weighted direction:** each stock’s signal counts by its index weight.
- **Participation:** the share of index weight moving the trade’s way. A long starts from at least 55%, a value to be tuned.
- **Concentration:** if five heavy stocks supply most of the move, confidence drops.
- **Futures activity:** price up with open interest up is a long build-up; price up with it down is short covering. The two falling cases are short build-up and long unwinding.
- **Sector ranking:** strongest and weakest sectors since 9:15, and distance from the 52-week high, as in videos 7 and 21.

Each stock also gets its own card, copying the fields shown in videos 17 and 19: rank, open-interest change, position against VWAP, order block, support, two resistances and reward-to-risk.

The NIFTY 50 list is stored with dates. [BSE replaced Wipro on 30 September 2026](https://www.angelone.in/news/market-updates/bse-to-enter-nifty-50-replace-wipro-from-september-30-2026), so a test on August data must still use Wipro. The spot index has no volume of its own, so VWAP and volume come from NIFTY futures.

**News**

News can block a trade or shrink it. It never opens one.

1. Collect exchange filings, RBI and economic calendar events, and publisher feeds whose terms allow it. Groww’s API documentation lists no news service.
2. Remove duplicates and link each item to a company, a sector or the whole index.
3. Score direction, importance and type with a finance language model (FinBERT, the model used in video 1) running on your machine.
4. Let the score fade with time.
5. Stop new entries around scheduled events such as RBI policy, the Budget and a company’s own results.

Every item keeps the time our system first saw it, and tests use only that time. Old news archives rarely record it, so the news filter has to prove itself on data collected from now on.

## Entry, target and stop-loss

Every trade idea carries an entry, a stop and a target from the chart, then has to survive costs before it is shown as tradable.

| Part | Rule for a long |
| --- | --- |
| Entry | Limit order at the edge of the 5-minute order block or fair value gap |
| Stop-loss | Below the sweep wick, plus a small buffer (one tenth of average true range to start) |
| Target | The unswept high from the 1-hour setup |
| Minimum reward-to-risk | 1:2 before costs |
| Expected value | Win chance × net win, minus loss chance × net loss, must be above zero |
| Early exit | A 5-minute candle closes against the structure that justified the trade |
| Clock | No new entries after 3:00 PM; everything closed by 3:20 PM |
| Daily limit | Trading stops after a 2% loss on the day or three losing trades |

**Worked example: buying a call**

NIFTY is at 25,900 with a stop 40 points away and a target 80 points away. The 25,900 call has 4 days left, 14% implied volatility and a 65-unit lot. Values are Black-Scholes prices one hour after entry, with 0.5 points of slippage each way and Groww’s charges.

| Per lot | Index points | Option premium | Rupees after costs |
| --- | --- | --- | --- |
| Entry | 25,900 | 160.0 |  |
| Target hit | +80 | 204.2 | +₹2,726 |
| Stop hit | −40 | 139.2 | −₹1,490 |
| Reward-to-risk | 2.00 | 2.11 | 1.83 |

The trade needs to win 35.3% of the time to break even, against 33.3% on paper. With ₹2,00,000 of capital and 1% risk, the budget is ₹2,000, which buys one lot.

**Why futures scalps are not the default**

Video 6 shorts NIFTY futures with a 14.06-point stop and an 85.31-point target, shown as 6.07 reward-to-risk. Charges on one lot come to about ₹1,000, or 15.4 points. A stopped trade therefore loses 29.4 points, not 14, and the real ratio is about 2.4. Most of that is securities transaction tax, which [rose to 0.05% on futures sales in April 2026](https://www.angelone.in/news/market-updates/stt-hike-in-budget-2026-27-what-changes-for-futures-traders).

**Options checks before a buy**

- Delta between 0.45 and 0.60, a tight bid-ask gap and enough open interest.
- Implied volatility and India VIX compared with the volatility the index is actually showing. Expensive options are skipped, especially before events that can deflate them.
- Open-interest walls marked as levels. In video 8, calls outweigh puts 5.2 to 1 at 26,000, and puts outweigh calls 3.3 to 1 at 25,700.
- Greeks and prices tested against your reference sheets. My first run gives 10.4506 for the sample call, matching the sheet.

## Tests before real money

No design can promise profit. SEBI found that [87.7% of individual F&O traders lost money in FY26](https://www.businesstoday.in/markets/story/rs91685-cr-lost-88-of-individual-traders-lost-money-in-fy26-options-drove-92-of-losses-550474-2026-08-21). The system therefore has to earn each step, in this order:

1. **No repainting.** The minute-by-minute replay test passes on every recorded day.
2. **Walk-forward test.** Rules are tuned on older data and scored on the next unseen period, rolling from 2020. The latest six months stay untouched until the end.
3. **Better than luck.** Results beat random entries that use the same stop, target and holding time.
4. **Positive after costs.** Across at least 200 unseen trades, the low end of the 95% range for average profit is above zero, adjusted for how many ideas were tried.
5. **Paper trading.** At least 30 trading days on live data, with fills no worse than the test assumed.
6. **One lot, with your approval on each order.** Automatic orders stay off until you turn them on.

Every pattern from the videos starts with zero influence and gains weight only by passing steps 2 to 4.

## Build order

| Stage | What you get | Done when |
| --- | --- | --- |
| 1. Data | Groww connection, tick recorder, market-hours calendar | One full session recorded with no unexplained gaps |
| 2. Candles | Running and closed candles on ten timeframes | Closed candles match Groww’s, and the repaint test passes |
| 3. Signals | Sweep, fair value gap, order block, structure shift; output per timeframe; confirmation steps | Hand-checked charts match the signals |
| 4. Market context | 50-stock breadth, futures activity, option chain, Greeks | Greeks match your reference sheets |
| 5. Backtest | Worst-case fills, full charges, walk-forward report | Steps 1 to 4 of the tests are reported, pass or fail |
| 6. News | Collection, matching, scoring, event blocks | Items are linked to the right company on a checked sample |
| 7. Dashboard and paper trading | Live screen, paper orders, daily report | 30 trading days completed |
| 8. Live orders | Groww orders with approval, OCO protection, kill switch | Your decision, after stage 7 |

## Sources

Checked on 25 December 2026.

- Groww API: [overview and limits](https://groww.in/trade-api/docs/python-sdk), [feed](https://groww.in/trade-api/docs/python-sdk/feed), [live data](https://groww.in/trade-api/docs/python-sdk/live-data), [historical candles](https://groww.in/trade-api/docs/python-sdk/backtesting), [smart orders](https://groww.in/trade-api/docs/python-sdk/smart-orders), and the published SDK package, version 1.5.0
- [Groww F&O charges](https://groww.in/pricing/futures-and-options)
- [Market timings and settlement from 7 December 2026, Kotak Neo](https://www.kotakneo.com/news/regulations/nse-new-closing-auction-and-f-and-o-trading-rules-from-7-december/)
- [Retail algo rules and the 10-orders-a-second line, Fyers](https://fyers.in/blog/sebi-algo-trading-rules-and-regulations-in-india/)
- [NIFTY lot size of 65, Angel One](https://www.angelone.in/news/market-updates/nse-revises-lot-sizes-for-index-derivatives-from-december-2025-nifty-lot-size-to-reduce-to-65)
- [SEBI’s FY26 study of individual F&O traders, Business Today](https://www.businesstoday.in/markets/story/rs91685-cr-lost-88-of-individual-traders-lost-money-in-fy26-options-drove-92-of-losses-550474-2026-08-21)
- [NSE’s data service for AI tools](https://www.nseindia.com/nse-mcp)
