# NIFTY and the 50 stocks: live paper test

29 Dec to 01 Jan 2027, market hours. Written 01 Jan 15:36, India time. Paper money only.

- The account went from ₹50,000 to ₹55,070: +₹5,070 in 16 trades, 4 won.
- Costs: ₹1,309.

| Setup | Trades | Won | Costs | Result |
|---|---:|---:|---:|---:|
| stock_block | 4 | 0 | ₹399 | −₹5,031 |
| swing | 4 | 1 | ₹256 | −₹1,673 |
| momentum | 3 | 2 | ₹303 | +₹15,355 |
| day_trend | 2 | 0 | ₹177 | −₹3,164 |
| step_scalp | 2 | 1 | ₹123 | −₹237 |

| In | Out | Setup | Contract | Why | Closed by | Result |
|---|---|---|---|---|---|---:|
| 01 Jan 13:50 | 01 Jan 14:00 | momentum | NIFTY 25500 PE 05 JAN 27 | 30% of the last hour's ground was progress down, against 13% by chance; price is below VWAP, and orders are not against it | stop-loss | −₹1,740 |
| 01 Jan 11:27 | 01 Jan 13:20 | swing | NIFTY 25200 PE 05 JAN 27 | 1h sideways, 4h sideways; return to the broken 1h low, 15m back in its fair value gap; 5m entry with live orders | stop-loss | −₹1,528 |
| 01 Jan 10:40 | 01 Jan 11:12 | step_scalp | NIFTY 25200 PE 05 JAN 27 | 1h sideways, 4h sideways; 15m: return to the broken 1h low; 5m sweep of the last high; 1m entry with live orders | stop-loss | −₹923 |
| 31 Dec 13:24 | 31 Dec 15:20 | swing | NIFTY 25250 PE 05 JAN 27 | 1h down, 4h sideways, but the last day of trading went nowhere; return to the broken 4h low, 15m back in its fair value gap; 5m entry with live orders | time is up | −₹336 |
| 31 Dec 09:48 | 31 Dec 13:01 | swing | NIFTY 25000 PE 05 JAN 27 | 1h down, 4h sideways; return to the broken 1h low, holds at the opening range high; 5m entry with live orders | stop-loss | −₹2,735 |
| 30 Dec 13:13 | 30 Dec 15:20 | day_trend | NIFTY 25300 PE 05 JAN 27 | price is below VWAP and the 5m, 15m and 1h trends agree; NIFTY has moved -203 points since the open, 13% of all the ground it covered | time is up | −₹117 |
| 30 Dec 11:08 | 30 Dec 13:13 | momentum | NIFTY 25550 PE 05 JAN 27 | 40% of the last hour's ground was progress down, against 13% by chance; price is below VWAP, and orders are not against it | target | +₹10,571 |
| 30 Dec 10:57 | 30 Dec 11:01 | stock_block | SHRIRAMFIN 840 PE 25 JAN 27 | no. 2 for selling among 50 stocks; 2.5 times the usual trade between 841.80 and 842.65, then price moved below it | stop-loss | −₹1,211 |
| 30 Dec 10:12 | 30 Dec 10:31 | step_scalp | NIFTY 25400 PE 05 JAN 27 | 1h sideways, 4h sideways; 15m: 15m sweep of the last high; 5m sweep of the last high, holds at the opening range high; 1m entry with live orders | target | +₹686 |
| 30 Dec 09:27 | 30 Dec 09:55 | stock_block | TRENT 3350 CE 25 JAN 27 | no. 1 for buying among 50 stocks; 5.3 times the usual trade between 3,338.40 and 3,347.90, then price moved above it | momentum faded | −₹1,030 |
| 29 Dec 13:03 | 29 Dec 13:53 | day_trend | NIFTY 25500 PE 05 JAN 27 | price is below VWAP and the 5m, 15m and 1h trends agree; NIFTY has moved -222 points since the open, 22% of all the ground it covered | stop-loss | −₹3,047 |
| 29 Dec 10:57 | 29 Dec 13:03 | momentum | NIFTY 25600 PE 05 JAN 27 | 33% of the last hour's ground was progress down, against 13% by chance; price is below VWAP, and orders are not against it | target | +₹6,524 |
| 29 Dec 09:56 | 29 Dec 10:56 | swing | NIFTY 25450 PE 05 JAN 27 | 1h sideways, 4h sideways; 15m sweep of the last high, 15m back in its fair value gap; 5m entry with live orders | target | +₹2,926 |
| 29 Dec 09:35 | 29 Dec 09:37 | stock_block | MARUTI 13200 PE 25 JAN 27 | no. 1 for selling among 50 stocks; 4.2 times the usual trade between 13,173.00 and 13,213.00, then price moved below it | momentum faded | −₹462 |
| 29 Dec 09:32 | 29 Dec 09:34 | stock_block | EICHERMOT 8500 CE 25 JAN 27 | no. 2 for buying among 50 stocks; 2.8 times the usual trade between 8,471.50 and 8,495.00, then price moved above it | stop-loss | −₹2,328 |

All signals, taken or not, in stop distances after costs:

| Setup | Signals | Average |
|---|---:|---:|
| day_trend | 3 | +0.84 |
| day_trend_waited | 2 | -1.10 |
| failed_breakout | 101 | -0.76 |
| momentum | 3 | -0.46 |
| momentum_waited | 5 | -0.23 |
| mtf | 12 | -1.08 |
| opening_range | 96 | -0.78 |
| order_flow | 9 | -0.14 |
| order_flow_waited | 20 | +0.38 |
| pullback | 2 | -1.28 |
| scalp | 2 | +0.11 |
| step_scalp | 5 | -0.61 |
| stock_block | 89 | -0.70 |
| stock_block_waited | 329 | -0.76 |
| swing | 7 | +0.58 |
| value_area_break | 101 | -0.44 |

One week cannot prove a system. This is not financial advice.
