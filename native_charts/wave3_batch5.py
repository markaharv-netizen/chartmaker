#!/usr/bin/env python3
"""Wave 3 Batch 5 native Python chart generators: the final 15 bot3 monthly / quarterly tabs.

bot3 (My Bot's Sheets):
  Bitcoin Monthly returns            heatmap table (canonical CSV of month-end returns, Yahoo BTC-USD)
  BTC vs Global M2                   BTC YoY (live Yahoo BTC-USD, 1st-of-month close) vs 12-country Global M2 YoY
                                     (canonical CSV of the 12-country USD sum)
  Foreign Holders of US Treasuries   live US Treasury TIC (mfhhis01.txt history + slt_table5.txt latest months),
                                     % change since Jan 2020; canonical CSV fallback
  M1 by country and Bitcoin          centered table PNG (canonical CSV, CEIC M1 + Bitcoin market cap)
  Tether Reserves                    3 charts: US Treasury bills, market cap (canonical CSV + live DefiLlama
                                     USDT circulating), estimated BTC holdings (Tether attestations)
  MSTR / TSLA / SPCX Largest Shareholders, BTC ETF Largest Holders
                                     Steve's dark "Who Owns ..." 13F cards (canonical CSV of Q3 2026 13Fs)
  Hyperscaler FCF (estimates)        canonical CSV (10-K actuals + Steve estimates)
  SpaceX Free Cash Flow / Capex      canonical CSV (S-1 actuals + Steve SPCX DCF base case)
  Options OI % of Market Cap         canonical CSV (Steve's monthly Nasdaq option-chain screen)
  Tesla Delivery Growth              canonical CSV (Tesla 10-K / Q4 delivery releases)
  TSLA Quarterly Deliveries          canonical CSV (Tesla quarterly delivery releases), 2 charts

Every tab writes / refreshes its canonical CSV in data/charts/bot3/, renders the full PNG(s) +
thumbnail, and refreshes the interactive JSON where the tab has one.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import os
import re
import statistics
import subprocess
import sys
import time
from typing import Callable, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DEFAULT = os.path.dirname(SCRIPT_DIR)
if REPO_DEFAULT not in sys.path:
    sys.path.insert(0, REPO_DEFAULT)

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
from PIL import Image, ImageDraw, ImageFont

from native_charts.pipeline import build_thumbnail, write_csv
from native_charts.wave2_batch1 import _S, render_chart
from native_charts.wave3_batch3 import _guard_layout
from native_charts.wave3_batch4 import (_csv_path, _curl, _f, _full_png, _json_path, _num, _r, _read_csv,
                                        _thumb, _update_json, render_period_columns)

BOOK = "bot3"
WORKBOOK = "My Bot's Sheets"


def _png_n(repo: str, gid: int, n: int) -> str:
    return os.path.join(repo, "static", "sheets", "full", BOOK, "%d.png" % gid if n <= 1 else "%d_%d.png" % (gid, n))


def _json_n(repo: str, gid: int, n: int) -> str:
    return os.path.join(repo, "static", "sheets", "data", BOOK, "%d.json" % gid if n <= 1 else "%d_%d.json" % (gid, n))


def _update_json_n(repo: str, gid: int, n: int, categories, series_data, source: str,
                   series_names: Optional[Sequence[str]] = None, title: Optional[str] = None) -> None:
    p = _json_n(repo, gid, n)
    with open(p, encoding="utf-8") as f:
        doc = json.load(f)
    assert len(doc["series"]) == len(series_data), (gid, n, len(doc["series"]), len(series_data))
    doc["categories"] = list(categories)
    for i, (s, data) in enumerate(zip(doc["series"], series_data)):
        s["data"] = list(data)
        if series_names:
            s["name"] = series_names[i]
    if title:
        doc["title"] = title
    doc["x"] = {"title": ""}
    doc["subtitle"] = ""
    from scripts.interactive_sources import clean_interactive_source
    doc["source"] = clean_interactive_source(source)
    doc["generated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")


def _serial_to_iso(n) -> str:
    return (dt.date(1899, 12, 30) + dt.timedelta(int(float(n)))).isoformat()


def _today() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


def _madd(m: str, k: int) -> str:
    y, mo = int(m[:4]), int(m[5:7])
    t = y * 12 + (mo - 1) + k
    return "%04d-%02d-01" % (t // 12, t % 12 + 1)


# ---------------------------------------------------------------------------
# Yahoo BTC-USD daily closes (full history since 2014-09-17)
# ---------------------------------------------------------------------------
def _yahoo_btc_daily(cache: dict) -> Dict[dt.date, float]:
    if "btc_daily" not in cache:
        raw = _curl("https://query1.finance.yahoo.com/v8/finance/chart/BTC-USD?period1=1356912000&period2=%d&interval=1d"
                    % int(time.time() + 86400))
        j = json.loads(raw)["chart"]["result"][0]
        out = {}
        for t, c in zip(j["timestamp"], j["indicators"]["quote"][0]["close"]):
            if c is not None:
                out[dt.datetime.fromtimestamp(t, dt.timezone.utc).date()] = float(c)
        cache["btc_daily"] = out
    return cache["btc_daily"]


def _month_end_closes(daily: Dict[dt.date, float]) -> Dict[Tuple[int, int], Tuple[dt.date, float]]:
    out: Dict[Tuple[int, int], Tuple[dt.date, float]] = {}
    for d in sorted(daily):
        out[(d.year, d.month)] = (d, daily[d])
    return out


def _first_of_month_closes(daily: Dict[dt.date, float]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for d in sorted(daily):
        if d.day == 1:
            out[d.isoformat()] = daily[d]
    return out


# ---------------------------------------------------------------------------
# Generic column renderer (single or grouped, +/- colours, value labels)
# ---------------------------------------------------------------------------
def render_columns(
    out_png: str, title: str, y_title: str, labels: Sequence[str],
    series: Sequence[Tuple[str, Sequence[Optional[float]], str]], source_line: str,
    y_fmt: Optional[Callable[[float], str]] = None,
    label_fmt: Optional[Callable[[float], str]] = None,
    neg_color: Optional[str] = None,
    bg: str = "#FFFFFF", grid: str = "#E5E7EB", ink: str = "#111827", tick: str = "#374151",
    value_labels: bool = True, label_colors: Optional[Sequence[str]] = None,
    highlight: Optional[Dict[int, str]] = None, highlight_label_color: Optional[str] = None,
    estimates_from: Optional[int] = None, estimates_color: str = "#F7D9CC",
    shade_last: bool = False, rotate: bool = False, y_axis_visible: bool = True,
    legend: bool = True, figsize: Tuple[float, float] = (12.8, 7.2), dpi: int = 150,
    zero_line: bool = True, source_color: str = "#6B7280", end_label_only: bool = False,
    last_alpha: Optional[float] = None,
    delivery_estimates: Optional[Dict[int, float]] = None,
    delivery_quarters: Optional[Sequence[str]] = None,
    hide_footer: bool = False,
    auto_rotate: bool = False,
    grouped_width: float = 0.72,
    legend_above: bool = False,
    tight_bottom: bool = False,
) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.linewidth": 1.0})
    fig, ax = plt.subplots(figsize=figsize, dpi=dpi, facecolor=bg)
    ax.set_facecolor(bg)
    n = len(labels)
    k = len(series)
    xs = list(range(n))
    width = grouped_width / k if k > 1 else 0.66
    allv: List[float] = [0.0]
    bars_info = []
    for j, (name, vals, color) in enumerate(series):
        offs = (j - (k - 1) / 2) * width
        cols = []
        for i, v in enumerate(vals):
            c = color
            if neg_color and v is not None and v < 0:
                c = neg_color
            if highlight and i in highlight:
                c = highlight[i]
            cols.append(c)
        bars = ax.bar([x + offs for x in xs], [0 if v is None else v for v in vals], width=width * (0.9 if k > 1 else 1.0),
                      color=cols, label=name, zorder=3)
        if shade_last and n:
            bars[-1].set_alpha(last_alpha or 0.55)
        if delivery_estimates:
            from matplotlib.colors import to_rgb
            for i, v in delivery_estimates.items():
                fg, back = to_rgb(cols[i]), to_rgb(bg)
                faded = tuple(b + 0.40 * (f - b) for f, b in zip(fg, back))
                bars[i].set_facecolor(faded)
                bars[i].set_edgecolor(cols[i])
                bars[i].set_linewidth(1.5)
                bars[i].set_linestyle((0, (4, 2)))
        bars_info.append((offs, vals, cols))
        allv.extend(float(v) for v in vals if v is not None)
    lo, hi = min(allv), max(allv)
    rng = (hi - lo) or 1.0
    ax.set_ylim(lo - rng * (0.16 if lo < 0 else 0.0), hi + rng * (0.14 if hi > 0 else 0.05))
    if delivery_estimates:
        ax.set_ylim(top=hi + rng * 0.32)
    if lo < 0 and zero_line:
        ax.axhline(0, color="#6B7280", linewidth=1.1, zorder=4)
    if estimates_from is not None:
        ax.axvspan(estimates_from - 0.5, n - 0.4, color=estimates_color, alpha=0.7, zorder=0)
        y0, y1 = ax.get_ylim()
        ax.text(estimates_from - 0.4, y1 - (y1 - y0) * 0.05, "Estimates", fontsize=15, color=tick, va="top", ha="left")
    if y_fmt and y_axis_visible:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: y_fmt(v)))
    for sp in ("top", "left", "right"):
        ax.spines[sp].set_visible(False)
    ax.spines["bottom"].set_color("#9CA3AF")
    if y_axis_visible:
        ax.grid(axis="y", color=grid, linewidth=1.0, zorder=1)
    else:
        ax.set_yticks([])
        ax.spines["bottom"].set_visible(False)
    ax.grid(axis="x", visible=False)
    ax.set_axisbelow(True)
    if value_labels:
        y0, y1 = ax.get_ylim()
        span = y1 - y0
        for j, (offs, vals, cols) in enumerate(bars_info):
            for i, v in enumerate(vals):
                if v is None:
                    continue
                if end_label_only and i != max(ii for ii, vv in enumerate(vals) if vv is not None):
                    continue
                txt = (label_fmt or (lambda z: "%.1f" % z))(float(v))
                col = cols[i] if k > 1 else ink
                if highlight and i in highlight and highlight_label_color:
                    col = highlight_label_color
                if label_colors:
                    col = label_colors[i]
                if v >= 0:
                    ax.text(i + offs, v + span * 0.012, txt, ha="center", va="bottom", fontsize=15,
                            fontweight="bold", color=col, zorder=5)
                else:
                    ax.text(i + offs, v - span * 0.012, txt, ha="center", va="top", fontsize=15,
                            fontweight="bold", color=col, zorder=5)
    ax.set_xlim(-0.6, n - 0.4)
    if rotate:
        ax.set_xticks(xs)
        ax.set_xticklabels(labels, fontsize=15, color=tick, rotation=90)
    elif n > 16:
        rotate = True
        ax.set_xticks(xs)
        ax.set_xticklabels(labels, fontsize=15, color=tick, rotation=90)
    elif n > 26:
        step = max(1, -(-n // 13))
        idx = list(range(n - 1, -1, -step))[::-1]
        ax.set_xticks(idx)
        ax.set_xticklabels([labels[i] for i in idx], fontsize=15, color=tick)
    else:
        ax.set_xticks(xs)
        ax.set_xticklabels(labels, fontsize=15, color=tick)
    ax.tick_params(axis="y", labelsize=15, colors=tick, length=0, pad=8)
    ax.tick_params(axis="x", length=0 if not y_axis_visible else 4, color="#9CA3AF", pad=8)
    if y_title and y_axis_visible:
        ax.set_ylabel(y_title, fontsize=16, color=tick, labelpad=12)
    ax.set_title(title, loc="left", fontsize=21, fontweight="bold", color=ink, pad=22)
    if legend and k > 1:
        if legend_above:
            ax.legend(loc="lower left", bbox_to_anchor=(0, 1.005), ncol=k, frameon=False,
                      fontsize=15, labelcolor=tick, borderaxespad=0, borderpad=0)
            ax.set_title(title, loc="left", fontsize=21, fontweight="bold", color=ink, pad=58)
        else:
            ax.legend(loc="upper left", ncol=k, frameon=False, fontsize=15, labelcolor=tick)
    if delivery_estimates:
        from matplotlib.colors import to_rgb
        from matplotlib.patches import Patch
        y0, y1 = ax.get_ylim()
        span = y1 - y0
        color0 = series[0][2]
        fg, back = to_rgb(color0), to_rgb(bg)
        faded = tuple(b + 0.40 * (f - b) for f, b in zip(fg, back))
        for i, v in sorted(delivery_estimates.items()):
            quarter = delivery_quarters[i]
            lines = []
            if i > 0 and (i - 1) not in delivery_estimates:
                lines.append("%s actual: {:,.0f}".format(series[0][1][i - 1]) % _tesla_short_quarter(delivery_quarters[i - 1]))
            lines.append("%sE: {:,.0f}".format(v) % _tesla_short_quarter(quarter))
            ax.text(n - 0.45, y1 - span * 0.025, "\n".join(lines),
                    ha="right", va="top", fontsize=15, fontweight="bold", color=ink,
                    linespacing=1.35, multialignment="left", zorder=6,
                    bbox=dict(facecolor=bg, edgecolor="none", pad=2))
        ax.legend(handles=[
            Patch(facecolor=color0, label="Actual deliveries"),
            Patch(facecolor=faded, edgecolor=color0, linewidth=1.5, linestyle=(0, (4, 2)),
                  label="Consensus estimate"),
        ], loc="upper left", frameon=True, facecolor=bg, edgecolor="none",
                  framealpha=1, fontsize=15, labelcolor=tick)
    if not hide_footer:
        fig.text(0.06, 0.03, source_line, fontsize=15, color=source_color, ha="left", va="bottom")
    bottom = 0.15
    if rotate or n > 16:
        bottom = 0.30
    if any("\n" in str(l) for l in labels):
        bottom = max(bottom, 0.24)
    fig.subplots_adjust(left=0.09 if y_axis_visible else 0.04, right=0.97, top=0.88, bottom=bottom)
    if tight_bottom:
        fig.canvas.draw()
        rend = fig.canvas.get_renderer()
        lowest = min(t.get_window_extent(rend).y0 for t in ax.get_xticklabels() if t.get_visible() and t.get_text())
        tight = (ax.bbox.y0 - lowest + 24 * dpi / 150.0) / fig.bbox.height
        fig.subplots_adjust(bottom=tight)
    if auto_rotate and n:
        fig.canvas.draw()
        rend = fig.canvas.get_renderer()
        ticks = ax.get_xticklabels()
        for t in ticks:
            t.set_rotation(0)
            t.set_ha("center")
        fig.canvas.draw()
        boxes = [t.get_window_extent(rend) for t in ticks]
        horizontal = all(
            boxes[i].x1 + 4 <= boxes[i + 1].x0 for i in range(len(boxes) - 1)
        ) and boxes[0].x0 >= 0 and boxes[-1].x1 <= fig.bbox.width
        if not horizontal:
            for t in ticks:
                t.set_rotation(90)
                t.set_ha("center")
                t.set_va("center_baseline")
    fig.savefig(out_png, dpi=dpi, facecolor=bg)
    plt.close(fig)


# ===========================================================================
# Bitcoin Monthly returns — heatmap table renderer (ported from
# /workspace/btc_monthly_returns_table/render.py, the approved library render)
# ===========================================================================
BMR_WHITE = (255, 255, 255)
BMR_BLACK = (0, 0, 0)
BMR_GREEN = (0x51, 0xCC, 0x8B)
BMR_RED = (0xFB, 0x71, 0x71)
BMR_GRAY = (0xD9, 0xD9, 0xD9)
BMR_SOURCE = (102, 102, 102)
BMR_FONT_REG = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
BMR_FONT_BOLD = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
BMR_MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
BMR_PCT = re.compile(r"^[+-]?\d+%$")

BMR_TITLE_PT, BMR_CELL_PT, BMR_SOURCE_PT = 26, 15, 15
BMR_MIN_PT = 15


def bmr_validate(doc: dict) -> None:
    if not str(doc.get("title") or "").strip():
        raise ValueError("table has no title")
    if list(doc.get("months") or []) != BMR_MONTHS:
        raise ValueError("month headers are not January..December")
    years = doc.get("years") or []
    if len(years) < 14:
        raise ValueError("expected at least 14 year rows (2013..current)")
    labels = [int(r[0]) for r in years]
    if labels != sorted(labels, reverse=True) or labels[-1] != 2013:
        raise ValueError("years must run newest-first down to 2013: %r" % labels)
    if any(b - a != -1 for a, b in zip(labels, labels[1:])):
        raise ValueError("year rows have a gap: %r" % labels)
    for r in years:
        if len(r) != 13:
            raise ValueError("year %s does not have 12 month cells" % r[0])
        cells = r[1:]
        for c in cells:
            if c and not BMR_PCT.match(c):
                raise ValueError("year %s has a non-percent cell %r" % (r[0], c))
        # Only trailing months of the newest year may be blank.
        if r is not years[0] and not all(cells):
            raise ValueError("year %s has blank months" % r[0])
    first = years[0][1:]
    seen_blank = False
    for c in first:
        if not c:
            seen_blank = True
        elif seen_blank:
            raise ValueError("newest year has a filled month after a blank one")
    stats = doc.get("stats") or []
    if [s[0] for s in stats] != ["Average", "Median"]:
        raise ValueError("expected Average and Median rows")
    for s in stats:
        if len(s) != 13 or not all(BMR_PCT.match(c) for c in s[1:]):
            raise ValueError("%s row is incomplete" % s[0])


def bmr_load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.bmr_load(f)
    bmr_validate(doc)
    return doc


def bmr_from_csv(text: str) -> dict:
    """Parse the connector's CSV of 'Bitcoin Monthly returns'!A1:O25."""
    rows = list(csv.reader(io.StringIO(text)))
    title, months, years, stats, source = "", None, [], [], ""
    for r in rows:
        r = [c.strip() for c in r] + [""] * 16
        if not title and r[2] and not r[1] and r[2] != "January":
            title = r[2]
        elif r[2] == "January":
            months = r[2:14]
        elif re.fullmatch(r"\d{4}", r[1]):
            years.append([r[1]] + r[2:14])
        elif r[1] in ("Average", "Median"):
            stats.append([r[1]] + r[2:14])
        elif r[1].startswith("@"):
            source = r[1]
    doc = {"title": title, "source": source or "@thepowerfulHRV",
           "months": months, "years": years, "stats": stats}
    bmr_validate(doc)
    return doc


def bmr_fill_for(text: str):
    if not text:
        return BMR_WHITE
    return BMR_GREEN if text.startswith("+") else BMR_RED


def bmr_dashed_rect(d, x0, y0, x1, y1, w, dash, gap):
    def hline(y, xa, xb):
        x = xa
        while x < xb:
            d.line([(x, y), (min(x + dash, xb), y)], fill=BMR_BLACK, width=w)
            x += dash + gap

    def vline(x, ya, yb):
        y = ya
        while y < yb:
            d.line([(x, y), (x, min(y + dash, yb))], fill=BMR_BLACK, width=w)
            y += dash + gap

    hline(y0, x0, x1)
    hline(y1, x0, x1)
    vline(x0, y0, y1)
    vline(x1, y0, y1)


def bmr_render(doc: dict, out_path: str, scale: int = 2) -> str:
    bmr_validate(doc)
    s = scale
    f_title = ImageFont.truetype(BMR_FONT_BOLD, BMR_TITLE_PT * s)
    f_head = ImageFont.truetype(BMR_FONT_BOLD, BMR_CELL_PT * s)
    f_cell = ImageFont.truetype(BMR_FONT_REG, BMR_CELL_PT * s)
    f_bold = ImageFont.truetype(BMR_FONT_BOLD, BMR_CELL_PT * s)
    f_src = ImageFont.truetype(BMR_FONT_REG, BMR_SOURCE_PT * s)
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))

    def tw(text, fnt):
        x0, _, x1, _ = probe.textbbox((0, 0), text, font=fnt)
        return x1 - x0

    pad = 14 * s
    month_w = max(tw(m, f_head) for m in BMR_MONTHS) + 2 * pad
    label_w = max(tw(x, f_bold) for x in ["Average", "Median"] + [r[0] for r in doc["years"]]) + 2 * pad
    row_h = 34 * s
    head_h = 36 * s
    gap_h = 22 * s            # the sheet's blank row 19
    margin = 48 * s
    title_h = 40 * s
    title_gap = 14 * s
    src_gap = 10 * s
    src_h = 22 * s

    table_w = label_w + 12 * month_w
    n_years, n_stats = len(doc["years"]), len(doc["stats"])
    table_h = head_h + n_years * row_h + gap_h + n_stats * row_h
    W = table_w + 2 * margin
    H = margin + title_h + title_gap + table_h + src_gap + src_h + margin
    img = Image.new("RGB", (W, H), BMR_WHITE)
    d = ImageDraw.Draw(img)

    x_tab = margin
    y = margin
    d.text((x_tab, y + title_h // 2), doc["title"].strip(), font=f_title, fill=BMR_BLACK, anchor="lm")
    y += title_h + title_gap

    def cx(col):
        return x_tab + (label_w if col > 0 else 0) + max(col - 1, 0) * month_w

    def cw(col):
        return label_w if col == 0 else month_w

    # Month headers (no header over the year column).
    for i, m in enumerate(BMR_MONTHS, 1):
        d.text((cx(i) + cw(i) / 2, y + head_h / 2), m, font=f_head, fill=BMR_BLACK, anchor="mm")
    y += head_h

    bw, dash, gap = max(1, s), 4 * s, 3 * s

    def row(cells, y, stat=False):
        d.text((cx(0) + label_w / 2, y + row_h / 2), cells[0], font=f_bold, fill=BMR_BLACK, anchor="mm")
        for i, c in enumerate(cells[1:], 1):
            x0, x1 = cx(i), cx(i) + cw(i)
            if not c:
                continue  # unfinished month: white, no border
            d.rectangle([x0, y, x1, y + row_h], fill=BMR_GRAY if stat else bmr_fill_for(c))
            bmr_dashed_rect(d, x0, y, x1, y + row_h, bw, dash, gap)
            d.text(((x0 + x1) / 2, y + row_h / 2), c, font=f_bold if stat else f_cell, fill=BMR_BLACK, anchor="mm")

    for r in doc["years"]:
        row(r, y)
        y += row_h
    y += gap_h
    for r in doc["stats"]:
        row(r, y, stat=True)
        y += row_h

    y += src_gap
    d.text((x_tab, y + src_h // 2), str(doc.get("source") or "@thepowerfulHRV"), font=f_src, fill=BMR_SOURCE, anchor="lm")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    img.save(out_path, "PNG", optimize=True)
    return out_path




def _pct_label(v: Optional[float]) -> str:
    if v is None:
        return ""
    p = int(round(v * 100))
    if p == 0 and v > 0:
        return "+0%"
    if p > 0:
        return "+%d%%" % p
    if p < 0:
        return "-%d%%" % abs(p)
    return "0%"


def run_bot3_1146551181(repo: str, cache: dict) -> dict:
    gid = 1146551181
    path = _csv_path(repo, BOOK, "%d.csv" % gid)
    rows = _read_csv(path)
    vals: Dict[Tuple[int, int], Optional[float]] = {}
    for r in rows:
        vals[(int(r["year"]), int(r["month"]))] = _num(r["monthly_return"])
    mode = "canonical CSV (month-end returns)"
    # Refresh completed months from live Yahoo BTC-USD month-end closes (history before Sep 2014 is pre-Yahoo).
    try:
        me = _month_end_closes(_yahoo_btc_daily(cache))
        today = _today()
        changed = 0
        for (y, m) in sorted(me):
            if (y, m) < (2014, 10):
                continue
            last_day, close = me[(y, m)]
            pm = (y, m - 1) if m > 1 else (y - 1, 12)
            if pm not in me:
                continue
            complete = (last_day.month != today.month or last_day.year != today.year)
            if not complete:
                continue  # current month still open: keep the saved month-to-date value
            ret = close / me[pm][1] - 1
            old = vals.get((y, m))
            if old is None or abs(old - ret) > 0.0005:
                changed += 1
            vals[(y, m)] = ret
        mode = "canonical CSV history + live Yahoo BTC-USD month-end closes (%d cells refreshed)" % changed
    except Exception as exc:
        print("WARN bot3/%d: Yahoo refresh skipped: %s" % (gid, exc), file=sys.stderr)
    years = sorted({y for (y, _) in vals}, reverse=True)
    months = BMR_MONTHS
    write_csv(path, ["year", "month", "month_name", "monthly_return"],
              [[y, m, months[m - 1], "" if vals.get((y, m)) is None else repr(vals[(y, m)])]
               for y in years for m in range(1, 13)])
    doc = {"title": "Bitcoin Monthly returns", "source": "@thepowerfulHRV", "months": list(months), "years": [], "stats": []}
    for y in years:
        doc["years"].append([str(y)] + [_pct_label(vals.get((y, m))) for m in range(1, 13)])
    avg, med = ["Average"], ["Median"]
    for m in range(1, 13):
        col = [vals[(y, m)] for y in years if vals.get((y, m)) is not None]
        avg.append(_pct_label(sum(col) / len(col)) if col else "")
        med.append(_pct_label(statistics.median(col)) if col else "")
    doc["stats"] = [avg, med]
    png = _full_png(repo, BOOK, gid)
    bmr_render(doc, png)
    _thumb(repo, BOOK, gid)
    newest = years[0]
    filled = [m for m in range(1, 13) if vals.get((newest, m)) is not None]
    lm = filled[-1]
    return {"key": "%s/%d" % (BOOK, gid), "tab": "Bitcoin Monthly returns", "latest": "%d-%02d" % (newest, lm),
            "val": "%s %d %s" % (months[lm - 1], newest, _pct_label(vals[(newest, lm)])), "rows": len(years), "mode": mode}


# ===========================================================================
# BTC vs Global M2
# ===========================================================================
def run_bot3_454282423(repo: str, cache: dict) -> dict:
    gid = 454282423
    path = _csv_path(repo, BOOK, "%d.csv" % gid)
    rows = _read_csv(path)
    months = [r["month"] for r in rows]
    btc = {r["month"]: _num(r["btc_usd_first_of_month"]) for r in rows}
    m2 = {r["month"]: _num(r["global_m2_usd_tn"]) for r in rows}
    mode = "canonical CSV (12-country Global M2) + saved BTC prices"
    try:
        live = _first_of_month_closes(_yahoo_btc_daily(cache))
        last = months[-1]
        for mth in sorted(live):
            if mth > last and mth <= _today().isoformat():
                months.append(mth)
        for mth in months:
            if mth in live and mth >= "2016-01-01":
                btc[mth] = live[mth]
        mode = "live Yahoo BTC-USD (1st-of-month close) + canonical CSV 12-country Global M2 (through %s)" % \
            max(m for m in months if m2.get(m) is not None)
    except Exception as exc:
        print("WARN bot3/%d: Yahoo refresh skipped: %s" % (gid, exc), file=sys.stderr)
    # Drop trailing months without a BTC price
    months = [m for m in months if btc.get(m) is not None]
    btc_yoy: List[Optional[float]] = []
    m2_yoy: List[Optional[float]] = []
    for mth in months:
        p = _madd(mth, -12)
        btc_yoy.append((btc[mth] / btc[p] - 1) * 100 if btc.get(p) else None)
        m2_yoy.append((m2[mth] / m2[p] - 1) * 100 if m2.get(mth) and m2.get(p) else None)
    write_csv(path, ["month", "btc_usd_first_of_month", "global_m2_usd_tn", "btc_yoy", "global_m2_yoy"],
              [[m, _f(btc.get(m), 4), _f(m2.get(m), 6),
                "" if a is None else repr(a / 100), "" if b is None else repr(b / 100)]
               for m, a, b in zip(months, btc_yoy, m2_yoy)])
    png = _full_png(repo, BOOK, gid)
    render_chart(
        png, "Bitcoin vs Global M2 — YoY %", "BTC YoY %",
        [_S("BTC YoY % (left)", months, btc_yoy, "#F59E0B", lambda v: "BTC %+.0f%%" % v)],
        "Source: Yahoo Finance BTC-USD; Global M2 = 12-economy M2 in USD (central banks)",
        right=[_S("Global M2 YoY % (right)", months, m2_yoy, "#38BDF8", lambda v: "M2 %+.1f%%" % v)],
        y2_title="Global M2 YoY %",
        left_fmt=lambda v: "%+.0f%%" % v, right_fmt=lambda v: "%+.0f%%" % v,
    )
    # legend
    _add_legend(png, [("BTC YoY % (left)", "#F59E0B"), ("Global M2 YoY % (right)", "#38BDF8")])
    _thumb(repo, BOOK, gid)
    _update_json(repo, BOOK, gid, months, [_r(btc_yoy, 4), _r(m2_yoy, 4)],
                 "Yahoo Finance BTC-USD · 12-country Global M2 in USD · native Python pipeline",
                 series_names=["BTC YoY %", "Global M2 YoY %"])
    li = max(i for i, v in enumerate(btc_yoy) if v is not None)
    lm = max(i for i, v in enumerate(m2_yoy) if v is not None)
    return {"key": "%s/%d" % (BOOK, gid), "tab": "BTC vs Global M2", "latest": months[li],
            "val": "BTC YoY %+.1f%% (%s) / Global M2 YoY %+.2f%% (%s)" % (btc_yoy[li], months[li], m2_yoy[lm], months[lm]),
            "rows": len(months), "mode": mode}


def _add_legend(png: str, items: Sequence[Tuple[str, str]], ncol: Optional[int] = None) -> None:
    """Redraw is not possible after save; instead overlay a compact legend at the top-right using PIL."""
    from PIL import Image as _I, ImageDraw as _D, ImageFont as _F
    im = _I.open(png).convert("RGB")
    W, H = im.size
    d = _D.Draw(im)
    font = _F.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 23)
    ncol = ncol or len(items)
    widths = []
    for name, _ in items:
        bb = d.textbbox((0, 0), name, font=font)
        widths.append(bb[2] - bb[0] + 60)
    rows = [items[i:i + ncol] for i in range(0, len(items), ncol)]
    roww = [sum(widths[i:i + ncol]) for i in range(0, len(items), ncol)]
    y = 112
    for ri, row in enumerate(rows):
        x = W - 60 - roww[ri]
        for name, col in row:
            d.line([(x, y + 14), (x + 34, y + 14)], fill=col, width=6)
            d.text((x + 44, y), name, font=font, fill=(55, 65, 81))
            bb = d.textbbox((0, 0), name, font=font)
            x += bb[2] - bb[0] + 60
        y += 36
    im.save(png, "PNG")


# ===========================================================================
# Foreign Holders of US Treasuries (Treasury TIC)
# ===========================================================================
FH_SERIES = [
    ("Japan", "japan", "#4285F4"),
    ("China, Mainland", "china", "#EA4335"),
    ("United Kingdom", "united_kingdom", "#FBBC04"),
    ("Belgium", "belgium", "#34A853"),
    ("Luxembourg", "luxembourg", "#FF6D01"),
    ("Switzerland", "switzerland", "#46BDC6"),
    ("Canada", "canada", "#7BAAF7"),
    ("Cayman Islands", "cayman_islands", "#F07B72"),
    ("Ireland", "ireland", "#FCD04F"),
    ("France", "france", "#71C287"),
    ("Grand Total", "total_foreign", "#B45309"),
]
FH_LABELS = {"Grand Total": "Total foreign", "China, Mainland": "China"}
FH_BASE = "2020-01-01"
FH_START = "2019-01-01"


def _tic_history(cache: dict) -> Dict[str, Dict[str, float]]:
    if "tic_hist" in cache:
        return cache["tic_hist"]
    txt = _curl("https://ticdata.treasury.gov/Publish/mfhhis01.txt").decode("utf-8", "ignore")
    hist: Dict[str, Dict[str, float]] = {}
    year = None
    for line in txt.splitlines():
        parts = [p.strip() for p in line.split("\t")]
        parts = [p for p in parts if p != ""]
        if not parts:
            continue
        if parts[0] == "Country" and len(parts) > 1 and parts[-1].isdigit():
            year = int(parts[-1])
            continue
        if year is None:
            continue
        name = parts[0].strip('"').strip()
        vals = parts[1:13]
        if len(vals) < 12:
            continue
        for i, v in enumerate(vals):
            try:
                fv = float(v.replace(",", ""))
            except ValueError:
                continue
            hist.setdefault(name, {}).setdefault("%d-%02d-01" % (year, 12 - i), fv)
    cache["tic_hist"] = hist
    return hist


def _tic_latest(cache: dict) -> Dict[str, Dict[str, float]]:
    if "tic_latest" in cache:
        return cache["tic_latest"]
    txt = _curl("https://ticdata.treasury.gov/resource-center/data-chart-center/tic/Documents/slt_table5.txt").decode("utf-8", "ignore")
    out: Dict[str, Dict[str, float]] = {}
    cols: List[str] = []
    for line in txt.splitlines():
        parts = [p.strip() for p in line.split("\t")]
        parts = [p for p in parts if p != ""]
        if not parts:
            continue
        if parts[0] == "Country":
            cols = parts[1:]
            continue
        if not cols:
            continue
        name = parts[0].strip('"').strip()
        for c, v in zip(cols, parts[1:]):
            try:
                out.setdefault(name, {})[c + "-01"] = float(v.replace(",", ""))
            except ValueError:
                continue
    cache["tic_latest"] = out
    return out


def run_bot3_628026316(repo: str, cache: dict) -> dict:
    gid = 628026316
    path = _csv_path(repo, BOOK, "%d.csv" % gid)
    seed = _read_csv(path)
    cols = [c for _, c, _ in FH_SERIES]
    data: Dict[str, Dict[str, Optional[float]]] = {r["month"]: {c: _num(r[c + "_usd_bn"]) for c in cols} for r in seed}
    mode = "canonical CSV (Treasury TIC snapshot)"
    try:
        hist = _tic_history(cache)
        latest = _tic_latest(cache)
        live: Dict[str, Dict[str, float]] = {}
        for tic_name, c, _ in FH_SERIES:
            for src in (hist.get(tic_name, {}), latest.get(tic_name, {})):
                for mth, v in src.items():
                    live.setdefault(mth, {})[c] = v
        # keep saved values where live is missing; live overrides
        for mth, vals in live.items():
            if mth < FH_START:
                continue
            cur = data.setdefault(mth, {c: None for c in cols})
            for c, v in vals.items():
                cur[c] = v
        mode = "live US Treasury TIC: mfhhis01.txt (history) + slt_table5.txt (latest months)"
    except Exception as exc:
        print("WARN bot3/%d: TIC refresh skipped: %s" % (gid, exc), file=sys.stderr)
    # months with a total, contiguous from start
    months = sorted(m for m in data if m >= FH_START and data[m].get("total_foreign") is not None)
    base = data[FH_BASE]
    pct: Dict[str, List[Optional[float]]] = {}
    for _, c, _ in FH_SERIES:
        b = base.get(c)
        pct[c] = [None if (data[m].get(c) is None or not b) else (data[m][c] / b - 1) * 100 for m in months]
    write_csv(path, ["month"] + [c + "_usd_bn" for c in cols],
              [[m] + [_f(data[m].get(c), 1) for c in cols] for m in months])
    names = [FH_LABELS.get(t, t) for t, _, _ in FH_SERIES]
    png = _full_png(repo, BOOK, gid)
    left = [_S(nm, months, pct[c], col, (lambda nm: lambda v: "%s %+.0f%%" % (nm, v))(nm))
            for nm, (_, c, col) in zip(names, FH_SERIES)]
    render_chart(png, "Foreign U.S. Treasury Holdings Since Jan 2020", "Change since Jan 2020 (%)",
                 left, "Source: US Treasury TIC, Major Foreign Holders of Treasury Securities, through %s" % _mlabel_long(months[-1]),
                 left_fmt=lambda v: "%+.0f%%" % v, hline=0.0)
    _thumb(repo, BOOK, gid)
    _update_json(repo, BOOK, gid, months, [_r(pct[c], 4) for c in cols],
                 "US Treasury TIC Major Foreign Holders · native Python pipeline", series_names=names)
    return {"key": "%s/%d" % (BOOK, gid), "tab": "Foreign Holders of US Treasuries", "latest": months[-1],
            "val": "; ".join("%s %+.1f%%" % (nm, pct[c][-1]) for nm, c in zip(names, cols) if pct[c][-1] is not None),
            "rows": len(months), "mode": mode}


def _mlabel_long(m: str) -> str:
    d = dt.date.fromisoformat(m)
    return d.strftime("%b %Y")


# ===========================================================================
# M1 by country and Bitcoin — centered table PNG
# ===========================================================================
def render_m1_table(out_png: str, rows: Sequence[Sequence[str]], highlight: Dict[int, str], source_line: str) -> None:
    headers = ["Rank", "Country / union", "M1 (USD)"]
    aligns = ["center", "left", "right"]
    widths = [0.18, 0.47, 0.35]
    n = len(rows)
    s = 2
    W = 800 * s
    margin = 64 * s
    title_lines = ["M1 (narrow money) by country vs", "Bitcoin, in USD trillion"]
    title_lh = 58 * s
    head_h = 64 * s
    row_h = 54 * s
    top = margin
    table_top = top + len(title_lines) * title_lh + 22 * s
    table_h = head_h + n * row_h
    src_gap = 22 * s
    src_h = 26 * s
    H = table_top + table_h + src_gap + src_h + margin
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    fb = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    fr = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    f_title = ImageFont.truetype(fb, 36 * s)
    f_head = ImageFont.truetype(fb, 25 * s)
    f_cell = ImageFont.truetype(fr, 25 * s)
    f_bold = ImageFont.truetype(fb, 25 * s)
    f_src = ImageFont.truetype(fr, 16 * s)
    x0 = margin
    tw = W - 2 * margin
    for i, t in enumerate(title_lines):
        d.text((x0, top + i * title_lh), t, font=f_title, fill=(17, 17, 17))

    def cell(x, w, y, h, text, font, fill, align):
        bb = d.textbbox((0, 0), text, font=font)
        th = bb[3] - bb[1]
        cy = y + h / 2 - th / 2 - bb[1]
        if align == "left":
            d.text((x + 18 * s, cy), text, font=font, fill=fill)
        elif align == "right":
            d.text((x + w - 18 * s - (bb[2] - bb[0]), cy), text, font=font, fill=fill)
        else:
            d.text((x + w / 2 - (bb[2] - bb[0]) / 2 - bb[0], cy), text, font=font, fill=fill)

    d.rectangle([x0, table_top, x0 + tw, table_top + head_h], fill=(91, 44, 158))
    x = x0
    for htxt, a, wf in zip(headers, aligns, widths):
        cell(x, tw * wf, table_top, head_h, htxt, f_head, "white", a)
        x += tw * wf
    for i, r in enumerate(rows):
        y = table_top + head_h + i * row_h
        bg = highlight.get(i, "#FFFFFF" if i % 2 == 0 else "#F3F0FB")
        d.rectangle([x0, y, x0 + tw, y + row_h], fill=bg)
        bold = i in highlight
        x = x0
        for val, a, wf in zip(r, aligns, widths):
            cell(x, tw * wf, y, row_h, str(val), f_bold if bold else f_cell, (17, 17, 17), a)
            x += tw * wf
    d.text((x0, table_top + table_h + src_gap), source_line, font=f_src, fill=(102, 102, 102))
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    img.save(out_png, "PNG", optimize=True)


def run_bot3_1092720424(repo: str, cache: dict) -> dict:
    gid = 1092720424
    path = _csv_path(repo, BOOK, "%d.csv" % gid)
    rows = _read_csv(path)
    table = []
    hi = {}
    for i, r in enumerate(rows):
        usd = float(r["m1_usd"])
        table.append([r["rank"], r["country_or_union"], "$%.2fT" % (usd / 1e12)])
        if r["country_or_union"].strip().lower() == "bitcoin":
            hi[i] = "#FCE5CD"
    png = _full_png(repo, BOOK, gid)
    render_m1_table(png, table, hi, "Source: CEIC Data (ceicdata.com, money supply M1); Bitcoin = market cap")
    _thumb(repo, BOOK, gid)
    btc = next(r for r in rows if r["country_or_union"].lower() == "bitcoin")
    return {"key": "%s/%d" % (BOOK, gid), "tab": "M1 by country and Bitcoin", "latest": "2026-11-02",
            "val": "Bitcoin #%s at $%.2fT" % (btc["rank"], float(btc["m1_usd"]) / 1e12), "rows": len(rows),
            "mode": "canonical CSV (CEIC M1 snapshot, quarterly) -> centered table PNG"}


# ===========================================================================
# Tether Reserves (3 charts)
# ===========================================================================
def _qlabel_dash2(q: str) -> str:
    d = dt.date.fromisoformat(q)
    return "Q%d-%02d" % ((d.month - 1) // 3 + 1, d.year % 100)


def _llama_usdt_monthly(cache: dict) -> Dict[str, float]:
    if "llama_usdt" not in cache:
        raw = _curl("https://stablecoins.llama.fi/stablecoincharts/all?stablecoin=1")
        by_day: Dict[dt.date, float] = {}
        for t in json.loads(raw):
            v = (t.get("totalCirculatingUSD") or {}).get("peggedUSD")
            if v is not None:
                by_day[dt.datetime.fromtimestamp(int(t["date"]), dt.timezone.utc).date()] = float(v)
        out: Dict[str, float] = {}
        for d0 in sorted(by_day):
            if d0.day == 1:
                out[d0.isoformat()] = by_day[d0] / 1e9
        cache["llama_usdt"] = out
    return cache["llama_usdt"]


def run_bot3_2081496397(repo: str, cache: dict) -> dict:
    gid = 2081496397
    # chart 1: US Treasury bills
    bills = _read_csv(_csv_path(repo, BOOK, "%d.csv" % gid))
    bq = [r["quarter_end"] for r in bills]
    bv = [float(r["us_treasury_bills_usd_bn"]) for r in bills]
    png1 = _png_n(repo, gid, 1)
    render_columns(png1, "Tether's U.S. Treasury Holdings", "Value of U.S. Treasury Bills (USD bn)",
                   bq, [("Value of U.S. Treasury Bills", bv, "#4285F4")],
                   "Source: Tether attestation reports (ISAE 3000R), U.S. Treasury Bills line, through %s" % bq[-1],
                   y_fmt=lambda v: "$%.0f" % v, value_labels=True, label_fmt=lambda v: "$%.1fB" % v,
                   end_label_only=True, rotate=True)
    _update_json_n(repo, gid, 1, bq, [_r(bv, 4)], "Tether attestation reports · native Python pipeline")

    # chart 2: market cap (monthly, 1st of month)
    mp = _csv_path(repo, BOOK, "%d_mcap.csv" % gid)
    mc_rows = _read_csv(mp)
    mc = {r["month"]: float(r["market_cap_usd_bn"]) for r in mc_rows}
    mode2 = "canonical CSV"
    try:
        live = _llama_usdt_monthly(cache)
        last_complete = _today().replace(day=1).isoformat()
        for mth, v in live.items():
            if mth >= "2025-09-01" and mth <= last_complete:
                mc[mth] = v
        mode2 = "canonical CSV history + live DefiLlama USDT circulating (from 2025-09)"
    except Exception as exc:
        print("WARN bot3/%d mcap: DefiLlama refresh skipped: %s" % (gid, exc), file=sys.stderr)
    mm = sorted(mc)
    mv = [mc[m] for m in mm]
    write_csv(mp, ["month", "market_cap_usd_bn"], [[m, _f(mc[m], 7)] for m in mm])
    png2 = _png_n(repo, gid, 2)
    render_chart(png2, "Tether Market Cap", "Market cap (USD bn)",
                 [_S("Market Cap", mm, mv, "#4285F4", lambda v: "$%.1fB" % v)],
                 "Source: DefiLlama USDT circulating supply (1st of month), through %s" % _mlabel_long(mm[-1]),
                 left_fmt=lambda v: "$%.0f" % v, left_lim=(0, None))
    _update_json_n(repo, gid, 2, mm, [_r(mv, 7)], "DefiLlama USDT circulating · native Python pipeline")

    # chart 3: estimated BTC holdings
    btc = _read_csv(_csv_path(repo, BOOK, "%d_btc.csv" % gid))
    ql = [r["quarter"] for r in btc]
    qv = [float(r["estimated_btc"]) for r in btc]
    png3 = _png_n(repo, gid, 3)
    render_columns(png3, "Tether BTC holdings", "Estimated BTC holdings", ql,
                   [("Estimated BTC", qv, "#434343")],
                   "Source: Tether attestation reports (Bitcoin holdings ÷ reported BTC price), through %s" % ql[-1],
                   y_fmt=lambda v: "{:,.0f}".format(v), label_fmt=lambda v: "{:,.0f}".format(v), figsize=(19.0, 8.0))
    _update_json_n(repo, gid, 3, ql, [_r(qv, 4)], "Tether attestation reports · native Python pipeline")
    _thumb(repo, BOOK, gid)
    return {"key": "%s/%d" % (BOOK, gid), "tab": "Tether Reserves",
            "latest": "bills %s / mcap %s / btc %s" % (bq[-1], mm[-1], ql[-1]),
            "val": "T-bills $%.2fB; market cap $%.2fB; BTC %s" % (bv[-1], mv[-1], "{:,.0f}".format(qv[-1])),
            "rows": len(bq) + len(mm) + len(ql), "mode": "canonical CSV (Tether attestations) + " + mode2}


# ===========================================================================
# Largest shareholders cards — Steve's dark "Who Owns ..." X-format renderer
# (ported from /workspace/tsla_holders/png_x.py and /workspace/btc_etf_holders/png_x.py)
# ===========================================================================
HC_JAKARTA = "/usr/share/fonts/truetype/sand-box/google/Plus Jakarta Sans/PlusJakartaSans-VariableFont_wght.ttf"
HC_INTER = "/usr/share/fonts/truetype/sand-box/google/Inter/Inter-VariableFont_opsz,wght.ttf"

HC_BG = (16, 14, 12)
HC_CREAM = (243, 237, 228)
HC_MUTED = (174, 167, 156)
HC_HEADER = (196, 189, 178)
HC_FOOTER = (150, 144, 134)
HC_GREEN = (61, 214, 140)
HC_RED = (232, 92, 92)
HC_HAIRLINE = (58, 53, 47)
HC_ROW_LINE = (42, 38, 33)
HC_RANK_FILL = (44, 40, 36)
HC_RANK_RING = (92, 84, 74)

HC_SCALE = 2
HC_W = HC_H = 1200 * HC_SCALE

HC_DEFAULTS = {
    "company": "Tesla",
    "ticker": "TSLA",
    "accent": [232, 33, 39],  # Tesla red #E82127
    "as_of": "9/30/2026",
    "close": 379.74,
    "close_date": "11/16",
    "csv": "top10.csv",
    "outdir": ".",
    "basename": "tsla_largest_shareholders",
    "dated": "2026-11-17",
}


def hc_vf(path: str, size: int, weight: int = 400, opsz: float | None = None) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(path, size)
    axes = f.get_variation_axes()
    vals = []
    for ax in axes:
        name = ax["name"].decode() if isinstance(ax["name"], bytes) else ax["name"]
        key = name.lower()
        if key in ("weight", "wght"):
            vals.append(weight)
        elif key in ("optical size", "opsz"):
            vals.append(float(opsz if opsz is not None else ax["default"]))
        else:
            vals.append(ax["default"])
    f.set_variation_by_axes(vals)
    return f


def hc_hex_or_rgb(c) -> tuple[int, int, int]:
    if isinstance(c, str) and c.startswith("#"):
        c = c.lstrip("#")
        return tuple(int(c[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore
    return tuple(c)  # type: ignore


def hc_btc_label(btc: float) -> str:
    return f"{btc:,.0f}"


def hc_shares_label(shares: float) -> str:
    if shares >= 1e9:
        return f"{shares / 1e9:.2f}B".replace(".00B", "B")
    return f"{shares / 1e6:.1f}M"


HC_FORCE_BILLIONS = False


def hc_value_label(value: float) -> str:
    if HC_FORCE_BILLIONS:
        return f"${value / 1e9:.2f}B"
    if abs(value) >= 1e9:
        return f"${value / 1e9:.2f}B"
    return f"${value / 1e6:.1f}M"


def hc_chg_label(qoq: float) -> str:
    pct = abs(qoq) * 100
    if pct >= 1000:
        return f"{pct:,.1f}%"
    return f"{pct:.1f}%"


def hc_load_rows(csv_path, btc_mode: bool = False) -> list[dict]:
    rows = []
    with open(csv_path) as f:
        for r in csv.DictReader(f):
            shares = float(r["btc"] if btc_mode else r["shares"])
            qoq = float(r["qoq"]) if r["qoq"] not in ("", None) else None
            value = float(r["value_at_close"])
            rows.append(
                {
                    "rank": int(r["rank"]),
                    "name": r["name"],
                    "hc_shares_label": hc_btc_label(shares) if btc_mode else hc_shares_label(shares),
                    "qoq": qoq,
                    "hc_chg_label": hc_chg_label(qoq) if qoq is not None else "—",
                    "hc_value_label": hc_value_label(value),
                }
            )
    return rows


def hc_text_w(draw, text, font) -> float:
    return draw.textlength(text, font=font)


def hc_draw_centered_text(draw, xy, text, font, fill):
    cx, cy = xy
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text((cx - tw / 2 - bbox[0], cy - th / 2 - bbox[1]), text, font=font, fill=fill)


def hc_draw_right_mid(draw, x_right, cy, text, font, fill):
    bbox = draw.textbbox((0, 0), text, font=font)
    th = bbox[3] - bbox[1]
    draw.text((x_right - hc_text_w(draw, text, font), cy - th / 2 - bbox[1]), text, font=font, fill=fill)


def hc_draw_left_mid(draw, x_left, cy, text, font, fill):
    bbox = draw.textbbox((0, 0), text, font=font)
    th = bbox[3] - bbox[1]
    draw.text((x_left, cy - th / 2 - bbox[1]), text, font=font, fill=fill)


def hc_render(cfg: dict, csv_path, dests) -> None:
    accent = hc_hex_or_rgb(cfg["accent"])
    btc_mode = bool(cfg.get("btc_mode"))
    rows = hc_load_rows(csv_path, btc_mode)
    img = Image.new("RGB", (HC_W, HC_H), HC_BG)
    overlay = Image.new("RGBA", (HC_W, HC_H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    d = ImageDraw.Draw(img)

    f_sub = hc_vf(HC_INTER, 34, 450, opsz=20)
    f_head = hc_vf(HC_INTER, 26, 650, opsz=14)
    f_head_sm = hc_vf(HC_INTER, 22, 600, opsz=14)
    f_rank = hc_vf(HC_JAKARTA, 36, 700)
    f_rank1 = hc_vf(HC_JAKARTA, 38, 800)
    f_rank10 = hc_vf(HC_JAKARTA, 30, 700)
    f_name = hc_vf(HC_INTER, 50, 600, opsz=24)
    f_num = hc_vf(HC_INTER, 48, 600, opsz=24)
    f_val = hc_vf(HC_INTER, 48, 700, opsz=24)
    f_foot = hc_vf(HC_INTER, 26, 450, opsz=16)

    d.rectangle([0, 0, HC_W, 12], fill=accent)

    mx = 80
    if btc_mode:
        title_l = cfg.get("title_left", "Who Owns ")
        title_m = cfg.get("title_accent", cfg.get("company", "Bitcoin"))
        title_q = cfg.get("title_right", " on Wall Street?")
    else:
        title_l = f"Who Owns {cfg['company']} "
        title_m = f"({cfg['ticker']})"
        title_q = "?"
    y_title = 56
    title_size = 108
    while True:
        f_title = hc_vf(HC_JAKARTA, title_size, 800)
        title_bb = d.textbbox((mx, y_title), title_l + title_m + title_q, font=f_title)
        if title_bb[2] <= HC_W - mx or title_size <= 72:
            break
        title_size -= 2
    d.text((mx, y_title), title_l, font=f_title, fill=HC_CREAM)
    tw = hc_text_w(d, title_l, f_title)
    d.text((mx + tw, y_title), title_m, font=f_title, fill=accent)
    tw2 = tw + hc_text_w(d, title_m, f_title)
    d.text((mx + tw2, y_title), title_q, font=f_title, fill=HC_CREAM)
    title_bb = d.textbbox((mx, y_title), title_l + title_m + title_q, font=f_title)
    if title_bb[2] > HC_W - mx:
        raise SystemExit(f"title overflows: {title_bb[2]} > {HC_W-mx}")

    close = cfg["close"]
    if btc_mode:
        close_s = f"{close:,.2f}" if isinstance(close, float) else str(close)
        sub = f"Top 13F holders of US spot bitcoin ETFs as of {cfg['as_of']}, valued at the ${close_s} close on {cfg['close_date']}"
    else:
        close_s = f"{close:.2f}" if isinstance(close, float) else str(close)
        sub = f"Top 13F holders as of {cfg['as_of']}, valued at the ${close_s} close on {cfg['close_date']}"
    y_sub = title_bb[3] + 18
    d.text((mx, y_sub), sub, font=f_sub, fill=HC_MUTED)
    sub_bb = d.textbbox((mx, y_sub), sub, font=f_sub)

    line_y = sub_bb[3] + 40
    d.line([(mx, line_y), (HC_W - mx, line_y)], fill=HC_HAIRLINE, width=2)

    x_rank = mx
    x_name = mx + 116
    x_shares_r = 1320
    x_chg_r = 1840
    x_val_r = HC_W - mx

    # If a QoQ label is very wide (e.g. 2,928.6%), slide the change column right
    max_chg_w = max(hc_text_w(d, r["hc_chg_label"], f_num) for r in rows)
    arrow_block = 22 + 14
    chg_needed = max_chg_w + arrow_block + 20
    shares_right_edge = x_shares_r
    # keep a gap after shares
    min_chg_right = shares_right_edge + 80 + chg_needed
    # leave room for values
    max_val_w = max(hc_text_w(d, r["hc_value_label"], f_val) for r in rows)
    val_left = x_val_r - max_val_w
    if min_chg_right > x_chg_r:
        # push chg right but not into values
        new_chg = min(min_chg_right, val_left - 40)
        if new_chg - chg_needed < shares_right_edge + 60:
            # tighten: slightly smaller num font already not an option mid-draw; shift shares left a bit
            pass
        x_chg_r = new_chg

    longest = max(hc_text_w(d, r["name"], f_name) for r in rows)
    shares_left = x_shares_r - max(hc_text_w(d, r["hc_shares_label"], f_num) for r in rows)
    gap = shares_left - (x_name + longest)
    print(f"name-to-shares gap at 2x: {gap:.0f}px; max chg width {max_chg_w:.0f}; x_chg_r={x_chg_r}")
    if gap < 40:
        raise SystemExit(f"name collides with shares (gap={gap})")

    y_head_mid = line_y + 50
    hc_draw_left_mid(d, x_name, y_head_mid, "FUND", f_head, HC_HEADER)
    hc_draw_right_mid(d, x_shares_r, y_head_mid, "BTC HELD" if btc_mode else "SHARES", f_head, HC_HEADER)
    hc_draw_right_mid(d, x_val_r, y_head_mid, "VALUE", f_head, HC_HEADER)
    h1, h2 = ("CHANGE IN BTC" if btc_mode else "CHANGE IN SHARES"), "(QoQ)"
    h1_w, h2_w = hc_text_w(d, h1, f_head), hc_text_w(d, h2, f_head_sm)
    h1_bb = d.textbbox((0, 0), h1, font=f_head)
    h2_bb = d.textbbox((0, 0), h2, font=f_head_sm)
    h1_h, h2_h = h1_bb[3] - h1_bb[1], h2_bb[3] - h2_bb[1]
    gap_h = 6
    block_h = h1_h + gap_h + h2_h
    h1_y = y_head_mid - block_h / 2 - h1_bb[1]
    h2_y = h1_y + h1_bb[1] + h1_h + gap_h - h2_bb[1]
    d.text((x_chg_r - h1_w, h1_y), h1, font=f_head, fill=HC_HEADER)
    d.text((x_chg_r - h2_w, h2_y), h2, font=f_head_sm, fill=HC_HEADER)

    y_rows0 = y_head_mid + 52
    y_foot_line = 2236
    n = len(rows)
    row_h = (y_foot_line - y_rows0) / n

    for i, r in enumerate(rows):
        top = y_rows0 + i * row_h
        if i > 0:
            d.line([(mx, top), (HC_W - mx, top)], fill=HC_ROW_LINE, width=1)

        name_cy = top + row_h / 2

        rr = 38
        cx, cy = x_rank + 38, name_cy
        lab = str(r["rank"])
        if r["rank"] == 1:
            od.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=accent + (255,))
            hc_draw_centered_text(od, (cx, cy), lab, f_rank1, HC_BG + (255,))
        else:
            od.ellipse(
                (cx - rr, cy - rr, cx + rr, cy + rr),
                fill=HC_RANK_FILL + (255,),
                outline=HC_RANK_RING + (255,),
                width=3,
            )
            rk_font = f_rank10 if r["rank"] == 10 else f_rank
            hc_draw_centered_text(od, (cx, cy), lab, rk_font, HC_CREAM + (255,))

        hc_draw_left_mid(d, x_name, name_cy, r["name"], f_name, HC_CREAM)
        hc_draw_right_mid(d, x_shares_r, name_cy, r["hc_shares_label"], f_num, HC_CREAM)

        qoq = r["qoq"]
        chg_text = r["hc_chg_label"]
        if qoq is None or abs(qoq) < 5e-4:
            hc_draw_right_mid(d, x_chg_r, name_cy, chg_text if qoq is not None else "—", f_num, HC_MUTED)
        else:
            up = qoq > 0
            color = HC_GREEN if up else HC_RED
            chg_w = hc_text_w(d, chg_text, f_num)
            arrow_w, arrow_h = 22, 18
            arrow_gap = 14
            block_w = arrow_w + arrow_gap + chg_w
            block_left = x_chg_r - block_w
            ax = block_left + arrow_w / 2
            if up:
                tri = [
                    (ax, name_cy - arrow_h / 2),
                    (ax + arrow_w / 2, name_cy + arrow_h / 2),
                    (ax - arrow_w / 2, name_cy + arrow_h / 2),
                ]
            else:
                tri = [
                    (ax, name_cy + arrow_h / 2),
                    (ax + arrow_w / 2, name_cy - arrow_h / 2),
                    (ax - arrow_w / 2, name_cy - arrow_h / 2),
                ]
            d.polygon(tri, fill=color)
            hc_draw_left_mid(d, block_left + arrow_w + arrow_gap, name_cy, chg_text, f_num, color)

        hc_draw_right_mid(d, x_val_r, name_cy, r["hc_value_label"], f_val, accent)

    d.line([(mx, y_foot_line), (HC_W - mx, y_foot_line)], fill=HC_HAIRLINE, width=2)
    src = ("Source: SEC EDGAR 13F-HR filings, US spot bitcoin ETF shares only"
          if btc_mode else "Source: SEC EDGAR 13F-HR filings, common shares only")
    foot_cy = y_foot_line + (HC_H - y_foot_line) / 2 + 4
    hc_draw_left_mid(d, mx, foot_cy, src, f_foot, HC_FOOTER)

    img = Image.alpha_composite(img.convert("RGBA"), overlay)
    out = img.convert("RGB").resize((1200, 1200), Image.Resampling.LANCZOS)
    for dest in dests:
        dest.parent.mkdir(parents=True, exist_ok=True)
        out.save(dest, "PNG", optimize=True)
        pass  # print(f"saved {dest}  {out.size[0]}x{out.size[1]}")




HOLDERS = {
    1496030446: {"tab": "MSTR Largest Shareholders", "company": "Strategy", "ticker": "MSTR", "accent": "#F7931A",
                 "close": 103.03},
    55678636: {"tab": "TSLA Largest Shareholders", "company": "Tesla", "ticker": "TSLA", "accent": "#E82127",
               "close": 379.74},
    1088933824: {"tab": "SPCX Largest Shareholders", "company": "SpaceX", "ticker": "SPCX", "accent": "#4C9AE8",
                 "close": 137.36},
    723768963: {"tab": "BTC ETF Largest Holders", "company": "Bitcoin", "ticker": "BTC", "accent": "#F7931A",
                "close": 64855.84, "btc_mode": True},
}


def _run_holders(repo: str, gid: int) -> dict:
    import tempfile
    cfg0 = HOLDERS[gid]
    rows = _read_csv(_csv_path(repo, BOOK, "%d.csv" % gid))
    btc_mode = bool(cfg0.get("btc_mode"))
    tmp = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="")
    w = csv.writer(tmp)
    w.writerow(["rank", "name", "btc" if btc_mode else "shares", "qoq", "value_at_close"])
    for r in rows:
        w.writerow([r["rank"], r["manager"], r["shares_or_btc"], r["qoq_change"], r["value_at_close"]])
    tmp.close()
    global HC_FORCE_BILLIONS
    HC_FORCE_BILLIONS = gid == 1496030446  # Steve's MSTR card shows sub-$1B values as $0.82B
    cfg = dict(cfg0)
    cfg.update({"as_of": "9/30/2026", "close_date": "11/16"})
    png = _full_png(repo, BOOK, gid)
    try:
        from pathlib import Path as _P; hc_render(cfg, tmp.name, [_P(png)])
    finally:
        os.unlink(tmp.name)
    _thumb(repo, BOOK, gid)
    top = rows[0]
    unit = " BTC" if btc_mode else " sh"
    return {"key": "%s/%d" % (BOOK, gid), "tab": cfg0["tab"], "latest": "2026-09-30 (13F quarter)",
            "val": "#1 %s %s%s" % (top["manager"], "{:,.0f}".format(float(top["shares_or_btc"])), unit),
            "rows": len(rows), "mode": "canonical CSV (SEC EDGAR Q3 2026 13F-HR) -> Steve's dark Who Owns card"}


def run_bot3_1496030446(repo: str, cache: dict) -> dict:
    return _run_holders(repo, 1496030446)


def run_bot3_55678636(repo: str, cache: dict) -> dict:
    return _run_holders(repo, 55678636)


def run_bot3_1088933824(repo: str, cache: dict) -> dict:
    return _run_holders(repo, 1088933824)


def run_bot3_723768963(repo: str, cache: dict) -> dict:
    return _run_holders(repo, 723768963)


# ===========================================================================
# Hyperscaler FCF (estimates)
# ===========================================================================
def run_bot3_943655962(repo: str, cache: dict) -> dict:
    gid = 943655962
    rows = _read_csv(_csv_path(repo, BOOK, "%d.csv" % gid))
    years = [r["year"] for r in rows]
    keys = [("Alphabet", "alphabet_fcf_usd_bn", "#4285F4"), ("Meta", "meta_fcf_usd_bn", "#EA4335"),
            ("Microsoft", "microsoft_fcf_usd_bn", "#FBBC04"), ("Amazon", "amazon_fcf_usd_bn", "#34A853")]
    series = [(nm, [_num(r[k]) for r in rows], col) for nm, k, col in keys]
    png = _full_png(repo, BOOK, gid)
    est = years.index("2026") if "2026" in years else None
    render_columns(png, "Free cash flow ($bn) — 2026–2030 estimates", "Free cash flow (USD bn)", years, series,
                   "Source: company 10-K filings (OCF − capex); 2026–2030 Steve estimates", value_labels=False,
                   estimates_from=est, estimates_color="#E5E7EB")
    _thumb(repo, BOOK, gid)
    _update_json(repo, BOOK, gid, years, [_r(s[1], 2) for s in series],
                 "Company 10-K filings + Steve estimates · native Python pipeline")
    return {"key": "%s/%d" % (BOOK, gid), "tab": "Hyperscaler FCF", "latest": years[-1],
            "val": "2030e: " + " / ".join("%s %.2f" % (s[0], s[1][-1]) for s in series), "rows": len(years),
            "mode": "canonical CSV (10-K actuals + Steve estimates)"}


# ===========================================================================
# SpaceX Free Cash Flow / SpaceX Capex (cream, purple bars, estimates band)
# ===========================================================================
SPCX_BG = "#FFF1E5"
SPCX_PURPLE = "#7A5195"


def run_bot3_318084443(repo: str, cache: dict) -> dict:
    gid = 318084443
    rows = _read_csv(_csv_path(repo, BOOK, "%d.csv" % gid))
    years = [r["year"] for r in rows]
    vals = [float(r["spacex_fcf_usd_bn"]) for r in rows]
    est = next(i for i, r in enumerate(rows) if r["type"].lower().startswith("estimate"))
    png = _full_png(repo, BOOK, gid)
    render_columns(png, "SpaceX free cash flow ($bn)", "Free cash flow (USD bn)", years,
                   [("SpaceX FCF ($bn)", vals, SPCX_PURPLE)],
                   "Source: SpaceX S-1/424(b)(4) prospectus (Jun 2026), incl. xAI and X; 2026–2030 Steve SPCX DCF base case",
                   label_fmt=lambda v: "{:,.1f}".format(v), bg=SPCX_BG, grid="#CCC1B7", estimates_from=est)
    _thumb(repo, BOOK, gid)
    _update_json(repo, BOOK, gid, ["%s.0" % y for y in years], [_r(vals, 2)],
                 "SpaceX S-1 + Steve SPCX DCF base case · native Python pipeline")
    return {"key": "%s/%d" % (BOOK, gid), "tab": "SpaceX Free Cash Flow", "latest": years[-1],
            "val": "2030e %.1f USD bn" % vals[-1], "rows": len(years), "mode": "canonical CSV (S-1 actuals + Steve estimates)"}


def run_bot3_1027111563(repo: str, cache: dict) -> dict:
    gid = 1027111563
    rows = _read_csv(_csv_path(repo, BOOK, "%d.csv" % gid))
    years = [r["year"] for r in rows]
    vals = [float(r["spacex_capex_usd_bn"]) for r in rows]
    est = next(i for i, r in enumerate(rows) if r["type"].lower().startswith("estimate"))
    png = _full_png(repo, BOOK, gid)
    render_columns(png, "SpaceX capex ($bn)", "Capex (USD bn)", years,
                   [("SpaceX Capex ($bn)", vals, SPCX_PURPLE)],
                   "Source: SpaceX S-1/424(b)(4) prospectus (Jun 2026), incl. xAI and X; 2026–2030 Steve SPCX DCF base case",
                   label_fmt=lambda v: "{:,.1f}".format(v), bg=SPCX_BG, grid="#CCC1B7", estimates_from=est)
    _thumb(repo, BOOK, gid)
    _update_json(repo, BOOK, gid, ["%s.0" % y for y in years], [_r(vals, 2)],
                 "SpaceX S-1 + Steve SPCX DCF base case · native Python pipeline")
    return {"key": "%s/%d" % (BOOK, gid), "tab": "SpaceX Capex", "latest": years[-1],
            "val": "2030e %.1f USD bn" % vals[-1], "rows": len(years), "mode": "canonical CSV (S-1 actuals + Steve estimates)"}


def preview_spacex_revenue(repo: str, png: str) -> dict:
    """Unregistered preview; do not add to Chartmaker until approved."""
    rows = _read_csv(os.path.join(repo, "data", "previews", "spacex_revenue.csv"))
    years = [r["year"] for r in rows]
    vals = [float(r["spacex_revenue_usd_bn"]) for r in rows]
    est = next(i for i, r in enumerate(rows) if r["type"].lower().startswith("estimate"))
    render_columns(png, "SpaceX revenue ($bn)", "Revenue (USD bn)", years,
                   [("SpaceX Revenue ($bn)", vals, SPCX_PURPLE)],
                   "Source: SpaceX S-1/424(b)(4) prospectus (Jun 2026), incl. xAI and X; 2026–2030 Steve SPCX DCF base case",
                   label_fmt=lambda v: "{:,.1f}".format(v), bg=SPCX_BG, grid="#CCC1B7", estimates_from=est)
    return {"tab": "SpaceX Revenue", "latest": years[-1], "rows": len(rows), "png": png}


def _fetch_spacex_dcf(cache: dict):
    """Read Steve's SPCX DCF base case. Render itself only serves saved assets."""
    import math
    import urllib.request

    if cache.get("spcx_dcf") is not None:
        table = cache["spcx_dcf"]
    elif os.environ.get("SPCX_DCF_CSV"):
        with open(os.environ["SPCX_DCF_CSV"], encoding="utf-8-sig", newline="") as f:
            table = list(csv.reader(f))
    else:
        from scripts.refresh_btctop100 import access_token
        token, _ = access_token()
        sid = "1wZ83RNrxyRbHUs6xJ0mxFbgowzVyQgV4LwxFL12QLQk"
        if token:
            url = ("https://sheets.googleapis.com/v4/spreadsheets/%s/values/DCF!A1:J25"
                   "?valueRenderOption=UNFORMATTED_VALUE" % sid)
            req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
            with urllib.request.urlopen(req, timeout=30) as res:
                table = json.load(res).get("values", [])
        else:
            url = "https://docs.google.com/spreadsheets/d/%s/export?format=csv&gid=611259194" % sid
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as res:
                table = list(csv.reader(io.StringIO(res.read().decode("utf-8-sig"))))

    if not any("Scenario: Base." in str(c) for row in table[:4] for c in row):
        raise ValueError("SPCX DCF is not the base-case scenario")
    header = next(row for row in table if row and str(row[0]).strip() == "Free cash flow build")
    revenue = next(row for row in table if row and str(row[0]).strip() == "Revenue")
    capex = next(row for row in table if row and str(row[0]).strip() == "Less: capex")
    if revenue[1] != "$M" or capex[1] != "$M":
        raise ValueError("Unexpected SPCX DCF units")
    out = {}
    for year in range(2026, 2031):
        label = "FY%dE" % year if year == 2026 else "%dE" % year
        col = [str(c).strip() for c in header].index(label)
        pair = []
        for row in (revenue, capex):
            v = float(str(row[col]).replace(",", "")) / 1000.0
            if not math.isfinite(v) or v < 0:
                raise ValueError("Invalid SPCX DCF value")
            pair.append(v)
        out[str(year)] = ("%.3f" % pair[0], "%.2f" % pair[1])
    return out


def run_bot3_9000000067(repo: str, cache: dict) -> dict:
    from native_charts.pipeline import write_interactive_json

    gid = 9000000067
    title = "SpaceX revenue vs. capex ($bn)"
    path = _csv_path(repo, BOOK, "%d.csv" % gid)
    rows = _read_csv(path)
    try:
        dcf = _fetch_spacex_dcf(cache)
        updated = [dict(r) for r in rows]
        for r in updated:
            if r["type"].lower().startswith("estimate"):
                rev, cap = dcf[r["year"]]
                if (float(r["spacex_revenue_usd_bn"]), float(r["spacex_capex_usd_bn"])) != (float(rev), float(cap)):
                    r["spacex_revenue_usd_bn"] = rev
                    r["spacex_capex_usd_bn"] = cap
                    r["source"] = "Steve SPCX DCF base case"
        if updated != rows:
            write_csv(path, list(updated[0].keys()), [list(r.values()) for r in updated])
        rows = updated
        mode = "Steve SPCX DCF base case + S-1 actuals"
    except Exception as exc:
        print("SpaceX revenue vs. capex: DCF unavailable (%s); using saved CSV" % type(exc).__name__, file=sys.stderr)
        mode = "saved CSV fallback (S-1 actuals + Steve SPCX DCF base case)"

    years = [r["year"] for r in rows]
    rev = [float(r["spacex_revenue_usd_bn"]) for r in rows]
    cap = [float(r["spacex_capex_usd_bn"]) for r in rows]
    est = next(i for i, r in enumerate(rows) if r["type"].lower().startswith("estimate"))
    png = _full_png(repo, BOOK, gid)
    render_columns(png, title, "USD bn", years,
                   [("Revenue", rev, "#2563EB"), ("Capex", cap, SPCX_PURPLE)],
                   "",
                   label_fmt=lambda v: "{:,.1f}".format(v), bg=SPCX_BG, grid="#CCC1B7", estimates_from=est,
                   label_colors=["#111827"] * len(years), figsize=(16, 9),
                   grouped_width=0.88, legend_above=True, hide_footer=True, tight_bottom=True)
    _thumb(repo, BOOK, gid)
    series = [{"name": name, "type": "column", "axis": "left", "color": color, "data": vals,
               "labels": False, "smooth": False, "step": False}
              for name, color, vals in [("Revenue", "#2563EB", rev), ("Capex", SPCX_PURPLE, cap)]]
    write_interactive_json(repo, BOOK, gid, 1, gid, title, title, WORKBOOK, "",
                           years, "USD bn", "number", series, chart_type="column")
    return {"key": "%s/%d" % (BOOK, gid), "tab": title, "latest": years[-1],
            "val": "2030e revenue %.1f / capex %.1f USD bn" % (rev[-1], cap[-1]),
            "rows": len(rows), "mode": mode}


# ===========================================================================
# Tesla revenue vs. capex — bot3/9000000068
# ===========================================================================
def _fetch_tesla_dcf(cache: dict):
    """Read Steve's TSLA DCF base case; return revenue and capex in USD bn."""
    import math
    import urllib.request

    if cache.get("tsla_dcf") is not None:
        table = cache["tsla_dcf"]
    elif os.environ.get("TSLA_DCF_CSV"):
        with open(os.environ["TSLA_DCF_CSV"], encoding="utf-8-sig", newline="") as f:
            table = list(csv.reader(f))
    else:
        from scripts.refresh_btctop100 import access_token
        token, _ = access_token()
        if not token:
            raise RuntimeError("No Google Sheets access token")
        sid = "1NXwofKbDLXQ1xJTCWYM2pFrgONyasB02oDlRvOSsKvQ"
        url = ("https://sheets.googleapis.com/v4/spreadsheets/%s/values/DCF!A1:J30"
               "?valueRenderOption=UNFORMATTED_VALUE" % sid)
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
        with urllib.request.urlopen(req, timeout=30) as res:
            table = json.load(res).get("values", [])

    if not any("Scenario: Base." in str(c) for row in table[:4] for c in row):
        raise ValueError("TSLA DCF is not the base-case scenario")
    header = next(row for row in table if row and str(row[0]).strip() == "Free cash flow build")
    revenue = next(row for row in table if row and str(row[0]).strip() == "Revenue")
    capex = next(row for row in table if row and str(row[0]).strip() == "Less: capex (core + weighted optionality)")
    if revenue[1] != "$M" or capex[1] != "$M":
        raise ValueError("Unexpected TSLA DCF units")
    out = {}
    for year in range(2026, 2031):
        label = "FY%dE" % year if year == 2026 else "%dE" % year
        col = [str(c).strip() for c in header].index(label)
        pair = []
        for row in (revenue, capex):
            v = float(str(row[col]).replace(",", "")) / 1000.0
            if not math.isfinite(v) or v < 0:
                raise ValueError("Invalid TSLA DCF value")
            pair.append("%.6f" % v)
        out[str(year)] = tuple(pair)
    return out


def _fetch_tesla_sec_actuals(cache: dict) -> dict:
    """Return annual Tesla 10-K revenue and cash capex; only complete year pairs."""
    import math
    from native_charts.live_fetchers import fetch_sec_companyfacts

    facts = cache.get("tsla_sec_facts")
    if facts is None:
        facts = fetch_sec_companyfacts("0001318605")
    if not facts:
        raise RuntimeError("SEC company facts unavailable")
    gaap = facts["facts"]["us-gaap"]
    today = _today()
    out = {}
    for year in range(2020, today.year + 1):
        start, end = "%d-01-01" % year, "%d-12-31" % year
        if dt.date(year, 12, 31) >= today:
            continue

        def latest(concepts):
            vals = []
            for concept in concepts:
                for v in gaap.get(concept, {}).get("units", {}).get("USD", []):
                    if (v.get("start") == start and v.get("end") == end
                            and v.get("form") in ("10-K", "10-K/A")):
                        # Prefer total Revenues when both concepts were filed on the same day.
                        vals.append((v["filed"], concept == "Revenues", v))
            if not vals:
                return None
            vals.sort(key=lambda x: (x[0], x[1]))
            return vals[-1][2]

        r = latest(("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"))
        c = latest(("PaymentsToAcquirePropertyPlantAndEquipment",))
        if r is None or c is None:
            continue
        rv, cv = float(r["val"]) / 1e9, float(c["val"]) / 1e9
        if not all(math.isfinite(v) and v >= 0 for v in (rv, cv)):
            raise ValueError("Invalid SEC value for Tesla %d" % year)
        src = ("SEC EDGAR 10-K; revenue accession %s (filed %s); capex accession %s (filed %s)"
               % (r["accn"], r["filed"], c["accn"], c["filed"]))
        out[str(year)] = {
            "year": str(year), "tesla_revenue_usd_bn": "%.3f" % rv,
            "tesla_capex_usd_bn": "%.3f" % cv, "type": "Actual", "source": src,
        }
    if not out:
        raise ValueError("No annual Tesla SEC actuals found")
    return out


def run_bot3_9000000068(repo: str, cache: dict) -> dict:
    from native_charts.pipeline import write_interactive_json

    gid = 9000000068
    title = "Tesla revenue vs. capex ($bn)"
    path = _csv_path(repo, BOOK, "%d.csv" % gid)
    rows = _read_csv(path)
    updated = [dict(r) for r in rows]
    modes = []
    try:
        dcf = _fetch_tesla_dcf(cache)
        for r in updated:
            if r["type"].lower().startswith("estimate"):
                rev_s, cap_s = dcf[r["year"]]
                if (float(r["tesla_revenue_usd_bn"]), float(r["tesla_capex_usd_bn"])) != (float(rev_s), float(cap_s)):
                    r["tesla_revenue_usd_bn"] = rev_s
                    r["tesla_capex_usd_bn"] = cap_s
                    r["source"] = "Steve TSLA DCF base case; capex = core + weighted optionality"
        modes.append("Steve TSLA DCF base case")
    except Exception as exc:
        print("Tesla revenue vs. capex: DCF unavailable (%s); using saved CSV" % type(exc).__name__, file=sys.stderr)
        modes.append("saved CSV fallback for estimates")

    try:
        actuals = _fetch_tesla_sec_actuals(cache)
        for i, r in enumerate(updated):
            if r["year"] in actuals:
                updated[i] = dict(actuals[r["year"]])
        modes.append("SEC EDGAR XBRL actuals")
    except Exception as exc:
        print("Tesla revenue vs. capex: SEC unavailable (%s); using saved CSV" % type(exc).__name__, file=sys.stderr)
        modes.append("saved CSV fallback for actuals")

    if updated != rows:
        write_csv(path, list(updated[0].keys()), [list(r.values()) for r in updated])
    rows = updated

    est = next((i for i, r in enumerate(rows) if r["type"].lower().startswith("estimate")), None)
    years = [r["year"] for r in rows]
    rev = [float(r["tesla_revenue_usd_bn"]) for r in rows]
    cap = [float(r["tesla_capex_usd_bn"]) for r in rows]
    png = _full_png(repo, BOOK, gid)
    red, charcoal = "#E31937", "#33373D"
    render_columns(png, title, "USD bn", years,
                   [("Revenue", rev, red), ("Capex", cap, charcoal)],
                   "",
                   label_fmt=lambda v: "{:,.1f}".format(v), bg="#F2F3F5", grid="#C5CAD1",
                   estimates_from=est, estimates_color="#D3D9E2",
                   label_colors=["#111827"] * len(years), figsize=(16, 9),
                   grouped_width=0.88, legend_above=True, hide_footer=True, tight_bottom=True)
    _thumb(repo, BOOK, gid)
    series = [{"name": name, "type": "column", "axis": "left", "color": color, "data": vals,
               "labels": False, "smooth": False, "step": False}
              for name, color, vals in [("Revenue", red, rev), ("Capex", charcoal, cap)]]
    write_interactive_json(repo, BOOK, gid, 1, gid, title, title, WORKBOOK, "",
                           years, "USD bn", "number", series, chart_type="column")
    return {"key": "%s/%d" % (BOOK, gid), "tab": title, "latest": rows[-1]["year"],
            "val": "%s revenue %.1f / capex %.1f USD bn" % (rows[-1]["year"], rev[-1], cap[-1]),
            "rows": len(rows), "mode": " + ".join(modes)}


# ===========================================================================
# Options OI % of Market Cap (dark X-ready bars, MSTR in orange)
# ===========================================================================
def run_bot3_19854586(repo: str, cache: dict) -> dict:
    gid = 19854586
    rows = _read_csv(_csv_path(repo, BOOK, "%d.csv" % gid))
    tick = [r["ticker"] for r in rows]
    vals = [float(r["oi_pct_mcap"]) * 100 for r in rows]
    asof = rows[0]["as_of"]
    d = dt.date.fromisoformat(asof)
    png = _full_png(repo, BOOK, gid)
    hi = {i: "#F7931A" for i, t in enumerate(tick) if t == "MSTR"}
    render_columns(png, "Options open interest as a % of market cap", "", tick,
                   [("OI % of market cap", vals, "#5A5F6B")],
                   "Source: Nasdaq.com option chains & prices; market caps: Yahoo Finance (MSTR: Strategy.com) · %s close" % d.strftime("%b %-d, %Y"),
                   label_fmt=lambda v: "%.1f%%" % v, bg="#0B0B0F", ink="#FFFFFF", tick="#FFFFFF",
                   highlight=hi, highlight_label_color="#F7931A", y_axis_visible=False,
                   source_color="#A0A4AE", figsize=(14, 7.875))
    _thumb(repo, BOOK, gid)
    _update_json(repo, BOOK, gid, tick, [_r([v for v in vals], 4)],
                 "Nasdaq option chains + Yahoo Finance market caps · native Python pipeline")
    mi = tick.index("MSTR") if "MSTR" in tick else None
    return {"key": "%s/%d" % (BOOK, gid), "tab": "Options OI % of Market Cap", "latest": asof,
            "val": "%s %.1f%% leads; MSTR %s" % (tick[0], vals[0], "%.1f%%" % vals[mi] if mi is not None else "n/a"),
            "rows": len(rows), "mode": "canonical CSV (Steve monthly Nasdaq option-chain screen)"}


# ===========================================================================
# Tesla Delivery Growth / TSLA Quarterly Deliveries
# ===========================================================================
def run_bot3_1642407363(repo: str, cache: dict) -> dict:
    gid = 1642407363
    rows = _read_csv(_csv_path(repo, BOOK, "%d.csv" % gid))
    deliv = {int(r["year"]): float(r["deliveries"]) for r in rows}
    years = sorted(y for y in deliv if (y - 1) in deliv)
    growth = [(deliv[y] / deliv[y - 1] - 1) * 100 for y in years]
    png = _full_png(repo, BOOK, gid)
    render_columns(png, "Tesla Delivery Growth (YoY %)", "YoY growth (%)", [str(y) for y in years],
                   [("YoY %", growth, "#0E6B5C")],
                   "Source: Tesla 10-K filings and Q4 production & deliveries releases, %d–%d annual vehicle deliveries"
                   % (min(deliv), max(deliv)),
                   y_fmt=lambda v: "%.0f%%" % v, label_fmt=lambda v: "%.1f%%" % v, neg_color="#C44B3C",
                   bg="#FFF1E5", grid="#E2D4C4")
    _thumb(repo, BOOK, gid)
    _update_json(repo, BOOK, gid, ["%d.0" % y for y in years], [_r(growth, 4)],
                 "Tesla 10-K / Q4 delivery releases · native Python pipeline")
    return {"key": "%s/%d" % (BOOK, gid), "tab": "Tesla Delivery Growth", "latest": str(years[-1]),
            "val": "%d YoY %.1f%%" % (years[-1], growth[-1]), "rows": len(years),
            "mode": "canonical CSV (Tesla annual deliveries)"}


QEND_LBL = {"1": "3/31", "2": "6/30", "3": "9/30", "4": "12/31"}


def _tesla_short_quarter(quarter: str) -> str:
    year, q = _tesla_quarter_key(quarter)
    return "Q%d '%02d" % (q, year % 100)


def _tesla_quarter_key(quarter: str) -> Tuple[int, int]:
    m = re.fullmatch(r"Q([1-4]) (\d{4})", quarter)
    if not m:
        raise ValueError("Invalid Tesla deliveries quarter: %r" % quarter)
    return int(m.group(2)), int(m.group(1))


def _tesla_delivery_points(repo: str, gid: int):
    """Combine reported deliveries with estimates only for quarters lacking an actual."""
    q = _read_csv(_csv_path(repo, BOOK, "%d.csv" % gid))
    est_path = _csv_path(repo, BOOK, "%d_estimates.json" % gid)
    estimates = {}
    if os.path.exists(est_path):
        with open(est_path, encoding="utf-8") as f:
            estimates = json.load(f)
    # An empty placeholder is not an actual delivery figure.
    q = [r for r in q if (r.get("deliveries") or "").strip() or r["quarter"] not in estimates]
    ql = [r["quarter"] for r in q]
    qv = [float(r["deliveries"]) for r in q]
    points = list(zip(ql, qv))
    actual = set(ql)
    pending = {quarter: est for quarter, est in estimates.items() if quarter not in actual}
    if pending:
        for quarter, est in pending.items():
            points.append((quarter, float(est["deliveries"])))
        for quarter, _ in points:
            _tesla_quarter_key(quarter)
        points.sort(key=lambda point: _tesla_quarter_key(point[0]))
    return ql, qv, points, pending


def run_bot3_573914758(repo: str, cache: dict) -> dict:
    from native_charts.wave3_batch4 import _fit_text
    _fit_text()
    gid = 573914758
    ql, qv, points, pending = _tesla_delivery_points(repo, gid)
    png1 = _png_n(repo, gid, 1)
    json_source = "Tesla quarterly delivery releases · native Python pipeline"
    extra = {}
    json_categories = [quarter for quarter, _ in points]
    if pending:
        notes = []
        delivery_estimates = {}
        for i, (quarter, value) in enumerate(points):
            if quarter in pending:
                est = pending[quarter]
                published = dt.date.fromisoformat(est["published"])
                notes.append("%sE: %s (%s)" % (quarter, est["source"], published.strftime("%b %-d, %Y")))
                delivery_estimates[i] = value
                json_categories[i] = quarter + "E"
        note = "; ".join(notes)
        json_source += " · " + note
        extra["delivery_estimates"] = delivery_estimates
        extra["delivery_quarters"] = [quarter for quarter, _ in points]
    labels = [
        _tesla_short_quarter(x) + ("E" if x in pending else "")
        for x, _ in points
    ]
    rendered_values = [value for _, value in points]
    render_columns(png1, "Tesla Deliveries by Quarter", "Vehicles delivered", labels,
                   [("Deliveries", rendered_values, "#FF2020")], "",
                   y_fmt=lambda v: "{:,.0f}".format(v), value_labels=False, rotate=True,
                   figsize=(12.8, 6.4), hide_footer=True, auto_rotate=True, **extra)
    # Trim unused space below the quarterly chart's date labels.
    with Image.open(png1) as im:
        from PIL import ImageChops
        rgb = im.convert("RGB")
        bbox = ImageChops.difference(rgb, Image.new("RGB", rgb.size, (255, 255, 255))).getbbox()
        if bbox:
            new_h = min(im.height, bbox[3] + 36)
            cropped = im.crop((0, 0, im.width, new_h))
            cropped.save(png1, dpi=(150, 150))
    _update_json_n(repo, gid, 1, json_categories, [_r(rendered_values, 0)], json_source)
    a = _read_csv(_csv_path(repo, BOOK, "%d_annual.csv" % gid))
    al = [r["year"].replace(" (", "\n(") for r in a]
    av = [float(r["annual_deliveries"]) for r in a]
    png2 = _png_n(repo, gid, 2)
    render_columns(png2, "Tesla Deliveries by Year", "Vehicles delivered", al,
                   [("Annual deliveries", av, "#FF2020")],
                   "Source: Tesla 10-K filings and quarterly Production & Deliveries releases; 2026 YTD = Q1–Q3",
                   y_fmt=lambda v: "{:,.0f}".format(v), label_fmt=lambda v: "{:,.0f}".format(v),
                   shade_last="YTD" in a[-1]["year"], last_alpha=0.55, figsize=(12.8, 6.4))
    _update_json_n(repo, gid, 2, [r["year"] for r in a], [_r(av, 0)],
                   "Tesla 10-K / quarterly delivery releases · native Python pipeline")
    _thumb(repo, BOOK, gid)
    return {"key": "%s/%d" % (BOOK, gid), "tab": "TSLA Quarterly Deliveries", "latest": ql[-1],
            "val": "%s %s; %s %s" % (ql[-1], "{:,.0f}".format(qv[-1]), a[-1]["year"], "{:,.0f}".format(av[-1])),
            "rows": len(ql), "mode": "canonical CSV (Tesla delivery releases)"}


RUNNERS = [
    run_bot3_1146551181,
    run_bot3_454282423,
    run_bot3_628026316,
    run_bot3_1092720424,
    run_bot3_2081496397,
    run_bot3_1496030446,
    run_bot3_55678636,
    run_bot3_1088933824,
    run_bot3_723768963,
    run_bot3_943655962,
    run_bot3_318084443,
    run_bot3_1027111563,
    run_bot3_9000000067,
    run_bot3_9000000068,
    run_bot3_19854586,
    run_bot3_1642407363,
    run_bot3_573914758,
]


def _widen_left() -> None:
    """Give the left y-axis title room so it is not clipped at the image edge."""
    from matplotlib.figure import Figure
    if getattr(Figure, "_w3b5_left", False):
        return
    orig = Figure.subplots_adjust

    def adj(self, *a, **k):
        if k.get("left") == 0.10:
            k["left"] = 0.115
        return orig(self, *a, **k)

    Figure.subplots_adjust = adj
    Figure._w3b5_left = True


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    _guard_layout()
    _widen_left()
    cache: dict = {}
    return [fn(repo, cache) for fn in RUNNERS]


if __name__ == "__main__":
    print(json.dumps(run_all(REPO_DEFAULT), indent=2))
