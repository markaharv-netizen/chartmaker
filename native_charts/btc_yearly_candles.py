#!/usr/bin/env python3
"""Bitcoin Yearly Candles — bot3/9000000069.

2011 high/low: CoinMetrics daily PriceUSD. From 2012 onward, Bitstamp BTC/USD
daily candles (UTC). Opens and closes match Bitcoin Returns By Year (bot3/819961031).
Completed years remain frozen in the canonical CSV.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import os
import sys
import urllib.request

from native_charts.pipeline import build_thumbnail, write_csv, write_interactive_json

GID = 9000000069
TITLE = "Bitcoin Yearly Candles"
SOURCE = "Source: Bitstamp, CoinMetrics"
FIELDS = ["year", "open", "high", "low", "close"]
REPO_DEFAULT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _fmt(v):
    return format(round(float(v), 2), ".2f").rstrip("0").rstrip(".")


def fetch_bitstamp(start: dt.date, end: dt.date) -> dict:
    out = {}
    for year in range(start.year, end.year + 1):
        a = max(start, dt.date(year, 1, 1))
        b = min(end, dt.date(year, 12, 31))
        s = int(dt.datetime(a.year, a.month, a.day, tzinfo=dt.timezone.utc).timestamp())
        e = int(dt.datetime(b.year, b.month, b.day, tzinfo=dt.timezone.utc).timestamp())
        url = f"https://www.bitstamp.net/api/v2/ohlc/btcusd/?step=86400&limit=1000&start={s}&end={e}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.load(resp)
        for r in payload["data"]["ohlc"]:
            d = dt.datetime.fromtimestamp(int(r["timestamp"]), dt.timezone.utc).date().isoformat()
            if a.isoformat() <= d <= b.isoformat():
                h, l, c = float(r["high"]), float(r["low"]), float(r["close"])
                if not all(math.isfinite(v) and v > 0 for v in (h, l, c)) or l > h:
                    raise ValueError(f"Invalid Bitstamp candle for {d}")
                out[d] = {"h": h, "l": l, "c": c}
    if not out:
        raise ValueError("No Bitstamp candles")
    return out


def update_rows(repo: str, cache: dict, saved: list, state: dict, now: dt.datetime):
    from native_charts import wave1_batch3 as annual

    if not saved:
        raise ValueError("No saved Bitcoin yearly candles")
    today = now.date()
    by_year = {int(r["year"]): dict(r) for r in saved}
    frozen_through = max(int(state.get("frozen_through", 2026)), 2026)
    first = frozen_through + 1
    if first > today.year:
        return [dict(r) for r in saved], dict(state), state.get("latest", ""), "frozen"

    hist = [(y, float(by_year[y]["open"]), float(by_year[y]["close"]))
            for y in sorted(by_year) if y <= 2025]
    annual_rows, _, latest, _ = annual._annual_rows_since_2026(
        repo, cache, "BTC-USD", GID, hist, crypto=True)
    latest_date = dt.date.fromisoformat(latest)
    if latest_date > today:
        raise ValueError("Bitcoin price data is dated in the future")
    if latest_date < today - dt.timedelta(days=2):
        raise ValueError(f"Stale Bitcoin price data: {latest}")

    closes = {int(y): round(float(e), 2) for y, _, e in annual_rows}
    daily = fetch_bitstamp(dt.date(first, 1, 1), today)
    updated = [dict(r) for r in saved if int(r["year"]) < first]
    new_frozen = frozen_through

    for year in range(first, latest_date.year + 1):
        if year not in closes:
            raise ValueError(f"Missing Bitcoin close for {year}")
        if year < today.year:
            end = dt.date(year, 12, 31)
        else:
            end = latest_date
            available = [d for d in daily if d.startswith(f"{year}-")]
            if available:
                end = max(end, dt.date.fromisoformat(max(available)))
        days = []
        d = dt.date(year, 1, 1)
        while d <= end:
            key = d.isoformat()
            if key not in daily:
                raise ValueError(f"Missing Bitstamp candle for {key}")
            days.append(daily[key])
            d += dt.timedelta(days=1)
        o = round(float(updated[-1]["close"]), 2)
        c = closes[year]
        if not all(math.isfinite(v) and v > 0 for v in (o, c)):
            raise ValueError(f"Invalid Bitcoin open or close for {year}")
        h = max([o, c] + [r["h"] for r in days])
        l = min([o, c] + [r["l"] for r in days])
        updated.append({"year": str(year), "open": _fmt(o), "high": _fmt(h),
                        "low": _fmt(l), "close": _fmt(c)})
        if year < today.year:
            new_frozen = year

    return updated, {"frozen_through": new_frozen, "latest": latest}, latest, "live"


def render(rows: list, png: str):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.ticker as mticker
    from matplotlib.patches import Rectangle
    from matplotlib import font_manager

    with plt.rc_context():
        for key in ("patch.edgecolor", "patch.force_edgecolor", "patch.linewidth",
                    "font.weight", "axes.facecolor", "axes.edgecolor", "axes.linewidth",
                    "grid.linestyle", "savefig.bbox", "savefig.facecolor", "text.usetex"):
            plt.rcParams[key] = matplotlib.rcParamsDefault[key]
        families={f.name for f in font_manager.fontManager.ttflist}
        family=next((f for f in ["Liberation Sans","Arial","DejaVu Sans"] if f in families),"DejaVu Sans")
        plt.rcParams.update({"font.family":family,"font.size":16,"text.color":"#111827","axes.labelcolor":"#374151","xtick.color":"#374151","ytick.color":"#374151"})
        fig=plt.figure(figsize=(16,9),dpi=150,facecolor="white")
        ax=fig.add_axes([.105,.15,.875,.73])
        fig.text(.105,.91,"Bitcoin Yearly Candles",fontsize=30,fontweight="bold",ha="left",va="bottom",color="#111827")
        up="#16A34A"; down="#DC2626"
        labels=[]
        for i,r in enumerate(rows):
            o,h,l,c=[float(r[k]) for k in ["open","high","low","close"]]
            color=up if c>=o else down
            ax.vlines(i,l,h,color=color,lw=2.2,zorder=3)
            ax.add_patch(Rectangle((i-.30,min(o,c)),.60,abs(c-o),facecolor=color,edgecolor=color,lw=1,zorder=4))
            pct=(c/o-1)*100
            txt="0%" if abs(pct)<0.5 else (f"+{pct:,.0f}%" if pct>=0 else f"−{abs(pct):,.0f}%")
            lab=ax.annotate(txt,xy=(i,h if c>=o else l),xytext=(0,6 if c>=o else -6),textcoords="offset points",
                            ha="center",va="bottom" if c>=o else "top",fontsize=15,fontweight="bold",
                            color="#15803D" if c>=o else "#B91C1C",zorder=6)
            labels.append(lab)
        ax.set_yscale("log")
        low = min(float(r["low"]) for r in rows)
        high = max(float(r["high"]) for r in rows)
        ax.set_ylim(.12 if low >= .15 else low / 2, 300000 if high <= 240000 else high * 2)
        ticks = [.1,1,10,100,1000,10000,100000]
        while ticks[-1] * 10 < ax.get_ylim()[1]:
            ticks.append(ticks[-1] * 10)
        ax.yaxis.set_major_locator(mticker.FixedLocator(ticks))
        ax.yaxis.set_minor_locator(mticker.NullLocator())
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v,_: "$0.10" if v<1 else "$"+format(v,",.0f")))
        ax.set_ylabel("Bitcoin price (USD, log scale)",fontsize=18,labelpad=12)
        ax.set_xlim(-.8,len(rows)-.2)
        ax.set_xticks(range(len(rows)),[str(r["year"]) for r in rows])
        ax.tick_params(axis="both",labelsize=16,length=0,pad=9)
        ax.grid(axis="y",color="#E5E7EB",lw=1,zorder=0)
        for s in ["top","right","left"]: ax.spines[s].set_visible(False)
        ax.spines["bottom"].set_color("#CBD5E1")
        fig.text(.105,.035,SOURCE,fontsize=15,color="#64748B",ha="left",va="bottom")
        os.makedirs(os.path.dirname(png), exist_ok=True)
        fig.savefig(png,dpi=150,facecolor="white")
        plt.close(fig)


def run(repo: str = REPO_DEFAULT, cache: dict | None = None) -> dict:
    if cache is None:
        cache = {}
    path = os.path.join(repo, "data", "charts", "bot3", f"{GID}.csv")
    state_path = os.path.join(repo, "data", "charts", "bot3", f"{GID}_state.json")
    with open(path, encoding="utf-8", newline="") as f:
        saved = list(csv.DictReader(f))
    state = {"frozen_through": 2026, "latest": "2026-12-31"}
    if os.path.isfile(state_path):
        with open(state_path, encoding="utf-8") as f:
            state = json.load(f)

    try:
        rows, new_state, latest, mode = update_rows(repo, cache, saved, state, _now())
    except Exception as exc:
        print(f"{TITLE}: live data unavailable ({type(exc).__name__}: {exc}); using saved CSV", file=sys.stderr)
        rows, new_state = saved, state
        latest = state.get("latest", "")
        mode = "saved CSV fallback"
    if mode != "saved CSV fallback":
        if rows != saved:
            write_csv(path, FIELDS, [[r[k] for k in FIELDS] for r in rows])
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(new_state, f, indent=2)
            f.write("\n")

    png = os.path.join(repo, "static", "sheets", "full", "bot3", f"{GID}.png")
    render(rows, png)
    build_thumbnail(png, os.path.join(repo, "static", "sheets", "thumbs", "bot3", f"{GID}.jpg"))
    now_year = _now().year
    categories = [f'{r["year"]} YTD' if int(r["year"]) >= now_year else str(r["year"]) for r in rows]
    series = [
        {"name": name, "type": "line", "axis": "left", "color": color,
         "data": [float(r[key]) for r in rows], "labels": False, "smooth": False, "step": False}
        for name, key, color in [
            ("Open", "open", "#64748B"), ("High", "high", "#16A34A"),
            ("Low", "low", "#DC2626"), ("Close", "close", "#F7931A")]
    ]
    write_interactive_json(repo, "bot3", GID, 1, GID, TITLE, TITLE, "My Bot's Sheets",
                           SOURCE, categories, "Bitcoin price (USD, log scale)", "currency",
                           series, chart_type="line", y_min=None, y_log=True)
    last = rows[-1]
    close = float(last["close"])
    pct = (close / float(last["open"]) - 1) * 100
    value = f"{categories[-1]} {pct:+.1f}% (" + "$" + format(close, ",.0f") + ")"
    return {"key": f"bot3/{GID}", "latest": latest, "val": value,
            "rows": len(rows), "mode": mode}


def run_all(repo: str = REPO_DEFAULT) -> list:
    return [run(repo, {})]


if __name__ == "__main__":
    print(json.dumps(run_all(), indent=2))
