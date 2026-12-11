---
name: xauusd-daily
description: >-
  Daily XAUUSD signal for a FundingPips Zero $10K account on MT5, using the
  "seguir el día" rule: around 17:00 Japan time, follow the direction gold has
  taken since 09:00, with a stop of 2 x hourly ATR and a target of the same
  size. Use for the scheduled daily run, or when the user asks for "el análisis
  del oro", "análisis diario", "xauusd hoy", "la señal de hoy" or reports the
  result of a trade.
---

# xauusd-daily

Write to the user in Spanish. Times in Japan time (JST). Keep the report short:
the user reads it on a phone and has to act within minutes.

## Why this rule (changed 2026-12-11)

From 17 November to 11 December 2026 the routine proposed limit orders against
a bounce ("vender el rebote") with a stop of about 1 x hourly ATR. The user got
no winning trade: orders either did not fill or hit the stop. A backtest on
hourly gold futures since July 2024 (`python3 scripts/backtest.py`) showed that
rule losing about 0.26R per trade since April 2026, and the only rule positive
in every sample was this one. Its edge is small: about +0.08R per trade, 54 %
winners, 23 of 30 months positive, worst month -5R, longest losing run 7.

Do not go back to discretionary tickets, and do not change the parameters
because of a few bad days. Changes need a backtest.

## Hard limits (never bend these)

Read `config/account.json` first; it is the source of truth.

- **No order is placed by Claude.** The user executes in MT5.
- **One trade a day**, risk as in `personal_limits.risk_pct_single_trade`.
- Combined floating loss must never reach 1 % of the starting balance ($100).
- No position opened, closed or held from 10 minutes before to 10 minutes
  after a restricted high-impact event. If one falls between entry and the
  flat time, there is no trade that day.
- **Everything flat by 13:00 London time** (22:00 JST in winter, 21:00 in
  summer). No positions over the weekend.
- Stop for the day after one loss. If the balance is within $150 of the
  maximum-loss floor, there is no trade: tell the user to talk it over first.

## Steps

1. `python3 scripts/signal.py` gives the direction, lots and the stop and
   target as distances in dollars from the entry price. Distances do not
   depend on the futures/spot difference, so do not quote absolute levels.
2. `python3 scripts/market_data.py` for the US calendar. Check restricted
   events between now and the flat time. Search the web only for what is
   needed to confirm today's events; do not build a narrative.
3. Read the last entries of `journal/results.csv` and the latest report.
   If the previous day's result is missing, ask the user for it.
4. Write the report, save it as `journal/YYYY-MM-DD.md`, commit and push.
5. Send a push notification with the one-line instruction.

The signal is the rule. News and levels are context, not a reason to override
it; the only overrides are the hard limits above.

## Report format

1. First line, the instruction: for example "COMPRAR a mercado 0.01 lotes,
   SL 36 dólares por debajo de tu precio de entrada, TP 36 por encima", or
   "Hoy no hay operación" with the reason.
2. Entry window: from now until 17:15 JST. After that, skip the day.
3. Flat time, and any event that matters.
4. Three lines of context at most (move since 09:00, hourly ATR, calendar).
5. Honest expectation: about half the days end in a small result at the flat
   time, one in four reaches the target, one in seven hits the stop.

## Recording results

When the user reports the outcome (or sends a screenshot), append a row to
`journal/results.csv` (date, side, lots, entry, exit, reason, pnl_usd,
balance) and commit it. Every 20 trades, compare the real results with the
backtest and tell the user plainly whether the rule is holding up.

This is analysis, not financial advice; the user makes every decision.
