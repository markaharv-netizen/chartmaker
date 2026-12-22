#!/usr/bin/env python3
"""Wave 2 Batch 1 native Python chart generators: 15 bot1 weekly charts (Bot experiments).

Live sources only (no Google Sheets):
- FRED (IPv4 curl via pipeline.fetch_fred_csv): CBBTCUSD, CBETHUSD
- Yahoo Finance daily chart API: GC=F, TSLA, ^NDX, MSTR, IBIT, INDA, MCHI, XLU, SPY,
  SOL-USD, ETH-USD, BTC-USD, COIN, IREN, CIFR, WULF, MARA, ^GSPC, KWEB, QQQ, ITA

Each tab writes its canonical CSV to data/charts/bot1/<gid>.csv, a minimalist full PNG
(static/sheets/full/bot1/<gid>.png) + thumbnail, and refreshes the interactive JSON
(static/sheets/data/bot1/<gid>.json) keeping the existing chartId / styling metadata.

Sampling follows the original Sheets tabs: Friday closes (Thursday when Friday is a
market holiday and the tab recorded Thursday); month-end tabs use calendar month-ends
plus the latest Friday ("latest week running").
"""
from __future__ import annotations

import calendar
import datetime as dt
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from typing import Callable, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DEFAULT = os.path.dirname(SCRIPT_DIR)
if REPO_DEFAULT not in sys.path:
    sys.path.insert(0, REPO_DEFAULT)

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

from native_charts.pipeline import FORBIDDEN_X_TITLES, build_thumbnail, fetch_fred_csv, write_csv

BOOK = "bot1"
WORKBOOK = "Bot experiments"


# ---------------------------------------------------------------------------
# Data access
# ---------------------------------------------------------------------------
def _yahoo(cache: dict, sym: str) -> Tuple[Dict[str, float], Dict[str, float]]:
    """Full daily history from Yahoo: ({date: close}, {date: adjclose})."""
    key = "yh_" + sym
    if key in cache:
        return cache[key]
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        + urllib.parse.quote(sym, safe="")
        + f"?period1=883612800&period2={int(time.time())}&interval=1d&events=div%2Csplit"
    )
    last_err: Optional[Exception] = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=40) as resp:
                payload = json.load(resp)
            break
        except Exception as exc:  # transient network error
            last_err = exc
            time.sleep(2 + attempt * 3)
    else:
        raise RuntimeError(f"Yahoo fetch failed for {sym}: {last_err}")
    res = payload["chart"]["result"][0]
    tzname = res.get("meta", {}).get("exchangeTimezoneName") or "UTC"
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(tzname)
    except Exception:
        tz = dt.timezone.utc
    q = res["indicators"]["quote"][0]
    adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose")
    close: Dict[str, float] = {}
    adjc: Dict[str, float] = {}
    for i, t in enumerate(res["timestamp"]):
        c = q["close"][i]
        if c is None:
            continue
        d = dt.datetime.fromtimestamp(t, tz).date().isoformat()
        close[d] = float(c)
        a = adj[i] if adj and i < len(adj) and adj[i] is not None else c
        adjc[d] = float(a)
    cache[key] = (close, adjc)
    return cache[key]


def _fred(cache: dict, sid: str) -> Dict[str, float]:
    key = "fred_" + sid
    if key not in cache:
        data = fetch_fred_csv(sid)
        _ffill_missing_fridays(data)
        cache[key] = data
    return cache[key]


def _ffill_missing_fridays(*series_list: Dict[str, float]) -> None:
    """FRED drops the occasional daily observation (e.g. CBBTCUSD 2020-09-04). Carry the
    prior day's value forward so weekly Friday samples and rolling windows stay complete."""
    for series in series_list:
        if not series:
            continue
        keys = sorted(series)
        d = dt.date.fromisoformat(keys[0])
        end = dt.date.fromisoformat(keys[-1])
        last = None
        while d <= end:
            k = d.isoformat()
            if k in series:
                last = series[k]
            elif d.weekday() == 4 and last is not None:
                series[k] = last
            d += dt.timedelta(days=1)


def _asof(series: Dict[str, float], d: str, back: int = 7) -> Optional[float]:
    day = dt.date.fromisoformat(d)
    for k in range(back + 1):
        v = series.get((day - dt.timedelta(days=k)).isoformat())
        if v is not None:
            return v
    return None


def _shift(d: str, days: int = 0, weeks: int = 0) -> str:
    return (dt.date.fromisoformat(d) + dt.timedelta(days=days, weeks=weeks)).isoformat()


def _last_friday(today: Optional[dt.date] = None) -> str:
    today = today or dt.date.today()
    back = (today.weekday() - 4) % 7
    if back == 0:
        back = 7  # on a Friday use the previous completed Friday
    return (today - dt.timedelta(days=back)).isoformat()


def _weekly_dates(start: str, end: str, holiday_series: Optional[Dict[str, float]] = None) -> List[str]:
    """Fridays from start..end. If holiday_series is given and Friday has no value
    (market holiday), use the Thursday instead (matches the original tabs)."""
    d = dt.date.fromisoformat(start)
    while d.weekday() != 4:
        d += dt.timedelta(days=1)
    out: List[str] = []
    e = dt.date.fromisoformat(end)
    while d <= e:
        s = d.isoformat()
        if holiday_series is not None and s not in holiday_series:
            prev = (d - dt.timedelta(days=1)).isoformat()
            if prev in holiday_series:
                s = prev
        out.append(s)
        d += dt.timedelta(days=7)
    return out


def _month_end_dates(start: str, end_friday: str) -> List[str]:
    """Calendar month-ends from start through the last completed month, plus end_friday."""
    out: List[str] = []
    d = dt.date.fromisoformat(start)
    ef = dt.date.fromisoformat(end_friday)
    while True:
        last = dt.date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])
        while last.weekday() >= 5:  # month-end on a weekend -> last weekday (original tabs use the last trading day)
            last -= dt.timedelta(days=1)
        if last >= ef:
            break
        out.append(last.isoformat())
        d = dt.date(d.year, d.month, calendar.monthrange(d.year, d.month)[1]) + dt.timedelta(days=1)
    if not out or out[-1] != end_friday:
        out.append(end_friday)
    return out


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> float:
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return num / den if den else 0.0


def _beta(y: Sequence[float], x: Sequence[float]) -> float:
    mx = sum(x) / len(x)
    my = sum(y) / len(y)
    cov = sum((a - my) * (b - mx) for a, b in zip(y, x))
    var = sum((b - mx) ** 2 for b in x)
    return cov / var if var else 0.0


def _realized_vol(series: Dict[str, float], d: str, n: int, ann: float = 365.0) -> Optional[float]:
    days = [_shift(d, days=-k) for k in range(n + 1)][::-1]
    vals = [series.get(x) for x in days]
    if any(v is None for v in vals):
        return None
    r = [math.log(vals[i] / vals[i - 1]) for i in range(1, len(vals))]
    m = sum(r) / len(r)
    sd = math.sqrt(sum((a - m) ** 2 for a in r) / (len(r) - 1))
    return sd * math.sqrt(ann) * 100.0


# ---------------------------------------------------------------------------
# Rendering (minimalist: title, lines, end labels, tiny source line; fonts >= 15)
# ---------------------------------------------------------------------------
def _date_axis(ax, dates: Sequence[str]) -> None:
    xs = [dt.datetime.strptime(d, "%Y-%m-%d") for d in dates]
    span = max(1, (max(xs) - min(xs)).days)
    if span > 365 * 15:
        ax.xaxis.set_major_locator(mdates.YearLocator(5))
    elif span > 365 * 5:
        ax.xaxis.set_major_locator(mdates.YearLocator(2))
    elif span > 365 * 2:
        ax.xaxis.set_major_locator(mdates.YearLocator(1))
    elif span > 240:
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
        return
    else:
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=1))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
        return
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))


def _end_labels(ax, pts: List[list]) -> None:
    """pts: [x, y, text, color]; de-overlap vertically."""
    if not pts:
        return
    ylo, yhi = ax.get_ylim()
    if ax.get_yscale() == "log":
        gap = (math.log(yhi) - math.log(ylo)) * 0.06
        order = sorted(range(len(pts)), key=lambda i: pts[i][1])
        placed: List[float] = []
        for i in order:
            y = math.log(pts[i][1])
            if placed and y - placed[-1] < gap:
                y = placed[-1] + gap
            placed.append(y)
            pts[i][1] = math.exp(y)
        pts_sorted = [pts[i] for i in order]
    else:
        gap = (yhi - ylo) * 0.06
        pts_sorted = sorted(pts, key=lambda p: p[1])
        placed = []
        for p in pts_sorted:
            y = p[1]
            if placed and y - placed[-1] < gap:
                y = placed[-1] + gap
            placed.append(y)
            p[1] = y
    for x_end, y_pos, txt, col in pts_sorted:
        ax.annotate(txt, xy=(x_end, y_pos), xytext=(10, 0), textcoords="offset points",
                    va="center", ha="left", fontsize=15, fontweight="bold", color=col, zorder=5,
                    annotation_clip=False)


def render_chart(
    out_png: str,
    title: str,
    y_title: str,
    left: Sequence[dict],
    source_line: str,
    right: Sequence[dict] = (),
    y2_title: str = "",
    left_fmt: Optional[Callable[[float], str]] = None,
    right_fmt: Optional[Callable[[float], str]] = None,
    log: bool = False,
    left_lim: Optional[Tuple[Optional[float], Optional[float]]] = None,
    right_lim: Optional[Tuple[Optional[float], Optional[float]]] = None,
    hline: Optional[float] = None,
    x_title: str = "",
) -> None:
    if x_title.strip().lower() in FORBIDDEN_X_TITLES:
        raise ValueError("Forbidden time-label x-axis title: %r" % x_title)
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.linewidth": 1.0})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    axes_r = ax.twinx() if right else None

    all_dates: List[dt.datetime] = []

    def draw(target, series_list, pts):
        for s in series_list:
            xs, ys = [], []
            for d, v in zip(s["dates"], s["values"]):
                if v is None:
                    continue
                xs.append(dt.datetime.strptime(d, "%Y-%m-%d"))
                ys.append(float(v))
            if not xs:
                continue
            all_dates.extend(xs)
            target.plot(xs, ys, color=s["color"], linewidth=2.6, solid_capstyle="round", zorder=3)
            target.scatter([xs[-1]], [ys[-1]], color=s["color"], s=50, zorder=4)
            label = s["end"](ys[-1]) if s.get("end") else f"{ys[-1]:,.2f}"
            pts.append([xs[-1], ys[-1], label, s["color"]])

    lpts: List[list] = []
    rpts: List[list] = []
    draw(ax, left, lpts)
    if axes_r is not None:
        draw(axes_r, right, rpts)

    def lims(target, series_list, lim, is_log):
        vals = [float(v) for s in series_list for v in s["values"] if v is not None]
        if not vals:
            return
        if is_log:
            target.set_yscale("log")
            target.set_ylim(min(vals) / 1.25, max(vals) * 1.25)
            target.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
            target.yaxis.set_minor_formatter(mticker.NullFormatter())
            return
        vmin, vmax = min(vals), max(vals)
        rng = (vmax - vmin) or 1.0
        lo = lim[0] if lim and lim[0] is not None else vmin - rng * 0.08
        hi = lim[1] if lim and lim[1] is not None else vmax + rng * 0.10
        target.set_ylim(lo, hi)

    lims(ax, left, left_lim, log)
    if axes_r is not None:
        lims(axes_r, right, right_lim, False)

    if left_fmt and not log:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: left_fmt(v)))
    if axes_r is not None and right_fmt:
        axes_r.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: right_fmt(v)))

    if hline is not None:
        ax.axhline(hline, color="#9CA3AF", linewidth=1.2, linestyle="--", zorder=2)

    for a in (ax, axes_r):
        if a is None:
            continue
        for sp in ("top", "left", "right"):
            a.spines[sp].set_visible(False)
        a.spines["bottom"].set_color("#9CA3AF")
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.grid(axis="x", visible=False)
    ax.set_axisbelow(True)

    tsize = 21
    fig.canvas.draw()
    _rend = fig.canvas.get_renderer()
    for _try in (21, 20, 19, 18, 17, 16, 15):
        tsize = _try
        _t = ax.set_title(title, loc="left", fontsize=tsize, fontweight="bold", color="#111827", pad=22)
        if _t.get_window_extent(_rend).x1 <= fig.bbox.width * 0.985:
            break
    ax.set_title(title, loc="left", fontsize=tsize, fontweight="bold", color="#111827", pad=22)
    ax.set_ylabel(y_title, fontsize=16, color="#374151", labelpad=14)
    if axes_r is not None and y2_title:
        axes_r.set_ylabel(y2_title, fontsize=16, color="#374151", labelpad=14)
    if x_title:
        ax.set_xlabel(x_title, fontsize=15, color="#374151")

    nseries = len(left) + len(right)
    longest = max([len(p[2]) for p in lpts + rpts] or [4])
    if all_dates:
        mn, mx = min(all_dates), max(all_dates)
        span = max(1, (mx - mn).days)
        pad_frac = 0.10 + 0.011 * longest if (nseries > 1 or axes_r is not None) else 0.10
        ax.set_xlim(mn - dt.timedelta(days=max(3, int(span * 0.02))),
                    mx + dt.timedelta(days=max(14, int(span * pad_frac))))
    _date_axis(ax, [d.strftime("%Y-%m-%d") for d in all_dates])
    ax.tick_params(axis="both", labelsize=15, colors="#374151", length=0, pad=8)
    ax.tick_params(axis="x", length=4, color="#9CA3AF")
    if axes_r is not None:
        axes_r.tick_params(axis="y", labelsize=15, colors="#374151", length=0, pad=8)

    _end_labels(ax, lpts)
    if axes_r is not None:
        _end_labels(axes_r, rpts)

    fig.text(0.06, 0.03, source_line, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.10, right=0.80 if axes_r is not None else 0.96, top=0.88, bottom=0.15)
    fig.savefig(out_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


def _S(name: str, dates, values, color: str, end: Optional[Callable[[float], str]] = None) -> dict:
    return {"name": name, "dates": list(dates), "values": list(values), "color": color, "end": end}


# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------
def _paths(repo: str, gid: int) -> Tuple[str, str]:
    return (
        os.path.join(repo, "data", "charts", BOOK, f"{gid}.csv"),
        os.path.join(repo, "static", "sheets", "full", BOOK, f"{gid}.png"),
    )


def _fmt(v, nd=4):
    return "" if v is None else f"{v:.{nd}f}"


def _update_json(repo: str, gid: int, categories: Sequence[str], series_data: Sequence[Sequence[Optional[float]]],
                 source: str) -> None:
    """Refresh categories + series data of the existing interactive JSON (keeps chartId, names, axes)."""
    p = os.path.join(repo, "static", "sheets", "data", BOOK, f"{gid}.json")
    with open(p, encoding="utf-8") as f:
        doc = json.load(f)
    assert len(doc["series"]) == len(series_data), (gid, len(doc["series"]), len(series_data))
    doc["categories"] = list(categories)
    for s, data in zip(doc["series"], series_data):
        s["data"] = list(data)
    doc["x"] = {"title": ""}
    doc["subtitle"] = ""
    doc["source"] = source
    doc["generated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")


def _finish(repo: str, gid: int, full_png: str) -> None:
    thumb = os.path.join(repo, "static", "sheets", "thumbs", BOOK, f"{gid}.jpg")
    build_thumbnail(full_png, thumb)


def _r(vals, nd):
    return [None if v is None else round(v, nd) for v in vals]


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
def run_bot1_1169775304(repo: str, cache: dict) -> dict:
    """02 ETH-BTC ratio (FRED CBETHUSD / CBBTCUSD, Friday closes)."""
    gid = 1169775304
    btc = _fred(cache, "CBBTCUSD"); eth = _fred(cache, "CBETHUSD")
    dates = [d for d in _weekly_dates("2019-07-05", _last_friday()) if d in btc and d in eth]
    vals = [eth[d] / btc[d] for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "eth_usd", "btc_usd", "eth_btc_ratio"],
              [[d, f"{eth[d]:.2f}", f"{btc[d]:.2f}", f"{v:.6f}"] for d, v in zip(dates, vals)])
    title = "Ether priced in Bitcoin: ETH/BTC ratio since 2019"
    render_chart(png, title, "ETH/BTC ratio",
                 [_S("ETH/BTC ratio", dates, vals, "#2563EB", lambda v: f"{v:.4f}")],
                 f"Source: FRED (CBETHUSD, CBBTCUSD), Friday closes through {dates[-1]}",
                 left_fmt=lambda v: f"{v:.3f}", left_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(vals, 4)], "FRED (CBETHUSD / CBBTCUSD) · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "02 ETH-BTC ratio", "latest": dates[-1], "val": round(vals[-1], 4), "rows": len(dates)}


def _usd_label(prefix: str, v: float) -> str:
    return prefix + " $" + f"{v:,.0f}"


def run_bot1_1810821762(repo: str, cache: dict) -> dict:
    """04 BTC vs 200-week MA (FRED CBBTCUSD Friday closes; 200-week SMA)."""
    gid = 1810821762
    btc = _fred(cache, "CBBTCUSD")
    dates = [d for d in _weekly_dates("2019-07-05", _last_friday()) if d in btc]
    price, ma = [], []
    for d in dates:
        price.append(btc[d])
        win = [btc.get(_shift(d, weeks=-k)) for k in range(200)]
        ma.append(None if any(v is None for v in win) else sum(win) / 200.0)
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "btc_usd", "btc_200w_ma_usd"],
              [[d, f"{p:.2f}", _fmt(m, 2)] for d, p, m in zip(dates, price, ma)])
    title = "Bitcoin vs its 200-week moving average"
    render_chart(png, title, "USD (log scale)",
                 [_S("BTC price (USD)", dates, price, "#2563EB", lambda v: _usd_label("BTC", v)),
                  _S("200-week moving avg (USD)", dates, ma, "#DC2626", lambda v: _usd_label("200WMA", v))],
                 f"Source: FRED (CBBTCUSD), Friday closes through {dates[-1]}", log=True)
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(price, 2), _r(ma, 2)], "FRED CBBTCUSD · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "04 BTC vs 200-week MA", "latest": dates[-1],
            "val": f"BTC {price[-1]:,.0f} vs 200WMA {ma[-1]:,.0f}", "rows": len(dates)}


def run_bot1_739558050(repo: str, cache: dict) -> dict:
    """24 BTC vs ETH volatility (FRED, 30d realized vol, calendar days)."""
    gid = 739558050
    btc = _fred(cache, "CBBTCUSD"); eth = _fred(cache, "CBETHUSD")
    dates = [d for d in _weekly_dates("2019-07-05", _last_friday()) if d in btc and d in eth]
    vb = [_realized_vol(btc, d, 30) for d in dates]
    ve = [_realized_vol(eth, d, 30) for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "btc_30d_realized_vol_pct", "eth_30d_realized_vol_pct"],
              [[d, _fmt(a, 2), _fmt(b, 2)] for d, a, b in zip(dates, vb, ve)])
    title = "Ether vs Bitcoin: 30-day realized volatility"
    render_chart(png, title, "Annualized vol (%)",
                 [_S("BTC", dates, vb, "#F7931A", lambda v: f"BTC {v:.0f}%"),
                  _S("ETH", dates, ve, "#9467BD", lambda v: f"ETH {v:.0f}%")],
                 f"Source: FRED (CBBTCUSD, CBETHUSD), 30-day realized volatility, through {dates[-1]}",
                 left_fmt=lambda v: f"{v:.0f}%", left_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(vb, 2), _r(ve, 2)], "FRED CBBTCUSD, CBETHUSD · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "24 BTC vs ETH volatility", "latest": dates[-1],
            "val": f"BTC {vb[-1]:.1f}% / ETH {ve[-1]:.1f}%", "rows": len(dates)}


def run_bot1_434267729(repo: str, cache: dict) -> dict:
    """25 ETH beta to BTC (FRED, 90d beta and correlation of daily log returns)."""
    gid = 434267729
    btc = _fred(cache, "CBBTCUSD"); eth = _fred(cache, "CBETHUSD")
    dates = [d for d in _weekly_dates("2019-07-05", _last_friday()) if d in btc and d in eth]
    betas, corrs = [], []
    for d in dates:
        days = [_shift(d, days=-k) for k in range(91)][::-1]
        b = [btc.get(x) for x in days]; e = [eth.get(x) for x in days]
        if any(v is None for v in b + e):
            betas.append(None); corrs.append(None); continue
        rb = [math.log(b[i] / b[i - 1]) for i in range(1, len(b))]
        re_ = [math.log(e[i] / e[i - 1]) for i in range(1, len(e))]
        betas.append(_beta(re_, rb)); corrs.append(_pearson(rb, re_))
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "eth_beta_to_btc_90d", "eth_btc_corr_90d"],
              [[d, _fmt(a), _fmt(c)] for d, a, c in zip(dates, betas, corrs)])
    title = "Ether's 90-day beta and correlation to Bitcoin"
    render_chart(png, title, "Beta (x)",
                 [_S("ETH beta to BTC (90d)", dates, betas, "#9467BD", lambda v: f"Beta {v:.2f}")],
                 f"Source: FRED (CBETHUSD, CBBTCUSD), 90-day daily log returns, through {dates[-1]}",
                 right=[_S("ETH-BTC correlation (90d)", dates, corrs, "#6B7280", lambda v: f"Corr {v:.2f}")],
                 y2_title="Correlation", left_fmt=lambda v: f"{v:.1f}", right_fmt=lambda v: f"{v:.2f}",
                 left_lim=(0.0, None), right_lim=(0.0, 1.0))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(betas, 3), _r(corrs, 3)], "FRED CBBTCUSD, CBETHUSD · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "25 ETH beta to BTC", "latest": dates[-1],
            "val": f"beta {betas[-1]:.2f} / corr {corrs[-1]:.2f}", "rows": len(dates)}


def run_bot1_497665546(repo: str, cache: dict) -> dict:
    """26 BTC vs gold correlation (FRED CBBTCUSD; Yahoo GC=F; 52-wk corr of weekly log returns)."""
    gid = 497665546
    btc = _fred(cache, "CBBTCUSD")
    gc, _ = _yahoo(cache, "GC=F")
    dates = _weekly_dates("2019-07-05", _last_friday())
    vals = []
    for d in dates:
        ds = [_shift(d, weeks=-k) for k in range(53)][::-1]
        b = [btc.get(x) for x in ds]
        g = [_asof(gc, x, 6) for x in ds]
        if any(v is None for v in b + g):
            vals.append(None); continue
        rb = [math.log(b[i] / b[i - 1]) for i in range(1, len(b))]
        rg = [math.log(g[i] / g[i - 1]) for i in range(1, len(g))]
        vals.append(_pearson(rb, rg))
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "btc_usd", "gold_usd", "corr_52w_btc_gold"],
              [[d, _fmt(btc.get(d), 2), _fmt(_asof(gc, d, 6), 2), _fmt(v)] for d, v in zip(dates, vals)])
    title = "Is Bitcoin digital gold? 52-week correlation of weekly returns"
    render_chart(png, title, "Correlation",
                 [_S("52-wk corr BTC vs gold", dates, vals, "#F59E0B", lambda v: f"{v:+.2f}")],
                 f"Source: FRED (CBBTCUSD), Yahoo Finance (GC=F), through {dates[-1]}",
                 left_fmt=lambda v: f"{v:.1f}", hline=0.0)
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(vals, 3)], "FRED CBBTCUSD; Yahoo Finance GC=F · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "26 BTC vs gold correlation", "latest": dates[-1], "val": round(vals[-1], 3), "rows": len(dates)}


def _drawdown(series: Dict[str, float]) -> Dict[str, float]:
    peak = None
    out = {}
    for d in sorted(series):
        peak = series[d] if peak is None else max(peak, series[d])
        out[d] = (series[d] / peak - 1.0) * 100.0
    return out


def run_bot1_450495048(repo: str, cache: dict) -> dict:
    """83 TSLA drawdown (Yahoo TSLA, ^NDX closes; drawdown vs record close)."""
    gid = 450495048
    tsla, _ = _yahoo(cache, "TSLA"); ndx, _ = _yahoo(cache, "^NDX")
    dt_, dn = _drawdown(tsla), _drawdown(ndx)
    dates = _weekly_dates("2019-01-04", _last_friday(), holiday_series=tsla)
    a = [_asof(dt_, d) for d in dates]; b = [_asof(dn, d) for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "tsla_drawdown_pct", "ndx_drawdown_pct"],
              [[d, _fmt(x, 2), _fmt(y, 2)] for d, x, y in zip(dates, a, b)])
    title = "Tesla drawdowns from its record close vs the Nasdaq-100"
    render_chart(png, title, "% below prior record close",
                 [_S("TSLA", dates, a, "#CC0000", lambda v: f"TSLA {v:.1f}%"),
                  _S("Nasdaq-100", dates, b, "#6B7280", lambda v: f"NDX {v:.1f}%")],
                 f"Source: Yahoo Finance (TSLA, ^NDX), through {dates[-1]}",
                 left_fmt=lambda v: f"{v:.0f}%", hline=0.0)
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(a, 2), _r(b, 2)], "Yahoo Finance TSLA, ^NDX · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "83 TSLA drawdown", "latest": dates[-1],
            "val": f"TSLA {a[-1]:.1f}% / NDX {b[-1]:.1f}%", "rows": len(dates)}


def run_bot1_2133126570(repo: str, cache: dict) -> dict:
    """96 MSTR vs IBIT (Yahoo MSTR, IBIT rebased Jan 11 2024)."""
    gid = 2133126570
    mstr, _ = _yahoo(cache, "MSTR"); ibit, _ = _yahoo(cache, "IBIT")
    bm, bi = mstr["2024-01-11"], ibit["2024-01-11"]
    dates = _weekly_dates("2024-01-12", _last_friday(), holiday_series=mstr)
    m = [_asof(mstr, d) / bm * 100 for d in dates]
    i = [_asof(ibit, d) / bi * 100 for d in dates]
    r = [x / y * 100 for x, y in zip(m, i)]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "mstr_index", "ibit_index", "mstr_div_ibit"],
              [[d, f"{x:.2f}", f"{y:.2f}", f"{z:.2f}"] for d, x, y, z in zip(dates, m, i, r)])
    title = "Strategy vs the iShares Bitcoin ETF since ETF launch (rebased to 100)"
    render_chart(png, title, "Index, Jan 11 2024=100",
                 [_S("MSTR", dates, m, "#D00000", lambda v: f"MSTR {v:.0f}"),
                  _S("IBIT", dates, i, "#F7931A", lambda v: f"IBIT {v:.0f}"),
                  _S("MSTR ÷ IBIT", dates, r, "#111827", lambda v: f"MSTR÷IBIT {v:.0f}")],
                 f"Source: Yahoo Finance (MSTR, IBIT), through {dates[-1]}",
                 left_fmt=lambda v: f"{v:,.0f}", left_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(m, 2), _r(i, 2), _r(r, 2)], "Yahoo Finance MSTR, IBIT · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "96 MSTR vs IBIT", "latest": dates[-1],
            "val": f"MSTR {m[-1]:.1f} / IBIT {i[-1]:.1f} / ratio {r[-1]:.1f}", "rows": len(dates)}


def run_bot1_614337209(repo: str, cache: dict) -> dict:
    """121 India vs China stocks (Yahoo adjusted INDA, MCHI; month-end, latest week running)."""
    gid = 614337209
    _, inda = _yahoo(cache, "INDA"); _, mchi = _yahoo(cache, "MCHI")
    dates = _month_end_dates("2012-02-29", _last_friday())
    b1, b2 = _asof(inda, dates[0], 0), _asof(mchi, dates[0], 0)
    a = [_asof(inda, d) / b1 * 100 for d in dates]
    c = [_asof(mchi, d) / b2 * 100 for d in dates]
    r = [x / y * 100 for x, y in zip(a, c)]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "inda_index", "mchi_index", "inda_div_mchi_index"],
              [[d, f"{x:.2f}", f"{y:.2f}", f"{z:.2f}"] for d, x, y, z in zip(dates, a, c, r)])
    title = "India vs China stocks in US dollars (INDA ÷ MCHI, total return)"
    render_chart(png, title, "Index, Feb 2012=100",
                 [_S("INDA", dates, a, "#138808", lambda v: f"INDA {v:.0f}"),
                  _S("MCHI", dates, c, "#D62728", lambda v: f"MCHI {v:.0f}")],
                 f"Source: Yahoo Finance (adjusted INDA, MCHI), through {dates[-1]}",
                 right=[_S("India ÷ China", dates, r, "#FF7F0E", lambda v: f"Rel {v:.0f}")],
                 y2_title="Relative (INDA ÷ MCHI)", left_fmt=lambda v: f"{v:.0f}", right_fmt=lambda v: f"{v:.0f}",
                 left_lim=(0.0, None), right_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(a, 2), _r(c, 2), _r(r, 2)], "Yahoo Finance adjusted INDA, MCHI · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "121 India vs China stocks", "latest": dates[-1],
            "val": f"INDA {a[-1]:.1f} / MCHI {c[-1]:.1f} / rel {r[-1]:.1f}", "rows": len(dates)}


def _prev_year_month_end(d: str) -> str:
    x = dt.date.fromisoformat(d)
    y, m = x.year - 1, x.month
    return dt.date(y, m, calendar.monthrange(y, m)[1]).isoformat()


def run_bot1_386604193(repo: str, cache: dict) -> dict:
    """138 Utilities vs S&P (Yahoo adjusted XLU, SPY; month-end, latest week running)."""
    gid = 386604193
    _, xlu = _yahoo(cache, "XLU"); _, spy = _yahoo(cache, "SPY")
    dates = _month_end_dates("2000-01-31", _last_friday())
    bx, bs = _asof(xlu, dates[0], 0), _asof(spy, dates[0], 0)
    rel = [(_asof(xlu, d) / bx) / (_asof(spy, d) / bs) * 100 for d in dates]
    spread = []
    for d in dates:
        p = _prev_year_month_end(d)
        px, ps = _asof(xlu, p), _asof(spy, p)
        if px is None or ps is None:
            spread.append(None); continue
        spread.append(((_asof(xlu, d) / px - 1) - (_asof(spy, d) / ps - 1)) * 100)
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "xlu_div_spy_index", "xlu_minus_spy_12m_pct_pts"],
              [[d, f"{x:.2f}", _fmt(y, 2)] for d, x, y in zip(dates, rel, spread)])
    title = "The AI power trade: utilities vs the S&P 500 (XLU ÷ SPY, total return)"
    render_chart(png, title, "Relative index, Jan 2000=100",
                 [_S("Utilities ÷ S&P 500", dates, rel, "#FF7F0E", lambda v: f"XLU÷SPY {v:.0f}")],
                 f"Source: Yahoo Finance (adjusted XLU, SPY), through {dates[-1]}",
                 right=[_S("12-mo spread", dates, spread, "#6B7280", lambda v: f"12-mo {v:+.0f} pts")],
                 y2_title="12-mo spread (pct pts)", left_fmt=lambda v: f"{v:.0f}", right_fmt=lambda v: f"{v:.0f}",
                 left_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(rel, 2), _r(spread, 2)], "Yahoo Finance adjusted XLU, SPY · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "138 Utilities vs S&P (AI power)", "latest": dates[-1],
            "val": f"rel {rel[-1]:.1f} / 12m spread {spread[-1]:+.1f}", "rows": len(dates)}


def run_bot1_2125842791(repo: str, cache: dict) -> dict:
    """141 SOL vs ETH ratio (Yahoo SOL-USD, ETH-USD, BTC-USD)."""
    gid = 2125842791
    sol, _ = _yahoo(cache, "SOL-USD"); eth, _ = _yahoo(cache, "ETH-USD"); btc, _ = _yahoo(cache, "BTC-USD")
    dates = [d for d in _weekly_dates("2021-01-01", _last_friday()) if d in sol and d in eth and d in btc]
    se = [sol[d] / eth[d] for d in dates]
    sb = [sol[d] / btc[d] * 1000 for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "sol_usd", "eth_usd", "btc_usd", "sol_eth", "sol_btc_x1000"],
              [[d, f"{sol[d]:.4f}", f"{eth[d]:.2f}", f"{btc[d]:.2f}", f"{x:.6f}", f"{y:.4f}"] for d, x, y in zip(dates, se, sb)])
    title = "Solana priced in ether and bitcoin (SOL/ETH and SOL/BTC×1000)"
    render_chart(png, title, "ETH per SOL",
                 [_S("SOL/ETH", dates, se, "#9945FF", lambda v: f"SOL/ETH {v:.4f}")],
                 f"Source: Yahoo Finance (SOL-USD, ETH-USD, BTC-USD), through {dates[-1]}",
                 right=[_S("SOL/BTC x1000", dates, sb, "#F7931A", lambda v: f"SOL/BTC×1000 {v:.2f}")],
                 y2_title="BTC per SOL ×1000", left_fmt=lambda v: f"{v:.3f}", right_fmt=lambda v: f"{v:.1f}",
                 left_lim=(0.0, None), right_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(se, 4), _r(sb, 4)], "Yahoo Finance SOL-USD, ETH-USD, BTC-USD · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "141 SOL vs ETH ratio", "latest": dates[-1],
            "val": f"SOL/ETH {se[-1]:.4f} / SOL/BTC×1000 {sb[-1]:.3f}", "rows": len(dates)}


def run_bot1_1286532189(repo: str, cache: dict) -> dict:
    """143 Coinbase vs BTC (Yahoo COIN, BTC-USD; 52-wk beta of weekly log returns)."""
    gid = 1286532189
    coin, _ = _yahoo(cache, "COIN"); btc, _ = _yahoo(cache, "BTC-USD")
    base = coin["2021-04-16"] / btc["2021-04-16"]
    dates = _weekly_dates("2022-04-14", _last_friday(), holiday_series=coin)
    rel, beta = [], []
    for d in dates:
        rel.append((_asof(coin, d) / _asof(btc, d)) / base * 100)
        # beta windows step back in whole weeks from the Friday of that week (holiday weeks are dated Thursday)
        fri = d if dt.date.fromisoformat(d).weekday() == 4 else _shift(d, days=1)
        ds = [_shift(fri, weeks=-k) for k in range(53)][::-1]
        c = [_asof(coin, x) for x in ds]; b = [_asof(btc, x) for x in ds]
        rc = [math.log(c[i] / c[i - 1]) for i in range(1, len(c))]
        rb = [math.log(b[i] / b[i - 1]) for i in range(1, len(b))]
        beta.append(_beta(rc, rb))
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "coin_div_btc_index", "coin_52w_beta_to_btc"],
              [[d, f"{x:.3f}", f"{y:.4f}"] for d, x, y in zip(dates, rel, beta)])
    title = "Coinbase stock vs bitcoin: relative price and 52-week beta"
    render_chart(png, title, "Relative index, Apr 2021=100",
                 [_S("COIN ÷ BTC", dates, rel, "#0052FF", lambda v: f"COIN÷BTC {v:.1f}")],
                 f"Source: Yahoo Finance (COIN, BTC-USD), through {dates[-1]}",
                 right=[_S("52-wk beta", dates, beta, "#6B7280", lambda v: f"Beta {v:.2f}")],
                 y2_title="Beta (x)", left_fmt=lambda v: f"{v:.0f}", right_fmt=lambda v: f"{v:.1f}",
                 left_lim=(0.0, None), right_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(rel, 3), _r(beta, 3)], "Yahoo Finance COIN, BTC-USD · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "143 Coinbase vs BTC", "latest": dates[-1],
            "val": f"rel {rel[-1]:.1f} / beta {beta[-1]:.2f}", "rows": len(dates)}


def run_bot1_1414734123(repo: str, cache: dict) -> dict:
    """144 BTC miners AI pivot (Yahoo IREN, CIFR, WULF equal-wt, MARA, BTC-USD rebased Dec 29 2023)."""
    gid = 1414734123
    iren, _ = _yahoo(cache, "IREN"); cifr, _ = _yahoo(cache, "CIFR"); wulf, _ = _yahoo(cache, "WULF")
    mara, _ = _yahoo(cache, "MARA"); btc, _ = _yahoo(cache, "BTC-USD")
    b = "2023-12-29"
    dates = _weekly_dates(b, _last_friday(), holiday_series=mara)
    ai = [sum(_asof(s, d) / s[b] for s in (iren, cifr, wulf)) / 3 * 100 for d in dates]
    ma = [_asof(mara, d) / mara[b] * 100 for d in dates]
    bt = [_asof(btc, d) / btc[b] * 100 for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "ai_pivot_miners_eq_wt_index", "mara_index", "btc_index"],
              [[d, f"{x:.2f}", f"{y:.2f}", f"{z:.2f}"] for d, x, y, z in zip(dates, ai, ma, bt)])
    title = "AI-pivot bitcoin miners vs MARA and bitcoin (Dec 29 2023 = 100)"
    render_chart(png, title, "Index (log), Dec 29 2023=100",
                 [_S("AI-pivot miners", dates, ai, "#9467BD", lambda v: f"AI miners {v:.0f}"),
                  _S("MARA", dates, ma, "#6B7280", lambda v: f"MARA {v:.0f}"),
                  _S("Bitcoin", dates, bt, "#F7931A", lambda v: f"BTC {v:.0f}")],
                 f"Source: Yahoo Finance (IREN, CIFR, WULF, MARA, BTC-USD), through {dates[-1]}", log=True)
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(ai, 2), _r(ma, 2), _r(bt, 2)], "Yahoo Finance IREN, CIFR, WULF, MARA, BTC-USD · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "144 BTC miners AI pivot", "latest": dates[-1],
            "val": f"AI {ai[-1]:.1f} / MARA {ma[-1]:.1f} / BTC {bt[-1]:.1f}", "rows": len(dates)}


def _vs_sma(series: Dict[str, float], d: str, n: int = 200) -> Optional[float]:
    ds = sorted(x for x in series if x <= d)
    if len(ds) < n:
        return None
    win = ds[-n:]
    return (series[ds[-1]] / (sum(series[x] for x in win) / n) - 1.0) * 100.0


def run_bot1_1003143037(repo: str, cache: dict) -> dict:
    """193 Stocks vs 200-day average (Yahoo ^GSPC, ^NDX vs 200-trading-day SMA)."""
    gid = 1003143037
    sp, _ = _yahoo(cache, "^GSPC"); ndx, _ = _yahoo(cache, "^NDX")
    dates = _weekly_dates("2019-01-04", _last_friday(), holiday_series=sp)
    a = [_vs_sma(sp, d) for d in dates]; b = [_vs_sma(ndx, d) for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "sp500_vs_200d_pct", "ndx_vs_200d_pct"],
              [[d, _fmt(x, 2), _fmt(y, 2)] for d, x, y in zip(dates, a, b)])
    title = "S&P 500 and Nasdaq-100: % above/below their 200-day moving average"
    render_chart(png, title, "% above (+) / below (−) 200-day average",
                 [_S("S&P 500", dates, a, "#1F77B4", lambda v: f"S&P {v:+.1f}%"),
                  _S("Nasdaq-100", dates, b, "#9467BD", lambda v: f"NDX {v:+.1f}%")],
                 f"Source: Yahoo Finance (^GSPC, ^NDX), through {dates[-1]}",
                 left_fmt=lambda v: f"{v:.0f}%", hline=0.0)
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(a, 2), _r(b, 2)], "Yahoo Finance ^GSPC, ^NDX · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "193 Stocks vs 200-day average", "latest": dates[-1],
            "val": f"S&P {a[-1]:+.1f}% / NDX {b[-1]:+.1f}%", "rows": len(dates)}


def run_bot1_594760140(repo: str, cache: dict) -> dict:
    """262 China tech vs Nasdaq (Yahoo adjusted KWEB, QQQ; month-end, latest week running)."""
    gid = 594760140
    _, kweb = _yahoo(cache, "KWEB"); _, qqq = _yahoo(cache, "QQQ")
    dates = _month_end_dates("2014-01-31", _last_friday())
    bk, bq = _asof(kweb, dates[0], 0), _asof(qqq, dates[0], 0)
    vals = [(_asof(kweb, d) / bk) / (_asof(qqq, d) / bq) * 100 for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "kweb_div_qqq_index"], [[d, f"{v:.2f}"] for d, v in zip(dates, vals)])
    title = "China internet stocks vs US tech: KWEB ÷ QQQ total return (month-end)"
    render_chart(png, title, "Relative performance (start = 100)",
                 [_S("KWEB ÷ QQQ", dates, vals, "#D62728", lambda v: f"{v:.1f}")],
                 f"Source: Yahoo Finance (adjusted KWEB, QQQ), through {dates[-1]}",
                 left_fmt=lambda v: f"{v:.0f}", left_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(vals, 2)], "Yahoo Finance adjusted KWEB, QQQ · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "262 China tech vs Nasdaq", "latest": dates[-1], "val": round(vals[-1], 2), "rows": len(dates)}


def run_bot1_1925440514(repo: str, cache: dict) -> dict:
    """278 Defense stocks vs S&P (Yahoo adjusted ITA, SPY; month-end, latest week running)."""
    gid = 1925440514
    _, ita = _yahoo(cache, "ITA"); _, spy = _yahoo(cache, "SPY")
    dates = _month_end_dates("2007-01-31", _last_friday())
    bi, bs = _asof(ita, dates[0], 0), _asof(spy, dates[0], 0)
    vals = [(_asof(ita, d) / bi) / (_asof(spy, d) / bs) * 100 for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "ita_div_spy_index"], [[d, f"{v:.2f}"] for d, v in zip(dates, vals)])
    title = "Defense stocks vs the market: ITA ÷ SPY, total return (month-end)"
    render_chart(png, title, "Relative performance (Jan 2007 = 100)",
                 [_S("ITA ÷ SPY", dates, vals, "#8A8D1B", lambda v: f"{v:.0f}")],
                 f"Source: Yahoo Finance (adjusted ITA, SPY), through {dates[-1]}",
                 left_fmt=lambda v: f"{v:.0f}", left_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(vals, 2)], "Yahoo Finance adjusted ITA, SPY · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "278 Defense stocks vs S&P", "latest": dates[-1], "val": round(vals[-1], 2), "rows": len(dates)}


RUNNERS = [
    run_bot1_1169775304,
    run_bot1_1810821762,
    run_bot1_739558050,
    run_bot1_434267729,
    run_bot1_497665546,
    run_bot1_450495048,
    run_bot1_2133126570,
    run_bot1_614337209,
    run_bot1_386604193,
    run_bot1_2125842791,
    run_bot1_1286532189,
    run_bot1_1414734123,
    run_bot1_1003143037,
    run_bot1_594760140,
    run_bot1_1925440514,
]


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    cache: dict = {}
    return [fn(repo, cache) for fn in RUNNERS]


if __name__ == "__main__":
    print(json.dumps(run_all(REPO_DEFAULT), indent=2))
