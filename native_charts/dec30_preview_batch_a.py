#!/usr/bin/env python3
"""Preview-only native charts for proposals #1-#14 (Dec 30, 2026).

Renders PNGs to /workspace/new_charts_dec30b/<gid>.png and writes fallback CSVs
to data/charts/bot3/<gid>.csv. Not registered in the catalog or run_all; nothing
here is published until Mark approves the previews.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter, MultipleLocator

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from native_charts.dec30_new_charts import (  # noqa: E402
    BG, INK, BLUE, NAVY, RED, ORANGE, TEAL, AVG, GRID, SPINE,
    _setup_fonts, _check_layout, _render_line_chart, _round_int,
)
from native_charts.wave1_batch3 import _render_btc_returns_by_year, _fetch_yahoo_period  # noqa: E402

OUT_DIR = "/workspace/new_charts_dec30b"
RAW = os.path.join(OUT_DIR, "raw")
BOOK = "bot3"
GREEN = "#3E8E41"
NY = ZoneInfo("America/New_York")


def curl(url: str, timeout: int = 45) -> str:
    cmd = ["curl", "-4", "-g", "-fsSL", "--max-time", str(timeout)]
    last = None
    for _ in range(3):
        try:
            return subprocess.check_output(cmd + [url]).decode("utf-8-sig")
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1)
    raise last


def out_png(gid: int) -> str:
    return os.path.join(OUT_DIR, f"{gid}.png")


def save_csv(gid: int, headers: Sequence[str], rows: Sequence[Sequence[object]]) -> None:
    path = os.path.join(REPO_ROOT, "data", "charts", BOOK, f"{gid}.csv")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerows(rows)


def pct_label(p: float, decimals: int = 0) -> str:
    if decimals == 0:
        n = _round_int(p)
        return "0%" if n == 0 else (f"-{abs(n):,}%" if n < 0 else f"+{n:,}%")
    q = Decimal(str(round(p, 6))).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    if q == 0:
        return "0.0%"
    return f"-{abs(q)}%" if q < 0 else f"+{q}%"


def coinmetrics_btc() -> Dict[str, float]:
    url = ("https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=btc"
           "&metrics=PriceUSD&frequency=1d&start_time=2010-01-01&page_size=10000")
    d = json.loads(curl(url))
    if d.get("next_page_token"):
        raise ValueError("Coin Metrics pagination unexpected")
    with open(os.path.join(RAW, "cm.json"), "w") as f:
        json.dump(d, f)
    return {x["time"][:10]: float(x["PriceUSD"]) for x in d["data"] if x.get("PriceUSD")}


def fred(series: str) -> Dict[str, float]:
    txt = curl(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}", timeout=40)
    out = {}
    for row in csv.reader(io.StringIO(txt)):
        if len(row) >= 2 and row[0][:2] in ("19", "20") and row[1] not in ("", "."):
            out[row[0]] = float(row[1])
    if not out:
        raise ValueError(f"empty FRED {series}")
    return out


def year_end_closes(series: Dict[str, float]) -> Dict[int, Tuple[str, float]]:
    ends: Dict[int, Tuple[str, float]] = {}
    for d in sorted(series):
        ends[int(d[:4])] = (d, series[d])
    return ends


def render_table(gid: int, title: str, columns: Sequence[str], rows: Sequence[Sequence[str]],
                 ratios: Sequence[float], pct_cols: Sequence[int]) -> None:
    """Returns-by-year table style (bot3/819961031), generalized to custom columns."""
    from matplotlib import font_manager
    from matplotlib.patches import Rectangle

    try:
        font_manager.findfont("Liberation Sans", fallback_to_default=False)
        family = "Liberation Sans"
    except ValueError:
        family = "DejaVu Sans"
    margin = 16.0
    width = 860.0
    title_h, head_h, row_h = 58.0, 42.0, 38.0
    height = title_h + head_h + row_h * len(rows)
    fig_w, fig_h = width + 2 * margin, height + 2 * margin
    navy = "#1A365D"
    grid = "#D9D9D9"
    fig = plt.figure(figsize=(fig_w / 72.0, fig_h / 72.0), dpi=150, facecolor="#FFFFFF")
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, fig_w)
    ax.set_ylim(fig_h, 0)
    ax.axis("off")

    def rect(x, y, w, h, color):
        ax.add_patch(Rectangle((x, y), w, h, facecolor=color, edgecolor="none", zorder=1))

    def text(x, y, value, size, color, bold=False):
        ax.text(x, y, value, fontsize=size, color=color, fontfamily=family,
                fontweight="bold" if bold else "normal", ha="center", va="center", zorder=4)

    left = top = margin
    right, bottom = margin + width, margin + height
    edges = [left]
    for r in ratios:
        edges.append(edges[-1] + width * r)
    text(left + width / 2, top + title_h / 2, title, 31, navy, True)
    header_top = top + title_h
    body_top = header_top + head_h
    rect(left, header_top, width, head_h, navy)
    for c, label in enumerate(columns):
        text((edges[c] + edges[c + 1]) / 2, header_top + head_h / 2, label, 21, "#FFFFFF", True)
    for r, row in enumerate(rows):
        y = body_top + r * row_h
        rect(left, y, width, row_h, "#FFFFFF" if r % 2 == 0 else "#EFEFEF")
        for c, value in enumerate(row):
            color = "#000000"
            if c in pct_cols:
                color = "#000000" if value in ("0%", "0.0%") else ("#C0392B" if value.startswith("-") else "#6AA84F")
            text((edges[c] + edges[c + 1]) / 2, y + row_h / 2, value, 21, color, c == 0 or c in pct_cols)
    ax.plot([left, right], [header_top, header_top], color=grid, linewidth=0.9, zorder=3)
    for r in range(1, len(rows)):
        y = body_top + r * row_h
        ax.plot([left, right], [y, y], color=grid, linewidth=0.8, zorder=3)
    for x in edges[1:-1]:
        ax.plot([x, x], [header_top, body_top], color="#8A98AA", linewidth=0.9, zorder=3)
        ax.plot([x, x], [body_top, bottom], color=grid, linewidth=0.8, zorder=3)
    ax.plot([left, right], [body_top, body_top], color="#F4A340", linewidth=1.4, zorder=3)
    ax.add_patch(Rectangle((left, top), width, height, fill=False, edgecolor="#CFCFCF",
                           linewidth=1.1, zorder=5, clip_on=False))
    fig.savefig(out_png(gid), dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


def _footer(fig, source: str) -> None:
    if source and "yahoo" not in source.lower():
        fig.text(0.045, 0.022, source, fontsize=15, color="#6B7280", ha="left", va="bottom")


def render_hbars(gid: int, title: str, labels: Sequence[str], values: Sequence[float],
                 x_title: str, fmt, source: str, colors: Optional[Sequence[str]] = None,
                 left: float = 0.20) -> List[str]:
    _setup_fonts()
    n = len(labels)
    fig = plt.figure(figsize=(16, 9), dpi=120, facecolor=BG)
    ax = fig.add_axes([left, 0.15, 0.955 - left, 0.72], facecolor=BG)
    fig.text(0.045, 0.925, title, fontsize=32, fontweight="bold", va="center", color=INK)
    y = np.arange(n)
    cols = list(colors) if colors is not None else [BLUE] * n
    ax.barh(y, values, color=cols, height=0.68, zorder=3)
    ax.invert_yaxis()
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=17, color=INK)
    vmin, vmax = min(min(values), 0.0), max(max(values), 0.0)
    span = vmax - vmin
    lo = vmin - (span * 0.20 if vmin < 0 else 0.0)
    ax.set_xlim(lo, vmax + span * 0.15)
    ax.xaxis.set_major_formatter(FuncFormatter(fmt))
    if vmin < 0:
        ax.axvline(0, color="#6B655D", lw=1.4, zorder=4)
    for i, v in enumerate(values):
        off = span * 0.012
        if v >= 0:
            ax.text(v + off, i, fmt(v, 0), va="center", ha="left", fontsize=17, fontweight="bold", color=INK, zorder=5)
        else:
            ax.text(v - off, i, fmt(v, 0), va="center", ha="right", fontsize=17, fontweight="bold", color=INK, zorder=5)
    ax.set_xlabel(x_title, fontsize=19, labelpad=12)
    ax.tick_params(axis="both", labelsize=17, length=0, pad=8)
    ax.grid(axis="x", color=GRID, linewidth=1, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(SPINE)
    ax.set_ylim(n - 0.4, -0.6)
    _footer(fig, source)
    issues = _check_layout(fig, ax, gid)
    fig.savefig(out_png(gid), dpi=120, facecolor=BG)
    plt.close(fig)
    return issues


def render_bars(gid: int, title: str, labels: Sequence[str], values: Sequence[float],
                y_title: str, fmt, source: str, colors: Optional[Sequence[str]] = None,
                label_fmt=None, x_step: int = 1, rot: int = 0, left: float = 0.085,
                width: float = 0.68) -> List[str]:
    _setup_fonts()
    n = len(labels)
    fig = plt.figure(figsize=(16, 9), dpi=120, facecolor=BG)
    bottom = 0.115 if rot == 0 else 0.15
    ax = fig.add_axes([left, bottom, 0.955 - left, 0.865 - bottom], facecolor=BG)
    fig.text(0.045, 0.925, title, fontsize=32, fontweight="bold", va="center", color=INK)
    x = np.arange(n)
    cols = list(colors) if colors is not None else [BLUE] * n
    ax.bar(x, values, color=cols, width=width, zorder=3)
    vmin, vmax = min(min(values), 0.0), max(max(values), 0.0)
    span = max(vmax - vmin, 1e-9)
    ax.set_ylim(vmin - (span * 0.18 if vmin < 0 else 0.0), vmax + span * 0.14)
    if vmin < 0:
        ax.axhline(0, color="#6B655D", lw=1.4, zorder=4)
    if label_fmt is not None:
        for i, v in enumerate(values):
            ax.annotate(label_fmt(v), xy=(i, v), xytext=(0, 6 if v >= 0 else -7), textcoords="offset points",
                        ha="center", va="bottom" if v >= 0 else "top", fontsize=15, fontweight="bold", color=INK)
    ticks = list(range(0, n, max(1, x_step)))
    if (n - 1) not in ticks:
        if ticks and (n - 1) - ticks[-1] < max(1, x_step) * 0.6:
            ticks[-1] = n - 1
        else:
            ticks.append(n - 1)
    ax.set_xticks(ticks)
    ax.set_xticklabels([labels[i] for i in ticks], rotation=rot, ha="right" if rot else "center",
                       rotation_mode="anchor" if rot else "default")
    ax.set_xlim(-0.6, n - 0.4)
    ax.yaxis.set_major_formatter(FuncFormatter(fmt))
    ax.set_ylabel(y_title, fontsize=19, labelpad=12)
    ax.tick_params(axis="both", labelsize=17, length=0, pad=8)
    ax.grid(axis="y", color=GRID, linewidth=1, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(SPINE)
    _footer(fig, source)
    issues = _check_layout(fig, ax, gid)
    fig.savefig(out_png(gid), dpi=120, facecolor=BG)
    plt.close(fig)
    return issues


def render_grouped(gid: int, title: str, labels: Sequence[str], a: Sequence[float], b: Sequence[float],
                   name_a: str, name_b: str, color_a: str, color_b: str, y_title: str, fmt, source: str,
                   x_step: int = 2) -> List[str]:
    _setup_fonts()
    n = len(labels)
    fig = plt.figure(figsize=(16, 9), dpi=120, facecolor=BG)
    left = 0.09
    ax = fig.add_axes([left, 0.115, 0.955 - left, 0.75], facecolor=BG)
    fig.text(0.045, 0.925, title, fontsize=32, fontweight="bold", va="center", color=INK)
    x = np.arange(n)
    w = 0.4
    ax.bar(x - w / 2, a, width=w, color=color_a, zorder=3, label=name_a)
    ax.bar(x + w / 2, b, width=w, color=color_b, zorder=3, label=name_b)
    vmax = max(max(a), max(b), 0)
    ax.set_ylim(0, vmax * 1.22)
    ticks = list(range(0, n, x_step))
    ax.set_xticks(ticks)
    ax.set_xticklabels([labels[i] for i in ticks])
    ax.set_xlim(-0.6, n - 0.4)
    ax.yaxis.set_major_formatter(FuncFormatter(fmt))
    ax.set_ylabel(y_title, fontsize=19, labelpad=12)
    ax.tick_params(axis="both", labelsize=17, length=0, pad=8)
    ax.grid(axis="y", color=GRID, linewidth=1, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(SPINE)
    ax.legend(loc="upper left", frameon=False, fontsize=17, ncol=2)
    _footer(fig, source)
    issues = _check_layout(fig, ax, gid)
    fig.savefig(out_png(gid), dpi=120, facecolor=BG)
    plt.close(fig)
    return issues


def btc_annual(cm: Dict[str, float]):
    ends = year_end_closes(cm)
    rows = []
    for y in range(2011, max(ends) + 1):
        sd, s = ends[y - 1]
        ed, e = ends[y]
        rows.append(dict(year=y, start_date=sd, start=s, end_date=ed, end=e, pct=(e / s - 1) * 100))
    return rows


def chart_01(cm):
    gid = 9000000041
    title = "Bitcoin's Returns After a Down Year"
    ann = {r["year"]: r for r in btc_annual(cm)}
    cur = dt.datetime.now(NY).year
    rows, csv_rows = [], []
    for y in sorted(ann):
        if ann[y]["pct"] < 0 and (y + 1) in ann:
            nxt = ann[y + 1]
            ny = f"{y + 1} YTD" if y + 1 == cur else str(y + 1)
            rows.append([str(y), pct_label(ann[y]["pct"], 1), ny, pct_label(nxt["pct"], 1)])
            csv_rows.append([y, round(ann[y]["pct"], 2), y + 1, nxt["end_date"], round(nxt["pct"], 2)])
    render_table(gid, title, ["Down Year", "Return", "Next Year", "Next Year Return"], rows,
                 [0.22, 0.24, 0.26, 0.28], pct_cols=(1, 3))
    save_csv(gid, ["down_year", "down_year_return_pct", "next_year", "next_year_end_date", "next_year_return_pct"], csv_rows)
    return dict(id=gid, title=title, rows=rows, csv=csv_rows, source="Coin Metrics community API (PriceUSD)")


def chart_02(cm):
    gid = 9000000042
    title = "Bitcoin's 10 Worst Days Since 2014"
    ks = sorted(cm)
    rets = []
    for a, b in zip(ks, ks[1:]):
        if b >= "2014-01-01":
            rets.append((b, (cm[b] / cm[a] - 1) * 100, cm[b]))
    worst = sorted(rets, key=lambda r: r[1])[:10]
    labels = [dt.date.fromisoformat(d).strftime("%b %-d, %Y") for d, _, _ in worst]
    vals = [r[1] for r in worst]
    colors = [ORANGE if d.startswith("2026") else RED for d, _, _ in worst]
    issues = render_hbars(gid, title, labels, vals, "Daily price change",
                          lambda v, pos=None: f"{v:.1f}%", "Source: Coin Metrics", colors=colors, left=0.17)
    save_csv(gid, ["date", "daily_return_pct", "close_usd"], [[d, round(r, 2), round(c, 2)] for d, r, c in worst])
    w2026 = sorted([r for r in rets if r[0].startswith("2026")], key=lambda r: r[1])[:3]
    return dict(id=gid, title=title, worst=[(d, round(r, 2)) for d, r, _ in worst], issues=issues,
                worst_2026=[(d, round(r, 2)) for d, r, _ in w2026], last_date=ks[-1],
                source="Coin Metrics community API (PriceUSD)")


def rsi_series(cm: Dict[str, float], n: int = 14):
    ks = sorted(cm)
    closes = [cm[k] for k in ks]
    gains, losses = [], []
    for a, b in zip(closes, closes[1:]):
        ch = b - a
        gains.append(max(ch, 0.0))
        losses.append(max(-ch, 0.0))
    ag = sum(gains[:n]) / n
    al = sum(losses[:n]) / n

    def rsi(ag, al):
        return 100.0 if al == 0 else 100 - 100 / (1 + ag / al)

    out = [(ks[n], rsi(ag, al))]
    for i in range(n, len(gains)):
        ag = (ag * (n - 1) + gains[i]) / n
        al = (al * (n - 1) + losses[i]) / n
        out.append((ks[i + 1], rsi(ag, al)))
    return [(d, v) for d, v in out if d >= "2014-01-01"]


def add_guides(gid: int, title: str, y_title: str, color: str, dates, vals, lines, left_margin: float) -> List[str]:
    """Line chart with dashed horizontal guide lines, same geometry as _render_line_chart."""
    _setup_fonts()
    fig = plt.figure(figsize=(16, 9), dpi=120, facecolor=BG)
    right_margin = 0.91 - left_margin
    ax = fig.add_axes([left_margin, 0.10, right_margin, 0.76], facecolor=BG)
    fig.text(0.045, 0.925, title, fontsize=32, fontweight="bold", va="center", color=INK)
    dates = pd.Series(pd.to_datetime(list(dates))).reset_index(drop=True)
    vals = pd.Series([float(v) for v in vals]).reset_index(drop=True)
    ax.plot(dates, vals, color=color, lw=2.2, solid_capstyle="round", zorder=3)
    ax.set_ylim(0, 100)
    start_x = dates.iloc[0]
    last_date = dates.iloc[-1]
    span_days = max((last_date - start_x).days, 30)
    ax.set_xlim(start_x, last_date + pd.Timedelta(days=int(span_days * 0.05)))
    ticks = [t for t in pd.date_range(start_x.replace(month=1, day=1), last_date, freq="YS") if t >= start_x]
    ax.set_xticks(ticks)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.get_xticklabels()[0].set_horizontalalignment("left")
    ax.yaxis.set_major_locator(MultipleLocator(10))
    ax.tick_params(axis="both", labelsize=17, length=0, pad=10)
    ax.set_ylabel(y_title, fontsize=19, labelpad=12)
    ax.grid(axis="y", color=GRID, linewidth=1, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(SPINE)
    for lvl, lab, below in lines:
        ax.axhline(lvl, color=AVG, lw=1.8, ls=(0, (6, 5)), zorder=2)
        if below:
            ax.text(start_x + pd.Timedelta(days=int(span_days * 0.012)), lvl - 1.5, lab, fontsize=15,
                    fontweight="bold", color="#6E6555", va="top", ha="left", zorder=4,
                    bbox=dict(facecolor=BG, edgecolor="none", pad=1.5, alpha=0.85))
        else:
            ax.text(start_x + pd.Timedelta(days=int(span_days * 0.012)), lvl + 1.5, lab, fontsize=15,
                    fontweight="bold", color="#6E6555", va="bottom", ha="left", zorder=4,
                    bbox=dict(facecolor=BG, edgecolor="none", pad=1.5, alpha=0.85))
    last_val = float(vals.iloc[-1])
    ax.scatter([last_date], [last_val], s=60, color=color, zorder=5, edgecolor=BG, linewidth=1.2, clip_on=False)
    ax.text(1.016, last_val, f"{last_val:.0f}", transform=ax.get_yaxis_transform(), ha="left", va="center",
            fontsize=19, fontweight="bold", color=color, clip_on=False)
    issues = _check_layout(fig, ax, gid)
    fig.savefig(out_png(gid), dpi=120, facecolor=BG)
    plt.close(fig)
    return issues


def chart_03(cm):
    gid = 9000000043
    title = "Bitcoin 14-Day RSI"
    rows = rsi_series(cm)
    issues = add_guides(gid, title, "14-day RSI", BLUE, [r[0] for r in rows], [r[1] for r in rows],
                        [(30, "Oversold below 30", True), (70, "Overbought above 70", False)], 0.085)
    save_csv(gid, ["date", "rsi_14"], [[d, round(v, 2)] for d, v in rows])
    mn = min(rows, key=lambda r: r[1])
    recent_min = min([r for r in rows if r[0] >= "2026-01-01"], key=lambda r: r[1])
    return dict(id=gid, title=title, latest=f"{rows[-1][1]:.1f} on {rows[-1][0]}", min=(mn[0], round(mn[1], 1)),
                low_2026=(recent_min[0], round(recent_min[1], 1)), issues=issues,
                source="Coin Metrics community API (PriceUSD), Wilder 14-day RSI")


def chart_04(cm):
    gid = 9000000044
    fx = [
        ("US dollar", None, None),
        ("Euro", "DEXUSEU", "usd_per_fx"),
        ("British pound", "DEXUSUK", "usd_per_fx"),
        ("Japanese yen", "DEXJPUS", "fx_per_usd"),
        ("Chinese yuan", "DEXCHUS", "fx_per_usd"),
        ("Canadian dollar", "DEXCAUS", "fx_per_usd"),
        ("Swiss franc", "DEXSZUS", "fx_per_usd"),
        ("Australian dollar", "DEXUSAL", "usd_per_fx"),
        ("South Korean won", "DEXKOUS", "fx_per_usd"),
        ("Indian rupee", "DEXINUS", "fx_per_usd"),
        ("Brazilian real", "DEXBZUS", "fx_per_usd"),
        ("Mexican peso", "DEXMXUS", "fx_per_usd"),
    ]
    series = {sid: fred(sid) for _, sid, _ in fx if sid}
    common_end = min(max(s) for s in series.values())
    end = max(d for d in cm if d <= common_end)
    # Roll over only when Bitcoin and every exchange-rate series cover a date
    # in the new year; until then keep showing the previous year's returns.
    year = int(end[:4])
    title = f"Bitcoin's {year} Return by Currency"
    start = max(d for d in cm if d <= f"{year - 1}-12-31")

    def fx_on(s: Dict[str, float], d: str) -> Tuple[str, float]:
        k = max(x for x in s if x <= d)
        return k, s[k]

    rows = []
    for label, sid, kind in fx:
        if sid is None:
            rows.append((label, (cm[end] / cm[start] - 1) * 100, start, end))
            continue
        s = series[sid]
        k0, v0 = fx_on(s, start)
        k1, v1 = fx_on(s, end)
        if kind == "usd_per_fx":
            p0, p1 = cm[start] / v0, cm[end] / v1
        else:
            p0, p1 = cm[start] * v0, cm[end] * v1
        rows.append((label, (p1 / p0 - 1) * 100, k0, k1))
    rows.sort(key=lambda r: -r[1])
    labels = [r[0] for r in rows]
    vals = [r[1] for r in rows]
    colors = [ORANGE if r[0] == "US dollar" else RED for r in rows]
    end_lbl = dt.date.fromisoformat(end).strftime("%b %-d, %Y")
    issues = render_hbars(gid, title, labels, vals, f"Bitcoin return, Dec 31, {year - 1} to {end_lbl}",
                          lambda v, pos=None: f"{v:.1f}%",
                          "Source: Coin Metrics; Federal Reserve exchange rates (FRED)",
                          colors=colors, left=0.19)
    save_csv(gid, ["currency", "btc_return_pct", "fx_start_date", "fx_end_date"],
             [[a, round(b, 2), c, d] for a, b, c, d in rows])
    return dict(id=gid, title=title, rows=[(a, round(b, 1), c, d) for a, b, c, d in rows], start=start, end=end,
                btc_start=cm[start], btc_end=cm[end], issues=issues,
                source="Coin Metrics PriceUSD; FRED H.10 exchange rates")


def chart_05():
    gid = 9000000045
    title = "Bitcoin Mining Pool Concentration"
    d = json.loads(curl("https://mempool.space/api/v1/mining/pools/3m"))
    pools = sorted(d["pools"], key=lambda p: -p["blockCount"])
    tot = sum(p["blockCount"] for p in pools)
    top = pools[:10]
    rest = sum(p["blockCount"] for p in pools[10:])
    labels = [p["name"] for p in top] + ["All other pools"]
    counts = [p["blockCount"] for p in top] + [rest]
    vals = [100 * c / tot for c in counts]
    colors = [BLUE] * 10 + [AVG]
    issues = render_hbars(gid, title, labels, vals, "Share of blocks mined, last 3 months",
                          lambda v, pos=None: f"{v:.1f}%", "Source: mempool.space", colors=colors, left=0.17)
    save_csv(gid, ["pool", "blocks_3m", "share_pct"], [[l, c, round(v, 2)] for l, c, v in zip(labels, counts, vals)])
    return dict(id=gid, title=title, total_blocks=tot, top2=round(vals[0] + vals[1], 1),
                rows=[(l, c, round(v, 1)) for l, c, v in zip(labels, counts, vals)], issues=issues,
                source="mempool.space API /api/v1/mining/pools/3m")


def chart_06():
    gid = 9000000046
    title = "Bitcoin Difficulty Adjustments"
    d = json.loads(curl("https://mempool.space/api/v1/mining/difficulty-adjustments/5y"))
    rows = []
    for ts, height, diff, ratio in d:
        day = dt.datetime.fromtimestamp(ts, dt.timezone.utc).date()
        if day >= dt.date(2023, 1, 1):
            rows.append((day, height, diff, (ratio - 1) * 100))
    rows.sort()
    labels = []
    seen_years = set()
    for r in rows:
        if r[0].year not in seen_years:
            seen_years.add(r[0].year)
            labels.append(str(r[0].year))
        else:
            labels.append("")
    labels[-1] = "Dec '26"
    vals = [r[3] for r in rows]
    colors = [TEAL if v >= 0 else RED for v in vals]
    issues = render_bars(gid, title, labels, vals, "Difficulty change", lambda v, p: f"{v:+.0f}%",
                         "Source: mempool.space", colors=colors, x_step=1, left=0.08, width=0.75)
    save_csv(gid, ["date", "block_height", "difficulty", "change_pct"],
             [[r[0].isoformat(), r[1], r[2], round(r[3], 3)] for r in rows])
    return dict(id=gid, title=title, latest=f"{rows[-1][3]:+.2f}% on {rows[-1][0]} (block {rows[-1][1]})",
                prev=f"{rows[-2][3]:+.2f}% on {rows[-2][0]}", n=len(rows), issues=issues,
                source="mempool.space API difficulty adjustments")


def chart_07():
    gid = 9000000047
    title = "Crypto Fear & Greed Index"
    d = json.loads(curl("https://api.alternative.me/fng/?limit=0&format=json"))["data"]
    rows = sorted((dt.datetime.fromtimestamp(int(x["timestamp"]), dt.timezone.utc), int(x["value"]),
                   x["value_classification"]) for x in d)
    issues = add_guides(gid, title, "Index (0 = extreme fear, 100 = extreme greed)", ORANGE,
                        [r[0] for r in rows], [r[1] for r in rows],
                        [(25, "Extreme fear below 25", True), (75, "Extreme greed above 75", False)], 0.075)
    save_csv(gid, ["timestamp_utc", "value", "classification"], [[r[0].isoformat(), r[1], r[2]] for r in rows])
    return dict(id=gid, title=title, latest=f"{rows[-1][1]} ({rows[-1][2]}) at {rows[-1][0].isoformat()}",
                prev=[(r[0].date().isoformat(), r[1]) for r in rows[-4:]], start=str(rows[0][0].date()), issues=issues,
                source="Alternative.me Crypto Fear & Greed Index API")


def chart_08():
    gid = 9000000048
    title = "CME Bitcoin Futures Open Interest"
    url = ("https://publicreporting.cftc.gov/resource/gpe5-46if.json?$where=cftc_contract_market_code='133741'"
           "&$select=report_date_as_yyyy_mm_dd,open_interest_all&$order=report_date_as_yyyy_mm_dd%20ASC&$limit=5000")
    d = json.loads(curl(url))
    rows = [(x["report_date_as_yyyy_mm_dd"][:10], int(x["open_interest_all"])) for x in d]
    dates = pd.Series(pd.to_datetime([r[0] for r in rows]))
    vals = pd.Series([float(r[1]) for r in rows])
    _render_line_chart(
        gid=gid, out_png=out_png(gid), title=title, dates=dates, vals=vals,
        y_title="Open interest (contracts)", y_fmt=lambda v, p: f"{v:,.0f}",
        latest_fmt=lambda v: f"{v:,.0f}", line_color=NAVY, y_min=0, x_freq="YS", right_pad_frac=0.06,
    )
    save_csv(gid, ["report_date", "open_interest_contracts"], rows)
    pk = max(rows, key=lambda r: r[1])
    return dict(id=gid, title=title, latest=f"{rows[-1][1]:,} contracts on {rows[-1][0]}", peak=pk,
                start=rows[0], source="CFTC Commitments of Traders, disaggregated futures-only (code 133741)")


def chart_09():
    gid = 9000000049
    title = "Strategy (MSTR) Returns By Year"
    raw = _fetch_yahoo_period("MSTR", start_year=2009)
    now = dt.datetime.now(NY)
    today = now.date()
    cutoff = (today if (now.hour, now.minute) >= (16, 15) else today - dt.timedelta(days=1)).isoformat()
    series = {d: round(v["c"], 2) for d, v in raw.items() if d <= cutoff}
    ends = year_end_closes(series)
    rows, cells = [], []
    for y in range(2020, max(ends) + 1):
        sd, s = ends[y - 1]
        ed, e = ends[y]
        pct = (e / s - 1) * 100
        rows.append([y, sd, s, ed, e, round(pct, 4)])
        lab = f"{y} YTD" if (y == today.year and not ed.endswith("-12-31")) else str(y)
        cells.append([lab, f"${s:,.2f}", f"${e:,.2f}", pct_label(pct)])
    _render_btc_returns_by_year(out_png=out_png(gid), title=title,
                                col_labels=["Year", "Year Start", "Year End", "% Change"], cell_rows=cells)
    save_csv(gid, ["year", "start_date", "year_start", "end_date", "year_end", "pct_change"], rows)
    return dict(id=gid, title=title, cells=cells, latest=f"${rows[-1][4]} on {rows[-1][3]} ({cells[-1][3]})",
                source="Daily closes, split-adjusted (Yahoo feed, not credited)")


def chart_10():
    gid = 9000000050
    title = "Corporate Bitcoin Holdings by Country"
    d = json.load(open(os.path.join(REPO_ROOT, "btctop100.json")))
    names = {"US": "United States", "JP": "Japan", "CN": "China", "HK": "Hong Kong", "CA": "Canada",
             "BR": "Brazil", "SG": "Singapore", "SE": "Sweden", "FR": "France", "UK": "United Kingdom",
             "NL": "Netherlands", "IL": "Israel", "NO": "Norway", "KR": "South Korea", "AE": "UAE",
             "DE": "Germany", "GI": "Gibraltar", "TR": "Turkey", "AU": "Australia", "TH": "Thailand",
             "ES": "Spain", "PL": "Poland"}
    agg: Dict[str, List[float]] = {}
    for c in d["companies"]:
        a = agg.setdefault(c["country"], [0, 0])
        a[0] += c["btc"] or 0
        a[1] += 1
    order = sorted(agg, key=lambda k: -agg[k][0])
    top = order[:10]
    rest = order[10:]
    labels = [names.get(k, k) for k in top]
    vals = [agg[k][0] for k in top]
    if rest:
        labels.append(f"Other ({len(rest)} countries)")
        vals.append(sum(agg[k][0] for k in rest))
    tot = sum(agg[k][0] for k in agg)
    issues = render_hbars(gid, title, labels, vals, "Bitcoin held by public companies",
                          lambda v, pos=None: f"{v:,.0f}",
                          "Source: company filings, via Chartmaker top-100 corporate Bitcoin holdings",
                          left=0.17)
    save_csv(gid, ["country", "btc", "companies"], [[k, agg[k][0], agg[k][1]] for k in order])
    strat = next(c for c in d["companies"] if c["ticker"] == "MSTR")
    return dict(id=gid, title=title, total=tot, us=agg["US"][0], us_share=round(100 * agg["US"][0] / tot, 1),
                strategy=strat["btc"], fetchedAt=d["fetchedAt"], n=len(d["companies"]), issues=issues,
                rows=list(zip(labels, vals)), source="btctop100.json (company filings)")


def chart_11():
    gid = 9000000051
    title = "Tesla vs. SpaceX Bitcoin Holdings"
    d = json.load(open(os.path.join(REPO_ROOT, "btctop100.json")))
    spx = next(c for c in d["companies"] if c["ticker"] == "SPCX")
    tsla = next(c for c in d["companies"] if c["ticker"] == "TSLA")
    labels = ["SpaceX", "Tesla"]
    vals = [float(spx["btc"]), float(tsla["btc"])]
    issues = render_bars(gid, title, labels, vals, "Bitcoin held", lambda v, p: f"{v:,.0f}",
                         "Source: SEC Form 10-Q filings (Q3 2026)", colors=[NAVY, RED],
                         label_fmt=lambda v: f"{v:,.0f} BTC", left=0.09, width=0.45)
    save_csv(gid, ["company", "btc", "as_of", "source"],
             [[spx["name"], spx["btc"], spx["asOf"], spx["source"]], [tsla["name"], tsla["btc"], tsla["asOf"], tsla["source"]]])
    return dict(id=gid, title=title, spacex=(spx["btc"], spx["asOf"], spx["source"]),
                tesla=(tsla["btc"], tsla["asOf"], tsla["source"]), issues=issues)


def _form4_rows():
    idx = json.load(open(os.path.join(RAW, "f4_index.json")))
    skip = {"0001209191-21-053889", "0001825170-26-000002"}  # duplicate filing; superseded by 4/A
    out = []
    seen = set()
    for filed, form, acc in idx:
        if acc in skip or acc in seen:
            continue
        seen.add(acc)
        root = ET.parse(os.path.join(RAW, "f4", f"{acc}.xml")).getroot()
        owner = "; ".join(o.findtext("reportingOwnerId/rptOwnerName") or "" for o in root.findall("reportingOwner"))
        for t in root.iter("nonDerivativeTransaction"):
            code = t.findtext("transactionCoding/transactionCode")
            if code not in ("P", "S"):
                continue
            sec = t.findtext("securityTitle/value") or ""
            sh = float(t.findtext("transactionAmounts/transactionShares/value") or 0)
            px = float(t.findtext("transactionAmounts/transactionPricePerShare/value") or 0)
            out.append(dict(owner=owner, date=t.findtext("transactionDate/value"), code=code, sec=sec,
                            shares=sh, price=px, value=sh * px, acc=acc))
    return out


def chart_12():
    gid = 9000000052
    title = "Strategy Insider Open-Market Trades"
    tx = _form4_rows()
    common = [t for t in tx if t["sec"].startswith("Class A Common")]
    pref_buys = [t for t in tx if t["code"] == "P" and not t["sec"].startswith("Class A Common")]
    q: Dict[str, List[float]] = {}
    for y in range(2020, 2027):
        for qq in range(1, 5):
            q[f"{y}Q{qq}"] = [0.0, 0.0]
    for t in common:
        y, m = int(t["date"][:4]), int(t["date"][5:7])
        key = f"{y}Q{(m - 1) // 3 + 1}"
        if key in q:
            q[key][0 if t["code"] == "P" else 1] += t["value"]
    keys = list(q)
    labels = [f"Q{k[-1]} '{k[2:4]}" for k in keys]
    buys = [q[k][0] / 1e6 for k in keys]
    sells = [q[k][1] / 1e6 for k in keys]
    issues = render_grouped(gid, title, labels, buys, sells, "Open-market buys", "Open-market sells",
                            GREEN, RED, "Class A common stock ($ millions)", lambda v, p: f"${v:,.0f}M",
                            "Source: SEC EDGAR Form 4 filings", x_step=2)
    save_csv(gid, ["quarter", "buys_usd", "sells_usd"], [[k, round(q[k][0], 2), round(q[k][1], 2)] for k in keys])
    common_buys = [(t["date"], t["owner"], round(t["value"] / 1e6, 3)) for t in common if t["code"] == "P"]
    return dict(id=gid, title=title, quarters={k: [round(v[0] / 1e6, 2), round(v[1] / 1e6, 2)] for k, v in q.items()},
                common_buys=common_buys, pref_buy_count=len(pref_buys),
                pref_buy_usd_m=round(sum(t["value"] for t in pref_buys) / 1e6, 2),
                last_trade=max(t["date"] for t in common), issues=issues,
                source="SEC EDGAR Form 4 XML, Strategy CIK 1050446")


def _annual_revenue(fn: str, concepts: Sequence[str]) -> Dict[int, Tuple[float, str]]:
    d = json.load(open(os.path.join(RAW, fn)))
    g = d["facts"]["us-gaap"]
    out: Dict[int, Tuple[float, str, str]] = {}
    for c in concepts:
        if c not in g:
            continue
        for u in g[c]["units"].get("USD", []):
            if u["form"] not in ("10-K", "10-K/A") or "start" not in u:
                continue
            s = dt.date.fromisoformat(u["start"])
            e = dt.date.fromisoformat(u["end"])
            if not 350 <= (e - s).days <= 380:
                continue
            prev = out.get(e.year)
            if prev is None or u["filed"] >= prev[1]:
                out[e.year] = (float(u["val"]), u["filed"], c)
    return {y: (v[0], v[2]) for y, v in out.items()}


def chart_13():
    gid = 9000000053
    title = "Strategy Software Revenue by Year"
    rev = _annual_revenue("mstr_facts.json", ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"])
    years = [y for y in sorted(rev) if y >= 2012]
    vals = [rev[y][0] / 1e6 for y in years]
    issues = render_bars(gid, title, [str(y) for y in years], vals, "Revenue ($ millions)",
                         lambda v, p: f"${v:,.0f}M", "Source: SEC EDGAR, Strategy 10-K filings",
                         label_fmt=lambda v: f"${v:,.0f}M")
    save_csv(gid, ["year", "revenue_usd", "concept"], [[y, rev[y][0], rev[y][1]] for y in years])
    return dict(id=gid, title=title, latest=f"{years[-1]}: ${vals[-1]:,.1f}M",
                rows=list(zip(years, [round(v, 1) for v in vals])), issues=issues,
                source="SEC XBRL company facts, CIK 1050446")


def chart_14():
    gid = 9000000054
    title = "Coinbase Annual Revenue"
    rev = _annual_revenue("coin_facts.json", ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"])
    years = sorted(rev)
    vals = [rev[y][0] / 1e9 for y in years]
    issues = render_bars(gid, title, [str(y) for y in years], vals, "Revenue ($ billions)",
                         lambda v, p: f"${v:,.0f}B", "Source: SEC EDGAR, Coinbase 10-K filings",
                         label_fmt=lambda v: f"${v:,.2f}B", width=0.6)
    save_csv(gid, ["year", "revenue_usd", "concept"], [[y, rev[y][0], rev[y][1]] for y in years])
    return dict(id=gid, title=title, latest=f"{years[-1]}: ${vals[-1]:,.3f}B",
                rows=list(zip(years, [round(v, 3) for v in vals])), issues=issues,
                source="SEC XBRL company facts, CIK 1679788")


def main():
    os.makedirs(RAW, exist_ok=True)
    cm = coinmetrics_btc()
    steps = [
        ("01", lambda: chart_01(cm)),
        ("02", lambda: chart_02(cm)),
        ("03", lambda: chart_03(cm)),
        ("04", lambda: chart_04(cm)),
        ("05", chart_05),
        ("06", chart_06),
        ("07", chart_07),
        ("08", chart_08),
        ("09", chart_09),
        ("10", chart_10),
        ("11", chart_11),
        ("12", chart_12),
        ("13", chart_13),
        ("14", chart_14),
    ]
    res = {}
    for name, fn in steps:
        try:
            res[name] = fn()
        except Exception as exc:  # noqa: BLE001
            import traceback
            res[name] = {"error": repr(exc), "tb": traceback.format_exc()[-800:]}
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
