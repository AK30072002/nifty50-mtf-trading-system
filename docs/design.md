# NIFTY 50 trading system: requirements and architecture

25 December 2026

The system watches live orders in the 50 NIFTY stocks and paper trades options on what it sees. The older chart setups lost ₹108 a trade on 12 years of real prices ([backtest results](backtest.md)), so they now trade only when the live odds make them worth their costs. One new setup, day trend, made money on the same prices ([what the reel added](reel.md)). Real orders stay locked.

## Decisions made

| Decision | Choice | Effect |
| --- | --- | --- |
| What to trade | Buying NIFTY options and options on the 50 stocks | Loss is limited to the premium. Option selling needs margin beyond this capital |
| Capital | ₹50,000 of paper money | One position at a time |
| Risk | Up to 5% of capital (₹2,500) per trade, 20% per day, three losing trades a day | Stops have room: never closer than one average 5-minute range |
| Futures scalping | The signal comes from NIFTY price and futures order flow; an option carries the trade | Charges fall from about 15 index points to about 2, and no futures margin is needed |
| Closing auction | Paper only, at most ₹1,500 of premium | It cannot reach real money, whatever its results |
| Testing | Live market only, on paper money | Every setup is scored on live prices, and a setup that keeps losing is watched instead of traded |
| Live data | A free, read-only Upstox token | Prices, volume, order books, history and option prices for paper trading, with no Groww plan |
| Real orders | Locked until paper results reach 90% winning trades and a real profit | See “What unlocks real orders” |
| Earlier code | Fresh start | The old repositories were not opened |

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
| Video 6 | NIFTY footprint short. Resistance broke on 285 lots of buying, but the candle closed as an inverted hammer. He sold after the next candle confirmed, for 1:2. The Big Trades tool showed the 285 lots were one single trade, which allowed an earlier entry for about 6R | Failed-breakout strategy: break, weak close, confirming candle. Order flow can veto it. The largest single trades are listed |
| Video 7 | Market Lab dashboard: every F&O stock since 9:15, sector map, order blocks, gaps, sweeps | Dashboard layout and pattern list |
| Video 8 | Open interest: 26,000 and 25,700 as breakout levels | Option walls, and a watch for fast moves when one breaks |
| Video 9 | Sensex put rising from 11 to 268 in the closing auction | Paper-only closing-auction strategy with a small fixed premium |
| Video 10 | How market makers earn: spread, time decay, and volatility sold above what occurs | Implied against actual volatility; option selling only when implied is higher |
| Video 11 | Put-call parity | A live check that option quotes are consistent |
| Video 12 | Gold. Price was rejected at a level it could not break, and aggressive sellers were absorbed without moving it. He sold only when a strong candle broke down and lost the previous day’s value-area high, for 1:2 | Value-area strategy. Heavy selling alone is not a signal; the strong close through the level is |
| Video 13 | Finding strategies on Google Scholar and SSRN | Published evidence on option buying and selling before adding a rule |
| Video 14 | 14 option ideas, from implied volatility to tail-risk hedging | Checklist for the options engine, including event premium and gamma exposure |
| Video 15 | Fincept Terminal, awesome-quant, Machine Learning for Trading | Library shortlist |
| Video 16 | 12 testing ideas, from walk-forward to multiple testing | The test plan |
| Video 17 | Zydus: large orders, order block confirmed, entry above it, exit when momentum faded | Stock card fields; exit on lost momentum |
| Video 18 | A wick through a high is only a clue | The sweep confirmation rule |
| Video 19 | Rank 212 stocks, then focus on the top three each side | Ranked stock list, long and short |
| Video 20 | Squared moves add up to elapsed time | Volatility measured from small time steps |
| Video 21 | NSE’s free data link for Claude: sectors near their 52-week high, the top 10 stocks in the top three sectors, and the fastest-climbing sector in about three months (Defence) | Sector ranking, distance from the 52-week high, ranked stock list |

The Tamil speech in videos 6, 12 and 21 was transcribed with an open speech model and read together with the charts. Names and numbers were checked against the screen, but small errors are possible. Profit figures shown in the videos were not checked and are not used.

## Live order flow

This is the main part of the system. It comes from videos 17 and 19, which show which stocks big orders are going into, and video 2, which turns evidence into odds.

**Order push, for each stock**

`order push = (rupees bought − rupees sold) ÷ rupees that usually trade in the same minutes`

- A trade counts as buying when it meets the seller’s price, and as selling when it meets the buyer’s price. Between the two, the last price change decides. The live feed does not state the side, so it has to be inferred.
- The usual trade comes from the last 20 or so trading days, minute by minute.
- Stocks are ranked by push over 5 and 30 minutes and by which side of VWAP they are on.

**What it does to NIFTY**

`points added = NIFTY’s previous close × stock’s index weight × stock’s price change`

The 50 results should add up to roughly NIFTY’s own move. The dashboard shows both, so you can see if a weight is out of date.

**Live odds**

`odds up = 1 × 1.04 (above VWAP) × 1.04 (futures orders) × 1.06 (stocks agreeing) = 1.15, or 53%`

- Video 2 uses ×1.17, ×1.23 and ×1.18, which gives 63%. On real NIFTY prices from 2011 to 2023 those moments were right 51% to 52% of the time, so the system starts from measured values instead.
- Orders in the 50 stocks and waiting orders cannot be measured from old prices. They start at ×1.00, which means not proven yet, and can move quickly.
- Each reading is checked against what NIFTY does next: one average 5-minute range up, or the same distance down.
- After every check all multipliers are corrected. Evidence that keeps being wrong fades towards ×1.00 or below.

**Do stocks follow their orders?**

NIFTY alone gives one answer at a time, so proof would take weeks. Every 15 minutes the system also checks all 50 stocks: did those with net buying rise more than NIFTY explains, and those with net selling fall more? Taking out each stock’s usual share of NIFTY’s move (its beta) leaves many more independent answers.

**The base: every trade climbs down the timeframes**

All on candles that are still forming.

| Step | Timeframe | Question |
| --- | --- | --- |
| Trend | 1 hour and 4 hours | Up, down or sideways? With a trend, only trades that go with it. Sideways, only from the edge of the range back inside |
| Setup | 15 minutes | At least one setup with a clear reason, meaning somebody on the other side has to trade: a sweep (stop-losses forced out), a range that breaks (the wrong side gets out), or the return to a broken high or low of the 1- or 4-hour chart. A fair value gap, order block, pullback to the average or level may support it but never starts a trade. Sideways two ideas must agree |
| Entry | 5 minutes | Price breaks the previous 5-minute candle our way, and the live orders of the 50 stocks or the future are behind it |

- **15m setup, 5m entry** is the main trade. Its target is a level of the 1- or 4-hour chart and may be days away.
- **5m setup, 1m entry** steps in when the 5 minutes have not confirmed for a quarter of an hour. Half the risk, at most 90 minutes.
- **Pullback trade**: while the 15 minutes run far ahead of their average and the 5 minutes turn, a small trade against them back to the average. Two fifths of the risk, at most an hour. It may stand beside an open main trade.

Day trend, momentum and stock block may trade too, but only when the 1-hour trend agrees and the 4-hour trend is not against them. Order flow and the older chart setups are scored on live prices without trading. `account` in the settings changes that.

**Overnight only with your yes**

Every trade is closed by 3:20 PM. From 3:00 PM the page asks about a main trade that is at least half a stop distance ahead, with the 1-hour trend intact, the target not reached, and an option that does not end that day. It shows the result, what is left to the target, and news against the trade. With your yes it stays until 3:20 PM of the next trading day, and you are asked again. Without an answer it is closed. News after the close can open the market beyond the stop, so a held trade can lose more than planned.

**Is NIFTY going anywhere?**

Before a trade the system reads the pace on the live price: how much of the ground covered in the last hour was real progress, and whether price has left the range of the last 90 minutes.

| Pace | Meaning | What happens |
| --- | --- | --- |
| Moving, or running | At least 30% of the last hour's ground was progress (chance gives 13%), or price left the range and keeps going | Trades with the move are allowed |
| Sideways, or unclear | Inside the range and getting nowhere | The system waits. Only failed breakouts, scalps and multi-timeframe setups may trade, and only from the edge of the range |

A setup that has to wait is still followed on the scoreboard as “while waiting”, so you can see whether waiting helps. In the first half hour there is no pace yet, and the setups follow their own rules.

**The four live setups**

| Setup | Entry | Exit |
| --- | --- | --- |
| Day trend (NIFTY option) | Once a day from 9:50 AM to 2:15 PM: price on one side of VWAP, the 5m, 15m and 1h trends agreeing, and a day that is already trending | Stop 2 average 5-minute ranges, target 6, or 3:20 PM |
| Momentum (NIFTY option) | At most once a day for each start, from 9:45 AM to 2:15 PM, inside the forming candle: the last hour went one way, or price has left its range and stays outside with the 50 stocks behind it. Price is on the right side of VWAP and orders are not against it | Stop 1.2 average 5-minute ranges, or behind the broken range. Target 6, or 3:20 PM. No early exit |
| Order flow (NIFTY option) | Orders in the 50 stocks lean one way, at least four more pieces of live evidence agree than disagree, neither VWAP nor futures orders disagree, and the live odds for that side are at least 50% | 1:2 target, stop, 3:20 PM, or when stock and futures orders turn round |
| Stock block (stock option) | One of the top three stocks on either side. A burst of at least 2.5 times the usual trade leaves a price zone, then price moves out of it on the right side of VWAP with orders still coming | 1:2 target, stop behind the zone, 3:20 PM, or when momentum fades |

Day trend comes from [the reel’s list](reel.md) and has 13 years of history behind it. It now acts inside the forming candle too. The other three are on trial: one lot each, at most ₹5,000 lost on trial trades in a day, until 30 live results are in. After that they trade only if the evidence makes them worth their costs. The chart setups follow the same rule, without a trial.

**Open projects checked**

| Project | What it does | Used here |
| --- | --- | --- |
| [OpenAlgo](https://github.com/marketcalls/openalgo) | Trading platform with many brokers | No. It would add a second server to run |
| [OrderFlowMap](https://github.com/Azhagesan-dev/OrderFlowMap) | Live order-flow chart for one symbol, needs OpenAlgo | No code used. It infers buying and selling in a similar way |
| [fyers-websockets](https://github.com/marketcalls/fyers-websockets) | 50-level order book for NIFTY futures | No. It needs a Fyers account and covers orders waiting, not all 50 stocks |

None of these three ranks live orders across the 50 stocks and links them to NIFTY, so that part was written here.

## What a trade is worth

Every trade is valued before it is taken. A trade with an average result below zero is refused.

1. **Movement.** A forecast from the last 5 minutes, half hour, today, yesterday, the last week and India VIX.
2. **Endings.** The forecast and the odds give the chance of stop, target or running out of time.
3. **Option price at each ending**, including the value lost to time, the bid-ask gap, slippage and charges.
4. **Contract.** The strike and expiry with the best average, from the next two NIFTY expiries, that fits the ₹2,500 risk limit.
5. **Size.** One lot on this account. A larger account takes up to half of what Kelly’s rule allows. With real money, a trade that is too big for the account is refused.

The open trade shows its chance of a profit, average result, average loss in the worst 1 in 20 cases, and the capital it needs to be a sensible bet.

## Where the references conflict

| Conflict | Decision |
| --- | --- |
| Video 4 accepts a sweep once the candle closes back inside; video 18 also wants a fair value gap to fail or structure to break | Both apply. Video 4’s rule marks the 1-hour setup, and video 18’s check is added at the confirmation step |
| Videos 4, 12, 17 and 18 treat a pattern as a trade; videos 2 and 5 say it only shifts the odds | Patterns propose trades. Tested probability after costs decides |
| Videos 6 and 12 need the volume bought and sold at each price; Groww does not document it | Read from Upstox |
| Video 9 trades the closing auction, but the rules have changed. Since 7 December 2026, expiring contracts [settle on the 3:00 to 3:30 PM average](https://zerodha.com/z-connect/updates/changes-to-closing-auction-session-cas-from-december-7-2026), not on the auction price | Paper only. It buys a contract that does not expire that day and sells it before 3:45 PM |
| Videos 7, 17 and 19 track the whole F&O list (212 stocks in video 19); your brief names the NIFTY 50 | The 50 constituents. The list can be widened later |
| Image 1 offers setups all day; video 4 needs a finished 1-hour candle | Early trades use the previous session’s 1-hour setup |

## What the Groww API allows

Groww is needed only for real orders, or if you prefer its data. Paper trading runs on Upstox alone.

Groww covers live prices, candles back to 2020, the option chain and orders. Its documented live feed carries no traded volume, so a true footprint needs a second data source.

| Need | What Groww gives | What the design does |
| --- | --- | --- |
| Live prices | [Feed](https://groww.in/trade-api/docs/python-sdk/feed) for up to 1,000 instruments; each update is a price and a time | The index and 50 stocks stream; futures and options are polled |
| Live volume and open interest | Only in the [quote call](https://groww.in/trade-api/docs/python-sdk/live-data), one instrument at a time | Polled on a fixed budget (below) |
| Candles | [1 minute to 1 month, from 2020](https://groww.in/trade-api/docs/python-sdk/backtesting); 30 days per request for 1 to 5 minutes | Downloaded once and stored; later runs fetch only what is missing |
| Options | Chain with open interest, volume and Greeks | Cross-checked against our own Black-Scholes values |
| Orders | [10 a second, 250 a minute](https://groww.in/trade-api/docs/python-sdk) | Limits are enforced in one place, with a share kept free for exits |
| Target and stop together | [OCO orders](https://groww.in/trade-api/docs/python-sdk/smart-orders): cash with MIS, F&O with NRML, only after a position exists | Our own watcher covers the gap between fill and OCO, and closes NRML trades before the session ends |
| Login | API key with daily approval, or TOTP | TOTP, so the system can start unattended |

The live-data limit is 300 calls a minute, shared by all live-data requests. The plan uses about 160:

- NIFTY futures every second: 60
- One stock future every 1.5 seconds, so all 50 refresh in about 75 seconds: 40
- Option chain once a minute: 1
- The open option, up to once a second: 60

Groww’s SDK 1.5.0 also defines message fields for volume and open interest, plus a detailed price topic that no public method uses. Volume is used if it arrives; nothing depends on it.

**Access you need:** live and historical data need the [₹499 a month API plan](https://groww.in/pricing/futures-and-options). Only orders need a [static IP registered with Groww](https://groww.in/blog/static-ip-api-trading-setup); data and paper trading do not.

## System at a glance

```mermaid
flowchart TD
    feed["Live feed (Upstox)<br/>price, volume and order book, 50 stocks"] --> rec
    rest["Requests<br/>history and option chain"] --> rec
    rec["Recorder and session clock<br/>every tick saved with its arrival time"] --> candles
    candles["Candle engine<br/>10 timeframes, index and 50 stocks, closed candles only"] --> out
    out["Independent output per timeframe<br/>trend, setup status, levels, hit rate, reasons"] --> conf
    conf["Confirmation and filters<br/>1-hour setup, 15-minute confirmation, 5-minute entry<br/>then live odds, 50-stock orders and news"] --> risk
    risk["Risk gate<br/>value after costs, position size, daily loss limit"] --> trade
    trade["Trade: entry, target, stop-loss<br/>dashboard and paper orders; Groww orders stay locked"]
    news["News and calendar<br/>filings, RBI, your event list"] -->|can block, never open| conf
    rec -->|ticks| watch["Live tick watcher<br/>fill, stop, target, cancel"]
    watch --> trade
```

The main column is the path for chart setups, which wait for closed candles. Day trend needs only the closed 5-minute candle, VWAP and the trends. The two order-flow setups read live trades directly. All of them pass the same risk gate.

**Language and tools**

- **Python 3.11 or newer for the whole engine.** Groww’s official SDK is Python, and one codebase means backtest and live run the same logic.
- **Speed is not the limit.** In a stripped-down test here, plain Python updated 51 instruments across 10 timeframes at about 370,000 ticks a second. Groww allows 10 requests a second.
- **Rust stays an option.** The candle engine sits behind a narrow interface, so it can be rewritten if live measurements show a need.
- **Dashboard in plain JavaScript**, served on your own computer only. It shows the timeframe grid, chart, open trade, footprint, option chain, 50 stocks, results and the live lock.
- **Storage:** Parquet files for candles, compressed files for ticks, SQLite for the trade journal.

**Broker layer:** strategy code talks to one broker interface with made-up prices, recorded days, paper trading or Groww behind it. Rate limits, login, retries and duplicate-order protection live only there. Credentials come from environment variables and never enter the repository.

## Running candles and closed candles

This section is about the chart setups. A running candle can take us out of a trade or hold us back, but only a closed candle can approve an entry. The two order-flow setups do not use candles for entries at all.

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
- An automatic test cuts the data at several points and reruns it. Any signal that differs fails the test.
- A second test runs the strategies on random prices, where no profit is possible. A profit there would mean the code can see the future.

**Session details**

- The 375-minute cash session does not divide evenly, so the last 30-minute, 1-hour and 4-hour candles are short. Those of half length or less are left out of pattern rules.
- Since [7 December 2026](https://www.kotakneo.com/news/regulations/nse-new-closing-auction-and-f-and-o-trading-rules-from-7-december/) the closing auction runs 3:30 to 3:40 PM and F&O trades to 3:45 PM. Expiring index contracts stop at 3:30 PM. The daily candle therefore closes after the auction.
- Groww history stops at 1-minute detail. The system records its own ticks from day one, so any recorded day can be replayed price by price.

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

A trade is valid only when all five steps pass in that order. The waiting setup is cancelled if price reaches the stop or target first, or if a step takes too long: twelve 15-minute candles for the confirmation, then four for the trigger. Both are starting values to be tuned.

Before 10:15 the 1-hour step can only use yesterday’s candles. Trades in the 9:15 to 9:45 momentum window therefore need a setup carried over from the previous session.

## Index, 50 stocks and news

An index trade needs the stocks underneath it to agree. The index and all 50 companies run through the same candle and timeframe engine.

**Turning 50 stocks into one reading**

- **Weighted direction:** each stock’s signal counts by its index weight.
- **Participation:** the share of index weight moving the trade’s way. A long starts from at least 55%, a value to be tuned.
- **Concentration:** if five stocks supply more than 80% of the move, the index trade is refused.
- **Futures activity:** price up with open interest up is a long build-up; price up with it down is short covering. The two falling cases are short build-up and long unwinding.
- **Stock trades** need the stock itself leaning the same way, and most of the index not moving against it.
- **Sector ranking:** strongest and weakest sectors since 9:15, and distance from the 52-week high, as in videos 7 and 21.

Each stock also gets its own card, based on videos 17 and 19: rank, strength, trend and open-interest class. Order blocks, support and resistance appear in its timeframe grid.

The NIFTY 50 list is stored with dates. [BSE replaced Wipro on 30 September 2026](https://www.angelone.in/news/market-updates/bse-to-enter-nifty-50-replace-wipro-from-september-30-2026), so a test on August data must still use Wipro. The spot index has no volume of its own, so order flow comes from NIFTY futures.

**News**

News can block a trade or shrink it. It never opens one.

1. Collect NSE filings, results and board-meeting notices, and RBI press releases. Groww’s API documentation lists no news service.
2. Remove duplicates and link each item to a company, a sector or the whole index.
3. Score direction with FinBERT, the model used in video 1, if you install it. Otherwise a small finance word list is used.
4. Let the score fade with time.
5. Stop new entries around events you list in the settings file, such as RBI policy, the Budget and company results.

Every item keeps the time our system first saw it, and tests use only that time. Old news archives rarely record it, so the news filter has to prove itself on data collected from now on.

## Strategies

All of them pass the same filters, costs and risk limits.

| Strategy | From | Rule |
| --- | --- | --- |
| Day trend | The reel, project 12 | See “Live order flow” |
| Order flow, stock block | Videos 2, 17 and 19 | See “Live order flow” |
| Multi-timeframe | Videos 4 and 18 | The five steps above |
| Failed breakout | Video 6 | A level breaks, the 5-minute candle closes back inside with a long wick, and the next candle confirms |
| Value-area break | Video 12 | A strong 5-minute candle closes through the previous day’s value-area edge |
| Opening range | Video 3 | A 5-minute close outside the first 15 minutes, before 11:00 AM |
| Scalp | Video 6, repaired | The failed breakout on 3-minute candles. The stop is at least one average 5-minute range, and the target must be worth four times the costs or the trade is dropped |
| Closing auction | Video 9 | A small option bought minutes before 3:30 PM in the direction of the last half hour. Paper only |

## Entry, target and stop-loss

Every trade idea carries an entry, a stop and a target from the chart. The table shows the multi-timeframe strategy; the others use their own levels and the same limits.

| Part | Rule for a long |
| --- | --- |
| Entry | Limit order at the edge of the 5-minute order block or fair value gap |
| Stop-loss | Below the sweep wick plus a small buffer, and never closer than one average 5-minute range |
| Target | The unswept high from the 1-hour setup |
| Minimum reward-to-risk | 1:2 before costs; 1:1.5 for scalps |
| Expected value | For real money, the strategy’s average paper result after charges must be above zero over at least 30 trades |
| Early exit | A 5-minute candle closes against the structure that justified the trade |
| Clock | No new entries after 3:00 PM; everything closed by 3:20 PM; only multi-timeframe trades from 12:00 to 1:00 PM |
| Daily limit | Trading stops after a 20% loss on the day or three losing trades |

**Worked example: buying a call**

NIFTY is at 25,900 with a stop 40 points away and a target 80 points away. The 25,900 call has 4 days left, 14% implied volatility and a 65-unit lot. Values are Black-Scholes prices one hour after entry, with 0.5 points of slippage each way and Groww’s charges.

| Per lot | Index points | Option premium | Rupees after costs |
| --- | --- | --- | --- |
| Entry | 25,900 | 160.0 |  |
| Target hit | +80 | 204.2 | +₹2,726 |
| Stop hit | −40 | 139.2 | −₹1,490 |
| Reward-to-risk | 2.00 | 2.11 | 1.83 |

The trade needs to win 35.3% of the time to break even, against 33.3% on paper. With ₹20,000 of capital and 10% risk, the budget is ₹2,000, which allows one lot costing about ₹10,400. With ₹5,000 this trade is not possible.

**Why scalps are not traded in futures**

Video 6 shorts NIFTY futures with a 14.06-point stop and an 85.31-point target, shown as 6.07 reward-to-risk. Charges on one lot come to about ₹1,000, or 15.4 points. A stopped trade therefore loses 29.4 points, not 14, and the real ratio is about 2.4. Most of that is securities transaction tax, which [rose to 0.05% on futures sales in April 2026](https://www.angelone.in/news/market-updates/stt-hike-in-budget-2026-27-what-changes-for-futures-traders).

**Options checks before a buy**

- The best average result after costs, a bid-ask gap under 3% of the premium and enough open interest.
- Never a contract that expires today. Stock options are also skipped the day before expiry, because they settle in shares.
- Movement expected against movement paid for. If the option is dear, the average result falls below zero and the trade is refused.
- Open-interest walls are shown on the dashboard. They do not block trades.
- Greeks and prices are tested against your reference sheets: the sample call gives 10.4506, matching the sheet.

## What unlocks real orders

You asked for at least 9 winning trades in 10. No design can promise that, so it is a lock instead: real orders stay off until paper trading shows all of these.

| Check | Needed |
| --- | --- |
| Winning trades | 90% |
| Closed paper trades | 50 |
| Trading days | 30 |
| Profit earned per ₹1 lost | ₹1.20 |
| Deepest fall in capital | Under 25% |
| Chance it is skill, not luck | 95% |

Each real order then also needs your approval on the dashboard. The closing-auction strategy is excluded for good.

**Why a win rate alone is not enough.** The same 2,480 random-price entries were tested with different target sizes, after charges:

| Target, compared with the stop | Trades won | Win rate needed to break even |
| --- | --- | --- |
| 0.15 times | 68% | 96% |
| 0.25 times | 78% | 88% |
| 0.5 times | 65% | 73% |
| 1 times | 50% | 55% |
| 2 times | 36% | 37% |
| 3 times | 31% | 27% |

Smaller targets win more often, up to the point where charges eat the win itself. Even the best row stops at 78% and still loses money. These are random prices, so they show the effect of target size only. Your own data can be tested the same way with `n50 backtest`. In the last row, trades still open at the time limit are why winning 31% is not a profit.

## What has been tested

| Test | Result |
| --- | --- |
| 112 automatic tests | All pass |
| Random prices, 4,800 made-up days per strategy | Every strategy averages zero before costs, within error. The code does not see the future |
| Full day from history to orders with a pretend broker | Every unit bought was sold, and a stop was placed each time |
| Recorded day replayed | Same trades as the first run |
| Day trend on real NIFTY history, 2011 to February 2023 | 1,402 trades, 38% won, +₹369 a trade after charges |
| The same, 2017 to 2023 only | 633 trades, 36% won, +₹231 a trade; likely range −₹30 to +₹504 |
| A fairly priced option with no signal | Valued at exactly minus its costs, so the calculation does not invent profit |
| Chart setups on real NIFTY history, 2011 to February 2023 | Loses money: 3,821 trades, 37% won, −₹108 a trade after charges |
| The same with the 50-stock check, 2017 to 2023 | 543 trades, 40% won, +₹23 a trade; too close to zero to call a profit |
| 45 stocks, 2017 to 2023 | Signals no better than a random direction |
| Live odds in a made-up market where orders do predict price | The system finds it: 209 of 277 checks right, and the 50-stock order test is sure within 6 days |
| The same where orders predict nothing | The system does not invent it: 96 of 204 right, no better than a coin, and the order test says 53% |
| Start-up on a stand-in for Upstox | Works |
| Real Upstox or Groww account | Not tested yet |

SEBI found that [87.7% of individual F&O traders lost money in FY26](https://www.businesstoday.in/markets/story/rs91685-cr-lost-88-of-individual-traders-lost-money-in-fy26-options-drove-92-of-losses-550474-2026-08-21). The chart setups, as they stand, would have been part of that majority. Day trend did better on the same prices but is not proven, and the order-flow setups have no live results yet.

## Next steps

1. Run the demo and look at the dashboard.
2. Create the free Upstox token, run `n50 check`, then run `n50 paper` on trading days.
3. After about two weeks, read the live scoreboard, the order test and the odds panel.
4. Look at the Groww API plan and a static IP only if the lock opens.

## Sources

Checked on 25 December 2026.

- Groww API: [overview and limits](https://groww.in/trade-api/docs/python-sdk), [feed](https://groww.in/trade-api/docs/python-sdk/feed), [live data](https://groww.in/trade-api/docs/python-sdk/live-data), [historical candles](https://groww.in/trade-api/docs/python-sdk/backtesting), [smart orders](https://groww.in/trade-api/docs/python-sdk/smart-orders), and the published SDK package, version 1.5.0
- [Groww F&O charges](https://groww.in/pricing/futures-and-options)
- [Market timings and settlement from 7 December 2026, Kotak Neo](https://www.kotakneo.com/news/regulations/nse-new-closing-auction-and-f-and-o-trading-rules-from-7-december/)
- [Retail algo rules and the 10-orders-a-second line, Fyers](https://fyers.in/blog/sebi-algo-trading-rules-and-regulations-in-india/)
- [NIFTY lot size of 65, Angel One](https://www.angelone.in/news/market-updates/nse-revises-lot-sizes-for-index-derivatives-from-december-2025-nifty-lot-size-to-reduce-to-65)
- [SEBI’s FY26 study of individual F&O traders, Business Today](https://www.businesstoday.in/markets/story/rs91685-cr-lost-88-of-individual-traders-lost-money-in-fy26-options-drove-92-of-losses-550474-2026-08-21)
- [NSE’s data service for AI tools](https://www.nseindia.com/nse-mcp)
- [Upstox read-only Analytics Token](https://upstox.com/developer/api-documentation/analytics-token/)
