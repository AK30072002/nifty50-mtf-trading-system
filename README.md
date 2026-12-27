# NIFTY 50 live order-flow desk

Shows where live orders are going in the 50 NIFTY stocks, what that does to NIFTY, and paper trades NIFTY and stock options on it. The dashboard runs on your own computer.

**Status: ready for live paper trading. Real orders are locked.** It has been tested with made-up prices and a stand-in for Upstox, not yet with a real Upstox account.

- **Day trend** made ₹369 a trade after charges on NIFTY prices from 2011 to 2023, winning 38% of the time. In the later years it made ₹231, which is not enough to call proven ([docs/reel.md](docs/reel.md)).
- **Timeframes are the base.** 1 hour and 4 hours give the trend, 15 minutes the setup, 5 minutes the entry, 1 minute the entry for scalps. Trades close by 3:20 PM; the page asks you before it holds one overnight.
- **Waiting and momentum.** The system waits while NIFTY goes sideways. When it runs, the momentum setup goes with it, inside the forming candle. On old prices that made 8 to 16 points a trade before costs of about 5, and won only one time in four.
- **The timeframe trades, momentum and stock block** are on trial, one lot each until 30 live results are in. Order flow is scored, not traded.
- **The older chart setups** lost money on 12 years of prices ([docs/backtest.md](docs/backtest.md)). They are followed and scored, not traded.

The rules, formulas and sources are in [docs/design.md](docs/design.md).

## Start with the demo (no account needed)

You need Python 3.11 or newer and Git. On Windows, open PowerShell:

```powershell
git clone https://github.com/AK30072002/nifty50-mtf-trading-system.git
cd nifty50-mtf-trading-system
py -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\n50 demo
```

On Linux or macOS, use `python3 -m venv .venv`, `.venv/bin/pip` and `.venv/bin/n50` instead.

The dashboard opens at http://127.0.0.1:8050 after about half a minute. Prices are made up and run at 60 times real speed. Press Ctrl+C in the terminal to stop. The commands below leave out the `.venv\Scripts\` part.

## Live paper trading (free)

1. Open an Upstox account. On its Developer Apps page, open the Analytics tab and create an Analytics Token ([Upstox’s guide](https://upstox.com/developer/api-documentation/analytics-token/)). It is free, lasts a year and cannot place orders. No static IP is needed.
2. Copy `.env.example` to `.env` and put the token after `UPSTOX_ACCESS_TOKEN=`. Never share this file or paste the token into a chat. Git ignores it.
3. Run `n50 check`. It tests the stock list, price history, option chain and live feed.
4. On a trading day, run `n50 paper` before 9:15 AM and leave it running until 3:45 PM. Start it fresh each morning. The first run downloads history, which takes a few minutes.

What to look at first:

| Panel | What it tells you |
| --- | --- |
| Where the orders are going | Which of the 50 stocks are being bought and sold right now, ranked by strength |
| What is moving NIFTY | How many index points each stock has added or taken away today |
| Live odds | Chance that NIFTY’s next move is up or down, and how often that has been right so far |
| Is the option worth its price? | How much NIFTY is likely to move, against how much the option price assumes |
| Do stocks follow their orders? | A live test, every 15 minutes, of whether stocks with net buying really rise more |
| Every setup, scored live | Real results of each setup, including trades the account did not take, and the chance that they are not luck |

Expect few trades. Day trend trades once or twice a week on average, trial trades stop for the day once they have lost ₹5,000, and everything else waits until it is worth its costs.

Everything it learns is kept in the `data` folder, along with a recording of every price update.

| Command | What it does |
| --- | --- |
| `n50 demo` | Dashboard on made-up prices |
| `n50 check` | Tests the live data connection |
| `n50 backfill --days 730` | From Groww: downloads 1-minute NIFTY history (`--symbols all` adds the 50 stocks) |
| `n50 backtest --walk` | Tests the strategies on that history, compares them with random entries, and shows what a higher win rate costs |
| `n50 backtest --csv file.csv` | The same on your own 1-minute file |
| `n50 backtest --minutes "folder/**/NIFTY.txt" --vix "folder/**/INDIAVIX.txt"` | Many years of minute files, scaled to today's index level |
| `n50 backtest --minutes … --futures "folder/**/NIFTY_F1.txt" --vix …` | The day-trend setup on the same files |
| `n50 paper` | Live prices, ₹50,000 of paper money |
| `n50 replay 2027-01-04` | Runs a recorded day again, price by price |
| `n50 report` | Paper results, and what is still missing before real orders unlock |
| `n50 live` | Real orders. Refuses to start until the lock below opens |

## The one-week test, without your computer

The workflow **One-week live paper test** runs on GitHub's computers each market day from 29 December 2026 to 1 January 2027, from 8:50 AM to 3:36 PM, on the frozen version in the branch `week-1`. The branch `results` shows the account, renewed every 15 minutes.

1. Make a free, read-only Analytics Token on Upstox.
2. In this repository open Settings, Secrets and variables, Actions, New repository secret. Name: `UPSTOX_ACCESS_TOKEN`. Paste the token there and nowhere else. GitHub hides it, also in a public repository.
3. To try it: Actions, One-week live paper test, Run workflow, tick the test box.

If Upstox refuses its live feed, for example because no trading segment of the account is active, the system reads quotes of all instruments every two seconds and tries the live feed again every five minutes.

**Holding overnight:** between 3:00 and 3:20 PM GitHub may open an issue here that asks whether a trade may stay. Write `yes` or `no` as a comment. Only the comment of the repository's owner counts, and without an answer the trade is closed.

## What unlocks real orders

All of these, measured on paper trades: 90% winning trades, at least 50 trades, at least 30 trading days, ₹1.20 earned per ₹1 lost, a deepest fall under 25% of capital, and a 95% chance that the result is not luck. After that you also need a Groww API plan and:

- `TRADING_MODE=live` and `LIVE_ORDERS_ENABLED=true` in `.env`
- a static IP registered with Groww
- your approval on the dashboard for each order

The limits are in [config/settings.toml](config/settings.toml). Lowering them removes the protection they are there for.

## Three rules the code keeps

1. All trades act on live prices, inside the forming candle. The older chart setups, which are only scored, wait for closed candles. Either way, a signal is never changed afterwards.
2. Demo, backtest, replay, paper and live share the same signal and trade code. Where the order of events inside a candle is unknown, the worst order is assumed.
3. Real orders stay off by default.

## Where things are

| Folder | Contents |
| --- | --- |
| `src/n50/market` | Market hours, holidays, running and closed candles, NIFTY 50 list |
| `src/n50/signals` | Patterns, one engine per timeframe, confirmation steps, strategies |
| `src/n50/context` | Live order flow (`tape.py`), live odds (`odds.py`), volatility forecast (`volatility.py`), options and Greeks, footprint, news |
| `src/n50/risk` | Charges, probabilities, the live lock |
| `src/n50/trade` | What a trade is worth and which option to buy (`value.py`), entries, exits, position size, paper fills |
| `src/n50/broker` | Groww, Upstox data, rate limits, real orders, made-up market |
| `src/n50/research` | Live scoreboard and order test, backtest, walk-forward, win-rate study |
| `src/n50/app` | Engine and dashboard |

Run the tests with `python -m pytest`.

## Keep up to date

- Holidays are entered for 2026 and 2027 in `src/n50/market/clock.py`.
- NIFTY 50 members and weights are a December 2026 snapshot in `src/n50/data/nifty50.csv`. Update it after each index review.
- Charges are Groww’s December 2026 prices in `src/n50/risk/costs.py`.

The reference videos are not stored here because they belong to other people. This project is for research. It is not financial advice, and trading derivatives can lose money.
