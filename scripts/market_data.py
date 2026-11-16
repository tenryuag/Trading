#!/usr/bin/env python3
"""Daily XAUUSD snapshot: price levels, economic calendar and headlines.

  python3 scripts/market_data.py            # markdown to stdout
  python3 scripts/market_data.py --json     # raw numbers

Sources (free, no key): Yahoo Finance chart endpoint (gold futures GC=F, dollar
index, US 10-year yield), Stooq (spot XAUUSD daily), the Forex Factory weekly
calendar feed and Yahoo's news RSS. Standard library only.

Prices come from gold FUTURES; the spot price in MT5 differs by a "basis" that
this script estimates. Always check levels against the MT5 chart.
"""
import argparse
import csv
import io
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

UA = {"User-Agent": "Mozilla/5.0"}
JST = timezone(timedelta(hours=9))
UTC = timezone.utc
# Macro headlines only: the feed is full of mining-company press releases.
NEWS_RE = re.compile(
    r"\b(fed|fomc|dollar|inflation|cpi|pce|yields?|treasur(y|ies)|rate (cut|hike)s?|interest rates?|"
    r"payrolls?|bullion|xau|tariffs?|central banks?|safe[- ]haven|precious metals|"
    r"gold (prices?|falls|rises|slips|jumps|climbs|drops|gains|steadies|hits|edges|rallies|"
    r"tumbles|holds|extends|retreats|slides|surges|sinks|rebounds|eases|firms))\b", re.I)


def get(url, timeout=30, tries=3):
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception:
            if attempt == tries - 1:
                raise
            time.sleep(2 * (attempt + 1))


def yahoo_bars(symbol, interval, rng):
    url = "https://query1.finance.yahoo.com/v8/finance/chart/%s?interval=%s&range=%s" % (
        urllib.parse.quote(symbol), interval, rng)
    res = json.loads(get(url))["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    bars = []
    for i, ts in enumerate(res.get("timestamp") or []):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None in (o, h, l, c):
            continue
        bars.append({"t": datetime.fromtimestamp(ts, UTC), "o": o, "h": h, "l": l, "c": c})
    return bars, res["meta"]


def stooq_spot_daily():
    rows = list(csv.DictReader(io.StringIO(get("https://stooq.com/q/d/l/?s=xauusd&i=d").decode())))
    out = []
    for r in rows:
        try:
            out.append({"d": r["Date"], "c": float(r["Close"])})
        except (KeyError, ValueError):
            pass
    return out


def ema(values, n):
    if not values:
        return None
    k = 2.0 / (n + 1)
    e = values[0]
    for v in values[1:]:
        e = v * k + e * (1 - k)
    return e


def atr(bars, n=14):
    trs = []
    for i in range(1, len(bars)):
        b, p = bars[i], bars[i - 1]
        trs.append(max(b["h"] - b["l"], abs(b["h"] - p["c"]), abs(b["l"] - p["c"])))
    trs = trs[-n:]
    return sum(trs) / len(trs) if trs else None


def hl(bars):
    return (max(b["h"] for b in bars), min(b["l"] for b in bars)) if bars else (None, None)


def gold_levels(now):
    daily, _ = yahoo_bars("GC=F", "1d", "6mo")
    hourly, meta = yahoo_bars("GC=F", "1h", "10d")
    last = meta.get("regularMarketPrice") or hourly[-1]["c"]
    closes_d = [b["c"] for b in daily]
    closes_h = [b["c"] for b in hourly]
    today = now.astimezone(UTC).date()
    done = [b for b in daily if b["t"].date() < today]
    prev = done[-1]
    day_start = datetime(today.year, today.month, today.day, tzinfo=UTC)
    asia = [b for b in hourly if day_start <= b["t"] < day_start + timedelta(hours=7)]
    london = [b for b in hourly if day_start + timedelta(hours=7) <= b["t"] < day_start + timedelta(hours=12)]
    week = [b for b in done if b["t"].date() >= today - timedelta(days=7)]
    e20, e50 = ema(closes_d[-120:], 20), ema(closes_d[-120:], 50)
    h20, h50 = ema(closes_h, 20), ema(closes_h, 50)

    def trend(p, fast, slow):
        if p > fast > slow:
            return "up"
        if p < fast < slow:
            return "down"
        return "mixed"

    basis = None
    try:
        spot = stooq_spot_daily()
        by_day = {b["t"].strftime("%Y-%m-%d"): b["c"] for b in daily}
        for row in reversed(spot):
            if row["d"] in by_day:
                basis = by_day[row["d"]] - row["c"]
                break
    except Exception as exc:  # spot is a convenience, not a requirement
        basis = None
        print("warn: spot basis unavailable (%s)" % exc, file=sys.stderr)

    wh, wl = hl(week)
    ah, al = hl(asia)
    lh, ll = hl(london)
    return {
        "source": "GC=F futures (Yahoo)", "last": last,
        "last_time_utc": hourly[-1]["t"].isoformat(),
        "futures_minus_spot": basis,
        "prev_day": {"high": prev["h"], "low": prev["l"], "close": prev["c"],
                     "date": prev["t"].strftime("%Y-%m-%d")},
        "asia_range": {"high": ah, "low": al}, "london_range": {"high": lh, "low": ll},
        "week_range": {"high": wh, "low": wl},
        "atr14_daily": atr(daily), "atr14_hourly": atr(hourly),
        "ema20_daily": e20, "ema50_daily": e50, "trend_daily": trend(last, e20, e50),
        "ema20_h1": h20, "ema50_h1": h50, "trend_h1": trend(last, h20, h50),
        "change_5d_pct": (last / closes_d[-6] - 1) * 100 if len(closes_d) > 6 else None,
    }


def context():
    out = {}
    for name, sym in (("dollar_index", "DX-Y.NYB"), ("us10y_yield", "^TNX")):
        try:
            bars, meta = yahoo_bars(sym, "1d", "1mo")
            last = meta.get("regularMarketPrice") or bars[-1]["c"]
            out[name] = {"last": last, "change_5d_pct": (last / bars[-6]["c"] - 1) * 100}
        except Exception as exc:
            out[name] = {"error": str(exc)}
    return out


def calendar(now, hours_ahead=30):
    events = json.loads(get("https://nfs.faireconomy.media/ff_calendar_thisweek.json"))
    out = []
    for e in events:
        try:
            t = datetime.fromisoformat(e["date"])
        except (KeyError, ValueError):
            continue
        if e.get("country") != "USD" or e.get("impact") not in ("High", "Medium"):
            continue
        if not (now - timedelta(hours=2) <= t <= now + timedelta(hours=hours_ahead)):
            continue
        j = t.astimezone(JST)
        item = {"title": e.get("title"), "impact": e["impact"], "time_jst": j.strftime("%a %m-%d %H:%M"),
                "time_utc": t.astimezone(UTC).isoformat(), "forecast": e.get("forecast"),
                "previous": e.get("previous")}
        if e["impact"] == "High":
            item["no_trade_window_jst"] = "%s-%s" % ((j - timedelta(minutes=10)).strftime("%H:%M"),
                                                     (j + timedelta(minutes=10)).strftime("%H:%M"))
        out.append(item)
    return sorted(out, key=lambda x: x["time_utc"])


def headlines(limit=12):
    url = "https://feeds.finance.yahoo.com/rss/2.0/headline?s=GC=F&region=US&lang=en-US"
    root = ET.fromstring(get(url))
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        if NEWS_RE.search(title):
            out.append({"title": title, "published": it.findtext("pubDate"), "link": it.findtext("link")})
    return out[:limit]


def snapshot():
    now = datetime.now(UTC)
    snap = {"generated_jst": now.astimezone(JST).strftime("%Y-%m-%d %H:%M"),
            "weekday_jst": now.astimezone(JST).strftime("%A")}
    for key, fn in (("gold", lambda: gold_levels(now)), ("context", context),
                    ("calendar_usd", lambda: calendar(now)), ("headlines", headlines)):
        try:
            snap[key] = fn()
        except Exception as exc:
            snap[key] = {"error": "%s: %s" % (type(exc).__name__, exc)}
    return snap


def f(x, nd=1):
    return "n/a" if x is None else ("%." + str(nd) + "f") % x


def render(s):
    L = ["# XAUUSD snapshot - %s JST (%s)" % (s["generated_jst"], s["weekday_jst"]), ""]
    g = s["gold"]
    if "error" in g:
        L.append("Gold data unavailable: " + g["error"])
    else:
        L += ["## Price (gold futures; subtract the basis for MT5 spot)",
              "- Last: %s | futures minus spot: %s" % (f(g["last"]), f(g["futures_minus_spot"])),
              "- Previous day (%s): high %s, low %s, close %s" % (
                  g["prev_day"]["date"], f(g["prev_day"]["high"]), f(g["prev_day"]["low"]), f(g["prev_day"]["close"])),
              "- Asia range today: %s - %s" % (f(g["asia_range"]["low"]), f(g["asia_range"]["high"])),
              "- London range today: %s - %s" % (f(g["london_range"]["low"]), f(g["london_range"]["high"])),
              "- Last 7 days: %s - %s" % (f(g["week_range"]["low"]), f(g["week_range"]["high"])),
              "- ATR(14): daily %s, hourly %s" % (f(g["atr14_daily"]), f(g["atr14_hourly"])),
              "- Trend: daily %s (EMA20 %s, EMA50 %s) | H1 %s (EMA20 %s, EMA50 %s)" % (
                  g["trend_daily"], f(g["ema20_daily"]), f(g["ema50_daily"]),
                  g["trend_h1"], f(g["ema20_h1"]), f(g["ema50_h1"])),
              "- 5-day change: %s%%" % f(g["change_5d_pct"], 2)]
    L += ["", "## Context"]
    for k, v in s["context"].items() if isinstance(s["context"], dict) else []:
        L.append("- %s: %s" % (k, v.get("error") or "%s (5d %s%%)" % (f(v["last"], 2), f(v["change_5d_pct"], 2))))
    L += ["", "## US calendar, next 30 hours (JST)"]
    cal = s["calendar_usd"]
    if isinstance(cal, dict):
        L.append("Calendar unavailable: " + cal["error"])
    elif not cal:
        L.append("- No high or medium impact US events.")
    else:
        for e in cal:
            w = " | NO-TRADE %s" % e["no_trade_window_jst"] if "no_trade_window_jst" in e else ""
            L.append("- %s [%s] %s (fcst %s, prev %s)%s" % (
                e["time_jst"], e["impact"], e["title"], e["forecast"] or "-", e["previous"] or "-", w))
    L += ["", "## Headlines"]
    hd = s["headlines"]
    if isinstance(hd, dict):
        L.append("Headlines unavailable: " + hd["error"])
    else:
        L += ["- %s (%s)" % (h["title"], h["published"]) for h in hd] or ["- none matched"]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    s = snapshot()
    print(json.dumps(s, indent=2, default=str) if a.json else render(s))


if __name__ == "__main__":
    main()
