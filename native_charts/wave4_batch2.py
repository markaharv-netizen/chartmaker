#!/usr/bin/env python3
"""Wave 4 Batch 2 native Python chart generators: first 21 live-metric bot1 tabs.

bot1 (Bot experiments):
  1.  1788831373  03 BTC by month                Live Yahoo Finance BTC-USD (2015-present)
  2.  300951275   23 BTC by weekday              Live Yahoo Finance BTC-USD (2016-present)
  3.  1642110491  31 BTC vs S&P by year          Live Yahoo Finance BTC-USD & ^GSPC (2017-present)
  4.  192458593   33 BTC daily move distribution Live Yahoo Finance BTC-USD (2017, 2021, trailing 365d)
  5.  1070995885  76 Software job postings       Live FRED IPv4 (IHLIDXUSTPSOFTDEVE, IHLIDXUS)
  6.  1836327978  85 TSLA deliveries vs price    Live Yahoo Finance TSLA + canonical deliveries CSV
  7.  877453467   91 TSLA storage vs cars        Canonical Tesla IR quarterly CSV (trailing 4Q)
  8.  1913133592  103 SpaceX vs world launches   Canonical orbital launch tracker CSV
  9.  1413634477  104 Falcon booster reuse       Canonical SpaceX booster reuse CSV
  10. 1438475208  105 Starlink sats in orbit     Canonical Starlink orbital tracker CSV
  11. 418716759   106 SpaceX share of mass       Canonical orbital payload mass CSV
  12. 1390301732  120 Country ETF scoreboard     Live Yahoo Finance iShares ETFs adjclose (YTD & 1Y)
  13. 1778759744  142 Crypto vs stocks scoreboard Live Yahoo Finance crypto/SPY/^IXIC/GLD (YTD & 1Y)
  14. 1796631140  156 Nasdaq dot-com vs AI era   Live Yahoo Finance ^IXIC AI run + historical dot-com CSV
  15. 1802447792  180 FX vs dollar scoreboard    Live Yahoo Finance 12 FX pairs (YTD & 1Y vs USD)
  16. 925046515   196 BTC halving cycles         Live Yahoo Finance BTC-USD 2024 cycle + 2012/2016/2020 CSV
  17. 134436208   203 Cloud growth race          Canonical earnings release segment YoY CSV
  18. 1307998812  211 Big Tech debt for AI       Canonical SEC 10-K/10-Q total debt CSV
  19. 919949704   228 Revenue per employee       Canonical SEC 10-K rev & opinc per employee CSV
  20. 322752733   229 Nvidia vs country GDPs     Live Yahoo Finance NVDA * SEC XBRL shares + IMF 2025 GDP CSV
  21. 179437664   247 Top 1% vs bottom 50% wealth Live FRED IPv4 (WFRBST01134, WFRBSB50215)
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import statistics
import subprocess
import sys
import textwrap
import time
from typing import Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DEFAULT = os.path.dirname(SCRIPT_DIR)
if REPO_DEFAULT not in sys.path:
    sys.path.insert(0, REPO_DEFAULT)

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np

from native_charts.live_fetchers import (
    fetch_big_tech_latest_debt,
    fetch_gcat_spacex_launches_by_year,
    fetch_gcat_spacex_mass_by_year,
    fetch_gcat_starlink_by_year,
)
from native_charts.pipeline import (
    LineSeries,
    build_thumbnail,
    fetch_fred_csv,
    render_minimalist_line_chart,
    write_csv,
)

BOOK = "bot1"
SEC_UA = "ChartmakerBot markaharv@gmail.com"
_BTC_DAILY_CACHE: Optional[Dict[str, float]] = None
_YAHOO_CLOSE_CACHE: Dict[Tuple[str, str, bool], Dict[str, float]] = {}


def _csv_p(repo: str, gid: int) -> str:
    return os.path.join(repo, "data", "charts", BOOK, f"{gid}.csv")


def _png_p(repo: str, gid: int) -> str:
    return os.path.join(repo, "static", "sheets", "full", BOOK, f"{gid}.png")


def _thumb_p(repo: str, gid: int) -> str:
    return os.path.join(repo, "static", "sheets", "thumbs", BOOK, f"{gid}.jpg")


def _json_p(repo: str, gid: int) -> str:
    return os.path.join(repo, "static", "sheets", "data", BOOK, f"{gid}.json")


def _read_csv_rows(path: str) -> Tuple[List[str], List[List[str]]]:
    with open(path, encoding="utf-8", newline="") as f:
        r = list(csv.reader(f))
    return (r[0], r[1:]) if r else ([], [])


def _update_existing_json(
    repo: str,
    gid: int,
    categories: Sequence[str],
    series_data: Sequence[Sequence[Optional[float]]],
    source: str,
    title: Optional[str] = None,
    series_names: Optional[Sequence[str]] = None,
    x_title: str = "",
) -> None:
    p = _json_p(repo, gid)
    if not os.path.isfile(p):
        return
    with open(p, encoding="utf-8") as f:
        doc = json.load(f)
    assert len(doc["series"]) == len(series_data), (gid, len(doc["series"]), len(series_data))
    doc["categories"] = list(categories)
    for i, (s, vals) in enumerate(zip(doc["series"], series_data)):
        s["data"] = [None if v is None else round(float(v), 6) for v in vals]
        if series_names:
            s["name"] = series_names[i]
    if title:
        doc["title"] = title
    doc["x"] = {"title": x_title}
    doc["subtitle"] = ""
    from scripts.interactive_sources import clean_interactive_source
    doc["source"] = clean_interactive_source(source)
    doc["generated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")


def _fetch_btc_daily_full() -> Dict[str, float]:
    global _BTC_DAILY_CACHE
    if _BTC_DAILY_CACHE is not None:
        return _BTC_DAILY_CACHE
    now = int(time.time()) + 86400
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/BTC-USD?period1=1410912000&period2={now}&interval=1d"
    r = subprocess.run(
        ["curl", "-4", "-sSL", "--max-time", "25", "-H", "User-Agent: Mozilla/5.0", url],
        capture_output=True,
        text=True,
        check=True,
    )
    jd = json.loads(r.stdout)
    res = jd["chart"]["result"][0]
    ts = res["timestamp"]
    closes = res["indicators"]["quote"][0]["close"]
    out: Dict[str, float] = {}
    for t, c in zip(ts, closes):
        if c is None:
            continue
        d = dt.datetime.fromtimestamp(int(t), tz=dt.timezone.utc).strftime("%Y-%m-%d")
        out[d] = float(c)
    _BTC_DAILY_CACHE = out
    return out


def _fetch_yahoo_series(symbol: str, range_str: str = "2y", use_adjclose: bool = False) -> Dict[str, float]:
    key = (symbol, range_str, use_adjclose)
    if key in _YAHOO_CLOSE_CACHE:
        return _YAHOO_CLOSE_CACHE[key]
    sym_enc = symbol.replace("^", "%5E").replace("=", "%3D")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym_enc}?range={range_str}&interval=1d"
    r = subprocess.run(
        ["curl", "-4", "-sSL", "--max-time", "25", "-H", "User-Agent: Mozilla/5.0", url],
        capture_output=True,
        text=True,
        check=True,
    )
    jd = json.loads(r.stdout)
    res = jd["chart"]["result"][0]
    ts = res["timestamp"]
    closes = res["indicators"]["quote"][0]["close"]
    adj = None
    if use_adjclose and "adjclose" in res["indicators"] and res["indicators"]["adjclose"]:
        adj = res["indicators"]["adjclose"][0].get("adjclose")
    vals = adj if adj is not None else closes
    out: Dict[str, float] = {}
    for t, c in zip(ts, vals):
        if c is None:
            continue
        d = dt.datetime.fromtimestamp(int(t), tz=dt.timezone.utc).strftime("%Y-%m-%d")
        out[d] = float(c)
    _YAHOO_CLOSE_CACHE[key] = out
    return out


def _fetch_yahoo_period(symbol: str, start_unix: int, use_adjclose: bool = False) -> Dict[str, float]:
    now = int(time.time()) + 86400
    sym_enc = symbol.replace("^", "%5E").replace("=", "%3D")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym_enc}?period1={start_unix}&period2={now}&interval=1d"
    r = subprocess.run(
        ["curl", "-4", "-sSL", "--max-time", "25", "-H", "User-Agent: Mozilla/5.0", url],
        capture_output=True,
        text=True,
        check=True,
    )
    jd = json.loads(r.stdout)
    res = jd["chart"]["result"][0]
    ts = res["timestamp"]
    closes = res["indicators"]["quote"][0]["close"]
    adj = None
    if use_adjclose and "adjclose" in res["indicators"] and res["indicators"]["adjclose"]:
        adj = res["indicators"]["adjclose"][0].get("adjclose")
    vals = adj if adj is not None else closes
    out: Dict[str, float] = {}
    for t, c in zip(ts, vals):
        if c is None:
            continue
        d = dt.datetime.fromtimestamp(int(t), tz=dt.timezone.utc).strftime("%Y-%m-%d")
        out[d] = float(c)
    return out


def _val_on_or_before(series: Dict[str, float], target_date: str) -> Tuple[str, float]:
    keys = [k for k in series.keys() if k <= target_date]
    if not keys:
        k = min(series.keys())
        return k, series[k]
    k = max(keys)
    return k, series[k]


def _fmt_mon_day_year(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return d.strftime("%b %-d %Y")


def _fmt_mon_year(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return d.strftime("%b %Y")



def _wrap_title(title: str, width: int = 64) -> str:
    return textwrap.fill(title, width=width)

def _render_grouped_bars(
    out_png: str,
    title: str,
    categories: Sequence[str],
    series: Sequence[Tuple[str, Sequence[Optional[float]], str]],
    y_title: str,
    source_line: str,
    rotate_x: int = 0,
    y_fmt=None,
    figsize: Tuple[float, float] = (13.0, 7.2),
) -> None:
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 15})
    fig, ax = plt.subplots(figsize=figsize, dpi=150)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    n_cat = len(categories)
    n_ser = len(series)
    x = np.arange(n_cat)
    total_w = 0.78
    w = total_w / max(n_ser, 1)

    for idx, (name, vals, color) in enumerate(series):
        offset = (idx - (n_ser - 1) / 2.0) * w
        clean_vals = [0.0 if v is None else float(v) for v in vals]
        ax.bar(x + offset, clean_vals, width=w * 0.92, label=name, color=color, edgecolor="none")

    ax.axhline(0, color="#6B7280", linewidth=1.0)
    ax.set_xticks(x)
    ax.set_xticklabels(
        categories,
        fontsize=15,
        color="#1F2937",
        rotation=rotate_x,
        ha="right" if rotate_x else "center",
    )
    ax.set_ylabel(y_title, fontsize=15, color="#374151", labelpad=8)
    ax.tick_params(axis="y", labelsize=15, colors="#374151")
    if y_fmt is not None:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(y_fmt))
    ax.yaxis.grid(True, color="#E5E7EB", linewidth=0.8)
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color("#9CA3AF")

    ax.legend(frameon=False, fontsize=15, loc="upper left", ncol=min(n_ser, 3), bbox_to_anchor=(0, 1.02))
    ax.set_title(_wrap_title(title, 66), fontsize=18, fontweight="bold", loc="left", pad=28, color="#111827")
    fig.text(0.01, 0.01, source_line, fontsize=15, color="#6B7280")
    fig.tight_layout(rect=[0.0, 0.04, 1.0, 0.98])
    fig.savefig(out_png, dpi=150, facecolor="white")
    plt.close(fig)


def _render_combo_chart(
    out_png: str,
    title: str,
    categories: Sequence[str],
    bar_series: Sequence[Tuple[str, Sequence[float], str]],
    line_series: Tuple[str, Sequence[float], str],
    left_y_title: str,
    right_y_title: str,
    source_line: str,
    stacked_bars: bool = False,
    rotate_x: int = 0,
    left_fmt=None,
    right_fmt=None,
    figsize: Tuple[float, float] = (13.0, 7.2),
) -> None:
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 15})
    fig, ax1 = plt.subplots(figsize=figsize, dpi=150)
    fig.patch.set_facecolor("white")
    ax1.set_facecolor("white")

    x = np.arange(len(categories))
    if stacked_bars:
        bottom = np.zeros(len(categories))
        for name, vals, color in bar_series:
            arr = np.array(vals, dtype=float)
            ax1.bar(x, arr, width=0.62, bottom=bottom, label=name, color=color, alpha=0.88)
            bottom = bottom + arr
    else:
        n_b = len(bar_series)
        w = 0.72 / max(n_b, 1)
        for i, (name, vals, color) in enumerate(bar_series):
            off = (i - (n_b - 1) / 2.0) * w
            ax1.bar(x + off, vals, width=w * 0.92, label=name, color=color, alpha=0.88)

    ax1.set_ylabel(left_y_title, fontsize=15, color="#374151", labelpad=8)
    ax1.tick_params(axis="y", labelsize=15, colors="#374151")
    if left_fmt is not None:
        ax1.yaxis.set_major_formatter(mticker.FuncFormatter(left_fmt))
    ax1.yaxis.grid(True, color="#E5E7EB", linewidth=0.8)
    ax1.set_axisbelow(True)
    ax1.spines["top"].set_visible(False)

    step = max(1, len(categories) // 10)
    tick_idx = list(range(0, len(categories), step))
    if (len(categories) - 1) not in tick_idx:
        tick_idx.append(len(categories) - 1)
    ax1.set_xticks(tick_idx)
    ax1.set_xticklabels(
        [categories[i] for i in tick_idx],
        fontsize=15,
        color="#1F2937",
        rotation=rotate_x,
        ha="right" if rotate_x else "center",
    )

    ax2 = ax1.twinx()
    lname, lvals, lcolor = line_series
    ax2.plot(x, lvals, color=lcolor, linewidth=3.0, marker="o", markersize=5, label=lname)
    ax2.set_ylabel(right_y_title, fontsize=15, color=lcolor, labelpad=8)
    ax2.tick_params(axis="y", labelsize=15, colors=lcolor)
    if right_fmt is not None:
        ax2.yaxis.set_major_formatter(mticker.FuncFormatter(right_fmt))
    ax2.spines["top"].set_visible(False)

    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, frameon=False, fontsize=15, loc="upper left", ncol=min(len(h1) + len(h2), 3), bbox_to_anchor=(0, 1.02))
    ax1.set_title(_wrap_title(title, 66), fontsize=18, fontweight="bold", loc="left", pad=28, color="#111827")
    fig.text(0.01, 0.01, source_line, fontsize=15, color="#6B7280")
    fig.tight_layout(rect=[0.0, 0.04, 1.0, 0.98])
    fig.savefig(out_png, dpi=150, facecolor="white")
    plt.close(fig)


def _render_dual_line_chart(
    out_png: str,
    title: str,
    categories: Sequence[str],
    s1: Tuple[str, Sequence[float], str],
    s2: Tuple[str, Sequence[float], str],
    left_y_title: str,
    right_y_title: str,
    source_line: str,
    figsize: Tuple[float, float] = (13.0, 7.2),
) -> None:
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 15})
    fig, ax1 = plt.subplots(figsize=figsize, dpi=150)
    fig.patch.set_facecolor("white")
    ax1.set_facecolor("white")

    x = np.arange(len(categories))
    n1, v1, c1 = s1
    n2, v2, c2 = s2
    ax1.plot(x, v1, color=c1, linewidth=3.0, label=n1)
    ax1.set_ylabel(left_y_title, fontsize=15, color=c1, labelpad=8)
    ax1.tick_params(axis="y", labelsize=15, colors=c1)
    ax1.yaxis.grid(True, color="#E5E7EB", linewidth=0.8)
    ax1.spines["top"].set_visible(False)

    step = max(1, len(categories) // 8)
    tick_idx = list(range(0, len(categories), step))
    if (len(categories) - 1) not in tick_idx:
        tick_idx.append(len(categories) - 1)
    ax1.set_xticks(tick_idx)
    ax1.set_xticklabels([categories[i] for i in tick_idx], fontsize=15, color="#1F2937")

    ax2 = ax1.twinx()
    ax2.plot(x, v2, color=c2, linewidth=3.0, label=n2)
    ax2.set_ylabel(right_y_title, fontsize=15, color=c2, labelpad=8)
    ax2.tick_params(axis="y", labelsize=15, colors=c2)
    ax2.spines["top"].set_visible(False)

    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, frameon=False, fontsize=15, loc="upper left", ncol=2, bbox_to_anchor=(0, 1.02))
    ax1.set_title(_wrap_title(title, 66), fontsize=18, fontweight="bold", loc="left", pad=28, color="#111827")
    fig.text(0.01, 0.01, source_line, fontsize=15, color="#6B7280")
    fig.tight_layout(rect=[0.0, 0.04, 1.0, 0.98])
    fig.savefig(out_png, dpi=150, facecolor="white")
    plt.close(fig)


def _render_numeric_x_lines(
    out_png: str,
    title: str,
    x_vals: Sequence[float],
    series: Sequence[Tuple[str, Sequence[Optional[float]], str, float]],
    x_title: str,
    y_title: str,
    source_line: str,
    log_y: bool = False,
    figsize: Tuple[float, float] = (13.0, 7.2),
) -> None:
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 15})
    fig, ax = plt.subplots(figsize=figsize, dpi=150)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    xmax = max(x_vals) if x_vals else 1.0
    for name, vals, color, lw in series:
        xs = [xv for xv, yv in zip(x_vals, vals) if yv is not None]
        ys = [float(yv) for yv in vals if yv is not None]
        if not xs:
            continue
        ax.plot(xs, ys, color=color, linewidth=lw, label=name)
        ax.annotate(
            f"{ys[-1]:,.0f}",
            xy=(xs[-1], ys[-1]),
            xytext=(6, 0),
            textcoords="offset points",
            va="center",
            ha="left",
            fontsize=15,
            fontweight="bold",
            color=color,
        )

    if log_y:
        ax.set_yscale("log")
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.set_xlim(0, xmax * 1.08)
    ax.set_xlabel(x_title, fontsize=15, color="#374151", labelpad=8)
    ax.set_ylabel(y_title, fontsize=15, color="#374151", labelpad=8)
    ax.tick_params(axis="both", labelsize=15, colors="#374151")
    ax.yaxis.grid(True, color="#E5E7EB", linewidth=0.8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=False, fontsize=15, loc="upper left", ncol=2, bbox_to_anchor=(0, 1.02))
    ax.set_title(_wrap_title(title, 66), fontsize=18, fontweight="bold", loc="left", pad=28, color="#111827")
    fig.text(0.01, 0.01, source_line, fontsize=15, color="#6B7280")
    fig.tight_layout(rect=[0.0, 0.04, 1.0, 0.98])
    fig.savefig(out_png, dpi=150, facecolor="white")
    plt.close(fig)


# 1. 1788831373 — 03 BTC by month (Live Yahoo BTC-USD)
def run_btc_by_month(repo: str) -> dict:
    gid = 1788831373
    btc = _fetch_btc_daily_full()
    dates = sorted(btc.keys())
    latest = dates[-1]
    month_end: Dict[str, float] = {}
    for d in dates:
        month_end[d[:7]] = btc[d]
    months_sorted = sorted(month_end.keys())
    by_m: Dict[int, List[float]] = {m: [] for m in range(1, 13)}
    for i in range(1, len(months_sorted)):
        ym = months_sorted[i]
        prev_ym = months_sorted[i - 1]
        y = int(ym[:4])
        m = int(ym[5:7])
        if y < 2015:
            continue
        ret = (month_end[ym] / month_end[prev_ym] - 1.0) * 100.0
        by_m[m].append(ret)

    labels = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    avgs = [round(statistics.mean(by_m[m]), 2) for m in range(1, 13)]
    meds = [round(statistics.median(by_m[m]), 2) for m in range(1, 13)]

    write_csv(
        _csv_p(repo, gid),
        ["month", "avg_monthly_return_pct", "median_monthly_return_pct"],
        [(labels[i], avgs[i], meds[i]) for i in range(12)],
    )
    title = f"Bitcoin's average return by calendar month (2015\u2013{_fmt_mon_year(latest)})"
    src = f"Source: Yahoo Finance BTC-USD (through {latest})"
    _render_grouped_bars(
        _png_p(repo, gid),
        title,
        labels,
        [("Avg monthly return (%)", avgs, "#F7931A"), ("Median monthly return (%)", meds, "#2563EB")],
        "Monthly return (%)",
        src,
        y_fmt=lambda v, _: f"{v:.0f}%",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, labels, [avgs, meds], src, title=title)
    return {"key": f"{BOOK}/{gid}", "latest": latest, "rows": 12}


# 2. 300951275 — 23 BTC by weekday (Live Yahoo BTC-USD)
def run_btc_by_weekday(repo: str) -> dict:
    gid = 300951275
    btc = _fetch_btc_daily_full()
    dates = sorted(btc.keys())
    latest = dates[-1]
    by_wd: Dict[int, List[float]] = {i: [] for i in range(7)}
    for i in range(1, len(dates)):
        d = dates[i]
        if d < "2016-01-01":
            continue
        ret = (btc[d] / btc[dates[i - 1]] - 1.0) * 100.0
        wd = dt.date.fromisoformat(d).weekday()
        by_wd[wd].append(ret)

    labels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    avgs = [round(statistics.mean(by_wd[i]), 3) for i in range(7)]
    meds = [round(statistics.median(by_wd[i]), 3) for i in range(7)]

    write_csv(
        _csv_p(repo, gid),
        ["weekday", "avg_daily_return_pct", "median_daily_return_pct"],
        [(labels[i], avgs[i], meds[i]) for i in range(7)],
    )
    title = f"Bitcoin by day of week: average daily return (2016\u2013{_fmt_mon_year(latest)})"
    src = f"Source: Yahoo Finance BTC-USD (through {latest})"
    _render_grouped_bars(
        _png_p(repo, gid),
        title,
        labels,
        [("Avg daily return (%)", avgs, "#F7931A"), ("Median daily return (%)", meds, "#2563EB")],
        "Daily return (%)",
        src,
        y_fmt=lambda v, _: f"{v:.2f}%",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, labels, [avgs, meds], src, title=title)
    return {"key": f"{BOOK}/{gid}", "latest": latest, "rows": 7}


# 3. 1642110491 — 31 BTC vs S&P by year (Live Yahoo BTC-USD & ^GSPC)
def run_btc_vs_sp_by_year(repo: str) -> dict:
    gid = 1642110491
    btc = _fetch_btc_daily_full()
    sp = _fetch_yahoo_period("^GSPC", 1451606400)
    latest = min(max(btc.keys()), max(sp.keys()))
    latest_year = int(latest[:4])

    def _year_end(series: Dict[str, float]) -> Dict[int, float]:
        ye: Dict[int, float] = {}
        for d in sorted(series.keys()):
            ye[int(d[:4])] = series[d]
        return ye

    btc_ye = _year_end(btc)
    sp_ye = _year_end(sp)
    cats: List[str] = []
    btc_rets: List[float] = []
    sp_rets: List[float] = []
    for y in range(2017, latest_year + 1):
        if (y - 1) not in btc_ye or y not in btc_ye or (y - 1) not in sp_ye or y not in sp_ye:
            continue
        cats.append(f"{y} YTD" if y == latest_year else str(y))
        btc_rets.append(round((btc_ye[y] / btc_ye[y - 1] - 1.0) * 100.0, 2))
        sp_rets.append(round((sp_ye[y] / sp_ye[y - 1] - 1.0) * 100.0, 2))

    write_csv(
        _csv_p(repo, gid),
        ["year", "btc_return_pct", "sp500_return_pct"],
        [(cats[i], btc_rets[i], sp_rets[i]) for i in range(len(cats))],
    )
    d_latest = dt.date.fromisoformat(latest)
    title = f"Bitcoin vs S&P 500: calendar-year returns ({latest_year} YTD to {d_latest.strftime('%b %-d')})"
    src = f"Source: Yahoo Finance BTC-USD & ^GSPC (through {latest})"
    _render_grouped_bars(
        _png_p(repo, gid),
        title,
        cats,
        [("Bitcoin (%)", btc_rets, "#F7931A"), ("S&P 500 price (%)", sp_rets, "#2563EB")],
        "Calendar-year return (%)",
        src,
        y_fmt=lambda v, _: f"{v:,.0f}%",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [btc_rets, sp_rets], src, title=title)
    return {"key": f"{BOOK}/{gid}", "latest": latest, "rows": len(cats)}


# 4. 192458593 — 33 BTC daily move distribution (Live Yahoo BTC-USD)
def run_btc_daily_moves(repo: str) -> dict:
    gid = 192458593
    btc = _fetch_btc_daily_full()
    dates = sorted(btc.keys())
    latest = dates[-1]
    daily_abs: List[Tuple[str, float]] = []
    for i in range(1, len(dates)):
        d = dates[i]
        pct = abs((btc[d] / btc[dates[i - 1]] - 1.0) * 100.0)
        daily_abs.append((d, pct))

    buckets = ["<1%", "1\u20132%", "2\u20133%", "3\u20135%", "5\u201310%", ">10%"]

    def _dist(vals: List[float]) -> List[float]:
        n = len(vals) or 1
        c = [0] * 6
        for v in vals:
            if v < 1.0:
                c[0] += 1
            elif v < 2.0:
                c[1] += 1
            elif v < 3.0:
                c[2] += 1
            elif v < 5.0:
                c[3] += 1
            elif v < 10.0:
                c[4] += 1
            else:
                c[5] += 1
        return [round(x * 100.0 / n, 2) for x in c]

    d2017 = _dist([v for d, v in daily_abs if d.startswith("2017-")])
    d2021 = _dist([v for d, v in daily_abs if d.startswith("2021-")])
    d365 = _dist([v for _, v in daily_abs[-365:]])

    write_csv(
        _csv_p(repo, gid),
        ["move_bucket", "pct_2017", "pct_2021", "pct_last_365d"],
        [(buckets[i], d2017[i], d2021[i], d365[i]) for i in range(6)],
    )
    title = "Bitcoin is calmer: share of days by size of daily move"
    src = f"Source: Yahoo Finance BTC-USD (trailing 365d through {latest})"
    _render_grouped_bars(
        _png_p(repo, gid),
        title,
        buckets,
        [
            ("2017 (% of days)", d2017, "#94A3B8"),
            ("2021 (% of days)", d2021, "#2563EB"),
            ("Last 365 days (% of days)", d365, "#F7931A"),
        ],
        "Share of days (%)",
        src,
        y_fmt=lambda v, _: f"{v:.0f}%",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, buckets, [d2017, d2021, d365], src, title=title)
    return {"key": f"{BOOK}/{gid}", "latest": latest, "rows": 6}


# 5. 1070995885 — 76 Software job postings (Live FRED IPv4)
def run_software_job_postings(repo: str) -> dict:
    gid = 1070995885
    sw = fetch_fred_csv("IHLIDXUSTPSOFTDEVE")
    tot = fetch_fred_csv("IHLIDXUS")
    common = sorted(set(sw.keys()) & set(tot.keys()))
    weekly = [d for d in common if d >= "2020-02-07" and dt.date.fromisoformat(d).weekday() == 4]
    if common and common[-1] not in weekly:
        weekly.append(common[-1])
    sw_vals = [round(sw[d], 2) for d in weekly]
    tot_vals = [round(tot[d], 2) for d in weekly]

    write_csv(
        _csv_p(repo, gid),
        ["date", "software_dev_index", "all_postings_index"],
        [(weekly[i], sw_vals[i], tot_vals[i]) for i in range(len(weekly))],
    )
    title = "AI and coders: software-developer job postings vs all postings (Indeed)"
    src = f"Source: Indeed Hiring Lab via FRED (IHLIDXUSTPSOFTDEVE, IHLIDXUS; through {weekly[-1]})"
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title=_wrap_title(title, 58),
        y_title="Index (Feb 2020 = 100)",
        series=[
            LineSeries("Software dev", weekly, sw_vals, color="#DC2626", end_label_fmt=lambda v: f"Software dev {v:.1f}"),
            LineSeries("All postings", weekly, tot_vals, color="#2563EB", end_label_fmt=lambda v: f"All postings {v:.1f}"),
        ],
        right_pad_frac=0.22,
        source_line=src,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, weekly, [sw_vals, tot_vals], src, title=title)
    return {"key": f"{BOOK}/{gid}", "latest": weekly[-1], "rows": len(weekly)}


# 6. 1836327978 — 85 TSLA deliveries vs price (Live Yahoo TSLA + canonical deliveries)
def run_tsla_deliveries_vs_price(repo: str) -> dict:
    gid = 1836327978
    csv_path = _csv_p(repo, gid)
    if os.path.isfile(csv_path):
        _, rows = _read_csv_rows(csv_path)
        deliv_by_q = {r[0]: float(r[2]) for r in rows}
    else:
        with open(_json_p(repo, gid), encoding="utf-8") as f:
            doc = json.load(f)
        deliv_by_q = {c: float(v) for c, v in zip(doc["categories"], doc["series"][1]["data"]) if v is not None}

    tsla = _fetch_yahoo_period("TSLA", 1577836800)
    q_prices: Dict[str, List[float]] = {}
    for d, p in tsla.items():
        y = int(d[:4])
        m = int(d[5:7])
        qm = ((m - 1) // 3) * 3 + 1
        qk = f"{y:04d}-{qm:02d}-01"
        q_prices.setdefault(qk, []).append(p)

    qs = sorted(deliv_by_q.keys())
    avg_prices = [round(statistics.mean(q_prices[q]), 2) if q in q_prices else 0.0 for q in qs]
    delivs = [round(deliv_by_q[q], 2) for q in qs]

    write_csv(
        csv_path,
        ["quarter_start", "tsla_avg_price_usd", "deliveries_thousands"],
        [(qs[i], avg_prices[i], delivs[i]) for i in range(len(qs))],
    )
    title = "Tesla quarterly deliveries vs its share price"
    src = f"Source: Tesla IR & Yahoo Finance TSLA (through {qs[-1]})"
    _render_combo_chart(
        _png_p(repo, gid),
        title,
        qs,
        [("Vehicle deliveries (thousands)", delivs, "#93C5FD")],
        ("TSLA avg share price (USD)", avg_prices, "#DC2626"),
        "Deliveries (thousands)",
        "TSLA avg share price (USD)",
        src,
        rotate_x=30,
        right_fmt=lambda v, _: "$" + f"{v:,.0f}",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, qs, [avg_prices, delivs], src, title=title)
    return {"key": f"{BOOK}/{gid}", "latest": qs[-1], "rows": len(qs)}


# 7. 877453467 — 91 TSLA storage vs cars (Canonical Tesla IR CSV)
def run_tsla_storage_vs_cars(repo: str) -> dict:
    gid = 877453467
    csv_path = _csv_p(repo, gid)
    if not os.path.isfile(csv_path):
        with open(_json_p(repo, gid), encoding="utf-8") as f:
            doc = json.load(f)
        rows = [
            (c, doc["series"][0]["data"][i], doc["series"][1]["data"][i])
            for i, c in enumerate(doc["categories"])
        ]
        write_csv(csv_path, ["quarter_start", "storage_ttm_gwh", "deliveries_ttm_millions"], rows)
    _, raw = _read_csv_rows(csv_path)
    qs = [r[0] for r in raw]
    stor = [float(r[1]) for r in raw]
    cars = [float(r[2]) for r in raw]

    title = "Tesla energy storage (GWh) vs vehicle deliveries, trailing four quarters"
    src = f"Source: Tesla quarterly production & deliveries releases (through {qs[-1]})"
    _render_dual_line_chart(
        _png_p(repo, gid),
        title,
        qs,
        ("Energy storage deployed, TTM (GWh)", stor, "#16A34A"),
        ("Vehicle deliveries, TTM (millions)", cars, "#2563EB"),
        "Storage deployed TTM (GWh)",
        "Deliveries TTM (millions)",
        src,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, qs, [stor, cars], src, title=title)
    return {"key": f"{BOOK}/{gid}", "latest": qs[-1], "rows": len(qs)}


def _seed_from_json_if_missing(repo: str, gid: int, headers: List[str]) -> Tuple[List[str], List[List[float]]]:
    csv_path = _csv_p(repo, gid)
    if not os.path.isfile(csv_path):
        with open(_json_p(repo, gid), encoding="utf-8") as f:
            doc = json.load(f)
        cats = [str(c).replace(".0", "") for c in doc["categories"]]
        n_s = len(doc["series"])
        rows = []
        for i, c in enumerate(cats):
            rows.append([c] + [doc["series"][s]["data"][i] for s in range(n_s)])
        write_csv(csv_path, headers, rows)
    _, raw = _read_csv_rows(csv_path)
    cats = [r[0] for r in raw]
    cols = [[float(r[j]) for r in raw] for j in range(1, len(headers))]
    return cats, cols


# 8. 1913133592 — 103 SpaceX vs world launches
def run_spacex_vs_world(repo: str) -> dict:
    gid = 1913133592
    headers = ["year", "spacex_launches", "row_launches", "spacex_share_pct"]
    cats, cols = _seed_from_json_if_missing(repo, gid, headers)
    try:
        live = fetch_gcat_spacex_launches_by_year(min_year=2010)
        if live:
            cur_yr = dt.date.today().year
            rows = [[cats[i], cols[0][i], cols[1][i], cols[2][i]] for i in range(len(cats))]
            changed = False
            if cur_yr in live:
                sx, rw = live[cur_yr]
                sh = round(sx / (sx + rw) * 100.0, 1) if (sx + rw) > 0 else 0.0
                ytd_lbl = f"{cur_yr} YTD"
                if rows and rows[-1][0].startswith(str(cur_yr)):
                    if sx + rw >= (rows[-1][1] + rows[-1][2]):
                        rows[-1] = [ytd_lbl, sx, rw, sh]
                        changed = True
                else:
                    rows.append([ytd_lbl, sx, rw, sh])
                    changed = True
            if changed:
                write_csv(_csv_p(repo, gid), headers, [[r[0], f"{r[1]:.0f}", f"{r[2]:.0f}", f"{r[3]:g}"] for r in rows])
                cats = [r[0] for r in rows]
                cols = [[float(r[j]) for r in rows] for j in range(1, 4)]
    except Exception:
        pass
    title = "SpaceX vs the rest of the world: orbital launch attempts per year"
    src = f"Source: Jonathan McDowell GCAT orbital launch tracker ({cats[0]}\u2013{cats[-1]})"
    _render_combo_chart(
        _png_p(repo, gid),
        title,
        cats,
        [("SpaceX launches", cols[0], "#2563EB"), ("Rest of world launches", cols[1], "#CBD5E1")],
        ("SpaceX share (%)", cols[2], "#F7931A"),
        "Orbital launch attempts",
        "SpaceX share (%)",
        src,
        stacked_bars=True,
        right_fmt=lambda v, _: f"{v:.0f}%",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, cols, src, title=title)
    return {"key": f"{BOOK}/{gid}", "latest": cats[-1], "rows": len(cats)}


# 9. 1413634477 — 104 Falcon booster reuse
def run_falcon_booster_reuse(repo: str) -> dict:
    gid = 1413634477
    cats, cols = _seed_from_json_if_missing(repo, gid, ["year", "reused_share_pct", "record_flights"])
    title = "Falcon booster reuse: share of launches on flown boosters and record flights per booster"
    src = "Source: SpaceX / Jonathan McDowell canonical booster tracker (2015\u20132026 YTD)"
    _render_combo_chart(
        _png_p(repo, gid),
        title,
        cats,
        [("Share flown on reused booster (%)", cols[0], "#93C5FD")],
        ("Highest booster flight #", cols[1], "#DC2626"),
        "Share on reused booster (%)",
        "Record flights per booster",
        src,
        left_fmt=lambda v, _: f"{v:.0f}%",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, cols, src, title=title)
    return {"key": f"{BOOK}/{gid}", "latest": cats[-1], "rows": len(cats)}


# 10. 1438475208 — 105 Starlink sats in orbit
def run_starlink_sats(repo: str) -> dict:
    gid = 1438475208
    headers = ["year", "launched", "reentered", "in_orbit_eop"]
    cats, cols = _seed_from_json_if_missing(repo, gid, headers)
    try:
        live = fetch_gcat_starlink_by_year(min_year=2019)
        if live:
            cur_yr = dt.date.today().year
            rows = [[cats[i], cols[0][i], cols[1][i], cols[2][i]] for i in range(len(cats))]
            changed = False
            if cur_yr in live:
                l_n, r_n, orb = live[cur_yr]
                ytd_lbl = f"{cur_yr} YTD"
                if rows and rows[-1][0].startswith(str(cur_yr)):
                    if l_n >= rows[-1][1]:
                        rows[-1] = [ytd_lbl, l_n, r_n, orb]
                        changed = True
                else:
                    rows.append([ytd_lbl, l_n, r_n, orb])
                    changed = True
            if changed:
                write_csv(_csv_p(repo, gid), headers, [[r[0], f"{r[1]:.0f}", f"{r[2]:.0f}", f"{r[3]:.0f}"] for r in rows])
                cats = [r[0] for r in rows]
                cols = [[float(r[j]) for r in rows] for j in range(1, 4)]
    except Exception:
        pass
    title = "Starlink: satellites launched, re-entered and still in orbit each year"
    src = f"Source: Jonathan McDowell GCAT Starlink catalog ({cats[0]}\u2013{cats[-1]})"
    _render_combo_chart(
        _png_p(repo, gid),
        title,
        cats,
        [("Launched", cols[0], "#3B82F6"), ("Re-entered", cols[1], "#EF4444")],
        ("In orbit (end of period)", cols[2], "#111827"),
        "Satellites launched / re-entered",
        "Satellites in orbit (EOP)",
        src,
        left_fmt=lambda v, _: f"{v:,.0f}",
        right_fmt=lambda v, _: f"{v:,.0f}",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, cols, src, title=title)
    return {"key": f"{BOOK}/{gid}", "latest": cats[-1], "rows": len(cats)}


# 11. 418716759 — 106 SpaceX share of mass
def run_spacex_mass_share(repo: str) -> dict:
    gid = 418716759
    headers = ["year", "spacex_tonnes", "row_tonnes", "spacex_share_pct"]
    cats, cols = _seed_from_json_if_missing(repo, gid, headers)
    try:
        live = fetch_gcat_spacex_mass_by_year(min_year=2012)
        if live:
            cur_yr = dt.date.today().year
            rows = [[cats[i], cols[0][i], cols[1][i], cols[2][i]] for i in range(len(cats))]
            changed = False
            if cur_yr in live:
                sx_t, rw_t = live[cur_yr]
                sh = round(sx_t / (sx_t + rw_t) * 100.0, 1) if (sx_t + rw_t) > 0 else 0.0
                ytd_lbl = f"{cur_yr} YTD"
                if rows and rows[-1][0].startswith(str(cur_yr)):
                    if sx_t + rw_t >= (rows[-1][1] + rows[-1][2]):
                        rows[-1] = [ytd_lbl, sx_t, rw_t, sh]
                        changed = True
                else:
                    rows.append([ytd_lbl, sx_t, rw_t, sh])
                    changed = True
            if changed:
                write_csv(_csv_p(repo, gid), headers, [[r[0], f"{r[1]:g}", f"{r[2]:g}", f"{r[3]:g}"] for r in rows])
                cats = [r[0] for r in rows]
                cols = [[float(r[j]) for r in rows] for j in range(1, 4)]
    except Exception:
        pass
    title = "SpaceX share of all payload mass launched to space each year"
    src = f"Source: Jonathan McDowell GCAT payload mass catalog ({cats[0]}\u2013{cats[-1]})"
    _render_combo_chart(
        _png_p(repo, gid),
        title,
        cats,
        [("SpaceX payload mass (t)", cols[0], "#2563EB"), ("Rest of world (t)", cols[1], "#CBD5E1")],
        ("SpaceX share of mass (%)", cols[2], "#F7931A"),
        "Payload mass (tonnes)",
        "SpaceX share (%)",
        src,
        stacked_bars=True,
        left_fmt=lambda v, _: f"{v:,.0f}",
        right_fmt=lambda v, _: f"{v:.0f}%",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, cols, src, title=title)
    return {"key": f"{BOOK}/{gid}", "latest": cats[-1], "rows": len(cats)}


# 12. 1390301732 — 120 Country ETF scoreboard (Live Yahoo Finance adjclose)
def run_country_etf_scoreboard(repo: str) -> dict:
    gid = 1390301732
    etfs = [
        ("South Korea (EWY)", "EWY"),
        ("Taiwan (EWT)", "EWT"),
        ("Japan (EWJ)", "EWJ"),
        ("Brazil (EWZ)", "EWZ"),
        ("United States (SPY)", "SPY"),
        ("Australia (EWA)", "EWA"),
        ("Canada (EWC)", "EWC"),
        ("United Kingdom (EWU)", "EWU"),
        ("Mexico (EWW)", "EWW"),
        ("Germany (EWG)", "EWG"),
        ("India (INDA)", "INDA"),
        ("China (MCHI)", "MCHI"),
    ]
    rows_out = []
    latest_all = ""
    for label, sym in etfs:
        s = _fetch_yahoo_series(sym, "2y", use_adjclose=True)
        latest = max(s.keys())
        if latest > latest_all:
            latest_all = latest
        yr = int(latest[:4])
        _, prev_ye = _val_on_or_before(s, f"{yr - 1}-12-31")
        d1y = (dt.date.fromisoformat(latest) - dt.timedelta(days=365)).isoformat()
        _, prev_1y = _val_on_or_before(s, d1y)
        cur = s[latest]
        ytd = round((cur / prev_ye - 1.0) * 100.0, 2)
        one_y = round((cur / prev_1y - 1.0) * 100.0, 2)
        rows_out.append((label, sym, ytd, one_y, latest))

    rows_out.sort(key=lambda r: r[2], reverse=True)
    write_csv(_csv_p(repo, gid), ["country_etf", "ticker", "ytd_return_pct", "one_year_return_pct", "as_of"], rows_out)

    cats = [r[0] for r in rows_out]
    ytds = [r[2] for r in rows_out]
    oneys = [r[3] for r in rows_out]
    yr_str = latest_all[:4]
    title = f"World stock markets in US dollars: {yr_str} YTD and 1-year total return (iShares country ETFs)"
    src = f"Source: Yahoo Finance total return adjclose (through {latest_all})"
    _render_grouped_bars(
        _png_p(repo, gid),
        title,
        cats,
        [(f"{yr_str} YTD total return, USD (%)", ytds, "#2563EB"), ("1-year total return, USD (%)", oneys, "#94A3B8")],
        "Total return in USD (%)",
        src,
        rotate_x=30,
        y_fmt=lambda v, _: f"{v:.0f}%",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(
        repo,
        gid,
        cats,
        [ytds, oneys],
        src,
        title=title,
        series_names=[f"{yr_str} YTD total return, USD (%)", "1-year total return, USD (%)"],
    )
    return {"key": f"{BOOK}/{gid}", "latest": latest_all, "rows": len(cats)}


# 13. 1778759744 — 142 Crypto vs stocks scoreboard (Live Yahoo Finance)
def run_crypto_vs_stocks(repo: str) -> dict:
    gid = 1778759744
    assets = [
        ("Bitcoin", "BTC-USD", False),
        ("Ether", "ETH-USD", False),
        ("Solana", "SOL-USD", False),
        ("XRP", "XRP-USD", False),
        ("Dogecoin", "DOGE-USD", False),
        ("Nasdaq Composite", "^IXIC", False),
        ("S&P 500 (SPY, TR)", "SPY", True),
        ("Gold (GLD)", "GLD", False),
    ]
    rows_out = []
    latest_all = ""
    for label, sym, use_adj in assets:
        s = _fetch_yahoo_series(sym, "2y", use_adjclose=use_adj)
        latest = max(s.keys())
        if latest > latest_all:
            latest_all = latest
        yr = int(latest[:4])
        _, prev_ye = _val_on_or_before(s, f"{yr - 1}-12-31")
        d1y = (dt.date.fromisoformat(latest) - dt.timedelta(days=365)).isoformat()
        _, prev_1y = _val_on_or_before(s, d1y)
        cur = s[latest]
        ytd = round((cur / prev_ye - 1.0) * 100.0, 2)
        one_y = round((cur / prev_1y - 1.0) * 100.0, 2)
        rows_out.append((label, sym, ytd, one_y, latest))

    write_csv(_csv_p(repo, gid), ["asset", "symbol", "ytd_return_pct", "one_year_return_pct", "as_of"], rows_out)
    cats = [r[0] for r in rows_out]
    ytds = [r[2] for r in rows_out]
    oneys = [r[3] for r in rows_out]
    yr_str = latest_all[:4]
    title = f"Crypto majors vs stocks and gold: {yr_str} YTD and 1-year returns (to {_fmt_mon_day_year(latest_all)})"
    src = f"Source: Yahoo Finance (through {latest_all})"
    _render_grouped_bars(
        _png_p(repo, gid),
        title,
        cats,
        [(f"{yr_str} YTD return (%)", ytds, "#F7931A"), ("1-year return (%)", oneys, "#2563EB")],
        "Return (%)",
        src,
        rotate_x=22,
        y_fmt=lambda v, _: f"{v:.0f}%",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(
        repo,
        gid,
        cats,
        [ytds, oneys],
        src,
        title=title,
        series_names=[f"{yr_str} YTD return (%)", "1-year return (%)"],
    )
    return {"key": f"{BOOK}/{gid}", "latest": latest_all, "rows": len(cats)}


# 14. 1796631140 — 156 Nasdaq dot-com vs AI era (Live Yahoo ^IXIC + historical dot-com)
# Weekly cadence (Mark, 2026-12-27): the daily native refresh calls this every morning,
# but it pulls fresh ^IXIC only when the last successful live refresh is at least 7 days
# old. A missed day is retried the next morning because a failed fetch does not advance
# the stamp. The dot-com series stays fixed; the AI-era series keeps its 5-trading-day
# grid and gains the latest trading day when that day is not already on the grid.
_NASDAQ_WEEKLY_DAYS = 7


def _nasdaq_weekly_state_path(repo: str) -> str:
    return os.path.join(repo, "data", "charts", BOOK, "1796631140_weekly.json")


def _nasdaq_et_today() -> dt.date:
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo("America/New_York")).date()
    except Exception:
        return dt.date.today()


def _nasdaq_last_refresh(repo: str) -> Optional[dt.date]:
    p = _nasdaq_weekly_state_path(repo)
    if not os.path.isfile(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            doc = json.load(f)
        return dt.date.fromisoformat(str(doc.get("last_refresh", "")))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None


def _nasdaq_write_refresh(repo: str, day: dt.date, latest: str) -> None:
    p = _nasdaq_weekly_state_path(repo)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"last_refresh": day.isoformat(), "ai_era_through": latest}, f, indent=2)
        f.write("\n")


def _nasdaq_drop_incomplete_session(ixic: Dict[str, float]) -> Dict[str, float]:
    """Drop today's ^IXIC bar until the regular session has closed (16:00 ET)."""
    try:
        from zoneinfo import ZoneInfo
        now = dt.datetime.now(ZoneInfo("America/New_York"))
    except Exception:
        return ixic
    today = now.date().isoformat()
    if today in ixic and (now.hour, now.minute) < (16, 0):
        ixic = dict(ixic)
        ixic.pop(today, None)
    return ixic


def run_nasdaq_dotcom_vs_ai(repo: str, force: bool = False) -> dict:
    gid = 1796631140
    csv_path = _csv_p(repo, gid)
    today = _nasdaq_et_today()
    last = _nasdaq_last_refresh(repo)
    if not force and last is not None and (today - last).days < _NASDAQ_WEEKLY_DAYS:
        return {
            "key": f"{BOOK}/{gid}",
            "skipped": True,
            "reason": "weekly gate",
            "last_refresh": last.isoformat(),
            "next_due": (last + dt.timedelta(days=_NASDAQ_WEEKLY_DAYS)).isoformat(),
        }

    if os.path.isfile(csv_path):
        _, raw = _read_csv_rows(csv_path)
    else:
        with open(_json_p(repo, gid), encoding="utf-8") as f:
            doc = json.load(f)
        raw = []
        for i, c in enumerate(doc["categories"]):
            dcv = doc["series"][0]["data"][i]
            aiv = doc["series"][1]["data"][i]
            raw.append([
                str(c),
                "" if dcv is None else str(dcv),
                "" if aiv is None else str(aiv),
            ])

    dotcom_by_td: Dict[int, Optional[float]] = {}
    ai_by_td: Dict[int, Optional[float]] = {}
    for r in raw:
        td = int(float(r[0]))
        dotcom_by_td[td] = float(r[1]) if r[1] != "" else None
        ai_by_td[td] = float(r[2]) if len(r) > 2 and r[2] != "" else None

    live = False
    latest_date = ""
    try:
        ixic = _nasdaq_drop_incomplete_session(_fetch_yahoo_period("^IXIC", 1669680000))
        dates = sorted(d for d in ixic.keys() if d >= "2022-11-30")
        if not dates or dates[0] != "2022-11-30":
            raise RuntimeError("Yahoo ^IXIC missing the Nov 30 2022 base session")
        base = ixic[dates[0]]
        latest_idx = len(dates) - 1
        latest_date = dates[-1]
        grid = set(dotcom_by_td)
        grid.add(latest_idx)
        max_td = max(grid) if grid else 0
        if latest_idx > max_td:
            nxt = max_td + 5
            while nxt <= latest_idx:
                grid.add(nxt)
                nxt += 5
        tdays = sorted(grid)
        dotcom = [dotcom_by_td.get(td) for td in tdays]
        ai_series: List[Optional[float]] = []
        for td in tdays:
            if td <= latest_idx:
                ai_series.append(round((ixic[dates[td]] / base) * 100.0, 2))
            else:
                ai_series.append(None)
        live = True
    except Exception as exc:
        print(f"nasdaq dot-com vs AI: live ^IXIC fetch failed ({exc}); keeping CSV", file=sys.stderr)
        tdays = sorted(dotcom_by_td)
        dotcom = [dotcom_by_td[td] for td in tdays]
        ai_series = [ai_by_td.get(td) for td in tdays]
        try:
            with open(_json_p(repo, gid), encoding="utf-8") as f:
                src_prev = json.load(f).get("source") or ""
        except (OSError, ValueError):
            src_prev = ""
        if "through " in src_prev:
            latest_date = src_prev.rsplit("through ", 1)[-1].rstrip(")")
        else:
            try:
                with open(_nasdaq_weekly_state_path(repo), encoding="utf-8") as f:
                    latest_date = str(json.load(f).get("ai_era_through") or "")
            except (OSError, ValueError):
                latest_date = ""

    write_csv(
        csv_path,
        ["trading_days", "dotcom_index", "ai_era_index"],
        [(tdays[i], "" if dotcom[i] is None else dotcom[i], "" if ai_series[i] is None else ai_series[i]) for i in range(len(tdays))],
    )
    title = "NASDAQ Composite: dot-com run (from Netscape IPO) vs AI run (from ChatGPT launch)"
    src = f"Source: Yahoo Finance ^IXIC (AI era through {latest_date})" if latest_date else "Source: Yahoo Finance ^IXIC"
    _render_numeric_x_lines(
        _png_p(repo, gid),
        title,
        tdays,
        [
            ("Dot-com (Aug 9 1995 = 100)", dotcom, "#94A3B8", 2.6),
            ("AI era (Nov 30 2022 = 100)", ai_series, "#2563EB", 3.2),
        ],
        "Trading days since start",
        "Index (start = 100)",
        src,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(
        repo,
        gid,
        [str(t) for t in tdays],
        [dotcom, ai_series],
        src,
        title=title,
        x_title="Trading days since start",
    )
    if live:
        _nasdaq_write_refresh(repo, today, latest_date)
    last_ai = next((v for v in reversed(ai_series) if v is not None), None)
    return {
        "key": f"{BOOK}/{gid}",
        "latest": latest_date,
        "latest_ai": last_ai,
        "rows": len(tdays),
        "live": live,
        "cadence": "updates weekly",
    }


# 15. 1802447792 — 180 FX vs dollar scoreboard (Live Yahoo Finance FX)
def run_fx_vs_dollar(repo: str) -> dict:
    gid = 1802447792
    pairs = [
        ("Korean won", "KRW=X", True),
        ("Brazilian real", "BRL=X", True),
        ("Australian dollar", "AUDUSD=X", False),
        ("Chinese yuan", "CNY=X", True),
        ("Mexican peso", "MXN=X", True),
        ("Japanese yen", "JPY=X", True),
        ("British pound", "GBPUSD=X", False),
        ("NZ dollar", "NZDUSD=X", False),
        ("Euro", "EURUSD=X", False),
        ("Canadian dollar", "CAD=X", True),
        ("Swiss franc", "CHF=X", True),
        ("Indian rupee", "INR=X", True),
    ]
    rows_out = []
    latest_all = ""
    for label, sym, invert in pairs:
        s = _fetch_yahoo_series(sym, "2y", use_adjclose=False)
        latest = max(s.keys())
        if latest > latest_all:
            latest_all = latest
        yr = int(latest[:4])
        _, prev_ye = _val_on_or_before(s, f"{yr - 1}-12-31")
        d1y = (dt.date.fromisoformat(latest) - dt.timedelta(days=365)).isoformat()
        _, prev_1y = _val_on_or_before(s, d1y)
        cur = s[latest]
        if invert:
            ytd = round((prev_ye / cur - 1.0) * 100.0, 2)
            one_y = round((prev_1y / cur - 1.0) * 100.0, 2)
        else:
            ytd = round((cur / prev_ye - 1.0) * 100.0, 2)
            one_y = round((cur / prev_1y - 1.0) * 100.0, 2)
        rows_out.append((label, sym, ytd, one_y, latest))

    rows_out.sort(key=lambda r: r[2], reverse=True)
    write_csv(_csv_p(repo, gid), ["currency", "symbol", "ytd_vs_usd_pct", "one_year_vs_usd_pct", "as_of"], rows_out)
    cats = [r[0] for r in rows_out]
    ytds = [r[2] for r in rows_out]
    oneys = [r[3] for r in rows_out]
    yr_str = latest_all[:4]
    title = f"Currencies vs the US dollar: {yr_str} YTD and 1-year change (to {_fmt_mon_day_year(latest_all)})"
    src = f"Source: Yahoo Finance FX rates (through {latest_all})"
    _render_grouped_bars(
        _png_p(repo, gid),
        title,
        cats,
        [(f"{yr_str} YTD vs USD (%)", ytds, "#2563EB"), ("1-year vs USD (%)", oneys, "#94A3B8")],
        "Change vs US dollar (%)",
        src,
        rotate_x=30,
        y_fmt=lambda v, _: f"{v:.0f}%",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(
        repo,
        gid,
        cats,
        [ytds, oneys],
        src,
        title=title,
        series_names=[f"{yr_str} YTD vs USD (%)", "1-year vs USD (%)"],
    )
    return {"key": f"{BOOK}/{gid}", "latest": latest_all, "rows": len(cats)}


# 16. 925046515 — 196 BTC halving cycles (Live Yahoo BTC-USD 2024 cycle)
def run_btc_halving_cycles(repo: str) -> dict:
    gid = 925046515
    csv_path = _csv_p(repo, gid)
    if os.path.isfile(csv_path):
        _, raw = _read_csv_rows(csv_path)
        days = [int(float(r[0])) for r in raw]
        c2012 = [float(r[1]) if r[1] != "" else None for r in raw]
        c2016 = [float(r[2]) if r[2] != "" else None for r in raw]
        c2020 = [float(r[3]) if r[3] != "" else None for r in raw]
    else:
        with open(_json_p(repo, gid), encoding="utf-8") as f:
            doc = json.load(f)
        days = [int(float(c)) for c in doc["categories"]]
        c2012 = [float(v) if v is not None else None for v in doc["series"][0]["data"]]
        c2016 = [float(v) if v is not None else None for v in doc["series"][1]["data"]]
        c2020 = [float(v) if v is not None else None for v in doc["series"][2]["data"]]

    btc = _fetch_btc_daily_full()
    latest = max(btc.keys())
    halving_2024 = dt.date(2024, 4, 20)
    _, base_2024 = _val_on_or_before(btc, halving_2024.isoformat())
    latest_dt = dt.date.fromisoformat(latest)
    c2024: List[Optional[float]] = []
    for d_off in days:
        target = halving_2024 + dt.timedelta(days=d_off)
        if target <= latest_dt:
            _, p = _val_on_or_before(btc, target.isoformat())
            c2024.append(round((p / base_2024) * 100.0, 1))
        else:
            c2024.append(None)

    write_csv(
        csv_path,
        ["days_since_halving", "cycle_2012", "cycle_2016", "cycle_2020", "cycle_2024"],
        [
            (
                days[i],
                "" if c2012[i] is None else c2012[i],
                "" if c2016[i] is None else c2016[i],
                "" if c2020[i] is None else c2020[i],
                "" if c2024[i] is None else c2024[i],
            )
            for i in range(len(days))
        ],
    )
    title = "Bitcoin after each halving: price since halving day (halving = 100)"
    src = f"Source: Yahoo Finance BTC-USD & CoinMetrics historical (2024 cycle through {latest})"
    _render_numeric_x_lines(
        _png_p(repo, gid),
        title,
        days,
        [
            ("2012 halving", c2012, "#CBD5E1", 2.0),
            ("2016 halving", c2016, "#94A3B8", 2.2),
            ("2020 halving", c2020, "#2563EB", 2.6),
            ("2024 halving", c2024, "#F7931A", 3.4),
        ],
        "Days since halving",
        "Index, halving day = 100 (log)",
        src,
        log_y=True,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(
        repo,
        gid,
        [str(d) for d in days],
        [c2012, c2016, c2020, c2024],
        src,
        title=title,
        x_title="Days since halving",
    )
    return {"key": f"{BOOK}/{gid}", "latest": latest, "rows": len(days)}


# 17. 134436208 — 203 Cloud growth race (Canonical quarterly segment CSV)
def run_cloud_growth_race(repo: str) -> dict:
    gid = 134436208
    cats, cols = _seed_from_json_if_missing(repo, gid, ["quarter_end", "aws_yoy_pct", "msft_cloud_yoy_pct", "gcp_yoy_pct"])
    title = "The cloud race: AWS vs Microsoft Cloud vs Google Cloud, quarterly revenue growth (YoY)"
    src = f"Source: Amazon, Microsoft & Alphabet quarterly earnings releases (through {cats[-1]})"
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title=_wrap_title(title, 58),
        y_title="YoY revenue growth (%)",
        series=[
            LineSeries("AWS", cats, cols[0], color="#F7931A", end_label_fmt=lambda v: f"AWS {v:.1f}%"),
            LineSeries("Microsoft Cloud", cats, cols[1], color="#2563EB", end_label_fmt=lambda v: f"MSFT {v:.1f}%"),
            LineSeries("Google Cloud", cats, cols[2], color="#16A34A", end_label_fmt=lambda v: f"GCP {v:.1f}%"),
        ],
        right_pad_frac=0.20,
        source_line=src,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, cols, src, title=title)
    return {"key": f"{BOOK}/{gid}", "latest": cats[-1], "rows": len(cats)}


# 18. 1307998812 — 211 Big Tech debt for AI (Canonical SEC 10-K/10-Q CSV)
def run_big_tech_debt(repo: str) -> dict:
    gid = 1307998812
    csv_path = _csv_p(repo, gid)
    headers = ["period", "oracle_bn", "meta_bn", "amazon_bn", "microsoft_bn", "alphabet_bn", "coreweave_bn"]
    if not os.path.isfile(csv_path):
        with open(_json_p(repo, gid), encoding="utf-8") as f:
            doc = json.load(f)
        rows = []
        for i, c in enumerate(doc["categories"]):
            rows.append([c] + ["" if doc["series"][s]["data"][i] is None else doc["series"][s]["data"][i] for s in range(6)])
        write_csv(csv_path, headers, rows)
    _, raw = _read_csv_rows(csv_path)
    try:
        live = fetch_big_tech_latest_debt()
        if live and raw:
            latest_lbl, dmap = live
            key_order = headers[1:]
            prev_latest = raw[-1] if raw[-1][0].startswith("Latest") else None
            new_row = [latest_lbl]
            for j, col_k in enumerate(key_order):
                if col_k in dmap:
                    new_row.append(f"{dmap[col_k]:g}")
                elif prev_latest is not None:
                    new_row.append(prev_latest[j + 1])
                else:
                    new_row.append("")
            if prev_latest is not None:
                raw[-1] = new_row
            else:
                raw.append(new_row)
            write_csv(csv_path, headers, raw)
    except Exception:
        pass
    cats = [r[0] for r in raw]
    cols = [[None if r[j] == "" else float(r[j]) for r in raw] for j in range(1, 7)]

    title = "Borrowing for AI: total debt at each fiscal year end vs the latest quarter"
    src = f"Source: SEC 10-K & 10-Q filings (through {cats[-1]})"
    palette = [
        ("Oracle", cols[0], "#DC2626"),
        ("Meta", cols[1], "#2563EB"),
        ("Amazon", cols[2], "#F59E0B"),
        ("Microsoft", cols[3], "#10B981"),
        ("Alphabet", cols[4], "#8B5CF6"),
        ("CoreWeave", cols[5], "#0F172A"),
    ]
    _render_grouped_bars(
        _png_p(repo, gid),
        title,
        cats,
        palette,
        "Total debt (USD billions)",
        src,
        y_fmt=lambda v, _: "$" + f"{v:,.0f}B",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, cols, src, title=title)
    return {"key": f"{BOOK}/{gid}", "latest": cats[-1], "rows": len(cats)}


# 19. 919949704 — 228 Revenue per employee (Canonical SEC 10-K CSV)
def run_rev_per_employee(repo: str) -> dict:
    gid = 919949704
    cats, cols = _seed_from_json_if_missing(repo, gid, ["company", "rev_per_emp_k", "opinc_per_emp_k"])
    title = "Revenue and operating profit per employee, latest fiscal year (Nvidia vs Big Tech)"
    src = "Source: Company latest FY 10-K filings"
    _render_grouped_bars(
        _png_p(repo, gid),
        title,
        cats,
        [
            ("Revenue per employee ($k)", cols[0], "#2563EB"),
            ("Operating profit per employee ($k)", cols[1], "#16A34A"),
        ],
        "USD thousands per employee",
        src,
        y_fmt=lambda v, _: "$" + f"{v:,.0f}k",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, cols, src, title=title)
    return {"key": f"{BOOK}/{gid}", "latest": "latest-FY", "rows": len(cats)}


# 20. 322752733 — 229 Nvidia vs country GDPs (Live NVDA mcap + canonical IMF 2025 GDP)
def _fetch_nvda_shares() -> float:
    url = "https://data.sec.gov/api/xbrl/companyfacts/CIK0001045810.json"
    try:
        r = subprocess.run(
            ["curl", "-4", "-sSL", "--max-time", "20", "-H", f"User-Agent: {SEC_UA}", url],
            capture_output=True,
            text=True,
            check=True,
        )
        facts = json.loads(r.stdout)
        dei = facts.get("facts", {}).get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", [])
        gaap = facts.get("facts", {}).get("us-gaap", {}).get("CommonStockSharesOutstanding", {}).get("units", {}).get("shares", [])
        all_sh = sorted(dei + gaap, key=lambda x: (x.get("end", ""), x.get("filed", "")))
        if all_sh:
            return float(all_sh[-1]["val"])
    except Exception:
        pass
    return 24_000_000_000.0


def run_nvidia_vs_country_gdps(repo: str) -> dict:
    gid = 322752733
    countries = [
        ("China", 19.50),
        ("Germany", 5.05),
        ("Japan", 4.44),
        ("United Kingdom", 4.00),
        ("India", 3.96),
        ("France", 3.37),
        ("Russia", 2.56),
        ("Italy", 2.55),
        ("Canada", 2.32),
        ("Brazil", 2.28),
        ("South Korea", 1.87),
    ]
    nvda_s = _fetch_yahoo_series("NVDA", "1mo", use_adjclose=False)
    latest = max(nvda_s.keys())
    price = nvda_s[latest]
    shares = _fetch_nvda_shares()
    mcap_tn = round((price * shares) / 1e12, 2)

    nvda_label = f"Nvidia ({_fmt_mon_day_year(latest)})"
    combined = [(name, val, 0.0) for name, val in countries] + [(nvda_label, 0.0, mcap_tn)]
    combined.sort(key=lambda r: max(r[1], r[2]), reverse=True)

    write_csv(_csv_p(repo, gid), ["entity", "gdp_2025_tn", "nvda_mcap_tn"], combined)
    cats = [r[0] for r in combined]
    gdps = [r[1] for r in combined]
    nvda_vals = [r[2] for r in combined]

    mcap_str = "$" + f"{mcap_tn:.2f}tn"
    title = f"Nvidia's market value ({mcap_str}) vs annual GDP of the largest economies (2025, excluding the US)"
    src = f"Source: IMF WEO 2025 GDP, Yahoo Finance NVDA & SEC 10-Q shares (as of {latest})"

    out_png = _png_p(repo, gid)
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 15})
    fig, ax = plt.subplots(figsize=(13.0, 7.6), dpi=150)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    y_pos = list(range(len(cats)))[::-1]
    vals = [max(g, n) for g, n in zip(gdps, nvda_vals)]
    colors = ["#76B900" if n > 0 else "#64748B" for n in nvda_vals]
    bars = ax.barh(y_pos, vals, color=colors, height=0.68)
    ax.set_yticks(y_pos)
    ax.set_yticklabels(cats, fontsize=15, color="#1F2937")
    ax.set_xlabel("USD trillions", fontsize=15, color="#374151", labelpad=8)
    ax.tick_params(axis="x", labelsize=15, colors="#374151")
    ax.xaxis.grid(True, color="#E5E7EB", linewidth=0.8)
    ax.set_axisbelow(True)
    vmax = max(vals) if vals else 20.0
    ax.set_xlim(0, vmax * 1.15)
    for bar, v, n in zip(bars, vals, nvda_vals):
        ax.text(
            v + vmax * 0.012,
            bar.get_y() + bar.get_height() / 2,
            "$" + f"{v:.2f}T",
            va="center",
            ha="left",
            fontsize=15,
            fontweight="bold" if n > 0 else "normal",
            color="#365314" if n > 0 else "#1F2937",
        )
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.set_title(_wrap_title(title, 66), fontsize=17, fontweight="bold", loc="left", pad=16, color="#111827")
    fig.text(0.01, 0.01, src, fontsize=15, color="#6B7280")
    fig.tight_layout(rect=[0.0, 0.04, 1.0, 0.98])
    fig.savefig(out_png, dpi=150, facecolor="white")
    plt.close(fig)

    build_thumbnail(out_png, _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [gdps, nvda_vals], src, title=title, x_title="USD trillions")
    return {"key": f"{BOOK}/{gid}", "latest": latest, "nvda_tn": mcap_tn, "rows": len(cats)}


# 21. 179437664 — 247 Top 1% vs bottom 50% wealth (Live FRED IPv4)
def run_wealth_concentration(repo: str) -> dict:
    gid = 179437664
    top1 = fetch_fred_csv("WFRBST01134")
    bot50 = fetch_fred_csv("WFRBSB50215")
    dates = sorted(set(top1.keys()) & set(bot50.keys()))
    t1_vals = [round(top1[d], 1) for d in dates]
    b50_vals = [round(bot50[d], 1) for d in dates]

    write_csv(
        _csv_p(repo, gid),
        ["date", "top_1_pct_share", "bottom_50_pct_share"],
        [(dates[i], t1_vals[i], b50_vals[i]) for i in range(len(dates))],
    )
    title = "Wealth concentration: share held by the top 1% vs the bottom 50% of US households"
    src = f"Source: Federal Reserve DFA via FRED (WFRBST01134, WFRBSB50215; through {dates[-1]})"
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title=_wrap_title(title, 58),
        y_title="Share of US household wealth (%)",
        series=[
            LineSeries("Top 1%", dates, t1_vals, color="#DC2626", end_label_fmt=lambda v: f"Top 1%: {v:.1f}%"),
            LineSeries("Bottom 50%", dates, b50_vals, color="#2563EB", end_label_fmt=lambda v: f"Bottom 50%: {v:.1f}%"),
        ],
        right_pad_frac=0.24,
        source_line=src,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, [t1_vals, b50_vals], src, title=title)
    return {"key": f"{BOOK}/{gid}", "latest": dates[-1], "rows": len(dates)}


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    runners = [
        run_btc_by_month,
        run_btc_by_weekday,
        run_btc_vs_sp_by_year,
        run_btc_daily_moves,
        run_software_job_postings,
        run_tsla_deliveries_vs_price,
        run_tsla_storage_vs_cars,
        run_spacex_vs_world,
        run_falcon_booster_reuse,
        run_starlink_sats,
        run_spacex_mass_share,
        run_country_etf_scoreboard,
        run_crypto_vs_stocks,
        run_nasdaq_dotcom_vs_ai,
        run_fx_vs_dollar,
        run_btc_halving_cycles,
        run_cloud_growth_race,
        run_big_tech_debt,
        run_rev_per_employee,
        run_nvidia_vs_country_gdps,
        run_wealth_concentration,
    ]
    out: List[dict] = []
    for fn in runners:
        out.append(fn(repo))
    return out


if __name__ == "__main__":
    print(json.dumps(run_all(REPO_DEFAULT), indent=2))
