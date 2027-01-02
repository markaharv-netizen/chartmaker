#!/usr/bin/env python3
"""Wave 4 Batch 4 native Python chart generators: first 26 live-metric bot2 tabs.

bot2 (bot experiments 2):
  1.  1497466824  1 BTC midterm year               Live Yahoo Finance BTC-USD (2018, 2022, 2026) + canonical 2014 CSV
  2.  560255331   2 MSTR BTC buys & sales          Canonical SEC 8-K weekly buys/sales CSV
  3.  1095486377  3 MSTR capital raised            Canonical Strategy 10-Q/10-K quarterly capital CSV
  4.  1172553519  4 MSTR preferred stack           Canonical weekly preferred stock stated-amount CSV
  5.  49428948    5 MSTR USD reserve vs dividends  Canonical weekly USD reserve & dividend obligation CSV
  6.  1690294676  6 MSTR vs ASST leverage          Hybrid: canonical weekly history + Live Yahoo BTC-USD & btctop100.json
  7.  1268488619  7 MSTR preferred yields          Live Yahoo Finance (STRF/STRC/STRK/STRD/SATA/SATS) + Strive dividends + FRED IPv4 (BAMLH0A0HYM2EY)
  8.  847213730   8 MSTR BTC cost by year          Hybrid: canonical yearly cost CSV + Live Yahoo BTC-USD close
  9.  1132545646  10 MSTR convertibles table       Hybrid table PNG: canonical notes CSV + Live Yahoo MSTR price
  10. 557289630   14 MSTR quarterly BTC gains      Canonical Strategy 10-Q/10-K quarterly BTC P&L CSV
  11. 591025300   15 Metaplanet BTC holdings       Canonical TSE disclosure CSV (+ btctop100.json check)
  12. 757276361   16 Strategy vs other corp BTC    Hybrid: canonical quarterly CSV + Live btctop100.json latest bar
  13. 751548644   24 Texas robotaxi fleets         Canonical TX DMV AV registry CSV
  14. 1601417155  25 Cybercab registrations        Canonical TX DMV Cybercab timeline CSV
  15. 1936535169  26 Tesla FSD subscriptions       Canonical Tesla quarterly FSD disclosures CSV
  16. 1670158709  27 Robotaxi coverage table       Canonical Tesla Robotaxi metro coverage table PNG
  17. 1379690938  29 BTC on exchanges              Live Coin Metrics Community API (SplyExNtv / SplyCur)
  18. 1543869427  30 Who holds bitcoin             Hybrid: canonical history + Live Coin Metrics SplyExNtv & btctop100.json
  19. 758746387   31 BTC active addresses          Live Coin Metrics Community API (AdrActCnt yearly average)
  20. 1082237727  32 BTC address distribution      Canonical BitInfoCharts wallet-tier table PNG
  21. 1017772069  33 BTC on-chain scoreboard       Live Coin Metrics Community API (now vs 1y & 4y ago) table PNG
  22. 617854800   37 Waymo paid rides per week     Canonical Waymo/Alphabet disclosures CSV
  23. 746117712   41 Starship flight test history  Canonical Starship Flights 1-14 table PNG
  25. 184640583   51 Ford Model e loss per EV      Canonical Ford 10-Q/earnings Model e EBIT/vehicle CSV
  26. 1291311485  52 Market cap per car sold vs legacy  Hybrid table PNG: canonical 2025 sales CSV + Live Yahoo & FX prices
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import re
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
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np

from native_charts.live_fetchers import (
    fetch_mstr_quarterly_btc_pnl,
    fetch_strategy_btc_transactions,
    fetch_strategy_credit_risk,
)
from native_charts.pipeline import (
    LineSeries,
    build_thumbnail,
    fetch_fred_csv,
    render_minimalist_line_chart,
    write_csv,
)

BOOK = "bot2"

_YAHOO_CACHE: Dict[Tuple[str, int], Dict[str, float]] = {}
_CM_CACHE: Optional[List[dict]] = None
_FRED_HY_CACHE: Optional[Dict[str, float]] = None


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


def _fmt_date_short(d_str: str) -> str:
    d = dt.datetime.strptime(d_str, "%Y-%m-%d")
    return f"{d.strftime('%b')} {d.day} {d.year}"


def _fetch_yahoo_period(symbol: str, start_unix: int) -> Dict[str, float]:
    key = (symbol, start_unix)
    if key in _YAHOO_CACHE:
        return _YAHOO_CACHE[key]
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
    out: Dict[str, float] = {}
    for t, c in zip(ts, closes):
        if c is None:
            continue
        d = dt.datetime.fromtimestamp(int(t), tz=dt.timezone.utc).strftime("%Y-%m-%d")
        out[d] = float(c)
    _YAHOO_CACHE[key] = out
    return out


def _fetch_btc_daily() -> Dict[str, float]:
    return _fetch_yahoo_period("BTC-USD", 1513728000)


def _fetch_fred_hy() -> Dict[str, float]:
    global _FRED_HY_CACHE
    if _FRED_HY_CACHE is None:
        _FRED_HY_CACHE = fetch_fred_csv("BAMLH0A0HYM2EY")
    return _FRED_HY_CACHE


def _fetch_coinmetrics_btc() -> List[dict]:
    global _CM_CACHE
    if _CM_CACHE is not None:
        return _CM_CACHE
    url = (
        "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"
        "?assets=btc&metrics=AdrActCnt,AdrBalCnt,FeeTotNtv,SplyCur,SplyExNtv"
        "&start_time=2015-01-01&page_size=10000"
    )
    r = subprocess.run(
        ["curl", "-4", "-sSL", "--max-time", "40", url],
        capture_output=True,
        text=True,
        check=True,
    )
    jd = json.loads(r.stdout)
    _CM_CACHE = jd.get("data") or []
    return _CM_CACHE


def _load_btctop100(repo: str) -> dict:
    p = os.path.join(repo, "btctop100.json")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _latest_on_or_before(series: Dict[str, float], d_str: str) -> Optional[float]:
    keys = [k for k in series.keys() if k <= d_str]
    return series[max(keys)] if keys else None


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


def _wrap_title(title: str, width: int = 58) -> str:
    return "\n".join(textwrap.wrap(title, width=width))


def _style_ax(ax: plt.Axes) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color("#9CA3AF")
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.grid(axis="x", visible=False)
    ax.set_axisbelow(True)
    ax.tick_params(axis="both", labelsize=15, colors="#374151", length=0, pad=8)
    ax.tick_params(axis="x", length=4, color="#9CA3AF")


def _render_bar_chart(
    out_png: str,
    title: str,
    y_title: str,
    categories: Sequence[str],
    series_list: Sequence[Tuple[str, Sequence[Optional[float]], str]],
    source_line: str,
    stacked: bool = False,
    y_formatter=None,
    y_min: Optional[float] = 0.0,
    y_max: Optional[float] = None,
    bar_label_fmt=None,
    x_tick_step: int = 1,
    x_rot: int = 0,
    legend: bool = False,
    hline: Optional[Tuple[float, str, str]] = None,
) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    n = len(categories)
    x = np.arange(n)

    if stacked:
        pos_bot = np.zeros(n)
        neg_bot = np.zeros(n)
        for name, vals, col in series_list:
            arr = np.array([0.0 if v is None else float(v) for v in vals])
            pos = np.where(arr >= 0, arr, 0.0)
            neg = np.where(arr < 0, arr, 0.0)
            if np.any(pos > 0):
                ax.bar(x, pos, bottom=pos_bot, color=col, width=0.68, label=name, zorder=3)
                pos_bot += pos
            if np.any(neg < 0):
                ax.bar(x, neg, bottom=neg_bot, color=col, width=0.68, label=name if not np.any(pos > 0) else None, zorder=3)
                neg_bot += neg
        if bar_label_fmt is not None:
            for i in range(n):
                tot = pos_bot[i] + neg_bot[i]
                if tot != 0:
                    y_pos = pos_bot[i] if pos_bot[i] > 0 else neg_bot[i]
                    va = "bottom" if y_pos >= 0 else "top"
                    off = 5 if y_pos >= 0 else -6
                    ax.annotate(
                        bar_label_fmt(tot),
                        xy=(x[i], y_pos),
                        xytext=(0, off),
                        textcoords="offset points",
                        ha="center",
                        va=va,
                        fontsize=15,
                        fontweight="bold",
                        color="#111827",
                    )
    else:
        name, vals, col = series_list[0]
        arr = np.array([0.0 if v is None else float(v) for v in vals])
        ax.bar(x, arr, color=col, width=0.65, label=name, zorder=3)
        if bar_label_fmt is not None:
            for i, v in enumerate(vals):
                if v is None:
                    continue
                lbl = bar_label_fmt(v)
                if not lbl:
                    continue
                va = "bottom" if v >= 0 else "top"
                off = 5 if v >= 0 else -6
                ax.annotate(
                    lbl,
                    xy=(x[i], v),
                    xytext=(0, off),
                    textcoords="offset points",
                    ha="center",
                    va=va,
                    fontsize=15,
                    fontweight="bold",
                    color="#111827",
                )

    if hline is not None:
        hval, hlbl, hcol = hline
        ax.axhline(hval, color=hcol, linewidth=2.4, linestyle="--", zorder=4)
        if hlbl:
            ax.annotate(
                hlbl,
                xy=(n - 0.5, hval),
                xytext=(0, 8),
                textcoords="offset points",
                ha="right",
                va="bottom",
                fontsize=15,
                fontweight="bold",
                color=hcol,
                zorder=5,
            )

    _style_ax(ax)
    wrapped = _wrap_title(title, 58)
    ax.set_title(wrapped, loc="left", fontsize=20, fontweight="bold", color="#111827", pad=18)
    ax.set_ylabel(y_title, fontsize=16, color="#374151", labelpad=12)
    if y_formatter is not None:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(y_formatter))
    if y_min is not None or y_max is not None:
        lo, hi = ax.get_ylim()
        ax.set_ylim(y_min if y_min is not None else lo, y_max if y_max is not None else hi * 1.12)

    tick_idx = list(range(0, n, max(1, x_tick_step)))
    if (n - 1) not in tick_idx:
        tick_idx.append(n - 1)
    ax.set_xticks(tick_idx)
    ax.set_xticklabels([categories[i] for i in tick_idx], fontsize=15, rotation=x_rot, ha="center" if x_rot == 90 else ("right" if x_rot else "center"))

    if legend and len(series_list) > 1:
        ax.legend(frameon=False, fontsize=15, loc="upper left", ncol=min(len(series_list), 3))

    if source_line:
        fig.text(0.06, 0.025, source_line, fontsize=15, color="#6B7280", ha="left", va="bottom")
    top = 0.84 if "\n" in wrapped else 0.88
    bot = 0.21 if x_rot else 0.15
    fig.subplots_adjust(left=0.125, right=0.96, top=top, bottom=bot)
    fig.savefig(out_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


def _render_stacked_area(
    out_png: str,
    title: str,
    y_title: str,
    dates: Sequence[str],
    series_list: Sequence[Tuple[str, Sequence[float], str]],
    source_line: str,
    y_formatter=None,
    y_max: Optional[float] = None,
) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    xs = [dt.datetime.strptime(d, "%Y-%m-%d") for d in dates]
    ys = [np.array([float(v) for v in vals]) for _, vals, _ in series_list]
    cols = [c for _, _, c in series_list]
    labels = [n for n, _, _ in series_list]
    ax.stackplot(xs, ys, labels=labels, colors=cols, alpha=0.88, zorder=3)

    total_last = sum(y[-1] for y in ys)
    ax.scatter([xs[-1]], [total_last], color="#111827", s=50, zorder=5)
    ax.annotate(
        f"${total_last:.1f}B",
        xy=(xs[-1], total_last),
        xytext=(10, 0),
        textcoords="offset points",
        va="center",
        ha="left",
        fontsize=15,
        fontweight="bold",
        color="#111827",
    )

    _style_ax(ax)
    wrapped = _wrap_title(title, 58)
    ax.set_title(wrapped, loc="left", fontsize=20, fontweight="bold", color="#111827", pad=18)
    ax.set_ylabel(y_title, fontsize=16, color="#374151", labelpad=12)
    if y_formatter is not None:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(y_formatter))
    ax.set_ylim(0, y_max if y_max is not None else total_last * 1.25)
    span_days = max(1, (xs[-1] - xs[0]).days)
    ax.set_xlim(xs[0] - dt.timedelta(days=5), xs[-1] + dt.timedelta(days=int(span_days * 0.14)))
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.legend(frameon=False, fontsize=15, loc="upper left", ncol=2)

    fig.text(0.06, 0.025, source_line, fontsize=15, color="#6B7280", ha="left", va="bottom")
    top = 0.84 if "\n" in wrapped else 0.88
    fig.subplots_adjust(left=0.12, right=0.96, top=top, bottom=0.15)
    fig.savefig(out_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


def _render_table_png(
    out_png: str,
    title: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    source_line: str,
    col_widths: Optional[Sequence[float]] = None,
    col_aligns: Optional[Sequence[str]] = None,
    has_total_row: bool = False,
    figsize: Tuple[float, float] = (12.8, 7.2),
    font_size: int = 15,
    header_font_size: int = 15,
    title_wrap: int = 62,
) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=figsize, dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    ax.axis("off")

    n_cols = len(headers)
    if col_widths is None:
        col_widths = [1.0 / n_cols] * n_cols
    else:
        tot_w = sum(col_widths)
        col_widths = [w / tot_w for w in col_widths]

    if col_aligns is None:
        col_aligns = ["left"] + ["center"] * (n_cols - 1)

    wrapped_title = _wrap_title(title, title_wrap)
    title_lines = wrapped_title.count("\n") + 1
    top_y = 0.94
    table_top = top_y - (0.065 * title_lines + 0.03)
    table_bot = 0.11
    table_left = 0.05
    table_width = 0.90

    fig.text(
        table_left,
        top_y,
        wrapped_title,
        fontsize=20,
        fontweight="bold",
        color="#111827",
        ha="left",
        va="top",
    )

    tbl_ax = fig.add_axes([table_left, table_bot, table_width, table_top - table_bot])
    tbl_ax.axis("off")

    tbl = tbl_ax.table(
        cellText=rows,
        colLabels=headers,
        colWidths=col_widths,
        loc="center",
        bbox=[0.0, 0.0, 1.0, 1.0],
    )
    tbl.auto_set_font_size(False)

    n_rows = len(rows)
    header_h = 1.35 / (n_rows + 1.35)
    body_h = (1.0 - header_h) / max(1, n_rows)

    for (r, c), cell in tbl.get_celld().items():
        cell.set_edgecolor("#E5E7EB")
        cell.set_linewidth(0.8)
        align = col_aligns[c]
        cell.get_text().set_ha(align)
        cell.PAD = 0.06
        if r == 0:
            cell.set_facecolor("#4C1D95")
            cell.set_edgecolor("#5B21B6")
            cell.set_height(header_h)
            cell.get_text().set_color("#FFFFFF")
            cell.get_text().set_fontweight("bold")
            cell.get_text().set_fontsize(header_font_size)
        else:
            cell.set_height(body_h)
            is_total = has_total_row and (r == n_rows)
            if is_total:
                cell.set_facecolor("#FDE6C4")
                cell.get_text().set_fontweight("bold")
            else:
                cell.set_facecolor("#FFFFFF" if r % 2 == 1 else "#F5F3FF")
            cell.get_text().set_color("#111827")
            cell.get_text().set_fontsize(font_size)

    fig.text(
        table_left,
        table_bot - 0.035,
        source_line,
        fontsize=15,
        color="#6B7280",
        ha="left",
        va="top",
    )
    fig.savefig(out_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


# ---------------------------------------------------------------------------
# 1. 1497466824 — 1 BTC midterm year (LIVE Yahoo BTC-USD + canonical 2014)
# ---------------------------------------------------------------------------
def build_btc_midterm_year(repo: str) -> dict:
    gid = 1497466824
    csv_p = _csv_p(repo, gid)
    _, old_rows = _read_csv_rows(csv_p)
    col_2014 = [_opt_float(r[2]) for r in old_rows[:365]]
    while len(col_2014) < 365:
        col_2014.append(None)

    btc = _fetch_btc_daily()

    def _year_indexed(year: int) -> List[Optional[float]]:
        prev_end = _latest_on_or_before(btc, f"{year - 1}-12-31")
        if prev_end is None:
            return [None] * 365
        out: List[Optional[float]] = []
        d0 = dt.date(year, 1, 1)
        last_v = 100.0
        today = dt.date.today()
        for day_i in range(365):
            d = d0 + dt.timedelta(days=day_i)
            if d > today:
                out.append(None)
                continue
            ds = d.strftime("%Y-%m-%d")
            if ds in btc:
                last_v = round(btc[ds] / prev_end * 100.0, 2)
                out.append(last_v)
            else:
                out.append(last_v)
        return out

    col_2026 = _year_indexed(2026)
    col_2018 = _year_indexed(2018)
    col_2022 = _year_indexed(2022)
    cats = [f"{i + 1}.0" for i in range(365)]

    rows_out = [
        [
            cats[i],
            "" if col_2026[i] is None else col_2026[i],
            "" if col_2014[i] is None else col_2014[i],
            "" if col_2018[i] is None else col_2018[i],
            "" if col_2022[i] is None else col_2022[i],
        ]
        for i in range(365)
    ]
    write_csv(csv_p, ["day_of_year", "btc_2026_idx", "btc_2014_idx", "btc_2018_idx", "btc_2022_idx"], rows_out)

    os.makedirs(os.path.dirname(_png_p(repo, gid)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    xs = np.arange(1, 366)
    specs = [
        ("2014", col_2014, "#2CA02C", 2.0),
        ("2018", col_2018, "#F7931A", 2.0),
        ("2022", col_2022, "#1D4ED8", 2.0),
        ("2026", col_2026, "#111827", 3.2),
    ]
    ends = []
    for lbl, vals, col, lw in specs:
        pts = [(x, v) for x, v in zip(xs, vals) if v is not None]
        if not pts:
            continue
        px, py = zip(*pts)
        ax.plot(px, py, color=col, linewidth=lw, zorder=4 if lbl == "2026" else 3)
        ax.scatter([px[-1]], [py[-1]], color=col, s=54, zorder=5)
        ends.append([px[-1], py[-1], f"{lbl}: {py[-1]:.0f}", col])

    ax.axhline(100.0, color="#9CA3AF", linewidth=1.2, linestyle="--", zorder=2)
    _style_ax(ax)
    title = "Bitcoin in midterm years (prior year-end close = 100)"
    ax.set_title(title, loc="left", fontsize=20, fontweight="bold", color="#111827", pad=18)
    ax.set_ylabel("Prior year-end close = 100", fontsize=16, color="#374151", labelpad=12)
    ax.set_xlabel("Day of year", fontsize=15, color="#374151", labelpad=8)
    ax.set_xlim(1, 415)
    ax.set_ylim(0, 155)
    ax.set_xticks([1, 60, 121, 182, 244, 305, 365])
    ax.set_xticklabels(["Jan 1", "Mar 1", "May 1", "Jul 1", "Sep 1", "Nov 1", "Dec 31"], fontsize=15)

    ends.sort(key=lambda p: p[1])
    placed = []
    for xe, ye, txt, col in ends:
        yp = ye
        if placed and yp - placed[-1] < 9.0:
            yp = placed[-1] + 9.0
        placed.append(yp)
        ax.annotate(txt, xy=(xe, yp), xytext=(8, 0), textcoords="offset points", va="center", ha="left", fontsize=15, fontweight="bold", color=col)

    last_2026 = [v for v in col_2026 if v is not None][-1]
    src = f"Source: Yahoo Finance (BTC-USD through {max(btc.keys())}); 2014 canonical history"
    fig.text(0.06, 0.025, src, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.11, right=0.96, top=0.88, bottom=0.15)
    fig.savefig(_png_p(repo, gid), dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [col_2026, col_2014, col_2018, col_2022], src, title=title, x_title="Day of year")
    return {"gid": gid, "tab": "1 BTC midterm year", "mode": "live", "latest": f"2026={last_2026:.1f}"}


# ---------------------------------------------------------------------------
# 2. 560255331 — 2 MSTR BTC buys & sales (canonical SEC 8-K CSV)
# ---------------------------------------------------------------------------
def build_mstr_btc_buys_sales(repo: str) -> dict:
    gid = 560255331
    csv_path = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_path)
    by_date = {r[0]: (r[1], r[2]) for r in rows if r}
    try:
        txs = fetch_strategy_btc_transactions(limit=100)
        if txs:
            max_existing = max(by_date.keys())
            changed = False
            for t in txs:
                d = str(t.get("date") or "")[:10]
                amt = t.get("btc_acquired")
                if not d or amt is None or d <= max_existing:
                    continue
                k_val = round(float(amt) / 1000.0, 3)
                if k_val >= 0:
                    by_date[d] = (f"{k_val:g}", "")
                else:
                    by_date[d] = ("", f"{k_val:g}")
                changed = True
            if changed:
                out_rows = [[d, by_date[d][0], by_date[d][1]] for d in sorted(by_date)]
                write_csv(csv_path, ["week_date", "btc_bought_k", "btc_sold_k"], out_rows)
                rows = out_rows
    except Exception:
        pass
    cats = [r[0] for r in rows]
    buys = [_opt_float(r[1]) for r in rows]
    sells = [_opt_float(r[2]) for r in rows]
    tot_sold = abs(sum(v for v in sells if v is not None)) * 1000.0
    title = f"Strategy's weekly bitcoin buys vs sales ({cats[0][:7]}–{cats[-1][:7]}): {tot_sold:,.0f} BTC sold"
    src = "Source: Strategy SEC Form 8-K filings (weekly bitcoin purchase/sale disclosures)"
    _render_bar_chart(
        _png_p(repo, gid),
        title,
        "Thousand BTC bought or sold",
        cats,
        [("BTC bought (k)", buys, "#F7931A"), ("BTC sold (k)", sells, "#8B5CF6")],
        src,
        stacked=True,
        y_min=-10.0,
        y_max=40.0,
        x_tick_step=12,
        x_rot=30,
        legend=True,
        hline=(0.0, "", "#9CA3AF"),
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [buys, sells], src, title=title)
    return {"gid": gid, "tab": "2 MSTR BTC buys & sales", "mode": "canonical", "rows": len(cats)}


# ---------------------------------------------------------------------------
# 3. 1095486377 — 3 MSTR capital raised (canonical quarterly 10-Q/10-K CSV)
# ---------------------------------------------------------------------------
def build_mstr_capital_raised(repo: str) -> dict:
    gid = 1095486377
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    s1 = [_opt_float(r[1]) or 0.0 for r in rows]
    s2 = [_opt_float(r[2]) or 0.0 for r in rows]
    s3 = [_opt_float(r[3]) or 0.0 for r in rows]
    s4 = [_opt_float(r[4]) or 0.0 for r in rows]
    tot = sum(s1) + sum(s2) + sum(s3) + sum(s4)
    pct_common = sum(s1) / tot * 100.0 if tot else 0.0
    title = f"How Strategy raised ${tot:.1f}B since 2024: {pct_common:.0f}% from new MSTR shares ({cats[0]}–{cats[-1]})"
    src = "Source: Strategy SEC 10-Q / 10-K & 8-K filings"
    _render_bar_chart(
        _png_p(repo, gid),
        title,
        "USD billions raised per quarter",
        cats,
        [
            ("MSTR common", s1, "#8B5CF6"),
            ("Preferred stock", s2, "#1F77B4"),
            ("Convertible notes", s3, "#7F7F7F"),
            ("Bitcoin sold", s4, "#F7931A"),
        ],
        src,
        stacked=True,
        y_formatter=lambda v, _: f"${v:.0f}B",
        y_min=0.0,
        y_max=21.0,
        bar_label_fmt=lambda v: f"${v:.1f}B" if v >= 0.5 else "",
        x_tick_step=1,
        x_rot=30,
        legend=True,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [s1, s2, s3, s4], src, title=title)
    return {"gid": gid, "tab": "3 MSTR capital raised", "mode": "canonical", "rows": len(cats)}


# ---------------------------------------------------------------------------
# 4. 1172553519 — 4 MSTR preferred stack (canonical weekly stated-amount CSV)
# ---------------------------------------------------------------------------
def build_mstr_preferred_stack(repo: str) -> dict:
    gid = 1172553519
    csv_path = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_path)
    try:
        cr = fetch_strategy_credit_risk()
        if cr:
            fdate = str(cr["filing_reported_date"])
            inst_map = {str(it.get("name") or "").upper(): float(it.get("notional_mUSD") or 0.0) / 1000.0 for it in (cr.get("instruments") or []) if it.get("type") == "preferred"}
            if fdate >= rows[-1][0] and inst_map.get("STRC", 0) > 0:
                new_row = [
                    fdate,
                    f"{inst_map.get('STRF', 0.0):.3f}",
                    f"{inst_map.get('STRC', 0.0):.3f}",
                    f"{inst_map.get('STRE', 0.0):.3f}",
                    f"{inst_map.get('STRK', 0.0):.3f}",
                    f"{inst_map.get('STRD', 0.0):.3f}",
                ]
                by_d = {r[0]: r for r in rows}
                by_d[fdate] = new_row
                rows = [by_d[d] for d in sorted(by_d)]
                write_csv(csv_path, ["week_date", "strf_bn", "strc_bn", "stre_bn", "strk_bn", "strd_bn"], rows)
    except Exception:
        pass
    cats = [r[0] for r in rows]
    s_strf = [_opt_float(r[1]) or 0.0 for r in rows]
    s_strc = [_opt_float(r[2]) or 0.0 for r in rows]
    s_stre = [_opt_float(r[3]) or 0.0 for r in rows]
    s_strk = [_opt_float(r[4]) or 0.0 for r in rows]
    s_strd = [_opt_float(r[5]) or 0.0 for r in rows]
    totals = [a + b + c + d + e for a, b, c, d, e in zip(s_strf, s_strc, s_stre, s_strk, s_strd)]
    peak = max(totals)
    latest = totals[-1]
    title = f"Strategy's preferred stock ({cats[0][:7]}–{cats[-1][:7]}): ${peak:.1f}B peak, ${latest:.1f}B current"
    src = "Source: Strategy SEC 8-K filings & strategy.com/preferreds (stated amount, USD billions)"
    _render_stacked_area(
        _png_p(repo, gid),
        title,
        "Outstanding, USD billions",
        cats,
        [
            ("STRF (10%)", s_strf, "#8B5CF6"),
            ("STRC (variable)", s_strc, "#F7931A"),
            ("STRE (10%, EUR)", s_stre, "#2CA02C"),
            ("STRK (8%)", s_strk, "#1F77B4"),
            ("STRD (10%)", s_strd, "#7F7F7F"),
        ],
        src,
        y_formatter=lambda v, _: f"${v:.0f}B",
        y_max=17.0,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [s_strf, s_strc, s_stre, s_strk, s_strd], src, title=title)
    return {"gid": gid, "tab": "4 MSTR preferred stack", "mode": "canonical", "latest": f"${latest:.2f}B"}


# ---------------------------------------------------------------------------
# 5. 49428948 — 5 MSTR USD reserve vs dividends (canonical weekly CSV)
# ---------------------------------------------------------------------------
def build_mstr_usd_reserve_vs_dividends(repo: str) -> dict:
    gid = 49428948
    csv_path = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_path)
    try:
        cr = fetch_strategy_credit_risk()
        if cr and cr.get("usd_reserve_mUSD") is not None:
            fdate = str(cr["filing_reported_date"])
            res_v = round(float(cr["usd_reserve_mUSD"]))
            div_v = round(float(cr["total_cum_int_div_mUSD"]))
            if fdate >= rows[-1][0] and 0 < res_v < 50000 and 100 < div_v < 10000:
                by_d = {r[0]: r for r in rows}
                by_d[fdate] = [fdate, str(res_v), str(div_v)]
                rows = [by_d[d] for d in sorted(by_d)]
                write_csv(csv_path, ["week_date", "usd_reserve_m", "annual_div_interest_m"], rows)
    except Exception:
        pass
    cats = [r[0] for r in rows]
    res_m = [_opt_float(r[1]) for r in rows]
    div_m = [_opt_float(r[2]) for r in rows]
    months = (res_m[-1] / (div_m[-1] / 12.0)) if (res_m[-1] and div_m[-1]) else 0.0
    title = f"Strategy USD reserve covers {months:.0f} mo of dividends"
    src = "Source: Strategy SEC 8-K filings & strategy.com"
    render_minimalist_line_chart(
        _png_p(repo, gid),
        title,
        "USD millions",
        [
            LineSeries("USD Reserve", cats, res_m, color="#8B5CF6", end_label_fmt=lambda v: f"Reserve: ${v:,.0f}M"),
            LineSeries("Annual div + interest", cats, div_m, color="#F7931A", end_label_fmt=lambda v: f"Annual cost: ${v:,.0f}M"),
        ],
        src,
        y_tick_formatter=lambda v, _: f"${v:,.0f}M",
        y_min=0.0,
        y_max=max(v for v in res_m if v is not None) * 1.18,
        right_pad_frac=0.26,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [res_m, div_m], src, title=title)
    return {"gid": gid, "tab": "5 MSTR USD reserve vs dividends", "mode": "canonical", "latest": f"{months:.1f} mo"}


# ---------------------------------------------------------------------------
# 6. 1690294676 — 6 MSTR vs ASST leverage (Hybrid LIVE: canonical + Yahoo BTC-USD & btctop100)
# ---------------------------------------------------------------------------
def build_mstr_vs_asst_leverage(repo: str) -> dict:
    gid = 1690294676
    csv_p = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_p)
    cats = [r[0] for r in rows]
    mstr_lev = [_opt_float(r[1]) for r in rows]
    asst_lev = [_opt_float(r[2]) for r in rows]

    btc = _fetch_btc_daily()
    b100 = _load_btctop100(repo)
    comps = b100.get("companies") or []
    mstr_btc = next((c["btc"] for c in comps if c.get("ticker") == "MSTR"), 855000)
    asst_btc = next((c["btc"] for c in comps if c.get("ticker") == "ASST"), 44350)

    MSTR_OBLIG_USD = 18_421_000_000.0
    ASST_OBLIG_USD = 2_141_000_000.0

    base_end = "2026-12-11"
    keep = [(c, m, a) for c, m, a in zip(cats, mstr_lev, asst_lev) if c <= base_end]
    cats = [x[0] for x in keep]
    mstr_lev = [x[1] for x in keep]
    asst_lev = [x[2] for x in keep]

    last_btc_date = max(btc.keys())
    cur = dt.date.fromisoformat(base_end) + dt.timedelta(days=7)
    end_d = dt.date.fromisoformat(last_btc_date)
    ext_dates = []
    while cur <= end_d:
        ext_dates.append(cur.isoformat())
        cur += dt.timedelta(days=7)
    if not ext_dates or ext_dates[-1] < last_btc_date:
        ext_dates.append(last_btc_date)

    for ds in ext_dates:
        px = _latest_on_or_before(btc, ds)
        if not px:
            continue
        cats.append(ds)
        mstr_lev.append(round(MSTR_OBLIG_USD / (mstr_btc * px) * 100.0, 2))
        asst_lev.append(round(ASST_OBLIG_USD / (asst_btc * px) * 100.0, 2))

    write_csv(
        csv_p,
        ["week_date", "mstr_leverage_pct", "asst_leverage_pct"],
        [[c, "" if m is None else m, "" if a is None else a] for c, m, a in zip(cats, mstr_lev, asst_lev)],
    )

    title = f"Strategy ({mstr_lev[-1]:.0f}%) vs Strive ({asst_lev[-1]:.0f}%) BTC leverage"
    src = f"Source: SEC 8-K/10-Q filings, btctop100.json & Yahoo Finance BTC-USD (through {cats[-1]})"
    ymax = max([v for v in (mstr_lev + asst_lev) if v is not None]) * 1.15
    render_minimalist_line_chart(
        _png_p(repo, gid),
        title,
        "Debt + preferred ÷ BTC value (%)",
        [
            LineSeries("Strategy", cats, mstr_lev, color="#F7931A", end_label_fmt=lambda v: f"Strategy: {v:.1f}%"),
            LineSeries("Strive", cats, asst_lev, color="#1565C0", end_label_fmt=lambda v: f"Strive: {v:.1f}%"),
        ],
        src,
        y_tick_formatter=lambda v, _: f"{v:.0f}%",
        y_min=0.0,
        y_max=ymax,
        right_pad_frac=0.22,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [mstr_lev, asst_lev], src, title=title)
    return {"gid": gid, "tab": "6 MSTR vs ASST leverage", "mode": "hybrid_live", "latest": f"MSTR {mstr_lev[-1]}%, ASST {asst_lev[-1]}%"}


# ---------------------------------------------------------------------------
_STRIVE_RATES_URL = "https://strive.com/api/treasury"


def _strive_rate_on(rates: Dict[str, Dict[str, float]], ticker: str, day: str) -> Optional[float]:
    return _latest_on_or_before(rates.get(ticker, {}), day)


def _fetch_strive_preferred(repo: str, cats: Sequence[str]):
    """Strive preferred current yields: annual dividend per share / closing price."""
    path = os.path.join(repo, "data", "charts", BOOK, "1268488619_strive_rates.csv")
    _, rows = _read_csv_rows(path)
    rates: Dict[str, Dict[str, float]] = {"SATA": {}, "SATS": {}}
    sources: Dict[Tuple[str, str], str] = {}
    for ticker, day, annual, source in rows:
        rates[ticker][day] = float(annual)
        sources[(ticker, day)] = source

    # The CSV records SEC-verified effective dates. Strive's issuer feed supplies
    # later changes to the variable SATA dividend.
    try:
        r = subprocess.run(
            ["curl", "-4", "-fsSL", "--max-time", "25", "-H", "User-Agent: Mozilla/5.0", _STRIVE_RATES_URL],
            capture_output=True, text=True, check=True,
        )
        feed = json.loads(r.stdout)["treasury"]["sataDividends"]
        observations: Dict[str, float] = {}
        paid = sorted(feed.get("paid") or [], key=lambda p: p["payment_date"])
        previous_month = None
        for p in paid:
            day = dt.date.fromisoformat(p["payment_date"]).isoformat()
            month = day[:7]
            effective = day
            # Daily SATA dividends accrue in monthly periods; the first business
            # day of a month can fall after the 1st.
            if day >= "2026-07-01" and previous_month is not None and previous_month != month:
                effective = month + "-01"
            previous_month = month
            observations[effective] = float(p["rate"])
        current = feed.get("current") or {}
        if current.get("month") and current.get("rate") is not None:
            day = dt.date.fromisoformat(current["month"] + "-01").isoformat()
            observations[day] = float(current["rate"])
        validated = []
        for day, rate in sorted(observations.items()):
            if not (0 < rate < 1):
                raise ValueError(f"Invalid Strive dividend rate: {rate}")
            validated.append((day, round(rate * 100.0, 4)))
        for day, annual in validated:
            # Preserve the SEC-verified historical schedule through its initial
            # coverage; only apply observations from the latest recorded period onward.
            if day >= "2027-01-01" and abs((_strive_rate_on(rates, "SATA", day) or 0) - annual) > 0.0001:
                rates["SATA"][day] = annual
                sources[("SATA", day)] = _STRIVE_RATES_URL
    except (subprocess.SubprocessError, ValueError, KeyError, TypeError) as e:
        print(f"[wave4_batch4] Strive dividend feed unavailable; using saved dividend rates: {e}", file=sys.stderr)

    result = {}
    prices_by_ticker = {}
    for ticker in ("SATA", "SATS"):
        first = min(rates[ticker])
        start = int(dt.datetime.strptime(first, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())
        now = int(time.time()) + 86400
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?period1={start}&period2={now}&interval=1d"
        r = subprocess.run(
            ["curl", "-4", "-fsSL", "--max-time", "25", "-H", "User-Agent: Mozilla/5.0", url],
            capture_output=True, text=True, check=True,
        )
        res = json.loads(r.stdout)["chart"]["result"][0]
        issuer = str(res["meta"].get("longName") or "")
        if res["meta"].get("symbol") != ticker or not issuer.lower().startswith("strive"):
            raise ValueError(f"{ticker} is not identified as a Strive preferred stock: {issuer!r}")
        prices = {}
        for t, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"]):
            day = dt.datetime.fromtimestamp(int(t), tz=dt.timezone.utc).strftime("%Y-%m-%d")
            if c is not None and float(c) > 0 and day >= first:
                prices[day] = float(c)
        if not prices:
            raise ValueError(f"No closing prices for {ticker}")
        prices_by_ticker[ticker] = prices
        vals: List[Optional[float]] = []
        for day in cats:
            price = _latest_on_or_before(prices, day)
            annual = _strive_rate_on(rates, ticker, day)
            vals.append(round(annual / price * 100.0, 2) if price and annual is not None else None)
        result[ticker] = vals

    write_csv(
        path,
        ["ticker", "effective_date", "annual_dividend_usd", "source"],
        [
            [ticker, day, f"{annual:.2f}", sources[(ticker, day)]]
            for ticker in ("SATA", "SATS")
            for day, annual in sorted(rates[ticker].items())
        ],
    )
    return result["SATA"], result["SATS"]


# 7. 1268488619 — 7 MSTR preferred yields (LIVE Yahoo STRF/STRC/STRK/STRD/SATA/SATS + Strive dividends + FRED HY)
# ---------------------------------------------------------------------------
def build_mstr_preferred_yields(repo: str) -> dict:
    gid = 1268488619
    csv_p = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_p)

    base_end = "2026-12-11"
    keep = [r for r in rows if r[0] <= base_end]
    cats = [r[0] for r in keep]
    s_strf = [_opt_float(r[1]) for r in keep]
    s_strc = [_opt_float(r[2]) for r in keep]
    s_strk = [_opt_float(r[3]) for r in keep]
    s_strd = [_opt_float(r[4]) for r in keep]
    s_hy = [_opt_float(r[5]) for r in keep]

    start_unix = 1796083200
    p_strf = _fetch_yahoo_period("STRF", start_unix)
    p_strc = _fetch_yahoo_period("STRC", start_unix)
    p_strk = _fetch_yahoo_period("STRK", start_unix)
    p_strd = _fetch_yahoo_period("STRD", start_unix)
    hy = _fetch_fred_hy()

    last_d = max(p_strf.keys())
    cur = dt.date.fromisoformat(base_end) + dt.timedelta(days=7)
    end_d = dt.date.fromisoformat(last_d)
    ext_dates = []
    while cur <= end_d:
        ext_dates.append(cur.isoformat())
        cur += dt.timedelta(days=7)
    if not ext_dates or ext_dates[-1] < last_d:
        ext_dates.append(last_d)

    for ds in ext_dates:
        pf = _latest_on_or_before(p_strf, ds)
        pc = _latest_on_or_before(p_strc, ds)
        pk = _latest_on_or_before(p_strk, ds)
        pd = _latest_on_or_before(p_strd, ds)
        phy = _latest_on_or_before(hy, ds)
        cats.append(ds)
        s_strf.append(round(10.0 / pf * 100.0, 2) if pf else None)
        s_strc.append(round(12.0 / pc * 100.0, 2) if pc else None)
        s_strk.append(round(8.0 / pk * 100.0, 2) if pk else None)
        s_strd.append(round(10.0 / pd * 100.0, 2) if pd else None)
        s_hy.append(round(phy, 2) if phy is not None else None)

    s_sata, s_sats = _fetch_strive_preferred(repo, cats)

    write_csv(
        csv_p,
        ["week_date", "strf_yield_pct", "strc_yield_pct", "strk_yield_pct", "strd_yield_pct", "us_hy_yield_pct", "sata_yield_pct", "sats_yield_pct"],
        [
            [c, "" if a is None else a, "" if b is None else b, "" if k is None else k, "" if d is None else d, "" if h is None else h, "" if sa is None else sa, "" if ss is None else ss]
            for c, a, b, k, d, h, sa, ss in zip(cats, s_strf, s_strc, s_strk, s_strd, s_hy, s_sata, s_sats)
        ],
    )

    latest_vals = [v for v in (s_strf[-1], s_strc[-1], s_strk[-1], s_strd[-1]) if v is not None]
    lo_y, hi_y = min(latest_vals), max(latest_vals)
    title = "Strategy preferred yields"
    src = ""  # Source footer removed at Mark's request (2027-01-01).
    render_minimalist_line_chart(
        _png_p(repo, gid),
        title,
        "Current yield (%)",
        [
            LineSeries("STRF", cats, s_strf, color="#8B5CF6", end_label_fmt=lambda v: f"STRF: {v:.1f}%"),
            LineSeries("STRC", cats, s_strc, color="#F7931A", end_label_fmt=lambda v: f"STRC: {v:.1f}%"),
            LineSeries("STRK", cats, s_strk, color="#1F77B4", end_label_fmt=lambda v: f"STRK: {v:.1f}%"),
            LineSeries("STRD", cats, s_strd, color="#7F7F7F", end_label_fmt=lambda v: f"STRD: {v:.1f}%"),
            LineSeries("SATA", cats, s_sata, color="#059669", end_label_fmt=lambda v: f"SATA: {v:.1f}%"),
            LineSeries("SATS", cats, s_sats, color="#DC2626", end_label_fmt=lambda v: f"SATS: {v:.1f}%"),
            LineSeries("US High Yield", cats, s_hy, color="#111827", linestyle="--", end_label_fmt=lambda v: f"US HY: {v:.1f}%"),
        ],
        src,
        y_tick_formatter=lambda v, _: f"{v:.0f}%",
        y_min=0.0,
        y_max=max([v for v in (s_strf + s_strc + s_strd + s_strk + s_sata + s_sats + s_hy) if v is not None]) * 1.15,
        right_pad_frac=0.22,
        trim_footer=True,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    json_p = _json_p(repo, gid)
    all_vals = [s_strf, s_strc, s_strk, s_strd, s_sata, s_sats, s_hy]
    y_max = max(v for vals in all_vals for v in vals if v is not None) * 1.15
    if os.path.isfile(json_p):
        with open(json_p, encoding="utf-8") as fh:
            doc = json.load(fh)
        old = {series["name"]: series for series in doc["series"]}
        definitions = [
            ("STRF current yield (%)", "#8B5CF6"),
            ("STRC current yield (%)", "#F7931A"),
            ("STRK current yield (%)", "#1F77B4"),
            ("STRD current yield (%)", "#7F7F7F"),
            ("SATA current yield (%)", "#059669"),
            ("SATS current yield (%)", "#DC2626"),
            ("US high-yield bonds, effective yield (%)", "#000000"),
        ]
        doc["series"] = [
            old.get(name) or {"name": name, "type": "line", "axis": "left", "color": color,
                              "labels": False, "smooth": False, "step": False, "data": []}
            for name, color in definitions
        ]
        previous_max = doc["y"][0].get("max") or 0
        doc["y"][0]["max"] = max(float(previous_max), float(int((y_max + 4.999) // 5) * 5))
        with open(json_p, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)
            fh.write("\n")
    _update_existing_json(repo, gid, cats, all_vals, src, title=title)
    return {"gid": gid, "tab": "7 MSTR preferred yields", "mode": "live", "latest": f"{lo_y:.1f}-{hi_y:.1f}% vs HY {s_hy[-1]:.1f}%"}


# ---------------------------------------------------------------------------
# 8. 847213730 — 8 MSTR BTC cost by year (Hybrid LIVE: canonical cost + Yahoo BTC-USD)
# ---------------------------------------------------------------------------
def build_mstr_btc_cost_by_year(repo: str) -> dict:
    gid = 847213730
    csv_p = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_p)
    cats = [r[0] for r in rows]
    avg_k = [_opt_float(r[1]) or 0.0 for r in rows]

    btc = _fetch_btc_daily()
    last_d = max(btc.keys())
    btc_k = round(btc[last_d] / 1000.0, 4)
    ref_line = [btc_k] * len(cats)
    write_csv(csv_p, ["year", "avg_price_paid_k", "btc_ref_price_k"], [[c, a, r] for c, a, r in zip(cats, avg_k, ref_line)])

    avg_2025 = avg_k[cats.index("2025")] if "2025" in cats else avg_k[-2]
    diff_pct = (btc_k / avg_2025 - 1.0) * 100.0
    status = f"{abs(diff_pct):.0f}% underwater" if diff_pct < 0 else f"+{diff_pct:.0f}% above cost"
    title = f"What Strategy paid for its bitcoin, by year: 2025's ${avg_2025 * 1000:,.0f} avg is {status}"
    src = f"Source: Strategy SEC 8-K filings & Yahoo Finance BTC-USD (${btc[last_d]:,.0f} on {_fmt_date_short(last_d)})"
    _render_bar_chart(
        _png_p(repo, gid),
        title,
        "USD thousands per bitcoin",
        cats,
        [("Avg price paid ($K)", avg_k, "#F7931A")],
        src,
        stacked=False,
        y_formatter=lambda v, _: f"${v:.0f}K",
        y_min=0.0,
        y_max=max(max(avg_k), btc_k) * 1.18,
        bar_label_fmt=lambda v: f"${v:.1f}K",
        hline=(btc_k, f"BTC: ${btc_k:.1f}K ({_fmt_date_short(last_d)})", "#8B5CF6"),
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(
        repo,
        gid,
        cats,
        [avg_k, ref_line],
        src,
        title=title,
        series_names=["Avg price paid per BTC (USD thousands)", f"BTC price, {_fmt_date_short(last_d)} close (USD thousands)"],
    )
    return {"gid": gid, "tab": "8 MSTR BTC cost by year", "mode": "hybrid_live", "latest": f"BTC=${btc[last_d]:,.0f}"}


# ---------------------------------------------------------------------------
# 9. 1132545646 — 10 MSTR convertibles table (Hybrid LIVE table PNG: canonical + Yahoo MSTR)
# ---------------------------------------------------------------------------
def build_mstr_convertibles_table(repo: str) -> dict:
    gid = 1132545646
    csv_p = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_p)

    mstr = _fetch_yahoo_period("MSTR", 1796083200)
    last_d = max(mstr.keys())
    mstr_px = mstr[last_d]

    tbl_rows = []
    tot_prin = 0.0
    itm_names = []
    for r in rows:
        notes, issued, prin, coup, put_d, mat_d, conv = r[0], r[1], float(r[2]), float(r[3]), r[4], r[5], float(r[6])
        tot_prin += prin
        rise_pct = (conv / mstr_px - 1.0) * 100.0
        if rise_pct <= 0:
            itm_names.append(notes.replace(" notes", ""))
        tbl_rows.append([
            notes,
            issued,
            f"{prin:,.1f}",
            f"{coup:.3f}",
            put_d,
            mat_d,
            f"{conv:,.2f}",
            f"{rise_pct:+.1f}%",
        ])
    tbl_rows.append(["Total", "", f"{tot_prin:,.1f}", "", "", "", "", ""])

    if not itm_names:
        itm_phrase = "none are in the money"
    elif len(itm_names) == 1:
        itm_phrase = f"only the {itm_names[0]} is in the money"
    else:
        itm_phrase = f"{len(itm_names)} of {len(rows)} are in the money"

    title = f"Strategy's ${tot_prin / 1000.0:.1f}B of convertible notes: {itm_phrase} (MSTR ${mstr_px:.2f}, {_fmt_date_short(last_d)})"
    src = f"Source: strategy.com/debt, Strategy 10-Q & Yahoo Finance MSTR ({_fmt_date_short(last_d)}); negative = in the money"
    _render_table_png(
        _png_p(repo, gid),
        title,
        ["Notes", "Issued", "Principal,\nUSD m", "Coupon\n(%)", "Holders can\nsell back", "Maturity", "Conv.\nprice ($)", "MSTR rise\nneeded"],
        tbl_rows,
        src,
        col_widths=[1.45, 1.05, 1.15, 0.95, 1.4, 1.4, 1.1, 1.15],
        col_aligns=["left", "center", "right", "center", "center", "center", "right", "right"],
        has_total_row=True,
        figsize=(13.6, 6.8),
        font_size=15,
        header_font_size=15,
        title_wrap=64,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    return {"gid": gid, "tab": "10 MSTR convertibles table", "mode": "hybrid_live", "latest": f"MSTR=${mstr_px:.2f}"}


# ---------------------------------------------------------------------------
# 10. 557289630 — 14 MSTR quarterly BTC gains (canonical 10-Q CSV)
# ---------------------------------------------------------------------------
def build_mstr_quarterly_btc_gains(repo: str) -> dict:
    gid = 557289630
    csv_path = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_path)
    try:
        pnl = fetch_mstr_quarterly_btc_pnl()
        if pnl:
            def _qk(q: str) -> Tuple[int, int]:
                p = q.split()
                return (int(p[1]), int(p[0][1:]))
            by_q = {r[0]: r for r in rows}
            last_k = _qk(rows[-1][0])
            changed = False
            for q, val_bn in sorted(pnl.items(), key=lambda kv: _qk(kv[0])):
                if _qk(q) > last_k and -100.0 <= val_bn <= 100.0:
                    by_q[q] = [q, f"{val_bn:g}", ""] if val_bn >= 0 else [q, "", f"{val_bn:g}"]
                    changed = True
            if changed:
                rows = [by_q[q] for q in sorted(by_q, key=_qk)]
                write_csv(csv_path, ["quarter", "gain_bn", "loss_bn"], rows)
    except Exception:
        pass
    cats = [r[0] for r in rows]
    gains = [_opt_float(r[1]) for r in rows]
    losses = [_opt_float(r[2]) for r in rows]
    latest_v = (gains[-1] or 0.0) + (losses[-1] or 0.0)
    title = f"Strategy's bitcoin profit/loss by quarter ({cats[0]}–{cats[-1]}): {latest_v:+.1f}B in {cats[-1]}"
    src = "Source: Strategy SEC 10-Q / 10-K filings (fair-value bitcoin unrealized/realized P&L)"
    _render_bar_chart(
        _png_p(repo, gid),
        title,
        "USD billions",
        cats,
        [("Gain ($B)", gains, "#F7931A"), ("Loss ($B)", losses, "#8B5CF6")],
        src,
        stacked=True,
        y_formatter=lambda v, _: f"${v:+.0f}B" if v != 0 else "$0",
        y_min=-22.0,
        y_max=25.0,
        bar_label_fmt=lambda v: f"${v:+.1f}B",
        legend=True,
        hline=(0.0, "", "#9CA3AF"),
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [gains, losses], src, title=title)
    return {"gid": gid, "tab": "14 MSTR quarterly BTC gains", "mode": "canonical", "rows": len(cats)}


# ---------------------------------------------------------------------------
# 11. 591025300 — 15 Metaplanet BTC holdings (canonical CSV + btctop100 check)
# ---------------------------------------------------------------------------
def build_metaplanet_btc_holdings(repo: str) -> dict:
    gid = 591025300
    csv_p = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_p)
    cats = [r[0] for r in rows]
    vals = [_opt_float(r[1]) or 0.0 for r in rows]

    b100 = _load_btctop100(repo)
    meta = next((c for c in (b100.get("companies") or []) if "metaplanet" in c.get("name", "").lower()), None)
    if meta and meta.get("btc") and int(meta["btc"]) != int(round(vals[-1])):
        cats.append(_fmt_date_short(meta["asOf"]) if meta.get("asOf") else "Latest")
        vals.append(float(meta["btc"]))
        write_csv(csv_p, ["date_label", "btc_held"], [[c, int(round(v))] for c, v in zip(cats, vals)])

    title = f"Metaplanet's bitcoin stack: {vals[0]:,.0f} → {vals[-1]:,.0f} BTC since {cats[0]}"
    src = "Source: Metaplanet TSE timely disclosures & btctop100.json"
    _render_bar_chart(
        _png_p(repo, gid),
        title,
        "Bitcoin held",
        cats,
        [("BTC held", vals, "#F7931A")],
        src,
        stacked=False,
        y_formatter=lambda v, _: f"{v / 1000:.0f}K" if v >= 1000 else f"{v:.0f}",
        y_min=0.0,
        y_max=max(vals) * 1.15,
        x_tick_step=6,
        x_rot=30,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "15 Metaplanet BTC holdings", "mode": "canonical", "latest": f"{vals[-1]:,.0f} BTC"}


# ---------------------------------------------------------------------------
# 12. 757276361 — 16 Strategy vs other corp BTC (Hybrid LIVE: canonical + btctop100.json)
# ---------------------------------------------------------------------------
def _short_quarter_label(period: str) -> str:
    """Display label only; stored CSV periods retain their original values."""
    m = re.fullmatch(r"Q([1-4])\s+(\d{4})", period)
    if m:
        return f"Q{m.group(1)} '{m.group(2)[-2:]}"
    d = dt.datetime.strptime(period, "%b %d %Y")
    return f"Q{(d.month - 1) // 3 + 1} '{d.year % 100:02d}"


def build_strategy_vs_other_corp_btc(repo: str) -> dict:
    gid = 757276361
    csv_p = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_p)
    hist = [r for r in rows if r[0].startswith("Q")]
    cats = [r[0] for r in hist]
    mstr_s = [_opt_float(r[1]) or 0.0 for r in hist]
    other_s = [_opt_float(r[2]) or 0.0 for r in hist]

    b100 = _load_btctop100(repo)
    comps = b100.get("companies") or []
    mstr_row = next((c for c in comps if c.get("ticker") == "MSTR"), None)
    if mstr_row:
        mstr_now = float(mstr_row["btc"])
        tot_now = float(sum(c["btc"] for c in comps))
        other_now = max(0.0, tot_now - mstr_now)
        asof = mstr_row.get("asOf") or dt.date.today().isoformat()
        cats.append(_fmt_date_short(asof))
        mstr_s.append(mstr_now)
        other_s.append(other_now)
        write_csv(csv_p, ["period", "strategy_btc", "other_public_btc"], [[c, int(round(m)), int(round(o))] for c, m, o in zip(cats, mstr_s, other_s)])

    tot_latest = mstr_s[-1] + other_s[-1]
    share = mstr_s[-1] / tot_latest * 100.0 if tot_latest else 0.0
    title = "Strategy vs. Other Public Companies: Bitcoin Held"
    src = ""
    display_cats = [_short_quarter_label(c) for c in cats]
    _render_bar_chart(
        _png_p(repo, gid),
        title,
        "Bitcoin held",
        display_cats,
        [("Strategy BTC", mstr_s, "#F7931A"), ("All other public companies", other_s, "#8B5CF6")],
        src,
        stacked=True,
        y_formatter=lambda v, _: f"{v / 1e6:.1f}M" if v >= 1e6 else f"{v / 1e3:.0f}K",
        y_min=0.0,
        y_max=max(a + b for a, b in zip(mstr_s, other_s)) * 1.18,
        x_tick_step=1,
        x_rot=90,
        legend=True,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, display_cats, [mstr_s, other_s], src, title=title)
    return {"gid": gid, "tab": "16 Strategy vs other corp BTC", "mode": "hybrid_live", "latest": f"{share:.1f}% ({mstr_s[-1]:,.0f})"}


# ---------------------------------------------------------------------------
# 13. 751548644 — 24 Texas robotaxi fleets (canonical TX DMV CSV)
# ---------------------------------------------------------------------------
def build_texas_robotaxi_fleets(repo: str) -> dict:
    gid = 751548644
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    my = [_opt_float(r[1]) for r in rows]
    cc = [_opt_float(r[2]) for r in rows]
    oth = [_opt_float(r[3]) for r in rows]
    tesla_tot = (my[0] or 0) + (cc[0] or 0)
    waymo_tot = oth[1] or 0
    title = f"Texas robotaxi registrations: Tesla {tesla_tot:,.0f} ({cc[0]:,.0f} Cybercabs) vs Waymo {waymo_tot:,.0f}"
    src = "Source: Texas DMV / TDLR autonomous vehicle registry"
    _render_bar_chart(
        _png_p(repo, gid),
        title,
        "Vehicles registered",
        cats,
        [("Tesla Model Y", my, "#F7931A"), ("Tesla Cybercab", cc, "#8B5CF6"), ("Other operators", oth, "#FBC77E")],
        src,
        stacked=True,
        y_formatter=lambda v, _: f"{v:,.0f}",
        y_min=0.0,
        y_max=max(tesla_tot, waymo_tot) * 1.2,
        bar_label_fmt=lambda v: f"{v:,.0f}",
        legend=True,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [my, cc, oth], src, title=title)
    return {"gid": gid, "tab": "24 Texas robotaxi fleets", "mode": "canonical", "latest": f"Tesla {tesla_tot:,.0f}"}


# ---------------------------------------------------------------------------
# 14. 1601417155 — 25 Cybercab registrations (canonical TX DMV timeline CSV)
# ---------------------------------------------------------------------------
def build_cybercab_registrations(repo: str) -> dict:
    gid = 1601417155
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    vals = [_opt_float(r[1]) or 0.0 for r in rows]
    title = f"Tesla Cybercabs on the Texas robotaxi registry: {vals[0]:,.0f} → {vals[-1]:,.0f} ({cats[-1]})"
    src = "Source: Texas DMV / TDLR autonomous vehicle registry"
    _render_bar_chart(
        _png_p(repo, gid),
        title,
        "Cybercabs registered in Texas",
        cats,
        [("Cybercabs registered", vals, "#F7931A")],
        src,
        stacked=False,
        y_formatter=lambda v, _: f"{v:,.0f}",
        y_min=0.0,
        y_max=max(vals) * 1.18,
        bar_label_fmt=lambda v: f"{v:,.0f}" if v in (vals[0], vals[-1]) else "",
        x_tick_step=2,
        x_rot=35,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "25 Cybercab registrations", "mode": "canonical", "latest": f"{vals[-1]:,.0f}"}


# ---------------------------------------------------------------------------
# 15. 1936535169 — 26 Tesla FSD subscriptions (canonical quarterly CSV)
# ---------------------------------------------------------------------------
def build_tesla_fsd_subscriptions(repo: str) -> dict:
    gid = 1936535169
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    vals = [_opt_float(r[1]) or 0.0 for r in rows]
    yoy = (vals[-1] / vals[-5] - 1.0) * 100.0 if len(vals) >= 5 else 0.0
    title = f"Tesla's active FSD subscriptions: {vals[-1]:.2f}M, up {yoy:.0f}% YoY ({cats[-1]})"
    src = "Source: Tesla quarterly earnings updates"
    _render_bar_chart(
        _png_p(repo, gid),
        title,
        "Active FSD subscriptions (millions)",
        cats,
        [("Active FSD subscriptions", vals, "#F7931A")],
        src,
        stacked=False,
        y_formatter=lambda v, _: f"{v:.1f}M",
        y_min=0.0,
        y_max=max(vals) * 1.2,
        bar_label_fmt=lambda v: f"{v:.2f}M",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "26 Tesla FSD subscriptions", "mode": "canonical", "latest": f"{vals[-1]:.2f}M"}


# ---------------------------------------------------------------------------
# 16. 1670158709 — 27 Robotaxi coverage table (canonical table PNG)
# ---------------------------------------------------------------------------
def build_robotaxi_coverage_table(repo: str) -> dict:
    gid = 1670158709
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    unsup = sum(1 for r in rows if "unsupervised" in r[2].lower())
    safety = sum(1 for r in rows if "safety driver" in r[2].lower())
    pending = len(rows) - unsup - safety
    title = f"Where Tesla Robotaxi runs: {unsup} metros unsupervised, {safety} with safety drivers, {pending} pending"
    src = "Source: Tesla Q2 2026 Update, tesla.com, press reports"
    wrapped_rows = [[r[0], r[1], "\n".join(textwrap.wrap(r[2], 24)), "\n".join(textwrap.wrap(r[3], 36))] for r in rows]
    _render_table_png(
        _png_p(repo, gid),
        title,
        ["State", "Metro", "Status (Tesla Q2 update)", "Update since"],
        wrapped_rows,
        src,
        col_widths=[1.1, 1.3, 2.3, 3.0],
        col_aligns=["left", "left", "left", "left"],
        figsize=(13.2, 8.2),
        font_size=15,
        header_font_size=15,
        title_wrap=60,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    return {"gid": gid, "tab": "27 Robotaxi coverage table", "mode": "canonical", "rows": len(rows)}


# ---------------------------------------------------------------------------
# 17. 1379690938 — 29 BTC on exchanges (LIVE Coin Metrics SplyExNtv / SplyCur)
# ---------------------------------------------------------------------------
def build_btc_on_exchanges(repo: str) -> dict:
    gid = 1379690938
    csv_p = _csv_p(repo, gid)
    cm = _fetch_coinmetrics_btc()

    by_ym: Dict[str, Tuple[str, float]] = {}
    for row in cm:
        d = row["time"][:10]
        if d < "2018-01-01":
            continue
        ex = row.get("SplyExNtv")
        sup = row.get("SplyCur")
        if not ex or not sup:
            continue
        pct = float(ex) / float(sup) * 100.0
        ym = d[:7]
        by_ym[ym] = (d, round(pct, 2))

    yms = sorted(by_ym.keys())
    dates_iso = [by_ym[ym][0] for ym in yms]
    labels = [dt.datetime.strptime(ym, "%Y-%m").strftime("%b %Y") for ym in yms]
    vals = [by_ym[ym][1] for ym in yms]

    write_csv(csv_p, ["month", "pct_supply_on_exchanges"], [[l, v] for l, v in zip(labels, vals)])

    peak_v = max(vals)
    peak_m = labels[vals.index(peak_v)]
    title = f"Bitcoin on exchanges: {vals[-1]:.1f}% of supply (peak {peak_v:.1f}%)"
    src = f"Source: Coin Metrics Community API (SplyExNtv / SplyCur, through {dates_iso[-1]})"
    render_minimalist_line_chart(
        _png_p(repo, gid),
        title,
        "% of bitcoin supply on exchanges",
        [LineSeries("On exchanges", dates_iso, vals, color="#F7931A", end_label_fmt=lambda v: f"{v:.1f}%")],
        src,
        y_tick_formatter=lambda v, _: f"{v:.0f}%",
        y_min=0.0,
        y_max=max(vals) * 1.15,
        right_pad_frac=0.12,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, labels, [vals], src, title=title)
    return {"gid": gid, "tab": "29 BTC on exchanges", "mode": "live", "latest": f"{vals[-1]:.2f}% ({labels[-1]})"}


# ---------------------------------------------------------------------------
# 18. 1543869427 — 30 Who holds bitcoin (Hybrid LIVE: canonical + Coin Metrics & btctop100)
# ---------------------------------------------------------------------------
def build_who_holds_bitcoin(repo: str) -> dict:
    gid = 1543869427
    csv_p = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_p)

    hist = [r for r in rows if r[0].isdigit()]
    last_canonical = rows[-1]
    cats = [r[0] for r in hist]
    ex_s = [_opt_float(r[1]) or 0.0 for r in hist]
    etf_s = [_opt_float(r[2]) or 0.0 for r in hist]
    pub_s = [_opt_float(r[3]) or 0.0 for r in hist]
    gov_s = [_opt_float(r[4]) for r in hist]

    cm = _fetch_coinmetrics_btc()
    cm_valid = [r for r in cm if r.get("SplyExNtv") and r.get("SplyCur")]
    last_cm = cm_valid[-1]
    ex_now = round(float(last_cm["SplyExNtv"]) / 1e6, 3)
    sup_now = float(last_cm["SplyCur"]) / 1e6
    cm_date = last_cm["time"][:10]

    b100 = _load_btctop100(repo)
    pub_now = round(sum(c["btc"] for c in (b100.get("companies") or [])) / 1e6, 3)
    etf_now = _opt_float(last_canonical[2]) or 1.297
    gov_now = _opt_float(last_canonical[4]) or 0.599

    cats.append(_fmt_date_short(cm_date))
    ex_s.append(ex_now)
    etf_s.append(etf_now)
    pub_s.append(pub_now)
    gov_s.append(gov_now)

    write_csv(
        csv_p,
        ["period", "exchanges_m_btc", "us_spot_etfs_m_btc", "public_companies_m_btc", "governments_m_btc"],
        [[c, e, f, p, "" if g is None else g] for c, e, f, p, g in zip(cats, ex_s, etf_s, pub_s, gov_s)],
    )

    title = f"Who holds the {sup_now:.1f}M BTC: ETFs ({etf_now:.2f}M) + public cos ({pub_now:.2f}M) vs exchanges ({ex_now:.2f}M)"
    src = f"Source: Coin Metrics (exchanges through {cm_date}), btctop100.json (public cos), ETF & gov trackers"
    _render_bar_chart(
        _png_p(repo, gid),
        title,
        "Million BTC",
        cats,
        [
            ("Exchanges", ex_s, "#F7931A"),
            ("US spot ETFs", etf_s, "#8B5CF6"),
            ("Public companies", pub_s, "#FBC77E"),
            ("Governments", gov_s, "#C4B0FB"),
        ],
        src,
        stacked=True,
        y_formatter=lambda v, _: f"{v:.1f}M",
        y_min=0.0,
        y_max=(ex_now + etf_now + pub_now + gov_now) * 1.18,
        bar_label_fmt=lambda v: f"{v:.2f}M",
        legend=True,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [ex_s, etf_s, pub_s, gov_s], src, title=title)
    return {"gid": gid, "tab": "30 Who holds bitcoin", "mode": "hybrid_live", "latest": f"Exch {ex_now:.2f}M, Pub {pub_now:.2f}M"}


# ---------------------------------------------------------------------------
# 19. 758746387 — 31 BTC active addresses (LIVE Coin Metrics AdrActCnt)
# ---------------------------------------------------------------------------
def build_btc_active_addresses(repo: str) -> dict:
    gid = 758746387
    csv_p = _csv_p(repo, gid)
    cm = _fetch_coinmetrics_btc()

    by_yr: Dict[int, List[float]] = {}
    last_d = ""
    for r in cm:
        v = r.get("AdrActCnt")
        if not v:
            continue
        d = r["time"][:10]
        yr = int(d[:4])
        if yr < 2015:
            continue
        by_yr.setdefault(yr, []).append(float(v))
        if d > last_d:
            last_d = d

    yrs = sorted(by_yr.keys())
    cats = [str(y) if y != yrs[-1] else f"{y} YTD" for y in yrs]
    vals = [round(sum(by_yr[y]) / len(by_yr[y])) for y in yrs]

    write_csv(csv_p, ["year", "avg_daily_active_addresses"], [[c, v] for c, v in zip(cats, vals)])

    peak_v = max(vals)
    peak_y = yrs[vals.index(peak_v)]
    title = f"Bitcoin's daily active addresses: {vals[-1] / 1000:.0f}K in {yrs[-1]} YTD (peak {peak_v / 1000:.0f}K in {peak_y})"
    src = f"Source: Coin Metrics Community API (AdrActCnt yearly average through {last_d})"
    _render_bar_chart(
        _png_p(repo, gid),
        title,
        "Average daily active addresses",
        cats,
        [("Avg daily active addresses", vals, "#F7931A")],
        src,
        stacked=False,
        y_formatter=lambda v, _: f"{v / 1000:.0f}K",
        y_min=0.0,
        y_max=peak_v * 1.18,
        bar_label_fmt=lambda v: f"{v / 1000:.0f}K",
        x_tick_step=1,
        x_rot=25,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "31 BTC active addresses", "mode": "live", "latest": f"{vals[-1]:,} ({last_d})"}


# ---------------------------------------------------------------------------
# 20. 1082237727 — 32 BTC address distribution (canonical BitInfoCharts table PNG)
# ---------------------------------------------------------------------------
def build_btc_address_distribution(repo: str) -> dict:
    gid = 1082237727
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    tbl_rows = [[r[0], f"{int(r[1]):,}", r[2], f"{int(r[3]):,}", r[4]] for r in rows]
    title = "Who owns bitcoin by wallet size: 58% of addresses hold under 0.001 BTC; 100+ BTC wallets hold 62% of supply"
    src = "Source: BitInfoCharts (canonical snapshot)"
    _render_table_png(
        _png_p(repo, gid),
        title,
        ["Balance range\n(BTC)", "Addresses", "% of\naddresses", "BTC held", "% of all\nBTC"],
        tbl_rows,
        src,
        col_widths=[1.5, 1.4, 1.1, 1.3, 1.1],
        col_aligns=["left", "right", "right", "right", "right"],
        figsize=(12.2, 8.2),
        font_size=15,
        header_font_size=15,
        title_wrap=58,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    return {"gid": gid, "tab": "32 BTC address distribution", "mode": "canonical", "rows": len(rows)}


# ---------------------------------------------------------------------------
# 21. 1017772069 — 33 BTC on-chain scoreboard (LIVE Coin Metrics table PNG)
# ---------------------------------------------------------------------------
def build_btc_onchain_scoreboard(repo: str) -> dict:
    gid = 1017772069
    csv_p = _csv_p(repo, gid)
    cm = _fetch_coinmetrics_btc()
    by_d = {r["time"][:10]: r for r in cm if r.get("AdrActCnt") and r.get("SplyCur")}
    dates = sorted(by_d.keys())
    d_now = dates[-1]
    dt_now = dt.date.fromisoformat(d_now)

    def _closest(target: dt.date) -> str:
        t_str = target.isoformat()
        cands = [d for d in dates if d <= t_str]
        return cands[-1] if cands else dates[0]

    d_1y = _closest(dt.date(dt_now.year - 1, dt_now.month, min(dt_now.day, 28)))
    d_4y = _closest(dt.date(dt_now.year - 4, dt_now.month, min(dt_now.day, 28)))

    def _avg30(end_d: str, field: str) -> float:
        idx = dates.index(end_d)
        window = dates[max(0, idx - 29): idx + 1]
        vals = [float(by_d[d][field]) for d in window if by_d[d].get(field)]
        return sum(vals) / len(vals)

    def _val(d: str, field: str) -> float:
        idx = dates.index(d)
        for j in range(idx, max(-1, idx - 10), -1):
            v = by_d[dates[j]].get(field)
            if v:
                return float(v)
        return 0.0

    ex_vals = [_val(d, "SplyExNtv") / 1e6 for d in (d_now, d_1y, d_4y)]
    sup_vals = [_val(d, "SplyCur") / 1e6 for d in (d_now, d_1y, d_4y)]
    sh_vals = [e / s * 100.0 for e, s in zip(ex_vals, sup_vals)]
    act_vals = [_avg30(d, "AdrActCnt") for d in (d_now, d_1y, d_4y)]
    bal_vals = [_val(d, "AdrBalCnt") / 1e6 for d in (d_now, d_1y, d_4y)]
    fee_vals = [_avg30(d, "FeeTotNtv") for d in (d_now, d_1y, d_4y)]

    csv_rows = [
        ["Bitcoin on exchanges (M BTC)", round(ex_vals[0], 2), round(ex_vals[1], 2), round(ex_vals[2], 2)],
        ["Exchange share of supply (%)", round(sh_vals[0], 1), round(sh_vals[1], 1), round(sh_vals[2], 1)],
        ["Active addresses (30-day avg)", round(act_vals[0]), round(act_vals[1]), round(act_vals[2])],
        ["Addresses with a balance (M)", round(bal_vals[0], 1), round(bal_vals[1], 1), round(bal_vals[2], 1)],
        ["Daily fees (BTC, 30-day avg)", round(fee_vals[0], 2), round(fee_vals[1], 2), round(fee_vals[2], 2)],
        ["Supply issued (M BTC)", round(sup_vals[0], 2), round(sup_vals[1], 2), round(sup_vals[2], 2)],
    ]
    write_csv(csv_p, ["metric", d_now, d_1y, d_4y], csv_rows)

    tbl_rows = [
        ["Bitcoin on exchanges (M BTC)", f"{ex_vals[0]:.2f}", f"{ex_vals[1]:.2f}", f"{ex_vals[2]:.2f}"],
        ["Exchange share of supply (%)", f"{sh_vals[0]:.1f}%", f"{sh_vals[1]:.1f}%", f"{sh_vals[2]:.1f}%"],
        ["Active addresses (30-day avg)", f"{act_vals[0]:,.0f}", f"{act_vals[1]:,.0f}", f"{act_vals[2]:,.0f}"],
        ["Addresses with a balance (M)", f"{bal_vals[0]:.1f}", f"{bal_vals[1]:.1f}", f"{bal_vals[2]:.1f}"],
        ["Daily fees (BTC, 30-day avg)", f"{fee_vals[0]:.2f}", f"{fee_vals[1]:.2f}", f"{fee_vals[2]:.2f}"],
        ["Supply issued (M BTC)", f"{sup_vals[0]:.2f}", f"{sup_vals[1]:.2f}", f"{sup_vals[2]:.2f}"],
    ]
    fee_chg = (fee_vals[0] / fee_vals[2] - 1.0) * 100.0 if fee_vals[2] else 0.0
    fee_phrase = f"fees down {abs(fee_chg):.0f}% vs {d_4y[:4]}" if fee_chg < 0 else f"fees up {fee_chg:.0f}% vs {d_4y[:4]}"
    title = f"Bitcoin on-chain, now vs 1 and 4 years ago: {ex_vals[0]:.2f}M BTC on exchanges, {fee_phrase}"
    src = f"Source: Coin Metrics Community API (as of {_fmt_date_short(d_now)})"
    _render_table_png(
        _png_p(repo, gid),
        title,
        ["Metric", _fmt_date_short(d_now), _fmt_date_short(d_1y), _fmt_date_short(d_4y)],
        tbl_rows,
        src,
        col_widths=[2.8, 1.25, 1.25, 1.25],
        col_aligns=["left", "center", "center", "center"],
        figsize=(12.2, 6.8),
        font_size=15,
        header_font_size=15,
        title_wrap=58,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    return {"gid": gid, "tab": "33 BTC on-chain scoreboard", "mode": "live", "latest": f"{d_now}: exch={ex_vals[0]:.2f}M"}


# ---------------------------------------------------------------------------
# 22. 617854800 — 37 Waymo paid rides per week (canonical disclosures CSV)
# ---------------------------------------------------------------------------
def build_waymo_paid_rides(repo: str) -> dict:
    gid = 617854800
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    vals = [_opt_float(r[1]) or 0.0 for r in rows]
    title = f"Waymo paid rides per week: {vals[0]:,.0f} ({cats[0]}) to {vals[-1]:,.0f} ({cats[-1]})"
    src = "Source: Waymo / Alphabet earnings calls & official announcements"
    _render_bar_chart(
        _png_p(repo, gid),
        title,
        "Paid rides per week",
        cats,
        [("Paid rides per week", vals, "#F7931A")],
        src,
        stacked=False,
        y_formatter=lambda v, _: f"{v / 1000:.0f}K" if v >= 1000 else f"{v:.0f}",
        y_min=0.0,
        y_max=max(vals) * 1.18,
        bar_label_fmt=lambda v: f"{v / 1000:.0f}K",
        x_tick_step=1,
        x_rot=25,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "37 Waymo paid rides per week", "mode": "canonical", "latest": f"{vals[-1]:,.0f}/wk"}


# ---------------------------------------------------------------------------
# 23. 746117712 — 41 Starship flight test history (canonical table PNG)
# ---------------------------------------------------------------------------
def build_starship_flight_history(repo: str) -> dict:
    gid = 746117712
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    succ = sum(1 for r in rows if "success" in r[3].lower())
    caught = sum(1 for r in rows if "caught by tower" in r[4].lower())
    title = f"Starship's {len(rows)} flight tests: {succ} reached planned trajectory; booster caught {caught} times"
    src = "Source: SpaceX, Wikipedia List of Starship launches, Reuters"
    wrapped = [
        [r[0], r[1], r[2], r[3], "\n".join(textwrap.wrap(r[4], 18)), "\n".join(textwrap.wrap(r[5], 18)), "\n".join(textwrap.wrap(r[6], 20))]
        for r in rows
    ]
    _render_table_png(
        _png_p(repo, gid),
        title,
        ["Flight", "Date", "Version", "Launch\noutcome", "Booster", "Ship", "Payload"],
        wrapped,
        src,
        col_widths=[0.65, 1.35, 0.9, 1.35, 1.7, 1.7, 1.9],
        col_aligns=["center", "left", "left", "left", "left", "left", "left"],
        figsize=(14.4, 11.2),
        font_size=15,
        header_font_size=15,
        title_wrap=66,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    return {"gid": gid, "tab": "41 Starship flight test history", "mode": "canonical", "rows": len(rows)}


def _fmt_mcap(b: float) -> str:
    if b >= 1000.0:
        return f"${b / 1000.0:.2f}T"
    if b >= 1.0:
        return f"${b:.1f}B"
    return f"${b * 1000.0:.0f}M"


# ---------------------------------------------------------------------------
# 25. 184640583 — 51 Ford Model e loss per EV (canonical quarterly 10-Q CSV)
# ---------------------------------------------------------------------------
def build_ford_model_e_loss_per_ev(repo: str) -> dict:
    gid = 184640583
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    vals = [_opt_float(r[1]) or 0.0 for r in rows]
    title = f"Ford's EV unit lost ${abs(vals[-1]) / 1000:.1f}K per vehicle shipped in {cats[-1]}"
    src = "Source: Ford Motor Company SEC 10-Q / quarterly earnings releases (Model e EBIT ÷ wholesales)"
    _render_bar_chart(
        _png_p(repo, gid),
        title,
        "Model e EBIT per vehicle wholesaled (USD)",
        cats,
        [("EBIT per vehicle", vals, "#F7931A")],
        src,
        stacked=False,
        y_formatter=lambda v, _: f"-${abs(v) / 1000:.0f}K" if v < 0 else f"${v / 1000:.0f}K",
        y_min=min(vals) * 1.25,
        y_max=2000.0,
        bar_label_fmt=lambda v: f"-${abs(v) / 1000:.1f}K",
        hline=(0.0, "", "#9CA3AF"),
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "51 Ford Model e loss per EV", "mode": "canonical", "latest": f"${vals[-1]:,.0f}"}


# ---------------------------------------------------------------------------
# 26. 1291311485 — 52 Market cap per car sold vs legacy (Hybrid LIVE table PNG)
# ---------------------------------------------------------------------------
def build_market_cap_per_car_legacy(repo: str) -> dict:
    gid = 1291311485
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    start_unix = 1796083200
    eurusd_map = _fetch_yahoo_period("EURUSD=X", start_unix)
    krw_map = _fetch_yahoo_period("KRW=X", start_unix)
    live_eurusd = eurusd_map[max(eurusd_map.keys())]
    live_krw_to_usd = 1.0 / krw_map[max(krw_map.keys())]

    computed = []
    asof = ""
    for r in rows:
        comp, ticker, ccy, base_mcap, base_px, base_fx, veh_m = r[0], r[1], r[2], float(r[3]), float(r[4]), float(r[5]), float(r[6])
        px_map = _fetch_yahoo_period(ticker, start_unix)
        ld = max(px_map.keys())
        if ld > asof:
            asof = ld
        live_px = px_map[ld]
        live_fx = 1.0 if ccy == "USD" else (live_eurusd if ccy == "EUR" else live_krw_to_usd)
        mcap_b = base_mcap * (live_px / base_px) * (live_fx / base_fx)
        per_car_k = (mcap_b * 1e9) / (veh_m * 1e6) / 1000.0
        computed.append((per_car_k, comp, _fmt_mcap(mcap_b), f"{veh_m:.2f}M", f"${per_car_k:,.1f}K"))

    computed.sort(key=lambda x: x[0], reverse=True)
    tbl_rows = [[c[1], c[2], c[3], c[4]] for c in computed]
    tsla_k = next(c[0] for c in computed if c[1] == "Tesla")
    tm_k = next(c[0] for c in computed if c[1] == "Toyota")
    gm_k = next(c[0] for c in computed if c[1] == "GM")
    stla_k = next(c[0] for c in computed if c[1] == "Stellantis")
    title = f"Investors value Tesla at ${tsla_k:,.0f}K per car sold in 2025; Toyota ${tm_k:,.0f}K, GM ${gm_k:,.0f}K, Stellantis ${stla_k:,.1f}K"
    src = f"Source: Yahoo Finance ({_fmt_date_short(asof)}), 2025 global vehicle sales via company reports"
    _render_table_png(
        _png_p(repo, gid),
        title,
        ["Company", f"Market cap\n({_fmt_date_short(asof)})", "Vehicles sold\nin 2025", "Market cap per\nvehicle sold"],
        tbl_rows,
        src,
        col_widths=[1.8, 1.5, 1.4, 1.5],
        col_aligns=["left", "center", "center", "center"],
        figsize=(12.2, 8.6),
        font_size=15,
        header_font_size=15,
        title_wrap=58,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    return {"gid": gid, "tab": "52 Market cap per car sold vs legacy", "mode": "hybrid_live", "latest": f"TSLA=${tsla_k:,.0f}K ({asof})"}


BUILDERS = [
    build_btc_midterm_year,
    build_mstr_btc_buys_sales,
    build_mstr_capital_raised,
    build_mstr_preferred_stack,
    build_mstr_usd_reserve_vs_dividends,
    build_mstr_vs_asst_leverage,
    build_mstr_preferred_yields,
    build_mstr_btc_cost_by_year,
    build_mstr_convertibles_table,
    build_mstr_quarterly_btc_gains,
    build_metaplanet_btc_holdings,
    build_strategy_vs_other_corp_btc,
    build_texas_robotaxi_fleets,
    build_cybercab_registrations,
    build_tesla_fsd_subscriptions,
    build_robotaxi_coverage_table,
    build_btc_on_exchanges,
    build_who_holds_bitcoin,
    build_btc_active_addresses,
    build_btc_address_distribution,
    build_btc_onchain_scoreboard,
    build_waymo_paid_rides,
    build_starship_flight_history,
    build_ford_model_e_loss_per_ev,
    build_market_cap_per_car_legacy,
]


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    results = []
    for fn in BUILDERS:
        info = fn(repo)
        results.append(info)
        print(f"[wave4_batch4] OK {info['gid']} ({info['tab']}): {info}")
    return results


if __name__ == "__main__":
    run_all(REPO_DEFAULT)
