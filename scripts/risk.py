#!/usr/bin/env python3
"""Position sizing and rule check for one XAUUSD order.

Example:
  python3 scripts/risk.py --side buy --entry 3890 --stop 3882 --target 3906 --risk-pct 0.8
  python3 scripts/risk.py --side sell --entry 3905 --stop 3911 --target 3890 --risk-pct 0.4 \
      --open-risk-pct 0.4 --day-pnl -35 --balance 10120

Standard library only. It places nothing; it prints a verdict (PASS / BLOCK).
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "..", "config", "account.json")


def load_config(path=CONFIG):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def size_order(cfg, side, entry, stop, target, risk_pct, open_risk_pct=0.0,
               day_pnl=0.0, balance=None, trades_today=0):
    start = cfg["starting_balance"]
    rules = cfg["rules"]
    own = cfg["personal_limits"]
    contract = cfg["contract_size_oz"]
    step = cfg["lot_step"]
    balance = start if balance is None else balance
    problems, warnings = [], []

    if side not in ("buy", "sell"):
        problems.append("side must be buy or sell")
    stop_dist = entry - stop if side == "buy" else stop - entry
    reward_dist = target - entry if side == "buy" else entry - target
    if stop_dist <= 0:
        problems.append("stop is on the wrong side of the entry")
    if reward_dist <= 0:
        problems.append("target is on the wrong side of the entry")
    if problems:
        return {"verdict": "BLOCK", "problems": problems, "warnings": warnings}

    # All percentages are measured against the STARTING balance, as the firm does.
    risk_usd_wanted = start * risk_pct / 100.0
    lots = math.floor(risk_usd_wanted / (stop_dist * contract) / step + 1e-9) * step
    lots = round(lots, 2)
    if lots < cfg["min_lot"]:
        problems.append(
            "stop is too wide for this risk: even %.2f lot risks more than %.2f%%"
            % (cfg["min_lot"], risk_pct))
        lots = 0.0
    risk_usd = lots * stop_dist * contract
    reward_usd = lots * reward_dist * contract
    rr = reward_dist / stop_dist
    risk_pct_real = risk_usd / start * 100.0
    total_open_pct = open_risk_pct + risk_pct_real

    if total_open_pct > own["max_total_open_risk_pct"] + 1e-9:
        problems.append(
            "total open risk would be %.2f%%, above the personal cap of %.2f%% "
            "(the firm closes the account at %.1f%% floating loss)"
            % (total_open_pct, own["max_total_open_risk_pct"], rules["max_open_risk_pct"]))
    if risk_pct_real > rules["risk_per_trade_idea_pct"]:
        problems.append("risk per trade idea above the firm limit")
    if rr < own["min_reward_risk"]:
        problems.append("reward/risk %.2f is below the minimum %.2f" % (rr, own["min_reward_risk"]))
    if trades_today >= own["max_trades_per_day"]:
        problems.append("daily trade count already at %d" % own["max_trades_per_day"])

    day_loss_limit = start * rules["daily_loss_pct"] / 100.0
    own_day_stop = start * own["stop_trading_day_loss_pct"] / 100.0
    worst_day = day_pnl - risk_usd - start * open_risk_pct / 100.0
    if -day_pnl >= own_day_stop:
        problems.append("day already down $%.0f: personal stop for the day reached" % -day_pnl)
    if -worst_day >= day_loss_limit:
        problems.append("a loss here could reach the firm's daily loss limit ($%.0f)" % day_loss_limit)

    floor = start * (1 - rules["max_loss_trailing_pct"] / 100.0)
    room = balance - floor
    if risk_usd + start * open_risk_pct / 100.0 >= room:
        problems.append("a loss here could reach the maximum loss floor")
    elif room < 3 * risk_usd:
        warnings.append("only $%.0f of room left above the max-loss floor (floor shown is the "
                        "initial one; check the trailing value in the dashboard)" % room)

    return {
        "verdict": "BLOCK" if problems else "PASS",
        "side": side, "entry": entry, "stop": stop, "target": target,
        "lots": lots, "stop_distance_usd": round(stop_dist, 2),
        "risk_usd": round(risk_usd, 2), "risk_pct": round(risk_pct_real, 3),
        "reward_usd": round(reward_usd, 2), "reward_risk": round(rr, 2),
        "total_open_risk_pct": round(total_open_pct, 3),
        "problems": problems, "warnings": warnings,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--side", required=True, choices=["buy", "sell"])
    ap.add_argument("--entry", required=True, type=float)
    ap.add_argument("--stop", required=True, type=float)
    ap.add_argument("--target", required=True, type=float)
    ap.add_argument("--risk-pct", required=True, type=float, help="percent of starting balance to risk")
    ap.add_argument("--open-risk-pct", type=float, default=0.0, help="risk already open in other trades")
    ap.add_argument("--day-pnl", type=float, default=0.0, help="closed P&L today in USD")
    ap.add_argument("--balance", type=float, default=None, help="current balance (default: starting)")
    ap.add_argument("--trades-today", type=int, default=0)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    res = size_order(load_config(), a.side, a.entry, a.stop, a.target, a.risk_pct,
                     a.open_risk_pct, a.day_pnl, a.balance, a.trades_today)
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print("VERDICT: %s" % res["verdict"])
        if "lots" in res:
            print("%s %.2f lot XAUUSD @ %.2f | SL %.2f | TP %.2f" % (
                res["side"].upper(), res["lots"], res["entry"], res["stop"], res["target"]))
            print("risk $%.2f (%.2f%%) | reward $%.2f | R:R %.2f | open risk after fill %.2f%%" % (
                res["risk_usd"], res["risk_pct"], res["reward_usd"], res["reward_risk"],
                res["total_open_risk_pct"]))
        for p in res["problems"]:
            print("BLOCK: " + p)
        for w in res["warnings"]:
            print("WARN: " + w)
    return 0 if res["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
