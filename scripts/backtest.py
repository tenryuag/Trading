#!/usr/bin/env python3
"""Backtest of simple intraday XAUUSD rules on gold-futures bars (Yahoo GC=F).

  python3 scripts/backtest.py                 # table of every rule, in-sample and out-of-sample
  python3 scripts/backtest.py --tf m5         # same rules on 5-minute bars (last 60 days only)
  python3 scripts/backtest.py --refresh       # re-download the price history

Results are in R (multiples of the amount risked), net of a round-trip cost.
Conservative fills: when a bar touches both stop and target, the stop is assumed first.

This measures the past. It does not predict anything, and futures bars differ
from the broker's spot feed. Standard library only.
"""
import argparse
import os
import pickle
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import market_data as md  # noqa: E402

CACHE = os.path.join(HERE, "..", "data", "bars.pkl")
UTC = timezone.utc
LON = ZoneInfo("Europe/London")
TYO = ZoneInfo("Asia/Tokyo")
NYC = ZoneInfo("America/New_York")
COST = 0.50          # USD per ounce, round trip: spread + commission + slippage
SPLIT = datetime(2026, 4, 1, tzinfo=UTC)   # before = in-sample, after = out-of-sample


def load(refresh=False):
    if not refresh and os.path.exists(CACHE):
        with open(CACHE, "rb") as fh:
            return pickle.load(fh)
    out = {}
    for name, (iv, rng) in {"h1": ("1h", "730d"), "m5": ("5m", "60d"), "d1": ("1d", "5y")}.items():
        out[name], _ = md.yahoo_bars("GC=F", iv, rng)
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    with open(CACHE, "wb") as fh:
        pickle.dump(out, fh)
    return out


def atr_series(bars, n=14):
    """ATR known at the OPEN of each bar (uses completed bars only)."""
    out, trs = [None] * len(bars), []
    for i in range(1, len(bars)):
        if len(trs) >= n:
            out[i] = sum(trs[-n:]) / n
        b, p = bars[i], bars[i - 1]
        trs.append(max(b["h"] - b["l"], abs(b["h"] - p["c"]), abs(b["l"] - p["c"])))
    return out


def ema_series(bars, n):
    """EMA of closes known at the OPEN of each bar."""
    out, e, k = [None] * len(bars), None, 2.0 / (n + 1)
    for i, b in enumerate(bars):
        out[i] = e
        e = b["c"] if e is None else b["c"] * k + e * (1 - k)
    return out


def run_trade(bars, i0, orders, expiry, flat):
    """Simulate OCO pending orders from bar index i0. Returns (R, info) or None if never filled.

    order: side 'buy'/'sell', kind 'stop'/'limit'/'market', entry, sl, tp (tp may be None).
    """
    pos = None
    for i in range(i0, len(bars)):
        b = bars[i]
        if pos is None:
            if b["t"] >= expiry:
                return None
            for o in orders:
                e, buy = o["entry"], o["side"] == "buy"
                if o["kind"] == "market":
                    fill = b["o"]
                elif (o["kind"] == "stop") == buy:        # buy stop / sell limit: fill when price rises to e
                    if b["h"] < e:
                        continue
                    fill = max(e, b["o"])
                else:                                      # sell stop / buy limit: fill when price falls to e
                    if b["l"] > e:
                        continue
                    fill = min(e, b["o"])
                risk = abs(e - o["sl"]) if o["kind"] != "market" else abs(fill - o["sl"])
                pos = dict(o, fill=fill, risk=risk, t=b["t"], fresh=True)
                break
            if pos is None:
                continue
        buy = pos["side"] == "buy"
        if not pos["fresh"] and b["t"] >= flat:
            return _close(pos, b["o"], "time", b["t"])
        sl_hit = b["l"] <= pos["sl"] if buy else b["h"] >= pos["sl"]
        tp = pos["tp"]
        tp_hit = tp is not None and (b["h"] >= tp if buy else b["l"] <= tp)
        if pos["fresh"]:
            pos["fresh"] = False
            if pos["kind"] == "limit":
                # adverse move after a limit fill is certain; favourable only if the bar closes beyond tp
                tp_hit = tp is not None and (b["c"] >= tp if buy else b["c"] <= tp)
            elif pos["kind"] == "market":
                pass
        else:
            gap = b["o"] <= pos["sl"] if buy else b["o"] >= pos["sl"]
            if gap:
                return _close(pos, b["o"], "sl", b["t"])
        if sl_hit:
            return _close(pos, pos["sl"], "sl", b["t"])
        if tp_hit:
            return _close(pos, tp, "tp", b["t"])
    return _close(pos, bars[-1]["c"], "time", bars[-1]["t"]) if pos else None


def _close(pos, price, why, t):
    pnl = (price - pos["fill"]) if pos["side"] == "buy" else (pos["fill"] - price)
    return (pnl - COST) / pos["risk"], {"why": why, "t": pos["t"], "exit_t": t, "side": pos["side"],
                                         "fill": pos["fill"], "exit": price, "risk": pos["risk"]}


class Ctx:
    def __init__(self, bars):
        self.bars = bars
        self.atr = atr_series(bars)
        self.e20 = ema_series(bars, 20)
        self.e50 = ema_series(bars, 50)
        step = (bars[1]["t"] - bars[0]["t"]).total_seconds()
        steps = sorted((bars[i + 1]["t"] - bars[i]["t"]).total_seconds() for i in range(min(500, len(bars) - 1)))
        self.per_hour = max(1, round(3600 / steps[len(steps) // 2]))
        if self.per_hour > 1:      # express ATR and EMAs in hourly terms on intraday bars
            self.atr = [a * self.per_hour ** 0.5 if a else None for a in atr_series(bars, 14 * self.per_hour)]
            self.e20 = ema_series(bars, 20 * self.per_hour)
            self.e50 = ema_series(bars, 50 * self.per_hour)
        self.days = {}
        for i, b in enumerate(bars):
            self.days.setdefault(b["t"].astimezone(TYO).date(), []).append(i)

    def idx_at(self, day, tz, hh, mm=0):
        """Index of the first bar opening at or after local time hh:mm on `day` (JST calendar day)."""
        target = datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz)
        for d in (day, day + timedelta(days=1)):
            for i in self.days.get(d, []):
                if self.bars[i]["t"] >= target:
                    return i if self.bars[i]["t"] - target < timedelta(hours=2) else None
        return None

    def rng(self, i0, i1):
        seg = self.bars[i0:i1]
        return (max(b["h"] for b in seg), min(b["l"] for b in seg)) if seg else (None, None)

    def local(self, day, tz, hh, mm=0):
        return datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz)


def trend(c, i):
    if c.e20[i] is None or c.e50[i] is None:
        return 0
    p = c.bars[i - 1]["c"]
    if p > c.e20[i] > c.e50[i]:
        return 1
    if p < c.e20[i] < c.e50[i]:
        return -1
    return 0


# ---- rules: each returns (start_index, orders, expiry, flat) or None for a given JST day ----

def pullback_limit(c, day, sl_k=1.1, tp_k=2.0, back_k=0.5):
    """What was traded Nov 17 - Dec 11: fade a bounce into the Asia extreme, with the H1 trend."""
    i0, ia = c.idx_at(day, LON, 7), c.idx_at(day, TYO, 9)
    if i0 is None or ia is None or i0 <= ia or not c.atr[i0]:
        return None
    hi, lo = c.rng(ia, i0)
    a, tr, px = c.atr[i0], trend(c, i0), c.bars[i0]["o"]
    if tr == -1:
        e = hi - back_k * a
        if e <= px:
            return None
        o = dict(side="sell", kind="limit", entry=e, sl=e + sl_k * a, tp=e - tp_k * a)
    elif tr == 1:
        e = lo + back_k * a
        if e >= px:
            return None
        o = dict(side="buy", kind="limit", entry=e, sl=e - sl_k * a, tp=e + tp_k * a)
    else:
        return None
    return i0, [o], c.local(day, LON, 12, 30), c.local(day, LON, 13)


def breakout(c, day, tz_r, r0, r1, tz_t, t1, flat, sl_k=1.5, tp_r=None, with_trend=False,
             buf_k=0.1, max_rng_k=None):
    """Range between r0 and r1 (local hours); OCO stop orders at its edges, valid until t1."""
    ia, i0 = c.idx_at(day, tz_r, *r0), c.idx_at(day, tz_r, *r1)
    if ia is None or i0 is None or i0 <= ia or not c.atr[i0]:
        return None
    hi, lo = c.rng(ia, i0)
    a = c.atr[i0]
    if max_rng_k and (hi - lo) > max_rng_k * a:
        return None
    tr = trend(c, i0)
    orders = []
    if not with_trend or tr == 1:
        e = hi + buf_k * a
        orders.append(dict(side="buy", kind="stop", entry=e, sl=e - sl_k * a,
                           tp=e + tp_r * sl_k * a if tp_r else None))
    if not with_trend or tr == -1:
        e = lo - buf_k * a
        orders.append(dict(side="sell", kind="stop", entry=e, sl=e + sl_k * a,
                           tp=e - tp_r * sl_k * a if tp_r else None))
    if not orders:
        return None
    return i0, orders, c.local(day, tz_t, *t1), c.local(day, tz_t, *flat)


def momentum(c, day, tz, ref, t, flat, sl_k=2.0, tp_r=None, min_k=0.5):
    """At local time t, follow the direction of the move since `ref`, if it is at least min_k x ATR."""
    ia, i0 = c.idx_at(day, tz, *ref), c.idx_at(day, tz, *t)
    if ia is None or i0 is None or i0 <= ia or not c.atr[i0]:
        return None
    a, px = c.atr[i0], c.bars[i0]["o"]
    mv = px - c.bars[ia]["o"]
    if abs(mv) < min_k * a:
        return None
    side = "buy" if mv > 0 else "sell"
    sgn = 1 if mv > 0 else -1
    o = dict(side=side, kind="market", entry=px, sl=px - sgn * sl_k * a,
             tp=px + sgn * tp_r * sl_k * a if tp_r else None)
    return i0, [o], c.local(day, tz, *t) + timedelta(hours=1), c.local(day, tz, *flat)


RULES = {
    # name: (description, function)
    "A  actual: limite contra el rebote, Londres, SL 1.1 ATR": lambda c, d: pullback_limit(c, d),
    "A2 igual con SL 2 ATR, TP 2 ATR": lambda c, d: pullback_limit(c, d, sl_k=2.0, tp_k=2.0),
    "B  ruptura rango Asia en Londres (16-22 JST), sin TP": lambda c, d: breakout(
        c, d, TYO, (9, 0), (16, 0), LON, (11, 0), (13, 0)),
    "B2 igual, solo a favor de tendencia H1": lambda c, d: breakout(
        c, d, TYO, (9, 0), (16, 0), LON, (11, 0), (13, 0), with_trend=True),
    "B3 igual a B2 con TP 1.5R": lambda c, d: breakout(
        c, d, TYO, (9, 0), (16, 0), LON, (11, 0), (13, 0), with_trend=True, tp_r=1.5),
    "C  ruptura primera hora Tokio (8-10), opera 10-15 JST": lambda c, d: breakout(
        c, d, TYO, (8, 0), (10, 0), TYO, (13, 0), (15, 0)),
    "C2 igual, solo a favor de tendencia H1": lambda c, d: breakout(
        c, d, TYO, (8, 0), (10, 0), TYO, (13, 0), (15, 0), with_trend=True),
    "D  ruptura rango Londres en NY (8:00-12:00 NY)": lambda c, d: breakout(
        c, d, LON, (7, 0), (13, 0), NYC, (11, 0), (15, 0)),
    "D2 igual, solo a favor de tendencia H1": lambda c, d: breakout(
        c, d, LON, (7, 0), (13, 0), NYC, (11, 0), (15, 0), with_trend=True),
    "E  momentum: 17:00 JST sigue el dia, cierra 22:00": lambda c, d: momentum(
        c, d, TYO, (9, 0), (17, 0), (22, 0)),
    "H  ELEGIDA: E con TP 1R (SL 2 ATR)": lambda c, d: momentum(
        c, d, TYO, (9, 0), (17, 0), (22, 0), tp_r=1.0),
    "F  momentum: 11:00 JST sigue la manana, cierra 15:00": lambda c, d: momentum(
        c, d, TYO, (8, 0), (11, 0), (15, 0)),
    "G  momentum: 10:00 NY sigue Londres, cierra 15:00 NY": lambda c, d: momentum(
        c, d, LON, (7, 0), (15, 0), (20, 0)),
}


def stats(rs):
    n = len(rs)
    if not n:
        return None
    wins = [r for r in rs if r > 0]
    gl = -sum(r for r in rs if r <= 0)
    streak = worst = 0
    for r in rs:
        streak = streak + 1 if r <= 0 else 0
        worst = max(worst, streak)
    eq = peak = dd = 0.0
    for r in rs:
        eq += r
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    return {"n": n, "win": 100.0 * len(wins) / n, "avg": sum(rs) / n, "total": sum(rs),
            "pf": sum(wins) / gl if gl else float("inf"), "streak": worst, "dd": dd}


def run_rule(c, fn):
    out = []
    for day in sorted(c.days):
        if day.weekday() > 4:
            continue
        spec = fn(c, day)
        if not spec:
            out.append((day, None, None))
            continue
        res = run_trade(c.bars, *spec)
        out.append((day, res[0], res[1]) if res else (day, None, None))
    return out


def fmt(s):
    if not s:
        return "%4s %5s %6s %7s %5s %4s %5s" % ("0", "-", "-", "-", "-", "-", "-")
    return "%4d %4.0f%% %+6.2f %+7.1f %5.2f %4d %5.1f" % (
        s["n"], s["win"], s["avg"], s["total"], s["pf"], s["streak"], s["dd"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tf", default="h1", choices=["h1", "m5"])
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--trades", help="print the trades of the rule whose name starts with this")
    a = ap.parse_args()
    data = load(a.refresh)
    c = Ctx(data[a.tf])
    print("bars: %s, %s to %s | cost %.2f USD/oz | split %s" % (
        a.tf, c.bars[0]["t"].date(), c.bars[-1]["t"].date(), COST, SPLIT.date()))
    head = "%4s %5s %6s %7s %5s %4s %5s" % ("n", "win", "avgR", "totR", "PF", "rach", "DD")
    print("%-56s | %s | %s" % ("regla", "ANTES  " + head, "DESPUES " + head))
    for name, fn in RULES.items():
        rows = run_rule(c, fn)
        ins = [r for d, r, _ in rows if r is not None and datetime(d.year, d.month, d.day, tzinfo=UTC) < SPLIT]
        oos = [r for d, r, _ in rows if r is not None and datetime(d.year, d.month, d.day, tzinfo=UTC) >= SPLIT]
        print("%-56s | %s | %s" % (name, "       " + fmt(stats(ins)), "        " + fmt(stats(oos))))
        if a.trades and name.startswith(a.trades):
            for d, r, info in rows[-40:]:
                if info:
                    print("   %s %-4s fill %.1f exit %.1f (%s) R %+.2f" % (
                        d, info["side"], info["fill"], info["exit"], info["why"], r))
                else:
                    print("   %s sin operacion" % d)


if __name__ == "__main__":
    main()
