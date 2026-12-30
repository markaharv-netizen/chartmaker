#!/usr/bin/env python3
"""Wave 4 Batch 3 native Python chart generators: remaining 20 live-metric bot1 tabs.

bot1 (Bot experiments):
  1.  2073191161  261 Fertility rates              Live World Bank API (SP.DYN.TFRT.IN) + canonical CSV fallback
  2.  1121141532  273 S&P 500 by calendar month    Live Yahoo Finance ^GSPC (1971-present)
  3.  860374575   274 Missing the best days        Live Yahoo Finance ^GSPC (trailing 20y daily)
  4.  1959457920  281 $1 invested since 1928       Canonical Damodaran NYU Stern annual CSV (1927-2025, log scale)
  5.  370876757   282 S&P annual returns spread    Canonical Damodaran annual total return buckets CSV (1928-2025)
  6.  88726790    284 Bitcoin bear markets         Live Yahoo Finance BTC-USD daily (2017, 2021, 2025-26 cycles)
  7.  496113047   296 Stocks vs bonds, 10-yr       Canonical Damodaran rolling 10-yr return gap CSV (1937-2025)
  8.  1097159598  300 Real returns by decade       Canonical Damodaran/CPI/BTC decade real returns CSV
  9.  239048982   301 Tesla regulatory credits     Canonical Tesla SEC 10-Q/10-K CSV (Q1 2019-Q3 2026)
  10. 406126240   303 Tesla R&D intensity          Live SEC EDGAR XBRL (CIK 0001318605, trailing 4Q R&D / Revenue)
  11. 1522447490  306 Tesla auto vs energy margin  Canonical Tesla SEC 10-Q/10-K segment CSV (Q1 2019-Q3 2026)
  13. 1715540423  312 Tesla inventory days         Live SEC EDGAR XBRL (CIK 0001318605, Inv / TTM CostOfRevenue * 365)
  14. 884128402   313 Starlink subscribers         Canonical SpaceX S-1 / filing CSV (2023-Q3 2026)
  15. 1763497571  314 Starlink ARPU                Canonical SpaceX S-1 / filing CSV (FY 2023-Q3 2026)
  16. 399190070   315 SpaceX revenue by segment    Canonical SpaceX S-1 / filing CSV (2023-TTM Sep '26)
  17. 501922147   316 SpaceX capex by segment      Canonical SpaceX S-1 / filing CSV (2023-TTM Sep '26, stacked)
  18. 906159148   317 SpaceX segment profits       Canonical SpaceX S-1 / filing CSV (2023-TTM Sep '26)
  19. 467293370   319 SpaceX free cash flow        Canonical SpaceX S-1 / filing CSV (2023-TTM Sep '26)
  20. 1214530761  320 SpaceX R&D by segment        Canonical SpaceX S-1 / filing CSV (2023-TTM Sep '26, stacked)
  21. 917876394   342 S&P 500 P/E                  Canonical Shiller 1950-Nov 2026 CSV + Live Yahoo ^GSPC scaled latest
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
import urllib.request
from typing import Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DEFAULT = os.path.dirname(SCRIPT_DIR)
if REPO_DEFAULT not in sys.path:
    sys.path.insert(0, REPO_DEFAULT)

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np

from native_charts.live_fetchers import fetch_annual_asset_factors_since_2025
from native_charts.pipeline import (
    LineSeries,
    build_thumbnail,
    render_minimalist_line_chart,
    write_csv,
)

BOOK = "bot1"
SEC_UA = "ChartmakerBot markaharv@gmail.com"
_BTC_DAILY_CACHE: Optional[Dict[str, float]] = None
_GSPC_DAILY_CACHE: Optional[Dict[str, float]] = None
_TSLA_XBRL_CACHE: Optional[dict] = None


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


def _opt_float(val: str) -> Optional[float]:
    s = (val or "").strip()
    return None if s == "" else float(s)


def _usd(v: float, fmt: str = ",.0f", suffix: str = "") -> str:
    return "$" + format(v, fmt) + suffix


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


def _fetch_yahoo_period(symbol: str, start_unix: int) -> Dict[str, float]:
    now = int(time.time()) + 86400
    sym_enc = symbol.replace("^", "%5E").replace("=", "%3D")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym_enc}?period1={start_unix}&period2={now}&interval=1d"
    r = subprocess.run(
        ["curl", "-4", "-sSL", "--max-time", "30", "-H", "User-Agent: Mozilla/5.0", url],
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
    return out


def _fetch_btc_daily_full() -> Dict[str, float]:
    global _BTC_DAILY_CACHE
    if _BTC_DAILY_CACHE is None:
        _BTC_DAILY_CACHE = _fetch_yahoo_period("BTC-USD", 1410912000)
    return _BTC_DAILY_CACHE


def _fetch_gspc_daily_full() -> Dict[str, float]:
    global _GSPC_DAILY_CACHE
    if _GSPC_DAILY_CACHE is None:
        # 1970-12-01 UTC
        _GSPC_DAILY_CACHE = _fetch_yahoo_period("^GSPC", 28857600)
    return _GSPC_DAILY_CACHE


def _fetch_tsla_xbrl() -> dict:
    global _TSLA_XBRL_CACHE
    if _TSLA_XBRL_CACHE is None:
        req = urllib.request.Request(
            "https://data.sec.gov/api/xbrl/companyfacts/CIK0001318605.json",
            headers={"User-Agent": SEC_UA},
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            _TSLA_XBRL_CACHE = json.loads(resp.read().decode("utf-8"))
    return _TSLA_XBRL_CACHE


def _extract_xbrl_quarterly_flows(usgaap: dict, tag_names: Sequence[str]) -> Dict[str, float]:
    by_span: Dict[Tuple[str, str], Tuple[float, str]] = {}
    for tag in tag_names:
        for u in usgaap.get(tag, {}).get("units", {}).get("USD", []):
            if u.get("form") not in ("10-Q", "10-K", "10-Q/A", "10-K/A"):
                continue
            s, e = u.get("start"), u.get("end")
            if not s or not e:
                continue
            filed = u.get("filed", "")
            key = (s, e)
            if key not in by_span or filed > by_span[key][1]:
                by_span[key] = (float(u["val"]), filed)
    q_single: Dict[str, float] = {}
    nine_m: Dict[str, float] = {}
    fy: Dict[str, float] = {}
    for (s, e), (val, _) in by_span.items():
        days = (dt.date.fromisoformat(e) - dt.date.fromisoformat(s)).days
        if 75 <= days <= 105:
            q_single[e] = val
        elif 250 <= days <= 290:
            nine_m[e] = val
        elif 345 <= days <= 380:
            fy[e] = val
    for e, fy_val in fy.items():
        y = e[:4]
        q3_end = f"{y}-09-30"
        if e not in q_single and q3_end in nine_m:
            q_single[e] = fy_val - nine_m[q3_end]
    return q_single


def _extract_xbrl_instant(usgaap: dict, tag_names: Sequence[str]) -> Dict[str, float]:
    by_end: Dict[str, Tuple[float, str]] = {}
    for tag in tag_names:
        for u in usgaap.get(tag, {}).get("units", {}).get("USD", []):
            if u.get("form") not in ("10-Q", "10-K", "10-Q/A", "10-K/A"):
                continue
            e = u.get("end")
            if not e:
                continue
            filed = u.get("filed", "")
            if e not in by_end or filed > by_end[e][1]:
                by_end[e] = (float(u["val"]), filed)
    return {k: v[0] for k, v in by_end.items()}


def _wrap_title(title: str, width: int = 64) -> str:
    return textwrap.fill(title, width=width)


def _fmt_mon_year(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return d.strftime("%b %Y")


def _fmt_q_label(iso: str) -> str:
    y = iso[:4]
    m = int(iso[5:7])
    q = (m - 1) // 3 + 1
    return f"Q{q} {y}"


def _render_bars(
    out_png: str,
    title: str,
    categories: Sequence[str],
    series: Sequence[Tuple[str, Sequence[Optional[float]], str]],
    y_title: str,
    source_line: str,
    x_title: str = "",
    stacked: bool = False,
    rotate_x: int = 0,
    y_fmt=None,
    show_bar_labels: bool = False,
    bar_label_fmt=None,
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

    if stacked:
        pos_bottom = np.zeros(n_cat)
        neg_bottom = np.zeros(n_cat)
        for name, vals, color in series:
            arr = np.array([0.0 if v is None else float(v) for v in vals], dtype=float)
            pos = np.where(arr >= 0, arr, 0.0)
            neg = np.where(arr < 0, arr, 0.0)
            ax.bar(x, pos, width=0.58, bottom=pos_bottom, label=name, color=color, edgecolor="none")
            if np.any(neg < 0):
                ax.bar(x, neg, width=0.58, bottom=neg_bottom, color=color, edgecolor="none")
            pos_bottom = pos_bottom + pos
            neg_bottom = neg_bottom + neg
        if show_bar_labels:
            for i in range(n_cat):
                tot = pos_bottom[i] + neg_bottom[i]
                lbl = bar_label_fmt(tot) if bar_label_fmt else f"{tot:,.1f}"
                y_pos = pos_bottom[i] if tot >= 0 else neg_bottom[i]
                va = "bottom" if tot >= 0 else "top"
                off = 4 if tot >= 0 else -4
                ax.annotate(lbl, xy=(x[i], y_pos), xytext=(0, off), textcoords="offset points",
                            ha="center", va=va, fontsize=15, fontweight="bold", color="#111827")
    else:
        total_w = 0.76 if n_ser > 1 else 0.58
        w = total_w / max(n_ser, 1)
        for idx, (name, vals, color) in enumerate(series):
            offset = (idx - (n_ser - 1) / 2.0) * w
            clean_vals = [0.0 if v is None else float(v) for v in vals]
            bars = ax.bar(x + offset, clean_vals, width=w * 0.92, label=name, color=color, edgecolor="none")
            if show_bar_labels and n_ser == 1:
                for b, v in zip(bars, vals):
                    if v is None:
                        continue
                    lbl = bar_label_fmt(v) if bar_label_fmt else f"{v:,.0f}"
                    va = "bottom" if v >= 0 else "top"
                    off = 4 if v >= 0 else -4
                    ax.annotate(lbl, xy=(b.get_x() + b.get_width() / 2.0, v), xytext=(0, off),
                                textcoords="offset points", ha="center", va=va,
                                fontsize=15, fontweight="bold", color="#111827")

    ax.axhline(0, color="#6B7280", linewidth=1.0)
    ax.set_xticks(x)
    ax.set_xticklabels(
        categories,
        fontsize=15,
        color="#1F2937",
        rotation=rotate_x,
        ha="right" if rotate_x else "center",
    )
    if x_title:
        ax.set_xlabel(x_title, fontsize=15, color="#374151", labelpad=8)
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

    if n_ser > 1:
        ax.legend(frameon=False, fontsize=15, loc="upper left", ncol=min(n_ser, 3), bbox_to_anchor=(0, 1.03))
    ax.margins(y=0.14)
    ax.set_title(_wrap_title(title, 64), fontsize=18, fontweight="bold", loc="left", pad=28 if n_ser > 1 else 16, color="#111827")
    fig.text(0.01, 0.01, source_line, fontsize=15, color="#6B7280")
    fig.tight_layout(rect=[0.0, 0.04, 1.0, 0.98])
    fig.savefig(out_png, dpi=150, facecolor="white")
    plt.close(fig)


def _render_combo_chart(
    out_png: str,
    title: str,
    categories: Sequence[str],
    bar_series: Tuple[str, Sequence[float], str],
    line_series: Tuple[str, Sequence[float], str],
    left_y_title: str,
    right_y_title: str,
    source_line: str,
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
    bname, bvals, bcolor = bar_series
    ax1.bar(x, bvals, width=0.58, label=bname, color=bcolor, alpha=0.88)
    ax1.axhline(0, color="#6B7280", linewidth=1.0)
    ax1.set_ylabel(left_y_title, fontsize=15, color=bcolor, labelpad=8)
    ax1.tick_params(axis="y", labelsize=15, colors=bcolor)
    if left_fmt is not None:
        ax1.yaxis.set_major_formatter(mticker.FuncFormatter(left_fmt))
    ax1.yaxis.grid(True, color="#E5E7EB", linewidth=0.8)
    ax1.set_axisbelow(True)
    ax1.spines["top"].set_visible(False)
    ax1.set_xticks(x)
    ax1.set_xticklabels(categories, fontsize=15, color="#1F2937")

    ax2 = ax1.twinx()
    lname, lvals, lcolor = line_series
    ax2.plot(x, lvals, color=lcolor, linewidth=3.0, marker="o", markersize=6, label=lname)
    ax2.set_ylabel(right_y_title, fontsize=15, color=lcolor, labelpad=8)
    ax2.tick_params(axis="y", labelsize=15, colors=lcolor)
    if right_fmt is not None:
        ax2.yaxis.set_major_formatter(mticker.FuncFormatter(right_fmt))
    ax2.spines["top"].set_visible(False)

    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, frameon=False, fontsize=15, loc="upper left", ncol=2, bbox_to_anchor=(0, 1.03))
    ax1.set_title(_wrap_title(title, 64), fontsize=18, fontweight="bold", loc="left", pad=28, color="#111827")
    fig.text(0.01, 0.01, source_line, fontsize=15, color="#6B7280")
    fig.tight_layout(rect=[0.0, 0.04, 1.0, 0.98])
    fig.savefig(out_png, dpi=150, facecolor="white")
    plt.close(fig)


def _render_log_date_lines(
    out_png: str,
    title: str,
    dates: Sequence[str],
    series: Sequence[Tuple[str, Sequence[Optional[float]], str]],
    y_title: str,
    source_line: str,
    figsize: Tuple[float, float] = (13.2, 7.4),
) -> None:
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 15})
    fig, ax = plt.subplots(figsize=figsize, dpi=150)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    d_objs = [dt.datetime.strptime(d, "%Y-%m-%d") for d in dates]
    end_pts = []
    for name, vals, color in series:
        xs = [do for do, v in zip(d_objs, vals) if v is not None and v > 0]
        ys = [float(v) for v in vals if v is not None and v > 0]
        if not xs:
            continue
        ax.plot(xs, ys, color=color, linewidth=2.6, label=name)
        ax.scatter([xs[-1]], [ys[-1]], color=color, s=48, zorder=4)
        short = name.split(" (")[0].replace(" incl. dividends", "")
        end_pts.append((xs[-1], ys[-1], short + ": " + _usd(ys[-1]), color))

    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: _usd(v, ",.0f") if v >= 1 else _usd(v, ".2f")))
    span = (d_objs[-1] - d_objs[0]).days
    ax.set_xlim(d_objs[0], d_objs[-1] + dt.timedelta(days=int(span * 0.24)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.set_ylabel(y_title, fontsize=15, color="#374151", labelpad=8)
    ax.tick_params(axis="both", labelsize=15, colors="#374151")
    ax.yaxis.grid(True, color="#E5E7EB", linewidth=0.8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    for xd, yd, lbl, col in end_pts:
        ax.annotate(lbl, xy=(xd, yd), xytext=(7, 0), textcoords="offset points",
                    va="center", ha="left", fontsize=15, fontweight="bold", color=col)

    ax.set_title(_wrap_title(title, 64), fontsize=18, fontweight="bold", loc="left", pad=16, color="#111827")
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
    end_fmt=None,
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
        ax.scatter([xs[-1]], [ys[-1]], color=color, s=48, zorder=4)
        lbl = end_fmt(ys[-1]) if end_fmt else f"{ys[-1]:.1f}%"
        ax.annotate(lbl, xy=(xs[-1], ys[-1]), xytext=(6, 0), textcoords="offset points",
                    va="center", ha="left", fontsize=15, fontweight="bold", color=color)

    ax.axhline(0, color="#6B7280", linewidth=1.0)
    ax.set_xlim(0, xmax * 1.10)
    ax.set_xlabel(x_title, fontsize=15, color="#374151", labelpad=8)
    ax.set_ylabel(y_title, fontsize=15, color="#374151", labelpad=8)
    ax.tick_params(axis="both", labelsize=15, colors="#374151")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.yaxis.grid(True, color="#E5E7EB", linewidth=0.8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=False, fontsize=15, loc="lower left", ncol=1)
    ax.set_title(_wrap_title(title, 64), fontsize=18, fontweight="bold", loc="left", pad=16, color="#111827")
    fig.text(0.01, 0.01, source_line, fontsize=15, color="#6B7280")
    fig.tight_layout(rect=[0.0, 0.04, 1.0, 0.98])
    fig.savefig(out_png, dpi=150, facecolor="white")
    plt.close(fig)


# 1. 2073191161 — 261 Fertility rates (Live World Bank API SP.DYN.TFRT.IN)
def run_fertility_rates(repo: str) -> dict:
    gid = 2073191161
    countries = [
        ("USA", "United States", "#1F77B4"),
        ("FRA", "France", "#1F3A93"),
        ("CHN", "China", "#D62728"),
        ("JPN", "Japan", "#E377C2"),
        ("ITA", "Italy", "#2CA02C"),
        ("KOR", "South Korea", "#FF7F0E"),
        ("IND", "India", "#8C564B"),
    ]
    url = (
        "https://api.worldbank.org/v2/country/USA;FRA;CHN;JPN;ITA;KOR;IND/"
        "indicator/SP.DYN.TFRT.IN?format=json&per_page=1000&date=1990:2026"
    )
    by_year: Dict[str, Dict[str, float]] = {}
    try:
        r = subprocess.run(
            ["curl", "-4", "-fsSL", "--max-time", "25", url],
            capture_output=True, text=True, check=True,
        )
        payload = json.loads(r.stdout)
        for row in payload[1] or []:
            if row.get("value") is None:
                continue
            y = str(row["date"])
            iso = row["countryiso3code"]
            by_year.setdefault(y, {})[iso] = round(float(row["value"]), 2)
    except Exception:
        if os.path.isfile(_csv_p(repo, gid)):
            _, rows = _read_csv_rows(_csv_p(repo, gid))
            for r in rows:
                y = r[0][:4]
                by_year[y] = {countries[i][0]: float(r[i + 1]) for i in range(len(countries)) if r[i + 1] != ""}

    years = sorted(y for y, d in by_year.items() if len(d) >= 5)
    dates = [f"{y}-01-01" for y in years]
    series_vals: List[List[Optional[float]]] = []
    for iso, _, _ in countries:
        series_vals.append([by_year[y].get(iso) for y in years])

    write_csv(
        _csv_p(repo, gid),
        ["date"] + [iso.lower() for iso, _, _ in countries],
        [[dates[i]] + ["" if series_vals[j][i] is None else series_vals[j][i] for j in range(len(countries))] for i in range(len(dates))],
    )

    title = "The baby bust: total fertility rate, births per woman (replacement \u2248 2.1)"
    src = f"Source: World Bank (SP.DYN.TFRT.IN, 1990\u2013{years[-1]})"
    line_objs = [
        LineSeries(
            name=name,
            dates=dates,
            values=series_vals[i],
            color=col,
            end_label_fmt=lambda v, n=name: f"{n}: {v:.2f}",
        )
        for i, (_, name, col) in enumerate(countries)
    ]
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title=_wrap_title(title, 52),
        y_title="Births per woman",
        series=line_objs,
        source_line=src,
        y_min=0.0,
        hline=2.1,
        right_pad_frac=0.22,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, series_vals, src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": dates[-1], "rows": len(dates)}


# 2. 1121141532 — 273 S&P 500 by calendar month (Live Yahoo ^GSPC, 1971-present)
def run_sp500_by_month(repo: str) -> dict:
    gid = 1121141532
    gspc = _fetch_gspc_daily_full()
    dates = sorted(gspc.keys())
    latest = dates[-1]
    month_end: Dict[str, float] = {}
    for d in dates:
        month_end[d[:7]] = gspc[d]
    months_sorted = sorted(month_end.keys())
    by_m: Dict[int, List[float]] = {m: [] for m in range(1, 13)}
    for i in range(1, len(months_sorted)):
        ym = months_sorted[i]
        prev_ym = months_sorted[i - 1]
        y = int(ym[:4])
        m = int(ym[5:7])
        if y < 1971:
            continue
        ret = (month_end[ym] / month_end[prev_ym] - 1.0) * 100.0
        by_m[m].append(ret)

    labels = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    avgs = [round(statistics.mean(by_m[m]), 2) for m in range(1, 13)]
    pos_pct = [round(100.0 * sum(1 for v in by_m[m] if v > 0) / len(by_m[m]), 2) for m in range(1, 13)]

    write_csv(
        _csv_p(repo, gid),
        ["month", "avg_monthly_return_pct", "pct_years_positive"],
        [(labels[i], avgs[i], pos_pct[i]) for i in range(12)],
    )
    end_yr = latest[:4]
    title = f"Seasonality: S&P 500 average return by calendar month and % positive, 1971\u2013{end_yr}"
    src = f"Source: Yahoo Finance ^GSPC (1971 through {latest})"
    _render_combo_chart(
        out_png=_png_p(repo, gid),
        title=title,
        categories=labels,
        bar_series=("Average monthly return (%)", avgs, "#1F77B4"),
        line_series=("% of years positive", pos_pct, "#7F7F7F"),
        left_y_title="Average return (%)",
        right_y_title="% of years positive",
        source_line=src,
        left_fmt=lambda v, _: f"{v:+.1f}%",
        right_fmt=lambda v, _: f"{v:.0f}%",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, labels, [avgs, pos_pct], src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": latest, "rows": 12}


# 3. 860374575 — 274 Missing the best days (Live Yahoo ^GSPC, trailing 20 years)
def run_sp500_missing_best_days(repo: str) -> dict:
    gid = 860374575
    gspc = _fetch_gspc_daily_full()
    dates = sorted(gspc.keys())
    latest = dates[-1]
    end_d = dt.date.fromisoformat(latest)
    start_target = dt.date(end_d.year - 20, end_d.month, min(end_d.day, 28)).isoformat()
    win_dates = [d for d in dates if d >= start_target]
    rets = [(gspc[win_dates[i]] / gspc[win_dates[i - 1]] - 1.0) for i in range(1, len(win_dates))]
    rets_sorted_desc = sorted(rets, reverse=True)

    scenarios = [
        ("Fully invested", 0),
        ("Missed 10 best days", 10),
        ("Missed 20 best days", 20),
        ("Missed 30 best days", 30),
        ("Missed 50 best days", 50),
    ]
    cats = [s[0] for s in scenarios]
    vals = []
    for _, k in scenarios:
        kept = rets_sorted_desc[k:]
        val = 10000.0
        for r in kept:
            val *= (1.0 + r)
        vals.append(round(val))

    write_csv(
        _csv_p(repo, gid),
        ["scenario", "missed_days", "ending_value_usd"],
        [(scenarios[i][0], scenarios[i][1], vals[i]) for i in range(len(scenarios))],
    )
    title = f"The cost of missing the best days: $10,000 in the S&P 500, {_fmt_mon_year(win_dates[0])} \u2013 {_fmt_mon_year(latest)} (price only)"
    src = f"Source: Yahoo Finance ^GSPC daily closes ({win_dates[0]} to {latest})"
    _render_bars(
        out_png=_png_p(repo, gid),
        title=title,
        categories=cats,
        series=[("Value of $10,000 (USD)", vals, "#1F77B4")],
        y_title="Ending value (USD)",
        source_line=src,
        x_title="Scenario",
        rotate_x=15,
        y_fmt=lambda v, _: _usd(v),
        show_bar_labels=True,
        bar_label_fmt=lambda v: _usd(v),
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title, x_title="Scenario")
    return {"key": f"{BOOK}/{gid}", "latest": latest, "rows": len(cats)}


# 4. 1959457920 — 281 $1 invested since 1928 (Canonical Damodaran CSV, log scale)
def run_one_dollar_since_1928(repo: str) -> dict:
    gid = 1959457920
    csv_path = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_path)
    try:
        factors = fetch_annual_asset_factors_since_2025()
        if factors and rows:
            base_rows = [r for r in rows if int(r[0][:4]) <= 2025]
            if base_rows and base_rows[-1][0].startswith("2025"):
                cur = [float(base_rows[-1][i]) for i in range(1, 6)]
                new_rows = list(base_rows)
                for yr in sorted(factors.keys()):
                    f = factors[yr]
                    cur = [
                        round(cur[0] * f["sp500"], 3),
                        round(cur[1] * f["t10"], 3),
                        round(cur[2] * f["tbill"], 3),
                        round(cur[3] * f["gold"], 3),
                        round(cur[4] * f["re"], 3),
                    ]
                    new_rows.append([f["date"]] + [f"{v:g}" for v in cur])
                rows = new_rows
                write_csv(csv_path, ["date", "sp500_total_return", "treasury_10y", "tbill_3m", "gold", "us_real_estate"], rows)
    except Exception:
        pass
    dates = [r[0] for r in rows]
    names_colors = [
        ("S&P 500 incl. dividends", "#1F77B4"),
        ("10-year Treasury bond", "#1F3A93"),
        ("3-month T-bill", "#7F7F7F"),
        ("Gold", "#C9A227"),
        ("US real estate (home prices)", "#8C564B"),
    ]
    svals = [[_opt_float(r[i + 1]) for r in rows] for i in range(5)]
    title = "What $1 invested at the start of 1928 became: stocks vs bonds, bills, gold and housing (nominal, log scale)"
    src = f"Source: Aswath Damodaran (NYU Stern) historical returns (1928\u2013{dates[-1][:4]})"
    _render_log_date_lines(
        out_png=_png_p(repo, gid),
        title=title,
        dates=dates,
        series=[(names_colors[i][0], svals[i], names_colors[i][1]) for i in range(5)],
        y_title="Value of $1 (log scale)",
        source_line=src,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, svals, src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": dates[-1], "rows": len(dates)}


# 5. 370876757 — 282 S&P annual returns spread (Canonical Damodaran CSV)
def run_sp500_annual_spread(repo: str) -> dict:
    gid = 370876757
    csv_path = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_path)
    cats = [r[0] for r in rows]
    vals = [float(r[1]) for r in rows]
    end_yr = 2025
    try:
        factors = fetch_annual_asset_factors_since_2025()
        cur_yr = dt.date.today().year
        if factors:
            completed = [yr for yr in sorted(factors) if yr < cur_yr]
            expected_total = 98 + len(completed)
            if completed and int(sum(vals)) < expected_total:
                edges = [(-100, -40), (-40, -30), (-30, -20), (-20, -10), (-10, 0), (0, 10), (10, 20), (20, 30), (30, 40), (40, 50), (50, 1000)]
                already = int(sum(vals)) - 98
                for yr in completed[already:]:
                    pct = (factors[yr]["sp500"] - 1.0) * 100.0
                    for idx_b, (lo, hi) in enumerate(edges):
                        if lo <= pct < hi:
                            vals[idx_b] += 1
                            break
                write_csv(csv_path, ["return_bucket", "num_years"], [[c, f"{v:.0f}"] for c, v in zip(cats, vals)])
            if completed:
                end_yr = completed[-1]
    except Exception:
        pass
    title = f"How often stocks return X% in a year: S&P 500 annual total returns, 1928\u2013{end_yr}"
    src = f"Source: Aswath Damodaran (NYU Stern) S&P 500 annual total returns (1928\u2013{end_yr})"
    _render_bars(
        out_png=_png_p(repo, gid),
        title=title,
        categories=cats,
        series=[(f"Number of years, 1928\u2013{end_yr}", vals, "#1F77B4")],
        y_title="Number of years",
        source_line=src,
        x_title="Annual total return",
        rotate_x=30,
        y_fmt=lambda v, _: f"{v:.0f}",
        show_bar_labels=True,
        bar_label_fmt=lambda v: f"{v:.0f}",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title, x_title="Annual total return")
    return {"key": f"{BOOK}/{gid}", "latest": f"{end_yr}-12-31", "rows": len(cats)}


# 6. 88726790 — 284 Bitcoin bear markets (Live Yahoo BTC-USD daily)
def run_btc_bear_markets(repo: str) -> dict:
    gid = 88726790
    btc = _fetch_btc_daily_full()
    latest = max(btc.keys())
    cycles = [
        ("2017-12-16", "#7F7F7F", 2.2),
        ("2021-11-08", "#1F77B4", 2.4),
        ("2025-10-06", "#F7931A", 3.2),
    ]
    max_days = max(400, (dt.date.fromisoformat(latest) - dt.date.fromisoformat("2025-10-06")).days)
    days = list(range(0, max_days + 1))
    series_vals: List[List[Optional[float]]] = []
    series_names: List[str] = []
    for peak_iso, _, _ in cycles:
        peak_d = dt.date.fromisoformat(peak_iso)
        peak_px = btc[peak_iso]
        lbl = f"From {peak_d.strftime('%b %-d %Y')} peak (" + _usd(peak_px) + ")"
        series_names.append(lbl)
        vals: List[Optional[float]] = []
        for k in days:
            d_iso = (peak_d + dt.timedelta(days=k)).isoformat()
            px = btc.get(d_iso)
            if px is None:
                vals.append(None)
            else:
                vals.append(round((px / peak_px - 1.0) * 100.0, 2))
        series_vals.append(vals)

    write_csv(
        _csv_p(repo, gid),
        ["days_since_peak", "cycle_2017_pct", "cycle_2021_pct", "cycle_2025_pct"],
        [[days[i], "" if series_vals[0][i] is None else series_vals[0][i],
          "" if series_vals[1][i] is None else series_vals[1][i],
          "" if series_vals[2][i] is None else series_vals[2][i]] for i in range(len(days))],
    )
    title = "Bitcoin bear markets compared: decline from each cycle peak, by days since the peak"
    src = f"Source: Yahoo Finance BTC-USD daily closes (through {latest})"
    _render_numeric_x_lines(
        out_png=_png_p(repo, gid),
        title=title,
        x_vals=days,
        series=[(series_names[i], series_vals[i], cycles[i][1], cycles[i][2]) for i in range(3)],
        x_title="Days since peak",
        y_title="% below cycle peak (daily close)",
        source_line=src,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(
        repo, gid, [str(d) for d in days], series_vals, src,
        title=title, series_names=series_names, x_title="Days since peak",
    )
    return {"key": f"{BOOK}/{gid}", "latest": latest, "rows": len(days)}


# 7. 496113047 — 296 Stocks vs bonds, 10-yr (Canonical Damodaran CSV)
def run_stocks_vs_bonds_10yr(repo: str) -> dict:
    gid = 496113047
    csv_path = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_path)
    try:
        _, p_rows = _read_csv_rows(_csv_p(repo, 1959457920))
        by_yr = {int(r[0][:4]): (float(r[1]), float(r[2])) for r in p_rows if r and r[1] and r[2]}
        existing = {int(r[0]): float(r[1]) for r in rows if r}
        changed = False
        for yr in sorted(by_yr.keys()):
            if yr >= 2026 and (yr - 10) in by_yr:
                sp_now, tb_now = by_yr[yr]
                sp_10, tb_10 = by_yr[yr - 10]
                if sp_10 > 0 and tb_10 > 0:
                    sp_cagr = ((sp_now / sp_10) ** 0.1 - 1.0) * 100.0
                    tb_cagr = ((tb_now / tb_10) ** 0.1 - 1.0) * 100.0
                    spread = round(sp_cagr - tb_cagr, 2)
                    if existing.get(yr) != spread:
                        existing[yr] = spread
                        changed = True
        if changed:
            rows = [[str(y), f"{existing[y]:.2f}"] for y in sorted(existing)]
            write_csv(csv_path, ["year", "sp500_minus_tbond_10y_pp"], rows)
    except Exception:
        pass
    years = [r[0] for r in rows]
    dates = [f"{y}-12-31" for y in years]
    vals = [float(r[1]) for r in rows]
    title = f"Do stocks always beat bonds? Rolling 10-year return of the S&P 500 minus Treasuries, {years[0]}\u2013{years[-1]}"
    src = f"Source: Aswath Damodaran (NYU Stern) annual returns ({years[0]}\u2013{years[-1]})"
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title=_wrap_title(title, 52),
        y_title="Percentage points per year",
        series=[LineSeries("S&P 500 minus 10-yr Treasury", dates, vals, "#1F77B4", end_label_fmt=lambda v: f"{v:+.1f} pp")],
        source_line=src,
        y_min=None,
        hline=0.0,
        right_pad_frac=0.14,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, years, [vals], src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": dates[-1], "rows": len(years)}


# 8. 1097159598 — 300 Real returns by decade (Canonical Damodaran/CPI/BTC CSV)
def run_real_returns_by_decade(repo: str) -> dict:
    gid = 1097159598
    csv_path = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_path)
    latest_date = "2025-12-31"
    try:
        factors = fetch_annual_asset_factors_since_2025()
        if factors and rows and rows[-1][0].startswith("2020"):
            base_cagr = [10.59, -4.37, 14.58, 45.99]
            cum = [(1.0 + r / 100.0) ** 6.0 for r in base_cagr]
            total_yrs = 6.0
            last_yr = 2025
            for yr in sorted(factors):
                f = factors[yr]
                cpi = f["cpi"] if f["cpi"] > 0 else 1.0
                cum[0] *= f["sp500"] / cpi
                cum[1] *= f["t10"] / cpi
                cum[2] *= f["gold"] / cpi
                cum[3] *= f["btc"] / cpi
                total_yrs += f["frac"]
                last_yr = yr
                latest_date = f["date"]
            new_cagr = [round((c ** (1.0 / total_yrs) - 1.0) * 100.0, 2) for c in cum]
            lbl = f"2020\u2013{str(last_yr)[2:]}"
            rows[-1] = [lbl] + [f"{v:.2f}" for v in new_cagr]
            write_csv(csv_path, ["decade", "sp500_real_pct", "treasury_10y_real_pct", "gold_real_pct", "btc_real_pct"], rows)
    except Exception:
        pass
    cats = [r[0] for r in rows]
    specs = [
        ("Stocks (S&P 500)", "#1F77B4"),
        ("10-year Treasuries", "#1F3A93"),
        ("Gold", "#C9A227"),
        ("Bitcoin", "#F7931A"),
    ]
    svals = [[_opt_float(r[i + 1]) for r in rows] for i in range(4)]
    title = "Real (after-inflation) annualized returns by decade: stocks, bonds, gold & Bitcoin"
    src = "Source: Aswath Damodaran (NYU Stern), BLS CPI-U"
    _render_bars(
        out_png=_png_p(repo, gid),
        title=title,
        categories=cats,
        series=[(specs[i][0], svals[i], specs[i][1]) for i in range(4)],
        y_title="Real return, % per year",
        source_line=src,
        rotate_x=20,
        y_fmt=lambda v, _: f"{v:.0f}%",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, svals, src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": latest_date, "rows": len(cats)}


# 9. 239048982 — 301 Tesla regulatory credits (Canonical Tesla SEC 10-Q/10-K CSV)
def run_tsla_reg_credits(repo: str) -> dict:
    gid = 239048982
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    dates = [r[0] for r in rows]
    vals = [float(r[1]) for r in rows]
    title = f"Tesla's regulatory-credit revenue is drying up: USD m per quarter, {_fmt_q_label(dates[0])}\u2013{_fmt_q_label(dates[-1])}"
    src = f"Source: Tesla SEC 10-Q / 10-K filings (through {_fmt_q_label(dates[-1])})"
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title=_wrap_title(title, 52),
        y_title="USD m per quarter",
        series=[LineSeries("Regulatory credits", dates, vals, "#CC0000", end_label_fmt=lambda v: _usd(v, ",.0f", "M"))],
        source_line=src,
        y_min=0.0,
        y_tick_formatter=lambda v, _: _usd(v, ",.0f", "M"),
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, [vals], src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": dates[-1], "rows": len(dates)}


# 10. 406126240 — 303 Tesla R&D intensity (Live SEC EDGAR XBRL CIK 0001318605)
def run_tsla_rd_intensity(repo: str) -> dict:
    gid = 406126240
    sec = _fetch_tsla_xbrl()
    usgaap = sec["facts"]["us-gaap"]
    rd = _extract_xbrl_quarterly_flows(usgaap, ["ResearchAndDevelopmentExpense"])
    rev = _extract_xbrl_quarterly_flows(usgaap, ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues"])
    q_dates = sorted(set(rd) & set(rev))
    dates: List[str] = []
    vals: List[float] = []
    for i in range(3, len(q_dates)):
        d = q_dates[i]
        if d < "2017-12-31":
            continue
        r4 = sum(rd[q_dates[j]] for j in range(i - 3, i + 1))
        v4 = sum(rev[q_dates[j]] for j in range(i - 3, i + 1))
        dates.append(d)
        vals.append(round(r4 / v4 * 100.0, 2))

    write_csv(
        _csv_p(repo, gid),
        ["quarter_end", "rd_pct_revenue_ttm"],
        [(dates[i], vals[i]) for i in range(len(dates))],
    )
    title = "Tesla R&D spending as a share of revenue, trailing four quarters"
    src = f"Source: SEC EDGAR XBRL (Tesla 10-Q/10-K, through {_fmt_q_label(dates[-1])})"
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title=_wrap_title(title, 52),
        y_title="% of revenue",
        series=[LineSeries("R&D % of revenue (TTM)", dates, vals, "#CC0000", end_label_fmt=lambda v: f"{v:.2f}%")],
        source_line=src,
        y_min=0.0,
        y_tick_formatter=lambda v, _: f"{v:.0f}%",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, [vals], src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": dates[-1], "rows": len(dates)}


# 11. 1522447490 — 306 Tesla auto vs energy margin (Canonical Tesla SEC 10-Q/10-K CSV)
def run_tsla_auto_vs_energy_margin(repo: str) -> dict:
    gid = 1522447490
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    dates = [r[0] for r in rows]
    auto_m = [float(r[1]) for r in rows]
    energy_m = [float(r[2]) for r in rows]
    title = "Tesla gross margin by segment: automotive vs energy generation & storage"
    src = f"Source: Tesla SEC 10-Q / 10-K filings (through {_fmt_q_label(dates[-1])})"
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title=_wrap_title(title, 52),
        y_title="Gross margin (%)",
        series=[
            LineSeries("Automotive", dates, auto_m, "#CC0000", end_label_fmt=lambda v: f"Auto: {v:.1f}%"),
            LineSeries("Energy", dates, energy_m, "#2CA02C", end_label_fmt=lambda v: f"Energy: {v:.1f}%"),
        ],
        source_line=src,
        y_min=None,
        hline=0.0,
        y_tick_formatter=lambda v, _: f"{v:.0f}%",
        right_pad_frac=0.18,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, [auto_m, energy_m], src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": dates[-1], "rows": len(dates)}


# 13. 1715540423 — 312 Tesla inventory days (Live SEC EDGAR XBRL CIK 0001318605)
def run_tsla_inventory_days(repo: str) -> dict:
    gid = 1715540423
    sec = _fetch_tsla_xbrl()
    usgaap = sec["facts"]["us-gaap"]
    cor = _extract_xbrl_quarterly_flows(usgaap, ["CostOfRevenue"])
    inv = _extract_xbrl_instant(usgaap, ["InventoryNet"])
    q_dates = sorted(set(cor) & set(inv))
    dates: List[str] = []
    vals: List[float] = []
    for i in range(3, len(q_dates)):
        d = q_dates[i]
        if d < "2017-12-31":
            continue
        c4 = sum(cor[q_dates[j]] for j in range(i - 3, i + 1))
        dates.append(d)
        vals.append(round(inv[d] / c4 * 365.0, 2))

    write_csv(
        _csv_p(repo, gid),
        ["quarter_end", "inventory_days_ttm"],
        [(dates[i], vals[i]) for i in range(len(dates))],
    )
    title = "Tesla inventory days: inventory \u00f7 trailing four-quarter cost of revenue \u00d7 365"
    src = f"Source: SEC EDGAR XBRL (Tesla 10-Q/10-K, through {_fmt_q_label(dates[-1])})"
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title=_wrap_title(title, 52),
        y_title="Days of cost of revenue",
        series=[LineSeries("Inventory days", dates, vals, "#CC0000", end_label_fmt=lambda v: f"{v:.1f}d")],
        source_line=src,
        y_min=0.0,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, [vals], src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": dates[-1], "rows": len(dates)}


# 14. 884128402 — 313 Starlink subscribers (Canonical SpaceX S-1 / filing CSV)
def run_starlink_subscribers(repo: str) -> dict:
    gid = 884128402
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    dates = [r[0] for r in rows]
    vals = [float(r[1]) for r in rows]
    title = f"Starlink subscribers (millions): {vals[0]:.1f}m at end-2023, {vals[-1]:.1f}m by {_fmt_mon_year(dates[-1])}"
    src = f"Source: SpaceX filings / investor disclosures (through {_fmt_mon_year(dates[-1])})"
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title=_wrap_title(title, 52),
        y_title="Subscribers (millions)",
        series=[LineSeries("Starlink subscribers", dates, vals, "#1F77B4", end_label_fmt=lambda v: f"{v:.1f}M")],
        source_line=src,
        y_min=0.0,
        y_tick_formatter=lambda v, _: f"{v:.0f}M",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, [vals], src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": dates[-1], "rows": len(dates)}


# 15. 1763497571 — 314 Starlink ARPU (Canonical SpaceX S-1 / filing CSV)
def run_starlink_arpu(repo: str) -> dict:
    gid = 1763497571
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    vals = [float(r[1]) for r in rows]
    title = "Starlink revenue per subscriber (ARPU, USD per month) keeps falling"
    src = f"Source: SpaceX filings / investor disclosures (through {cats[-1]})"
    _render_bars(
        out_png=_png_p(repo, gid),
        title=title,
        categories=cats,
        series=[("Starlink subscriber ARPU (USD/mo)", vals, "#1F77B4")],
        y_title="USD per subscriber per month",
        source_line=src,
        y_fmt=lambda v, _: _usd(v),
        show_bar_labels=True,
        bar_label_fmt=lambda v: _usd(v),
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": "2026-09-30", "rows": len(cats)}


# 16. 399190070 — 315 SpaceX revenue by segment (Canonical SpaceX S-1 / filing CSV)
def run_spacex_rev_by_segment(repo: str) -> dict:
    gid = 399190070
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    svals = [[float(r[i + 1]) for r in rows] for i in range(3)]
    specs = [
        ("Space (USD bn)", "#1F3A93"),
        ("Connectivity / Starlink (USD bn)", "#1F77B4"),
        ("AI / xAI, X (USD bn)", "#000000"),
    ]
    title = "SpaceX revenue by segment (USD bn): Starlink is the business"
    src = f"Source: SpaceX filings / investor disclosures ({cats[0]}\u2013{cats[-1]})"
    _render_bars(
        out_png=_png_p(repo, gid),
        title=title,
        categories=cats,
        series=[(specs[i][0], svals[i], specs[i][1]) for i in range(3)],
        y_title="USD bn",
        source_line=src,
        y_fmt=lambda v, _: _usd(v, ".0f", "B"),
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, svals, src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": "2026-09-30", "rows": len(cats)}


# 17. 501922147 — 316 SpaceX capex by segment (Canonical SpaceX S-1 / filing CSV, stacked)
def run_spacex_capex_by_segment(repo: str) -> dict:
    gid = 501922147
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    svals = [[float(r[i + 1]) for r in rows] for i in range(3)]
    specs = [
        ("Space capex (USD bn)", "#1F3A93"),
        ("Connectivity / Starlink capex (USD bn)", "#1F77B4"),
        ("AI / xAI, X capex (USD bn)", "#000000"),
    ]
    title = "SpaceX capex by segment (USD bn): the AI build-out dwarfs rockets and Starlink"
    src = f"Source: SpaceX filings / investor disclosures ({cats[0]}\u2013{cats[-1]})"
    _render_bars(
        out_png=_png_p(repo, gid),
        title=title,
        categories=cats,
        series=[(specs[i][0], svals[i], specs[i][1]) for i in range(3)],
        y_title="USD bn",
        source_line=src,
        stacked=True,
        y_fmt=lambda v, _: _usd(v, ".0f", "B"),
        show_bar_labels=True,
        bar_label_fmt=lambda v: _usd(v, ".1f", "B"),
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, svals, src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": "2026-09-30", "rows": len(cats)}


# 18. 906159148 — 317 SpaceX segment profits (Canonical SpaceX S-1 / filing CSV)
def run_spacex_segment_profits(repo: str) -> dict:
    gid = 906159148
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    svals = [[float(r[i + 1]) for r in rows] for i in range(3)]
    specs = [
        ("Space (USD bn)", "#1F3A93"),
        ("Connectivity / Starlink (USD bn)", "#1F77B4"),
        ("AI / xAI, X (USD bn)", "#000000"),
    ]
    title = "SpaceX operating income by segment (USD bn): Starlink profits vs AI and rocket losses"
    src = f"Source: SpaceX filings / investor disclosures ({cats[0]}\u2013{cats[-1]})"
    _render_bars(
        out_png=_png_p(repo, gid),
        title=title,
        categories=cats,
        series=[(specs[i][0], svals[i], specs[i][1]) for i in range(3)],
        y_title="USD bn (negative = loss)",
        source_line=src,
        y_fmt=lambda v, _: ("-$" + f"{abs(v):.0f}B") if v < 0 else (("+$" + f"{v:.0f}B") if v > 0 else "$0B"),
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, svals, src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": "2026-09-30", "rows": len(cats)}


# 19. 467293370 — 319 SpaceX free cash flow (Canonical SpaceX S-1 / filing CSV)
def run_spacex_fcf(repo: str) -> dict:
    gid = 467293370
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    vals = [float(r[1]) for r in rows]
    title = "SpaceX free cash flow (operating cash flow minus capex, USD bn)"
    src = f"Source: SpaceX filings / investor disclosures ({cats[0]}\u2013{cats[-1]})"
    _render_bars(
        out_png=_png_p(repo, gid),
        title=title,
        categories=cats,
        series=[("Free cash flow (USD bn)", vals, "#1F3A93")],
        y_title="USD bn (negative = cash burn)",
        source_line=src,
        y_fmt=lambda v, _: ("-$" + f"{abs(v):.0f}B") if v < 0 else (("+$" + f"{v:.0f}B") if v > 0 else "$0B"),
        show_bar_labels=True,
        bar_label_fmt=lambda v: ("-$" + f"{abs(v):.1f}B") if v < 0 else (("+$" + f"{v:.1f}B") if v > 0 else "$0.0B"),
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": "2026-09-30", "rows": len(cats)}


# 20. 1214530761 — 320 SpaceX R&D by segment (Canonical SpaceX S-1 / filing CSV, stacked)
def run_spacex_rd_by_segment(repo: str) -> dict:
    gid = 1214530761
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    svals = [[float(r[i + 1]) for r in rows] for i in range(3)]
    specs = [
        ("Space R&D (USD bn)", "#1F3A93"),
        ("Connectivity / Starlink R&D (USD bn)", "#1F77B4"),
        ("AI / xAI, X R&D (USD bn)", "#000000"),
    ]
    title = "SpaceX R&D spending by segment (USD bn): Starship vs Starlink vs AI"
    src = f"Source: SpaceX filings / investor disclosures ({cats[0]}\u2013{cats[-1]})"
    _render_bars(
        out_png=_png_p(repo, gid),
        title=title,
        categories=cats,
        series=[(specs[i][0], svals[i], specs[i][1]) for i in range(3)],
        y_title="USD bn",
        source_line=src,
        stacked=True,
        y_fmt=lambda v, _: _usd(v, ".0f", "B"),
        show_bar_labels=True,
        bar_label_fmt=lambda v: _usd(v, ".1f", "B"),
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, svals, src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": "2026-09-30", "rows": len(cats)}


# 21. 917876394 — 342 S&P 500 P/E (Canonical Shiller 1950-Nov 2026 CSV + Live Yahoo ^GSPC scaled latest)
def run_sp500_pe_vs_cape(repo: str) -> dict:
    gid = 917876394
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    base_rows = [r for r in rows if r[0] <= "2026-11-20"]
    dates = [r[0] for r in base_rows]
    pe_vals = [_opt_float(r[1]) for r in base_rows]
    cape_vals = [_opt_float(r[2]) for r in base_rows]

    anchor_date = dates[-1]
    anchor_pe = pe_vals[-1]
    anchor_cape = cape_vals[-1]
    try:
        gspc = _fetch_gspc_daily_full()
        latest_d = max(gspc.keys())
        anchor_keys = [k for k in gspc.keys() if k <= anchor_date]
        if latest_d > anchor_date and anchor_keys and anchor_pe and anchor_cape:
            ratio = gspc[latest_d] / gspc[max(anchor_keys)]
            dates.append(latest_d)
            pe_vals.append(round(anchor_pe * ratio, 2))
            cape_vals.append(round(anchor_cape * ratio, 2))
            write_csv(
                _csv_p(repo, gid),
                ["date", "trailing_pe", "shiller_cape"],
                [[dates[i], "" if pe_vals[i] is None else pe_vals[i], "" if cape_vals[i] is None else cape_vals[i]] for i in range(len(dates))],
            )
    except Exception:
        pass

    title = "S&P 500 P/E: trailing vs Shiller CAPE"
    src = f"Source: Robert Shiller (Yale) + Yahoo Finance ^GSPC price-scaled latest ({dates[-1]})"
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title=_wrap_title(title, 52),
        y_title="Price / Earnings (x)",
        series=[
            LineSeries("Trailing P/E", dates, pe_vals, "#4F81BD", end_label_fmt=lambda v: f"Trailing: {v:.1f}x"),
            LineSeries("Shiller CAPE", dates, cape_vals, "#C0504D", end_label_fmt=lambda v: f"CAPE: {v:.1f}x"),
        ],
        source_line=src,
        y_min=0.0,
        right_pad_frac=0.18,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, [pe_vals, cape_vals], src, title=title, x_title="")
    return {"key": f"{BOOK}/{gid}", "latest": dates[-1], "rows": len(dates)}


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    runners = [
        run_fertility_rates,
        run_sp500_by_month,
        run_sp500_missing_best_days,
        run_one_dollar_since_1928,
        run_sp500_annual_spread,
        run_btc_bear_markets,
        run_stocks_vs_bonds_10yr,
        run_real_returns_by_decade,
        run_tsla_reg_credits,
        run_tsla_rd_intensity,
        run_tsla_auto_vs_energy_margin,
        run_tsla_inventory_days,
        run_starlink_subscribers,
        run_starlink_arpu,
        run_spacex_rev_by_segment,
        run_spacex_capex_by_segment,
        run_spacex_segment_profits,
        run_spacex_fcf,
        run_spacex_rd_by_segment,
        run_sp500_pe_vs_cape,
    ]
    out: List[dict] = []
    for fn in runners:
        out.append(fn(repo))
    return out


if __name__ == "__main__":
    print(json.dumps(run_all(REPO_DEFAULT), indent=2))
