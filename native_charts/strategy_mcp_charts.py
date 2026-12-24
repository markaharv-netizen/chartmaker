#!/usr/bin/env python3
"""Sheetless bot3 charts fed by Strategy's official data MCP (mcp.strategy.com).

  bot3/9000000019  Strategy (MSTR) mNAV - Daily Close (4:00 PM ET)
                   get_history dataset=treasury, official daily mNAV since 2025-01-01.
  bot3/9000000020  Strategy (MSTR) Short Interest (% of Shares Outstanding)
                   get_short_interest_history tickers=[MSTR], FINRA twice-monthly.

Each run pulls fresh data, rewrites the canonical CSV under data/charts/bot3/,
re-renders the full PNG + thumbnail, and rewrites the interactive JSON.
If the MCP is unreachable, the chart is re-rendered from the last committed
canonical CSV so the daily refresh never fails on a transient outage.
Mark asked for both charts on 2026-12-24. No Google Sheet is involved.
"""
from __future__ import annotations

import csv
import json
import datetime as dt
import os
import sys
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from native_charts.pipeline import (  # noqa: E402
    LineSeries,
    build_thumbnail,
    render_minimalist_line_chart,
    write_csv,
    write_interactive_json,
)
from native_charts.strategy_mcp import call_tool  # noqa: E402

BOOK = "bot3"
WORKBOOK = "My Bot's Sheets"
MNAV_GID = 9000000019
SI_GID = 9000000020
MNAV_TITLE = "Strategy (MSTR) mNAV — Daily Close (4:00 PM ET)"
SI_TITLE = "Strategy (MSTR) Short Interest (% of Shares Outstanding)"
MNAV_TAB = MNAV_TITLE
SI_TAB = SI_TITLE
MNAV_Y = "mNAV (MSTR price / Net BTC per share)"
SI_Y = "% of shares outstanding"
MNAV_SOURCE = "Source: Strategy (mcp.strategy.com), 4:00 PM ET close"
SI_SOURCE = "Source: FINRA via Strategy (mcp.strategy.com)"
MNAV_START = dt.date(2025, 1, 1)
SI_START = dt.date(2015, 1, 1)
ORANGE = "#F7931A"
BLUE = "#2563EB"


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


def fetch_mnav(today: Optional[dt.date] = None) -> Dict[str, float]:
    """Official daily mNAV from Strategy treasury history, requested in ~3-month pieces."""
    today = today or dt.date.today()
    rows: Dict[str, float] = {}
    cur = MNAV_START
    while cur <= today:
        nxt = min(cur + dt.timedelta(days=100), today)
        res = call_tool("get_history", {
            "dataset": "treasury",
            "from": cur.isoformat(),
            "to": nxt.isoformat(),
            "fields": ["mnav"],
        })
        for x in (res or {}).get("data") or []:
            if x.get("date") and x.get("mnav") is not None:
                rows[str(x["date"])[:10]] = float(x["mnav"])
        cur = nxt + dt.timedelta(days=1)
    if len(rows) < 300:
        raise RuntimeError("Strategy MCP returned only %d mNAV rows" % len(rows))
    return rows


def fetch_short_interest(today: Optional[dt.date] = None) -> Dict[str, dict]:
    today = today or dt.date.today()
    res = call_tool("get_short_interest_history", {
        "tickers": ["MSTR"],
        "from": SI_START.isoformat(),
        "to": today.isoformat(),
    })
    rows: Dict[str, dict] = {}
    for x in (res or {}).get("data") or []:
        for s in x.get("short_interest") or []:
            if s.get("ticker") == "MSTR" and s.get("settlement_date"):
                rows[str(s["settlement_date"])[:10]] = s
    if len(rows) < 50:
        raise RuntimeError("Strategy MCP returned only %d MSTR short interest rows" % len(rows))
    return rows


def _num(v) -> str:
    return "" if v is None else str(v)


def run_mnav(repo: str) -> dict:
    csv_path, png, thumb = _paths(repo, MNAV_GID)
    mode = "live Strategy MCP get_history treasury"
    try:
        rows = fetch_mnav()
        dates = sorted(rows)
        write_csv(csv_path, ["date", "mnav"], [[d, "%.4f" % rows[d]] for d in dates])
    except Exception as e:  # noqa: BLE001 - fall back to committed CSV
        mode = "fallback canonical CSV (MCP error: %s)" % e
        old = _read_csv(csv_path)
        if not old:
            raise
        dates = [r["date"] for r in old]
        rows = {r["date"]: float(r["mnav"]) for r in old}
    vals = [rows[d] for d in dates]
    render_minimalist_line_chart(
        out_png=png,
        title=MNAV_TITLE,
        y_title=MNAV_Y,
        series=[LineSeries("mNAV", dates, vals, color=ORANGE, end_label_fmt=lambda v: "%.2fx" % v, linewidth=2.4)],
        source_line=MNAV_SOURCE,
        y_tick_formatter=lambda v, _: "%.2f" % v,
        y_min=0.75,
        y_max=max(vals) + 0.12,
        hline=1.0,
        right_pad_frac=0.07,
    )
    build_thumbnail(png, thumb)
    write_interactive_json(
        repo=repo, book=BOOK, gid=MNAV_GID, n=1, chart_id=MNAV_GID,
        title=MNAV_TITLE, tab=MNAV_TAB, workbook=WORKBOOK,
        source="Strategy (mcp.strategy.com), 4:00 PM ET close",
        categories=dates, y_title=MNAV_Y, y_format="number",
        series_list=[{"name": "mNAV", "type": "line", "axis": "left", "color": ORANGE,
                      "data": [round(v, 4) for v in vals], "labels": False, "smooth": False, "step": False}],
        y_min=0.75,
    )
    hi = max(dates, key=lambda d: rows[d])
    lo = min(dates, key=lambda d: rows[d])
    return {"key": "%s/%d" % (BOOK, MNAV_GID), "tab": MNAV_TAB, "latest": dates[-1], "val": rows[dates[-1]],
            "rows": len(dates), "first": dates[0], "high": [hi, rows[hi]], "low": [lo, rows[lo]], "mode": mode}


def run_short_interest(repo: str) -> dict:
    csv_path, png, thumb = _paths(repo, SI_GID)
    mode = "live Strategy MCP get_short_interest_history MSTR"
    try:
        rows = fetch_short_interest()
        dates = sorted(rows)
        write_csv(csv_path,
                  ["settlement_date", "short_interest_pct_shares_outstanding", "short_interest_shares",
                   "avg_daily_volume_shares", "days_to_cover"],
                  [[d, _num(rows[d].get("short_interest_pct_shares_outstanding")), _num(rows[d].get("short_interest_shares")),
                    _num(rows[d].get("avg_daily_volume_shares")), _num(rows[d].get("days_to_cover"))] for d in dates])
    except Exception as e:  # noqa: BLE001
        mode = "fallback canonical CSV (MCP error: %s)" % e
        old = _read_csv(csv_path)
        if not old:
            raise
        dates = [r["settlement_date"] for r in old]
        rows = {r["settlement_date"]: r for r in old}
    pct = {d: (float(rows[d]["short_interest_pct_shares_outstanding"])
               if rows[d].get("short_interest_pct_shares_outstanding") not in (None, "") else None) for d in dates}
    vals = [pct[d] for d in dates]
    good = [d for d in dates if pct[d] is not None]
    render_minimalist_line_chart(
        out_png=png,
        title=SI_TITLE,
        y_title=SI_Y,
        series=[LineSeries("Short interest %", dates, vals, color=BLUE, end_label_fmt=lambda v: "%.2f%%" % v, linewidth=2.6)],
        source_line=SI_SOURCE,
        y_tick_formatter=lambda v, _: "%g%%" % v,
        y_min=0.0,
        y_max=max(pct[d] for d in good) * 1.12,
        right_pad_frac=0.07,
    )
    build_thumbnail(png, thumb)
    write_interactive_json(
        repo=repo, book=BOOK, gid=SI_GID, n=1, chart_id=SI_GID,
        title=SI_TITLE, tab=SI_TAB, workbook=WORKBOOK,
        source="FINRA via Strategy (mcp.strategy.com)",
        categories=dates, y_title=SI_Y, y_format="number",
        series_list=[{"name": "Short interest (% of shares outstanding)", "type": "line", "axis": "left", "color": BLUE,
                      "data": [pct[d] for d in dates], "labels": False, "smooth": False, "step": False}],
        y_min=0,
    )
    hi = max(good, key=lambda d: pct[d])
    lo = min(good, key=lambda d: pct[d])
    return {"key": "%s/%d" % (BOOK, SI_GID), "tab": SI_TAB, "latest": dates[-1], "val": pct[dates[-1]],
            "rows": len(dates), "first": dates[0], "high": [hi, pct[hi]], "low": [lo, pct[lo]], "mode": mode}


# ---------------------------------------------------------------------------
# Three more Strategy MCP treasury charts (Mark, 2026-12-24):
#   bot3/9000000021  Strategy (MSTR) Amplification
#                    get_history dataset=treasury, daily amplification (BTC Reserve / Net Reserve) since 2024-01-01.
#   bot3/9000000022  Strategy (MSTR) BTC Yield & BTC Gain (Year to Date)
#                    daily YTD BTC Yield (%) left axis and YTD BTC Gain (BTC) right axis since 2025-01-01;
#                    the line breaks at the Jan 1 YTD reset.
#   bot3/9000000023  Strategy (MSTR) BTC Hurdle, Breakeven & Floor ARR
#                    daily BTC Hurdle / Breakeven / Floor ARR (%) since 2025-12-01.
# Same pattern as the mNAV / short-interest charts: fresh MCP pull -> canonical CSV -> PNG + thumb + interactive JSON,
# falling back to the committed canonical CSV if the MCP is unreachable.
# ---------------------------------------------------------------------------
import math

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

AMP_GID = 9000000021
YG_GID = 9000000022
ARR_GID = 9000000023
AMP_TITLE = "Strategy (MSTR) Amplification"
YG_TITLE = "Strategy (MSTR) BTC Yield & BTC Gain (Year to Date)"
ARR_TITLE = "Strategy (MSTR) BTC Hurdle, Breakeven & Floor ARR"
AMP_TAB, YG_TAB, ARR_TAB = AMP_TITLE, YG_TITLE, ARR_TITLE
AMP_Y = "Amplification (BTC Reserve / Net Reserve)"
YG_Y = "BTC Yield YTD (%)"
YG_Y2 = "BTC Gain YTD (BTC)"
ARR_Y = "BTC ARR (%)"
AMP_SOURCE = "Source: Strategy (mcp.strategy.com), BTC Reserve / Net Reserve, 4:00 PM ET bitcoin price"
YG_SOURCE = "Source: Strategy (mcp.strategy.com), YTD BTC Yield and BTC Gain; resets each Jan 1"
ARR_SOURCE = "Source: Strategy (mcp.strategy.com), daily BTC Hurdle, Breakeven and Floor ARR (%)"
AMP_START = dt.date(2024, 1, 1)
YG_START = dt.date(2025, 1, 1)
ARR_START = dt.date(2025, 12, 1)
GREEN = "#16A34A"
RED = "#DC2626"
DARK = "#111827"


def fetch_treasury_fields(start: dt.date, fields: List[str], today: Optional[dt.date] = None,
                          min_rows: int = 30) -> Dict[str, dict]:
    """Daily Strategy treasury history for the given fields, requested in ~3-month pieces."""
    today = today or dt.date.today()
    rows: Dict[str, dict] = {}
    cur = start
    while cur <= today:
        nxt = min(cur + dt.timedelta(days=100), today)
        res = call_tool("get_history", {
            "dataset": "treasury",
            "from": cur.isoformat(),
            "to": nxt.isoformat(),
            "fields": list(fields),
        })
        for x in (res or {}).get("data") or []:
            if x.get("date"):
                rows[str(x["date"])[:10]] = x
        cur = nxt + dt.timedelta(days=1)
    good = [d for d, x in rows.items() if any(x.get(f) is not None for f in fields)]
    if len(good) < min_rows:
        raise RuntimeError("Strategy MCP returned only %d treasury rows with %s" % (len(good), fields))
    return rows


def _f(v) -> Optional[float]:
    if v is None or v == "":
        return None
    return float(v)


def _load(repo: str, gid: int, start: dt.date, fields: List[str], min_rows: int):
    """Return (dates, {field: {date: value}}, mode). Live MCP first, committed CSV on failure."""
    csv_path = _paths(repo, gid)[0]
    mode = "live Strategy MCP get_history treasury"
    try:
        raw = fetch_treasury_fields(start, fields, min_rows=min_rows)
        dates = sorted(d for d in raw if d >= start.isoformat())
        data = {f: {d: _f(raw[d].get(f)) for d in dates} for f in fields}
        write_csv(csv_path, ["date"] + list(fields),
                  [[d] + [_num(data[f][d]) for f in fields] for d in dates])
    except Exception as e:  # noqa: BLE001 - fall back to committed CSV
        mode = "fallback canonical CSV (MCP error: %s)" % e
        old = _read_csv(csv_path)
        if not old:
            raise
        dates = [r["date"] for r in old]
        data = {f: {r["date"]: _f(r.get(f)) for r in old} for f in fields}
    return dates, data, mode


def _base_axes(title: str):
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.linewidth": 1.0})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    tsize = 21
    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    for tsize in (21, 20, 19, 18, 17, 16, 15):
        t = ax.set_title(title, loc="left", fontsize=tsize, fontweight="bold", color=DARK, pad=22)
        if t.get_window_extent(rend).x1 <= fig.bbox.width * 0.985:
            break
    return fig, ax


def _style(ax, right: bool = False):
    for sp in ("top", "left", "right"):
        ax.spines[sp].set_visible(False)
    ax.spines["bottom"].set_color("#9CA3AF")
    ax.tick_params(axis="both", labelsize=15, colors="#374151", length=0, pad=8)
    if not right:
        ax.tick_params(axis="x", length=4, color="#9CA3AF")
        ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
        ax.grid(axis="x", visible=False)
        ax.set_axisbelow(True)


def _date_axis(ax, dates: List[str], right_pad_days: int):
    xs = [dt.datetime.strptime(d, "%Y-%m-%d") for d in dates]
    mn, mx = min(xs), max(xs)
    span = max(1, (mx - mn).days)
    ax.set_xlim(mn - dt.timedelta(days=max(3, int(span * 0.02))), mx + dt.timedelta(days=right_pad_days))
    if span > 365 * 2:
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
    elif span > 240:
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
    else:
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))


def _plot(ax, dates, vals, color, lw=2.6, breaks: Optional[set] = None, ls="-"):
    xs, ys = [], []
    for d, v in zip(dates, vals):
        xs.append(dt.datetime.strptime(d, "%Y-%m-%d"))
        ys.append(float("nan") if (v is None or (breaks and d in breaks)) else float(v))
    ax.plot(xs, ys, color=color, linewidth=lw, linestyle=ls, solid_capstyle="round", zorder=3)
    last = [(x, y) for x, y in zip(xs, ys) if not math.isnan(y)][-1]
    ax.scatter([last[0]], [last[1]], color=color, s=56, zorder=4)
    return last


def _end_labels(ax, pts, min_gap_frac=0.07):
    """pts: list of [x, y, text, color]; de-overlap vertically."""
    ylo, yhi = ax.get_ylim()
    gap = (yhi - ylo) * min_gap_frac
    pts = sorted(pts, key=lambda p: p[1])
    placed: List[float] = []
    for x, y, txt, col in pts:
        yp = y
        if placed and yp - placed[-1] < gap:
            yp = placed[-1] + gap
        placed.append(yp)
        ax.annotate(txt, xy=(x, yp), xytext=(10, 0), textcoords="offset points", va="center", ha="left",
                    fontsize=15, fontweight="bold", color=col, zorder=5, annotation_clip=False)


def _stats(dates, vals):
    good = [d for d in dates if vals.get(d) is not None]
    hi = max(good, key=lambda d: vals[d])
    lo = min(good, key=lambda d: vals[d])
    return {"first": good[0], "first_val": vals[good[0]], "latest": good[-1], "latest_val": vals[good[-1]],
            "high": [hi, vals[hi]], "low": [lo, vals[lo]], "rows": len(good)}


def _write_json(repo, gid, title, tab, source, categories, y_axes, series_list):
    from native_charts.pipeline import write_interactive_json
    write_interactive_json(
        repo=repo, book=BOOK, gid=gid, n=1, chart_id=gid, title=title, tab=tab, workbook=WORKBOOK,
        source=source, categories=categories, y_title=y_axes[0]["title"], y_format="number",
        series_list=series_list, y_min=y_axes[0].get("min"),
    )
    if len(y_axes) > 1:
        p = os.path.join(repo, "static", "sheets", "data", BOOK, "%d.json" % gid)
        with open(p, encoding="utf-8") as f:
            doc = json.load(f)
        doc["y"] = y_axes
        with open(p, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2)
            f.write("\n")


def run_amplification(repo: str) -> dict:
    import json as _json
    gid = AMP_GID
    _, png, thumb = _paths(repo, gid)
    dates, data, mode = _load(repo, gid, AMP_START, ["amplification"], 300)
    amp = data["amplification"]
    vals = [amp[d] for d in dates]
    fig, ax = _base_axes(AMP_TITLE)
    last = _plot(ax, dates, vals, ORANGE)
    ax.axhline(1.0, color="#9CA3AF", linewidth=1.2, linestyle="--", zorder=2)
    good = [v for v in vals if v is not None]
    ax.set_ylim(min(0.95, min(good) - 0.03), max(good) + 0.08)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: "%.2fx" % v))
    _style(ax)
    ax.set_ylabel(AMP_Y, fontsize=16, color="#374151", labelpad=14)
    _date_axis(ax, dates, right_pad_days=95)
    _end_labels(ax, [[last[0], last[1], "%.2fx" % last[1], ORANGE]])
    fig.text(0.06, 0.03, AMP_SOURCE, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.10, right=0.96, top=0.88, bottom=0.15)
    os.makedirs(os.path.dirname(png), exist_ok=True)
    fig.savefig(png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    build_thumbnail(png, thumb)
    _write_json(repo, gid, AMP_TITLE, AMP_TAB, AMP_SOURCE.replace("Source: ", ""), dates,
                [{"title": AMP_Y, "format": "number", "log": False, "min": 0.95}],
                [{"name": "Amplification", "type": "line", "axis": "left", "color": ORANGE,
                  "data": [None if v is None else round(v, 4) for v in vals], "labels": False, "smooth": False, "step": False}])
    out = {"key": "%s/%d" % (BOOK, gid), "tab": AMP_TAB, "mode": mode}
    out.update(_stats(dates, amp))
    return out


def _year_resets(dates: List[str]) -> set:
    return {d for d in dates if d[5:] == "01-01" and d[:4] != dates[0][:4]}


def run_yield_gain(repo: str) -> dict:
    gid = YG_GID
    _, png, thumb = _paths(repo, gid)
    fields = ["btc_yield_ytd_pct", "btc_gain_ytd_btc"]
    dates, data, mode = _load(repo, gid, YG_START, fields, 300)
    yld, gain = data[fields[0]], data[fields[1]]
    resets = _year_resets(dates)
    fig, ax = _base_axes(YG_TITLE)
    ax2 = ax.twinx()
    yv = [yld[d] for d in dates]
    gv = [gain[d] for d in dates]
    last_y = _plot(ax, dates, yv, BLUE, breaks=resets)
    last_g = _plot(ax2, dates, gv, ORANGE, lw=3.4, breaks=resets, ls=(0, (2.2, 1.6)))
    ax.axhline(0.0, color="#9CA3AF", linewidth=1.2, linestyle="--", zorder=2)
    # Align zero on both axes: same fraction of the axis below zero.
    ylo_d, yhi_d = min(v for v in yv if v is not None), max(v for v in yv if v is not None)
    glo_d, ghi_d = min(v for v in gv if v is not None), max(v for v in gv if v is not None)
    span_y = yhi_d - ylo_d
    y_lo = min(0.0, ylo_d) - span_y * 0.20  # room under the end point for the BTC Gain end label
    y_hi = max(0.0, yhi_d) + span_y * 0.10
    frac_below = (0.0 - y_lo) / (y_hi - y_lo)
    span_g = ghi_d - glo_d
    g_lo_need = min(0.0, glo_d) - span_g * 0.08
    g_hi_need = max(0.0, ghi_d) + span_g * 0.10
    # choose right limits so that zero sits at frac_below and both needs are covered
    total = max((0.0 - g_lo_need) / max(frac_below, 1e-6), g_hi_need / max(1 - frac_below, 1e-6))
    g_lo = -frac_below * total
    g_hi = (1 - frac_below) * total
    ax.set_ylim(y_lo, y_hi)
    ax2.set_ylim(g_lo, g_hi)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: "%g%%" % v))
    ax2.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: "{:,.0f}".format(v)))
    _style(ax)
    _style(ax2, right=True)
    ax.set_ylabel(YG_Y, fontsize=16, color=BLUE, labelpad=14)
    ax2.set_ylabel(YG_Y2, fontsize=16, color="#C2410C", labelpad=14)
    _date_axis(ax, dates, right_pad_days=80)
    # Both series end at nearly the same spot, so stack the two end labels above/below it.
    yr_ = ax.get_ylim()
    off = (yr_[1] - yr_[0]) * 0.075
    ax.annotate("%.1f%%" % last_y[1], xy=(last_y[0], last_y[1] + off), xytext=(10, 0),
                textcoords="offset points", va="center", ha="left", fontsize=15, fontweight="bold",
                color=BLUE, zorder=5, annotation_clip=False)
    ax.annotate("{:,.0f}".format(last_g[1]), xy=(last_y[0], last_y[1] - off), xytext=(10, 0),
                textcoords="offset points", va="center", ha="left", fontsize=15, fontweight="bold",
                color=ORANGE, zorder=5, annotation_clip=False)
    # mark the YTD reset
    for r in sorted(resets):
        x = dt.datetime.strptime(r, "%Y-%m-%d")
        ax.axvline(x, color="#D1D5DB", linewidth=1.0, linestyle=":", zorder=1)
        ax.annotate("YTD reset", xy=(x, y_hi), xytext=(6, -6), textcoords="offset points",
                    ha="left", va="top", fontsize=15, color="#6B7280", zorder=5)
    fig.text(0.06, 0.03, YG_SOURCE, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.09, right=0.91, top=0.88, bottom=0.15)
    os.makedirs(os.path.dirname(png), exist_ok=True)
    fig.savefig(png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    build_thumbnail(png, thumb)
    jy = [None if (yld[d] is None or d in resets) else round(yld[d], 2) for d in dates]
    jg = [None if (gain[d] is None or d in resets) else round(gain[d]) for d in dates]
    _write_json(repo, gid, YG_TITLE, YG_TAB, YG_SOURCE.replace("Source: ", ""), dates,
                [{"title": YG_Y, "format": "number", "log": False},
                 {"title": YG_Y2, "format": "integer", "log": False}],
                [{"name": "BTC Yield YTD (%)", "type": "line", "axis": "left", "color": BLUE,
                  "data": jy, "labels": False, "smooth": False, "step": False},
                 {"name": "BTC Gain YTD (BTC)", "type": "line", "axis": "right", "color": ORANGE,
                  "data": jg, "labels": False, "smooth": False, "step": False}])
    out = {"key": "%s/%d" % (BOOK, gid), "tab": YG_TAB, "mode": mode,
           "yield": _stats(dates, yld), "gain": _stats(dates, gain)}
    for yr in sorted({d[:4] for d in dates}):
        ys = {d: yld[d] for d in dates if d.startswith(yr)}
        gs = {d: gain[d] for d in dates if d.startswith(yr)}
        out["yield_" + yr] = _stats(sorted(ys), ys)
        out["gain_" + yr] = _stats(sorted(gs), gs)
    return out


def run_arr(repo: str) -> dict:
    gid = ARR_GID
    _, png, thumb = _paths(repo, gid)
    fields = ["btc_hurdle_arr_pct", "btc_breakeven_arr_pct", "btc_floor_arr_pct"]
    dates, data, mode = _load(repo, gid, ARR_START, fields, 100)
    names = [("BTC Hurdle ARR", fields[0], ORANGE), ("BTC Breakeven ARR", fields[1], BLUE), ("BTC Floor ARR", fields[2], RED)]
    fig, ax = _base_axes(ARR_TITLE)
    pts = []
    allv = []
    for nm, f, col in names:
        vals = [data[f][d] for d in dates]
        allv += [v for v in vals if v is not None]
        last = _plot(ax, dates, vals, col)
        pts.append([last[0], last[1], "%s %.1f%%" % (nm.replace("BTC ", "").replace(" ARR", ""), last[1]), col])
    ax.axhline(0.0, color="#9CA3AF", linewidth=1.2, linestyle="--", zorder=2)
    rng = max(allv) - min(allv)
    ax.set_ylim(min(allv) - rng * 0.08, max(allv) + rng * 0.10)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: "%g%%" % v))
    _style(ax)
    ax.set_ylabel(ARR_Y, fontsize=16, color="#374151", labelpad=14)
    _date_axis(ax, dates, right_pad_days=95)
    _end_labels(ax, pts)
    fig.text(0.06, 0.03, ARR_SOURCE, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.10, right=0.96, top=0.88, bottom=0.15)
    os.makedirs(os.path.dirname(png), exist_ok=True)
    fig.savefig(png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    build_thumbnail(png, thumb)
    _write_json(repo, gid, ARR_TITLE, ARR_TAB, ARR_SOURCE.replace("Source: ", ""), dates,
                [{"title": ARR_Y, "format": "number", "log": False}],
                [{"name": nm, "type": "line", "axis": "left", "color": col,
                  "data": [None if data[f][d] is None else round(data[f][d], 4) for d in dates],
                  "labels": False, "smooth": False, "step": False} for nm, f, col in names])
    out = {"key": "%s/%d" % (BOOK, gid), "tab": ARR_TAB, "mode": mode}
    for nm, f, col in names:
        out[f] = _stats(dates, data[f])
    return out


def run_all_treasury(repo: str) -> List[dict]:
    return [run_amplification(repo), run_yield_gain(repo), run_arr(repo)]


def run_all(repo: str) -> List[dict]:
    return [run_mnav(repo), run_short_interest(repo)] + run_all_treasury(repo)


if __name__ == "__main__":
    import json
    print(json.dumps(run_all(sys.argv[1] if len(sys.argv) > 1 else REPO_ROOT), indent=2))
