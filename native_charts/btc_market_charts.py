#!/usr/bin/env python3
"""Sheetless bot3 market charts requested by Mark on 2026-12-26 (built by Steve).

  bot3/9000000024  Bitcoin's realized volatility vs. Semiconductors, Nasdaq-100 & Gold
                   Coinbase Exchange BTC-USD daily UTC closes (90 calendar days, sqrt(365);
                   Yahoo BTC-USD fills gaps / is the fallback) and Yahoo Finance
                   dividend-adjusted SMH, QQQ, GLD closes (63 trading days, sqrt(252)).
  bot3/9000000025  US spot Bitcoin ETFs: weekly & cumulative net flows
                   Farside Investors daily totals (https://farside.co.uk/bitcoin-etf-flow-all-data/).

Each run pulls fresh data, rewrites the canonical CSV(s) under data/charts/bot3/,
re-renders the full PNG + thumbnail with Steve's editorial styling, and rewrites
the interactive JSON. If a live fetch fails, the chart is re-rendered from the
last committed canonical CSV so the daily refresh never fails on an outage.
Standard library + matplotlib (+ Pillow for thumbnails) only. No Google Sheet.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.request
from collections import OrderedDict
from html.parser import HTMLParser
from typing import Dict, List, Optional, Tuple

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter, MultipleLocator

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from native_charts.pipeline import build_thumbnail, write_interactive_json  # noqa: E402

BOOK = "bot3"
WORKBOOK = "My Bot's Sheets"
VOL_GID = 9000000024
ETF_GID = 9000000025
VOL_TAB = "Bitcoin's realized volatility vs. Semiconductors, Nasdaq-100 & Gold"
ETF_TAB = "US spot Bitcoin ETFs: weekly & cumulative net flows"


def _paths(repo: str, gid: int) -> Tuple[str, str, str]:
    return (
        os.path.join(repo, "data", "charts", BOOK, "%d.csv" % gid),
        os.path.join(repo, "static", "sheets", "full", BOOK, "%d.png" % gid),
        os.path.join(repo, "static", "sheets", "thumbs", BOOK, "%d.jpg" % gid),
    )


def _read_csv(path: str) -> List[dict]:
    if not os.path.isfile(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _write_rows(path: str, header: List[str], rows: List[list]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


# ---------------------------------------------------------------------------
# Chart 1: realized volatility (Steve's build_btc_realized_vol.py, restyled)
# ---------------------------------------------------------------------------
VOL_HERE = os.path.dirname(os.path.abspath(__file__))
VOL_START = dt.date(2022, 8, 15)      # history before the first plotted window
PLOT_START = dt.date(2023, 1, 1)
UA = {"User-Agent": "Mozilla/5.0"}

BTC_WINDOW = 90
ETF_WINDOW = 63

COLORS = {
    "Bitcoin": "#F7931A",
    "Semiconductors": "#0F766E",
    "Nasdaq-100": "#475569",
    "Gold": "#B8860B",
}
END_LABELS = {
    "Bitcoin": "BTC",
    "Semiconductors": "SMH",
    "Nasdaq-100": "QQQ",
    "Gold": "GLD",
}
VOL_BG = "#FFFFFF"
TITLE = "Bitcoin's realized volatility vs. Semiconductors, Nasdaq-100 & Gold"


def _vol_get_json(url: str, tries: int = 3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=40) as resp:
                return json.load(resp)
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"GET failed: {url}: {last}")


def fetch_coinbase_btc(start: dt.date, end: dt.date) -> Dict[dt.date, float]:
    """Daily UTC closes. Coinbase caps a request at 300 candles."""
    out: Dict[dt.date, float] = {}
    cur = dt.datetime.combine(start, dt.time(), dt.timezone.utc)
    stop = dt.datetime.combine(end + dt.timedelta(days=1), dt.time(), dt.timezone.utc)
    while cur < stop:
        nxt = min(cur + dt.timedelta(days=290), stop)
        url = ("https://api.exchange.coinbase.com/products/BTC-USD/candles"
               f"?granularity=86400&start={cur.strftime('%Y-%m-%dT%H:%M:%SZ')}"
               f"&end={nxt.strftime('%Y-%m-%dT%H:%M:%SZ')}")
        for t, _lo, _hi, _op, close, _vol in _vol_get_json(url):
            out[dt.datetime.fromtimestamp(t, dt.timezone.utc).date()] = float(close)
        cur = nxt
        time.sleep(0.35)
    return out


def fetch_yahoo(symbol: str, start: dt.date, end: dt.date, adjusted: bool) -> Dict[dt.date, float]:
    p1 = int(dt.datetime.combine(start, dt.time(), dt.timezone.utc).timestamp())
    p2 = int(dt.datetime.combine(end + dt.timedelta(days=2), dt.time(), dt.timezone.utc).timestamp())
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           f"?period1={p1}&period2={p2}&interval=1d&events=div%2Csplit")
    res = _vol_get_json(url)["chart"]["result"][0]
    tz = int(res["meta"].get("gmtoffset", 0))
    closes = res["indicators"]["quote"][0]["close"]
    adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose")
    out: Dict[dt.date, float] = {}
    for i, t in enumerate(res["timestamp"]):
        v = adj[i] if (adjusted and adj and adj[i] is not None) else closes[i]
        if v is None:
            continue
        out[dt.datetime.fromtimestamp(t + tz, dt.timezone.utc).date()] = float(v)
    return out


def drop_incomplete_btc(series: Dict[dt.date, float], now_utc: dt.datetime) -> Dict[dt.date, float]:
    """A Coinbase daily candle for the current UTC date is still forming."""
    today = now_utc.date()
    return {d: v for d, v in series.items() if d < today}


def drop_incomplete_etf(series: Dict[dt.date, float], now_utc: dt.datetime) -> Dict[dt.date, float]:
    """Drop today's US session until 15 minutes after the 4:00 PM ET close."""
    try:
        from zoneinfo import ZoneInfo
        now_et = now_utc.astimezone(ZoneInfo("America/New_York"))
    except Exception:  # noqa: BLE001
        now_et = now_utc - dt.timedelta(hours=5)
    cutoff = now_et.date()
    if (now_et.hour, now_et.minute) >= (16, 15):
        cutoff = cutoff + dt.timedelta(days=1)
    return {d: v for d, v in series.items() if d < cutoff}


def btc_realized_vol(px: Dict[dt.date, float]) -> Dict[dt.date, float]:
    ds = sorted(px)
    rets = {ds[i]: math.log(px[ds[i]] / px[ds[i - 1]]) for i in range(1, len(ds))}
    out: Dict[dt.date, float] = {}
    for d in ds:
        if d < PLOT_START:
            continue
        vals = [rets.get(d - dt.timedelta(days=k)) for k in range(BTC_WINDOW)]
        if any(v is None for v in vals):
            continue
        m = sum(vals) / len(vals)
        sd = math.sqrt(sum((v - m) ** 2 for v in vals) / (len(vals) - 1))
        out[d] = sd * math.sqrt(365) * 100.0
    return out


def etf_realized_vol(px: Dict[dt.date, float]) -> Dict[dt.date, float]:
    ds = sorted(px)
    rets: List[Tuple[dt.date, float]] = [
        (ds[i], math.log(px[ds[i]] / px[ds[i - 1]])) for i in range(1, len(ds))
    ]
    out: Dict[dt.date, float] = {}
    for i in range(ETF_WINDOW - 1, len(rets)):
        d = rets[i][0]
        if d < PLOT_START:
            continue
        vals = [rets[j][1] for j in range(i - ETF_WINDOW + 1, i + 1)]
        m = sum(vals) / len(vals)
        sd = math.sqrt(sum((v - m) ** 2 for v in vals) / (len(vals) - 1))
        out[d] = sd * math.sqrt(252) * 100.0
    return out


def _vol_font() -> str:
    for path in (
        "/usr/share/fonts/truetype/sand-box/google/Inter/Inter-VariableFont_opsz,wght.ttf",
    ):
        if os.path.exists(path):
            font_manager.fontManager.addfont(path)
            return "Inter"
    return "DejaVu Sans"


def _spread(values: List[float], gap: float, lo: float, hi: float) -> List[float]:
    """Push label positions apart so neighbours are at least `gap` apart, staying in [lo, hi]."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    pos = [values[i] for i in order]
    for _ in range(200):
        moved = False
        for k in range(1, len(pos)):
            if pos[k] - pos[k - 1] < gap:
                mid = (pos[k] + pos[k - 1]) / 2
                pos[k - 1], pos[k] = mid - gap / 2, mid + gap / 2
                moved = True
        if pos[0] < lo:
            pos[0] = lo
        if pos[-1] > hi:
            pos[-1] = hi
        if not moved:
            break
    out = [0.0] * len(values)
    for k, i in enumerate(order):
        out[i] = pos[k]
    return out


def render_vol(series: Dict[str, Dict[dt.date, float]], out_png: str) -> None:
    family = _vol_font()
    plt.rcParams.update({
        "font.family": family,
        "font.size": 16,
        "axes.unicode_minus": False,
    })
    fig, ax = plt.subplots(figsize=(11.2, 6.9), dpi=200, facecolor=VOL_BG)
    ax.set_facecolor(VOL_BG)

    order = ["Bitcoin", "Semiconductors", "Nasdaq-100", "Gold"]
    widths = {"Bitcoin": 2.5, "Semiconductors": 2.1, "Nasdaq-100": 1.8, "Gold": 1.8}
    last_date = max(max(s) for s in series.values())
    for name in order:
        s = series[name]
        xs = sorted(s)
        ax.plot(xs, [s[d] for d in xs], color=COLORS[name], lw=widths[name],
                label=name, solid_capstyle="round", solid_joinstyle="round", zorder=3)

    ymax_data = max(max(s.values()) for s in series.values())
    top = max(70.0, math.ceil((ymax_data + 3) / 10.0) * 10.0)
    ax.set_ylim(0, top)
    ax.set_yticks(list(range(0, int(top) + 1, 10)))
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _p: f"{v:.0f}%"))
    ax.set_ylabel("Realized volatility, annualized", fontsize=17, labelpad=10, color="#334155")

    # Small gap after the last point; end labels sit in the right figure margin.
    ax.set_xlim(PLOT_START, last_date + dt.timedelta(days=10))
    ticks = []
    y, m = 2023, 1
    while dt.date(y, m, 1) <= last_date:
        ticks.append(dt.date(y, m, 1))
        m += 6
        if m > 12:
            m -= 12
            y += 1
    ax.set_xticks(ticks)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))

    ax.grid(axis="y", color="#E5E7EB", lw=1.0, linestyle=(0, (4, 4)), zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#94A3B8")
    ax.spines["bottom"].set_linewidth(1.1)
    ax.tick_params(axis="both", labelsize=16, colors="#334155", length=0, pad=6)

    bold_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    bold = font_manager.FontProperties(fname=bold_path) if os.path.exists(bold_path) else font_manager.FontProperties(weight="bold")
    fig.suptitle(TITLE, x=0.035, y=0.965, ha="left", fontsize=19, fontproperties=bold, color="#0F172A")

    # Legend: horizontal, frameless, top-left directly under the title.
    handles, labels = ax.get_legend_handles_labels()
    leg = fig.legend(handles, labels, loc="upper left", bbox_to_anchor=(0.035, 0.925),
                     ncol=4, frameon=False, fontsize=16, handlelength=1.6,
                     columnspacing=1.6, handletextpad=0.5)
    for t in leg.get_texts():
        t.set_color("#0F172A")

    fig.subplots_adjust(left=0.095, right=0.845, top=0.835, bottom=0.175)

    # Direct end-of-line labels in the right margin, nudged apart if they would collide.
    ends = []
    for name in order:
        s = series[name]
        d = max(s)
        ends.append((name, d, s[d]))
    gap = top * 0.062  # ~ one 16pt label height in data units on this layout
    ys = _spread([e[2] for e in ends], gap, 1.0, top - 1.0)
    x_text = last_date + dt.timedelta(days=18)
    for (name, d, v), yl in zip(ends, ys):
        ax.annotate(
            f"{END_LABELS[name]} {v:.1f}%",
            xy=(d, v), xytext=(x_text, yl),
            textcoords="data", ha="left", va="center",
            fontsize=16, color=COLORS[name], fontproperties=bold,
            annotation_clip=False,
            arrowprops=dict(arrowstyle="-", color=COLORS[name], lw=0.9,
                            shrinkA=0, shrinkB=3) if abs(yl - v) > gap * 0.15 else None,
        )

    fig.text(
        0.035, 0.022,
        "Sources: Coinbase and Yahoo Finance. Bitcoin over 90 calendar days;\n"
        "ETFs over 63 trading days (QQQ, SMH, GLD).",
        ha="left", va="bottom", fontsize=15, color="#64748B", linespacing=1.25,
    )

    fig.savefig(out_png, dpi=200, facecolor=VOL_BG)
    plt.close(fig)



# ---------------------------------------------------------------------------
# Chart 2: US spot Bitcoin ETF weekly & cumulative net flows (Steve's script)
# ---------------------------------------------------------------------------
ETF_HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE_URL = "https://farside.co.uk/bitcoin-etf-flow-all-data/"
SOURCE_NAME = "Farside Investors"
INCEPTION = dt.date(2024, 1, 11)

ETF_BG = "#FAF6F0"
INFLOW = "#0D7C66"
OUTFLOW = "#D1495B"
NAVY = "#1B2A4A"
INK = "#2B2A28"
MUTED = "#6B645C"
GRID = "#E4DCD0"
SPINE = "#C9BFB1"
ZERO = "#8C8378"

DATE_RE = re.compile(r"^\d{2}\s+[A-Za-z]{3}\s+\d{4}$")


class _TableParser(HTMLParser):
    """Collect table rows as lists of cell strings."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: List[List[str]] = []
        self._row: Optional[List[str]] = None
        self._cell: Optional[List[str]] = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def _etf_num(text: str) -> Optional[float]:
    s = text.replace(",", "").replace("\u2212", "-").strip()
    if s in ("", "-", "\u2013"):
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def fetch_html(url: str = SOURCE_URL) -> str:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=40) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except Exception as exc:  # fall back to curl
        print(f"urllib fetch failed ({exc}); trying curl", file=sys.stderr)
    res = subprocess.run(
        ["curl", "-4", "-fsSL", "--max-time", "40", "-A", headers["User-Agent"], url],
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout


def parse_farside(html: str) -> List[Tuple[dt.date, float]]:
    p = _TableParser()
    p.feed(html)
    by_date: Dict[dt.date, float] = {}
    for cells in p.rows:
        if len(cells) < 5 or not DATE_RE.match(cells[0]):
            continue
        funds = cells[1:-1]
        if not any(_etf_num(c) is not None for c in funds):
            continue  # not yet reported
        total = _etf_num(cells[-1])
        if total is None:
            total = sum(_etf_num(c) or 0.0 for c in funds)
        d = dt.datetime.strptime(cells[0], "%d %b %Y").date()
        by_date[d] = round(total, 1)
    rows = sorted(by_date.items())
    if len(rows) < 400 or rows[0][0] != INCEPTION:
        raise ValueError(
            f"unexpected Farside table: {len(rows)} rows, first {rows[0][0] if rows else None}"
        )
    return rows


def load_saved_daily(path: str) -> List[Tuple[dt.date, float]]:
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append((dt.date.fromisoformat(r["date"]), float(r["net_flow_usd_millions"])))
    rows.sort()
    if not rows:
        raise ValueError("saved daily CSV is empty")
    return rows


def build_daily(rows: List[Tuple[dt.date, float]]) -> List[dict]:
    out, cum = [], 0.0
    for d, v in rows:
        cum += v
        out.append({"date": d, "net_flow_usd_millions": v, "cumulative_net_flow_usd_millions": cum})
    return out


def build_weekly(daily: List[dict]) -> List[dict]:
    weeks: "OrderedDict[dt.date, dict]" = OrderedDict()
    for r in daily:
        d = r["date"]
        mon = d - dt.timedelta(days=d.weekday())
        w = weeks.setdefault(
            mon,
            {"week_start": mon, "last_date": d, "flow": 0.0, "days": 0, "cum": 0.0},
        )
        w["flow"] += r["net_flow_usd_millions"]
        w["days"] += 1
        w["last_date"] = d
        w["cum"] = r["cumulative_net_flow_usd_millions"]
    return list(weeks.values())


def write_csvs(daily: List[dict], weekly: List[dict], out_dir: str) -> Tuple[str, str]:
    dp = os.path.join(out_dir, "btc_etf_flows_daily.csv")
    wp = os.path.join(out_dir, "btc_etf_flows_weekly.csv")
    with open(dp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "date", "net_flow_usd_millions", "cumulative_net_flow_usd_millions",
            "cumulative_net_flow_usd_b", "source",
        ])
        for r in daily:
            c = r["cumulative_net_flow_usd_millions"]
            w.writerow([
                r["date"].isoformat(), f"{r['net_flow_usd_millions']:.1f}", f"{c:.1f}",
                f"{c / 1000:.3f}", SOURCE_URL,
            ])
    with open(wp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "week_start", "week_end_friday", "last_trading_date", "reported_days",
            "weekly_net_flow_usd_millions", "weekly_net_flow_usd_b",
            "cumulative_net_flow_usd_b",
        ])
        for r in weekly:
            fri = r["week_start"] + dt.timedelta(days=4)
            w.writerow([
                r["week_start"].isoformat(), fri.isoformat(), r["last_date"].isoformat(),
                r["days"], f"{r['flow']:.1f}", f"{r['flow'] / 1000:.3f}", f"{r['cum'] / 1000:.3f}",
            ])
    return dp, wp


def _etf_font() -> str:
    for path in (
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ):
        if os.path.exists(path):
            font_manager.fontManager.addfont(path)
    names = {f.name for f in font_manager.fontManager.ttflist}
    return "Liberation Sans" if "Liberation Sans" in names else "DejaVu Sans"


def _left_fmt(v, _pos=None) -> str:
    n = int(round(v))
    if n == 0:
        return "$0B"
    return f"+${n}B" if n > 0 else f"-${abs(n)}B"


def _right_fmt(v, _pos=None) -> str:
    return f"${int(round(v))}B"


def render_etf(daily: List[dict], weekly: List[dict], out_png: str) -> None:
    family = _etf_font()
    plt.rcParams.update({
        "font.family": family,
        "font.size": 16,
        "axes.unicode_minus": False,
    })

    latest_cum_b = daily[-1]["cumulative_net_flow_usd_millions"] / 1000
    last_date = daily[-1]["date"]

    fig, ax = plt.subplots(figsize=(11.2, 6.9), dpi=200)
    fig.patch.set_facecolor(ETF_BG)
    ax.set_facecolor(ETF_BG)
    ax2 = ax.twinx()
    ax2.set_facecolor("none")

    xs = [mdates.date2num(w["week_start"] + dt.timedelta(days=2)) for w in weekly]
    vals = [w["flow"] / 1000 for w in weekly]
    colors = [INFLOW if v >= 0 else OUTFLOW for v in vals]
    ax.bar(xs, vals, width=5.2, color=colors, linewidth=0, zorder=3)

    dx = [mdates.date2num(r["date"]) for r in daily]
    cum = [r["cumulative_net_flow_usd_millions"] / 1000 for r in daily]
    ax2.plot(dx, cum, color=NAVY, linewidth=2.4, zorder=4, solid_capstyle="round")
    ax2.scatter([dx[-1]], [cum[-1]], s=55, color=NAVY, zorder=5, edgecolors=ETF_BG, linewidths=1.2)

    lo = min(vals + [0.0])
    hi = max(vals + [0.0])
    left_bottom = -3.0 if lo >= -3.3 else float(-(int(-lo) + 1))
    left_top = 4.0 if hi <= 3.6 else float(int(hi) + 1)
    ax.set_ylim(left_bottom, left_top)
    ax.yaxis.set_major_locator(MultipleLocator(1))
    ax.yaxis.set_major_formatter(FuncFormatter(_left_fmt))
    ax.set_ylabel("Weekly net flows ($B)", fontsize=17, color=INK, labelpad=10)
    ax.axhline(0, color=ZERO, linewidth=1.1, zorder=2)

    peak = max(cum)
    # Keep a little headroom above the peak; 70B leaves room for the 2025 peak.
    right_top = 70.0 if peak <= 66.0 else float(int(peak / 10 + 1) * 10)
    ax2.set_ylim(0, right_top)
    ax2.yaxis.set_major_locator(MultipleLocator(10))
    ax2.yaxis.set_major_formatter(FuncFormatter(_right_fmt))
    ax2.set_ylabel("Cumulative net flows ($B)", fontsize=17, color=NAVY, labelpad=12)

    # Start ~3 weeks before Jan 1 so the "Jan 2024" tick label sits clear of
    # the bottom left-axis label ("-$3B").
    x0 = mdates.date2num(dt.date(2024, 1, 1) - dt.timedelta(days=21))
    # Small right margin, but stop before the next January tick so a partial
    # year label does not appear past the data.
    x1 = mdates.date2num(last_date + dt.timedelta(days=10))
    next_jan = dt.date(last_date.year + 1, 1, 1)
    if last_date.month == 12 and x1 >= mdates.date2num(next_jan):
        x1 = mdates.date2num(next_jan) - 1.5
    ax.set_xlim(x0, x1)
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 7)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))

    ax.yaxis.grid(True, color=GRID, linewidth=0.9, zorder=0)
    ax.set_axisbelow(True)
    ax2.grid(False)
    for a in (ax, ax2):
        a.spines["top"].set_visible(False)
        a.tick_params(axis="both", length=0, labelsize=15, pad=6)
    ax.tick_params(axis="x", pad=9)
    ax.spines["left"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["bottom"].set_color(SPINE)
    ax.spines["bottom"].set_linewidth(1.0)
    ax2.spines["left"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.spines["bottom"].set_visible(False)
    ax.tick_params(axis="y", colors=INK)
    ax.tick_params(axis="x", colors=INK)
    ax2.tick_params(axis="y", colors=NAVY)

    # Endpoint label sits in the clear band above the $60B gridline, just
    # left of the end dot, tied to the dot by a thin diagonal leader.
    ax2.annotate(
        f"${latest_cum_b:.1f}B",
        xy=(dx[-1], cum[-1]),
        xytext=(-30, 62),
        textcoords="offset points",
        ha="center",
        va="bottom",
        arrowprops=dict(
            arrowstyle="-", color=NAVY, linewidth=1.1,
            shrinkA=3, shrinkB=7,
        ),
        fontsize=17,
        fontweight="bold",
        color=NAVY,
        zorder=6,
        bbox=dict(boxstyle="round,pad=0.28", facecolor=ETF_BG, edgecolor=NAVY, linewidth=1.0),
    )

    title = f"US spot Bitcoin ETFs: ${latest_cum_b:.1f}B in cumulative net inflows"
    fig.text(0.045, 0.955, title, ha="left", va="top", fontsize=22, fontweight="bold", color=INK)

    handles = [
        Patch(facecolor=INFLOW, label="Weekly inflows"),
        Patch(facecolor=OUTFLOW, label="Weekly outflows"),
        Line2D([0], [0], color=NAVY, linewidth=2.4, label="Cumulative net flows"),
    ]
    leg = fig.legend(
        handles=handles, loc="upper left", bbox_to_anchor=(0.043, 0.895),
        ncol=3, frameon=False, fontsize=16, handlelength=1.6,
        handleheight=0.9, columnspacing=1.8, borderaxespad=0,
    )
    for t in leg.get_texts():
        t.set_color(INK)

    fig.text(
        0.045, 0.045,
        f"Source: {SOURCE_NAME}. Weekly bars (left axis) and daily cumulative total (right axis) "
        f"since Jan 11, 2024.",
        ha="left", va="bottom", fontsize=15, color=MUTED,
    )

    fig.subplots_adjust(left=0.090, right=0.885, top=0.80, bottom=0.155)
    fig.savefig(out_png, dpi=200, facecolor=ETF_BG)
    plt.close(fig)



# ---------------------------------------------------------------------------
# Repo integration
# ---------------------------------------------------------------------------
VOL_COLS = [
    ("Bitcoin", "bitcoin_pct"),
    ("Semiconductors", "semiconductors_smh_pct"),
    ("Nasdaq-100", "nasdaq100_qqq_pct"),
    ("Gold", "gold_gld_pct"),
]
VOL_HEADER = ["date"] + [c for _, c in VOL_COLS]


def _vol_live_series() -> Dict[str, Dict[dt.date, float]]:
    now_utc = dt.datetime.now(dt.timezone.utc)
    end = now_utc.date()
    yahoo_btc = fetch_yahoo("BTC-USD", VOL_START, end, adjusted=False)
    try:
        cb = fetch_coinbase_btc(VOL_START, end)
    except Exception as exc:  # noqa: BLE001
        print("Coinbase unavailable (%s); using Yahoo BTC-USD" % exc, file=sys.stderr)
        cb = {}
    btc = dict(yahoo_btc)
    btc.update(cb)
    btc = drop_incomplete_btc(btc, now_utc)
    etfs = {}
    for sym in ("SMH", "QQQ", "GLD"):
        etfs[sym] = drop_incomplete_etf(fetch_yahoo(sym, VOL_START, end, adjusted=True), now_utc)
    series = {
        "Bitcoin": btc_realized_vol(btc),
        "Semiconductors": etf_realized_vol(etfs["SMH"]),
        "Nasdaq-100": etf_realized_vol(etfs["QQQ"]),
        "Gold": etf_realized_vol(etfs["GLD"]),
    }
    for name, s in series.items():
        if not s:
            raise RuntimeError("no realized-vol points for %s" % name)
    return series


def _vol_series_from_csv(path: str) -> Dict[str, Dict[dt.date, float]]:
    series: Dict[str, Dict[dt.date, float]] = {name: {} for name, _ in VOL_COLS}
    for r in _read_csv(path):
        d = dt.date.fromisoformat(r["date"])
        for name, col in VOL_COLS:
            v = (r.get(col) or "").strip()
            if v:
                series[name][d] = float(v)
    if not all(series.values()):
        raise RuntimeError("canonical realized-vol CSV missing or incomplete: " + path)
    return series


def _vol_write_csv(path: str, series: Dict[str, Dict[dt.date, float]]) -> None:
    last = max(max(s) for s in series.values())
    rows = []
    d = PLOT_START
    while d <= last:
        row = [d.isoformat()]
        for name, _ in VOL_COLS:
            v = series[name].get(d)
            row.append("" if v is None else "%.4f" % v)
        rows.append(row)
        d += dt.timedelta(days=1)
    _write_rows(path, VOL_HEADER, rows)


def _patch_json(repo: str, gid: int, fn) -> None:
    p = os.path.join(repo, "static", "sheets", "data", BOOK, "%d.json" % gid)
    with open(p, encoding="utf-8") as f:
        doc = json.load(f)
    fn(doc)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")


def run_vol(repo: str) -> dict:
    csv_path, png, thumb = _paths(repo, VOL_GID)
    mode = "live Coinbase + Yahoo Finance"
    try:
        series = _vol_live_series()
        if os.path.isfile(csv_path):
            old = _vol_series_from_csv(csv_path)
            if max(max(s) for s in series.values()) < max(max(s) for s in old.values()):
                raise RuntimeError("live data ends before the committed CSV")
        _vol_write_csv(csv_path, series)
    except Exception as e:  # noqa: BLE001 - fall back to committed CSV
        mode = "fallback canonical CSV (live error: %s)" % e
        series = _vol_series_from_csv(csv_path)
    os.makedirs(os.path.dirname(png), exist_ok=True)
    render_vol(series, png)
    build_thumbnail(png, thumb)

    # Interactive: one row per calendar date; ETF values are blank on non-trading
    # days and the viewer connects across them (connectNulls), as the PNG does.
    last = max(max(s) for s in series.values())
    cats, d = [], PLOT_START
    while d <= last:
        cats.append(d)
        d += dt.timedelta(days=1)
    series_list = []
    for name, _ in VOL_COLS:
        s = series[name]
        series_list.append({
            "name": name, "type": "line", "axis": "left", "color": COLORS[name],
            "data": [None if s.get(x) is None else round(s[x], 2) for x in cats],
            "labels": False, "smooth": False, "step": False,
        })
    write_interactive_json(
        repo=repo, book=BOOK, gid=VOL_GID, n=1, chart_id=VOL_GID,
        title=TITLE, tab=VOL_TAB, workbook=WORKBOOK,
        source="Coinbase and Yahoo Finance. Bitcoin over 90 calendar days; ETFs over 63 trading days (QQQ, SMH, GLD).",
        categories=[x.isoformat() for x in cats], y_title="Realized volatility, annualized (%)",
        y_format="number", series_list=series_list, y_min=0,
    )

    def _cn(doc):
        doc["connectNulls"] = True
    _patch_json(repo, VOL_GID, _cn)
    latest = {name: {"date": max(series[name]).isoformat(), "vol_pct": round(series[name][max(series[name])], 2)}
              for name, _ in VOL_COLS}
    return {"key": "%s/%d" % (BOOK, VOL_GID), "tab": VOL_TAB, "mode": mode, "rows": len(cats), "latest": latest}


ETF_DAILY_HEADER = ["date", "net_flow_usd_millions", "cumulative_net_flow_usd_millions",
                    "cumulative_net_flow_usd_b", "source"]
ETF_WEEKLY_HEADER = ["week_start", "week_end_friday", "last_trading_date", "reported_days",
                     "weekly_net_flow_usd_millions", "weekly_net_flow_usd_b", "cumulative_net_flow_usd_b"]


def _etf_write_csvs(daily_path: str, weekly_path: str, daily: List[dict], weekly: List[dict]) -> None:
    rows = []
    for r in daily:
        c = r["cumulative_net_flow_usd_millions"]
        rows.append([r["date"].isoformat(), "%.1f" % r["net_flow_usd_millions"], "%.1f" % c,
                     "%.3f" % (c / 1000), SOURCE_URL])
    _write_rows(daily_path, ETF_DAILY_HEADER, rows)
    rows = []
    for r in weekly:
        fri = r["week_start"] + dt.timedelta(days=4)
        rows.append([r["week_start"].isoformat(), fri.isoformat(), r["last_date"].isoformat(), r["days"],
                     "%.1f" % r["flow"], "%.3f" % (r["flow"] / 1000), "%.3f" % (r["cum"] / 1000)])
    _write_rows(weekly_path, ETF_WEEKLY_HEADER, rows)


def run_etf(repo: str) -> dict:
    daily_path, png, thumb = _paths(repo, ETF_GID)
    weekly_path = os.path.join(repo, "data", "charts", BOOK, "%d_weekly.csv" % ETF_GID)
    mode = "live Farside Investors"
    rows = None
    try:
        rows = parse_farside(fetch_html())
        if os.path.isfile(daily_path):
            saved = load_saved_daily(daily_path)
            if rows[-1][0] < saved[-1][0] or len(rows) < len(saved):
                raise RuntimeError("live Farside table is shorter than the committed CSV")
    except Exception as e:  # noqa: BLE001
        mode = "fallback canonical CSV (live error: %s)" % e
        rows = load_saved_daily(daily_path)
    daily = build_daily(rows)
    weekly = build_weekly(daily)
    if not mode.startswith("fallback") or not os.path.isfile(weekly_path):
        _etf_write_csvs(daily_path, weekly_path, daily, weekly)
    os.makedirs(os.path.dirname(png), exist_ok=True)
    render_etf(daily, weekly, png)
    build_thumbnail(png, thumb)

    # Interactive combo on weekly categories (Monday week start), mirroring the
    # PNG: weekly net flow columns (inflows and outflows as separate series so
    # each keeps its colour) on the left axis and the cumulative line, taken at
    # each week's last trading day, on the right axis.
    latest_cum_b = daily[-1]["cumulative_net_flow_usd_millions"] / 1000
    title = "US spot Bitcoin ETFs: $%.1fB in cumulative net inflows" % latest_cum_b
    cats = [w["week_start"].isoformat() for w in weekly]
    inflow = [round(w["flow"] / 1000, 4) if w["flow"] >= 0 else None for w in weekly]
    outflow = [round(w["flow"] / 1000, 4) if w["flow"] < 0 else None for w in weekly]
    cum = [round(w["cum"] / 1000, 3) for w in weekly]
    write_interactive_json(
        repo=repo, book=BOOK, gid=ETF_GID, n=1, chart_id=ETF_GID,
        title=title, tab=ETF_TAB, workbook=WORKBOOK,
        source="Farside Investors. Weekly net flows (left axis) and cumulative total at each week's last trading day (right axis) since Jan 11, 2024.",
        categories=cats, y_title="Weekly net flows ($B)", y_format="number",
        series_list=[
            {"name": "Weekly inflows", "type": "column", "axis": "left", "color": INFLOW,
             "data": inflow, "labels": False, "smooth": False, "step": False},
            {"name": "Weekly outflows", "type": "column", "axis": "left", "color": OUTFLOW,
             "data": outflow, "labels": False, "smooth": False, "step": False},
            {"name": "Cumulative net flows", "type": "line", "axis": "right", "color": NAVY,
             "data": cum, "labels": False, "smooth": False, "step": False},
        ],
        chart_type="combo", y_min=None,
    )

    def _axes(doc):
        doc["y"] = [
            {"title": "Weekly net flows ($B)", "format": "number", "log": False},
            {"title": "Cumulative net flows ($B)", "format": "number", "log": False, "min": 0},
        ]
    _patch_json(repo, ETF_GID, _axes)
    last_w = weekly[-1]
    peak = max(daily, key=lambda r: r["cumulative_net_flow_usd_millions"])
    return {"key": "%s/%d" % (BOOK, ETF_GID), "tab": ETF_TAB, "mode": mode,
            "latest": daily[-1]["date"].isoformat(), "cumulative_b": round(latest_cum_b, 3),
            "latest_daily_m": daily[-1]["net_flow_usd_millions"],
            "latest_week": [last_w["week_start"].isoformat(), round(last_w["flow"] / 1000, 3), last_w["days"]],
            "peak_cumulative_b": [peak["date"].isoformat(), round(peak["cumulative_net_flow_usd_millions"] / 1000, 3)],
            "daily_rows": len(daily), "weekly_rows": len(weekly), "title": title}


def run_all(repo: str) -> List[dict]:
    out = []
    for fn in (run_vol, run_etf):
        try:
            out.append(fn(repo))
        except Exception as e:  # noqa: BLE001
            out.append({"error": "%s: %s" % (fn.__name__, e)})
    return out


if __name__ == "__main__":
    print(json.dumps(run_all(sys.argv[1] if len(sys.argv) > 1 else REPO_ROOT), indent=2))
