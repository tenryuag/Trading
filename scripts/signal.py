#!/usr/bin/env python3
"""Today's signal for the "seguir el dia" rule (see scripts/backtest.py, rule H).

  python3 scripts/signal.py                 # uses config/account.json
  python3 scripts/signal.py --risk-pct 0.4

Rule: around 17:00 JST, if gold has moved at least 0.5 x hourly ATR since 09:00
JST, enter AT MARKET in that direction. Stop 2 x hourly ATR away, target the same
distance (1R), everything closed by the flat time. One trade a day.

Output is a direction plus DISTANCES in dollars, so it does not depend on the
difference between futures (the data source) and the broker's spot price.
It places nothing.
"""
import argparse
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import market_data as md  # noqa: E402

TYO = ZoneInfo("Asia/Tokyo")
LON = ZoneInfo("Europe/London")
MIN_MOVE_K, STOP_K, TARGET_R = 0.5, 2.0, 1.0
MAX_MIN_LOT_RISK_PCT = 0.6      # skip the day if even the minimum lot risks more than this


def compute(risk_pct=None, now=None):
    with open(os.path.join(HERE, "..", "config", "account.json"), encoding="utf-8") as fh:
        cfg = json.load(fh)
    risk_pct = cfg["personal_limits"]["risk_pct_single_trade"] if risk_pct is None else risk_pct
    bars, meta = md.yahoo_bars("GC=F", "1h", "10d")
    now = now or datetime.now(timezone.utc)
    jst = now.astimezone(TYO)
    ref_t = datetime(jst.year, jst.month, jst.day, 9, 0, tzinfo=TYO)
    done = [b for b in bars if b["t"] + timedelta(hours=1) <= now]
    today = [b for b in bars if b["t"] >= ref_t]
    out = {"time_jst": jst.strftime("%Y-%m-%d %H:%M"), "weekday": jst.strftime("%A"), "signal": "none"}
    if jst.weekday() > 4 or not today or len(done) < 16:
        out["reason"] = "no hay barras de hoy desde las 09:00 JST (festivo o mercado cerrado)"
        return out
    trs = [max(b["h"] - b["l"], abs(b["h"] - p["c"]), abs(b["l"] - p["c"]))
           for p, b in zip(done[-15:-1], done[-14:])]
    atr = sum(trs) / len(trs)
    last = meta.get("regularMarketPrice") or bars[-1]["c"]
    ref = today[0]["o"]
    move = last - ref
    stop = STOP_K * atr
    flat = datetime(jst.year, jst.month, jst.day, 13, 0, tzinfo=LON).astimezone(TYO)
    out.update({
        "futures_last": round(last, 1), "futures_at_0900_jst": round(ref, 1),
        "move_usd": round(move, 1), "atr_h1": round(atr, 1), "move_in_atr": round(move / atr, 2),
        "min_move_usd": round(MIN_MOVE_K * atr, 1), "flat_by_jst": flat.strftime("%H:%M"),
        "day_high": round(max(b["h"] for b in today), 1), "day_low": round(min(b["l"] for b in today), 1),
    })
    if abs(move) < MIN_MOVE_K * atr:
        out["reason"] = "el oro se ha movido menos de 0.5 x ATR desde las 09:00: sin direccion clara"
        return out
    start = cfg["starting_balance"]
    per_lot = stop * cfg["contract_size_oz"]
    lots = math.floor(start * risk_pct / 100.0 / per_lot / cfg["lot_step"] + 1e-9) * cfg["lot_step"]
    if lots < cfg["min_lot"]:
        lots = cfg["min_lot"]
        if lots * per_lot / start * 100.0 > MAX_MIN_LOT_RISK_PCT:
            out["reason"] = ("la volatilidad es tan alta que el lote minimo arriesgaria %.2f%%"
                             % (lots * per_lot / start * 100.0))
            return out
    lots = round(lots, 2)
    out.update({
        "signal": "buy" if move > 0 else "sell", "lots": lots,
        "stop_distance_usd": round(stop, 1), "target_distance_usd": round(stop * TARGET_R, 1),
        "risk_usd": round(lots * per_lot, 2), "risk_pct": round(lots * per_lot / start * 100.0, 2),
        "reward_usd": round(lots * per_lot * TARGET_R, 2),
    })
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--risk-pct", type=float, default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    s = compute(a.risk_pct)
    if a.json:
        print(json.dumps(s, indent=2))
        return
    print("%s JST (%s)" % (s["time_jst"], s["weekday"]))
    if "atr_h1" in s:
        print("oro (futuros) %.1f | a las 09:00 JST %.1f | movimiento %+.1f USD = %+.2f x ATR (minimo %.1f)" % (
            s["futures_last"], s["futures_at_0900_jst"], s["move_usd"], s["move_in_atr"], s["min_move_usd"]))
        print("ATR horario %.1f | rango del dia %.1f - %.1f | todo cerrado a las %s JST" % (
            s["atr_h1"], s["day_low"], s["day_high"], s["flat_by_jst"]))
    if s["signal"] == "none":
        print("SIN OPERACION: " + s["reason"])
        return
    side = "COMPRAR" if s["signal"] == "buy" else "VENDER"
    sgn = "-" if s["signal"] == "buy" else "+"
    opp = "+" if s["signal"] == "buy" else "-"
    print("%s a mercado %.2f lotes" % (side, s["lots"]))
    print("SL = precio de entrada %s %.1f USD | TP = precio de entrada %s %.1f USD" % (
        sgn, s["stop_distance_usd"], opp, s["target_distance_usd"]))
    print("riesgo %.2f USD (%.2f%%) | beneficio en TP %.2f USD" % (s["risk_usd"], s["risk_pct"], s["reward_usd"]))


if __name__ == "__main__":
    main()
