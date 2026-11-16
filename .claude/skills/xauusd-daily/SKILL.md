---
name: xauusd-daily
description: >-
  Daily XAUUSD analysis for a FundingPips Zero $10K account on MT5. Gathers
  price levels, the US economic calendar and gold news, then proposes at most
  two trade tickets sized to the account rules. Use for the scheduled daily
  run, or when the user asks for "el análisis del oro", "análisis diario",
  "xauusd hoy" or wants a trade idea sized.
---

# xauusd-daily

Write to the user in Spanish. Times in Japan time (JST).

## Hard limits (never bend these)

Read `config/account.json` first; it is the source of truth.

- **No order is placed by Claude.** Claude proposes tickets; the user decides
  and executes in MT5. This changes only if the user reports written
  confirmation from FundingPips support that their own tool may place orders.
- Combined floating loss must never reach 1% of the starting balance ($100):
  one trade at 0.8% risk, or two at 0.4% each. Never more than 0.8% open.
- No position opened, closed or held from 10 minutes before to 10 minutes
  after a restricted high-impact event. A stop or target hit inside the
  window counts, so tickets must be flat or not yet filled before it.
- No positions over the weekend: nothing new on Friday that cannot be closed
  before the session ends, and a reminder to close everything.
- Daily loss limit 3% ($300); personal stop for the day at 1.5%.
- Every ticket has a stop and a target, and reward/risk of at least 1.5.

## Schedule (user lives in Japan)

The run fires about 20 minutes before 07:00 London time (16:00 JST in winter,
15:00 in summer). The trading window is the London morning only:

- Tickets are pending orders with an expiry of 21:30 JST (20:30 in summer).
- **Everything flat by 22:00 JST** (21:00 in summer): positions closed and
  pending orders cancelled, before US data and before the user sleeps. Say
  this in every report. Targets must be reachable inside the window: keep
  them within about 1 x hourly ATR x 3 of the entry.
- If a restricted event falls inside the window, the flat-by time moves to
  15 minutes before it.

## Steps

1. `python3 scripts/market_data.py` for levels, calendar and headlines.
   Prices are gold futures; tell the user to check levels against MT5 spot.
2. Search the web for today's gold drivers (Fed, dollar, yields, geopolitics)
   and the outcome of any data already released. Cite sources.
3. Read the latest files in `journal/` for open ideas and recent results.
4. Decide the bias: daily trend, H1 trend, position versus previous-day
   high/low and the Asia and London ranges. "No trade today" is a valid and
   frequent answer; say so plainly when the setup is poor or news is close.
5. For each idea (maximum two) use pending orders (limit or stop), with the
   stop beyond a real level and at least 0.5 x hourly ATR away. Size it:
   `python3 scripts/risk.py --side buy --entry E --stop S --target T --risk-pct 0.8`
   Only present tickets whose verdict is PASS.
6. Save the report to `journal/YYYY-MM-DD.md` and commit it.

## Report format

1. One-paragraph summary: bias and whether there is a trade today.
2. Key levels table.
3. Events in JST with their no-trade windows.
4. Tickets: side, order type, entry, stop, target, lots, dollars at risk,
   reward/risk, expiry time (cancel if not filled), and what invalidates it.
5. What was not checked or is uncertain.

This is analysis, not financial advice; the user makes every decision.
