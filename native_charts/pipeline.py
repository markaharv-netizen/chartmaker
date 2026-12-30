#!/usr/bin/env python3
"""Shared minimalist chart renderer, data fetchers, CSV writer, thumbnail builder, and interactive JSON exporter.

Follows Mark Harvey's Chartmaker style rules:
- Minimalist: title, lines, end labels, tiny source line, NO subtitle.
- All fonts >= 15 pt, axis titles visible, no text cut off.
- Never put "Date", "Year", or any time-label title on the horizontal axis.
- Interactive JSON matches static/sheets/data/<book>/<gid>.json schema validated by scripts/sheets_data.py --check.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import os
import subprocess
import urllib.request
from dataclasses import dataclass
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
from PIL import Image


FORBIDDEN_X_TITLES = {"date", "dates", "year", "years", "month", "months", "quarter", "quarters", "fiscal quarter end"}


@dataclass
class LineSeries:
    name: str
    dates: Sequence[str]  # YYYY-MM-DD
    values: Sequence[Optional[float]]
    color: str = "#8B5CF6"
    end_label_fmt: Optional[Callable[[float], str]] = None
    linewidth: float = 2.8
    linestyle: str = "-"


def fetch_yahoo_daily(symbol: str, range_str: str = "10y") -> Dict[str, dict]:
    """Fetch daily OHLCV from Yahoo Finance v8 chart API. Returns {YYYY-MM-DD: {c, h, l, v}}."""
    sym_enc = urllib.parse.quote(symbol, safe="") if hasattr(urllib, "parse") else symbol.replace("^", "%5E").replace("=", "%3D")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym_enc}?range={range_str}&interval=1d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
    res = payload["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    out: Dict[str, dict] = {}
    for i, t in enumerate(ts):
        d = dt.datetime.fromtimestamp(t, tz=dt.timezone.utc).strftime("%Y-%m-%d")
        c, h, l, v = q["close"][i], q["high"][i], q["low"][i], q["volume"][i]
        if c is None:
            continue
        cf = float(c)
        out[d] = {
            "c": cf,
            "h": float(h) if h is not None else cf,
            "l": float(l) if l is not None else cf,
            "v": float(v or 0),
        }
    return out


def fetch_fred_csv(series_id: str) -> Dict[str, float]:
    """Fetch a FRED series CSV over IPv4 (avoids IPv6 stalls on fred.stlouisfed.org)."""
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    r = subprocess.run(
        ["curl", "-4", "-fsSL", "--max-time", "30", url],
        capture_output=True,
        text=True,
        check=True,
    )
    out: Dict[str, float] = {}
    for row in csv.reader(io.StringIO(r.stdout)):
        if len(row) >= 2 and row[0] != "observation_date" and row[1] not in ("", "."):
            out[row[0]] = float(row[1])
    return out


def write_csv(path: str, headers: Sequence[str], rows: Iterable[Sequence[object]]) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(headers)
        for r in rows:
            w.writerow(r)


def render_minimalist_line_chart(
    out_png: str,
    title: str,
    y_title: str,
    series: Sequence[LineSeries],
    source_line: str,
    y_tick_formatter: Optional[Callable[[float, int], str]] = None,
    y_min: Optional[float] = 0.0,
    y_max: Optional[float] = None,
    x_title: str = "",
    bg_color: str = "#FFFFFF",
    hline: Optional[float] = None,
    annotation: Optional[Tuple[str, str]] = None,  # (YYYY-MM-DD, text)
    right_pad_frac: float = 0.15,
    figsize: tuple[float, float] = (12.8, 7.2),
    dpi: int = 150,
    trim_footer: bool = False,
) -> None:
    """Render a minimalist 16:9 PNG chart strictly adhering to Mark's X-ready style."""
    if x_title.strip().lower() in FORBIDDEN_X_TITLES:
        raise ValueError(f"Forbidden time-label x-axis title: {x_title!r}")

    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)

    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "axes.edgecolor": "#D1D5DB",
        "axes.linewidth": 1.0,
    })

    fig, ax = plt.subplots(figsize=figsize, dpi=dpi, facecolor=bg_color)
    ax.set_facecolor(bg_color)

    all_dates = []
    all_vals = []
    end_points = []
    date_to_val = {}

    for s in series:
        xs = []
        ys = []
        for d_str, v in zip(s.dates, s.values):
            if v is None:
                continue
            d_obj = dt.datetime.strptime(d_str, "%Y-%m-%d")
            xs.append(d_obj)
            ys.append(float(v))
            if not date_to_val or s is series[0]:
                date_to_val[d_str] = (d_obj, float(v))
        if not xs:
            continue
        all_dates.extend(xs)
        all_vals.extend(ys)
        ax.plot(xs, ys, color=s.color, linewidth=s.linewidth, linestyle=s.linestyle, solid_capstyle="round", zorder=3)
        ax.scatter([xs[-1]], [ys[-1]], color=s.color, s=56, zorder=4)
        label_txt = s.end_label_fmt(ys[-1]) if s.end_label_fmt else f"{ys[-1]:,.2f}"
        end_points.append([xs[-1], ys[-1], label_txt, s.color])

    if hline is not None:
        ax.axhline(hline, color="#9CA3AF", linewidth=1.2, linestyle="--", zorder=2)

    # Spines & minimalist horizontal gridlines only
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color("#9CA3AF")
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.grid(axis="x", visible=False)
    ax.set_axisbelow(True)

    # Title (bold, left-aligned, >= 20pt, NO subtitle)
    ax.set_title(title, loc="left", fontsize=21, fontweight="bold", color="#111827", pad=22)

    # Y axis
    ax.set_ylabel(y_title, fontsize=16, fontweight="normal", color="#374151", labelpad=14)
    if y_tick_formatter is not None:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(y_tick_formatter))
    if all_vals:
        lo = y_min if y_min is not None else min(all_vals) - (max(all_vals) - min(all_vals)) * 0.1
        hi = y_max if y_max is not None else max(all_vals) + (max(all_vals) - min(all_vals)) * 0.14
        if lo == hi:
            hi = lo + 1.0
        ax.set_ylim(lo, hi)

    # X axis (no time-label title)
    if x_title:
        ax.set_xlabel(x_title, fontsize=15, color="#374151", labelpad=10)
    if all_dates:
        min_d, max_d = min(all_dates), max(all_dates)
        span_days = max(1, (max_d - min_d).days)
        pad_right = dt.timedelta(days=max(14, int(span_days * right_pad_frac)))
        pad_left = dt.timedelta(days=max(3, int(span_days * 0.02)))
        ax.set_xlim(min_d - pad_left, max_d + pad_right)
        if span_days > 365 * 15:
            ax.xaxis.set_major_locator(mdates.YearLocator(10))
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        elif span_days > 365 * 5:
            ax.xaxis.set_major_locator(mdates.YearLocator(2))
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        elif span_days > 365 * 2:
            ax.xaxis.set_major_locator(mdates.YearLocator(1))
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        elif span_days > 240:
            ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
        else:
            ax.xaxis.set_major_locator(mdates.MonthLocator(interval=1))
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))

    # All tick labels >= 15pt
    ax.tick_params(axis="both", labelsize=15, colors="#374151", length=0, pad=8)
    ax.tick_params(axis="x", length=4, color="#9CA3AF")

    # Optional annotation on primary series
    if annotation and annotation[0] in date_to_val:
        ax_d, ax_v = date_to_val[annotation[0]]
        ax.axvline(ax_d, color="#6B7280", linewidth=1.2, linestyle=":", zorder=2)
        ylo, yhi = ax.get_ylim()
        ax.annotate(
            annotation[1],
            xy=(ax_d, ax_v),
            xytext=(-12, 28 if ax_v < (ylo + yhi) * 0.7 else -32),
            textcoords="offset points",
            ha="right",
            va="center",
            fontsize=15,
            fontweight="bold",
            color="#374151",
            arrowprops={"arrowstyle": "->", "color": "#6B7280", "lw": 1.2},
            zorder=6,
        )

    # End labels (>= 15pt, bold, right of last point, de-overlapped vertically if multi-series)
    if end_points:
        ylo, yhi = ax.get_ylim()
        min_gap = (yhi - ylo) * 0.065
        end_points.sort(key=lambda p: p[1])
        placed_y = []
        for idx, (x_end, y_end, txt, col) in enumerate(end_points):
            y_pos = y_end
            if placed_y and y_pos - placed_y[-1] < min_gap:
                y_pos = placed_y[-1] + min_gap
            placed_y.append(y_pos)
            ax.annotate(
                txt,
                xy=(x_end, y_pos),
                xytext=(10, 0),
                textcoords="offset points",
                va="center",
                ha="left",
                fontsize=15,
                fontweight="bold",
                color=col,
                zorder=5,
            )

    # Source line (bottom-left, understated gray, >= 15pt per Mark's font-size floor)
    if not trim_footer:
        fig.text(0.06, 0.03, source_line, fontsize=15, color="#6B7280", ha="left", va="bottom")

    fig.subplots_adjust(left=0.11, right=0.96, top=0.88, bottom=0.15)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    fig_w_px = fig.get_window_extent(renderer).width
    try:
        y_bb = ax.yaxis.get_tightbbox(renderer)
        if y_bb is not None and y_bb.x0 < 8:
            extra_l = (12 - y_bb.x0) / fig_w_px
            fig.subplots_adjust(left=min(0.18, fig.subplotpars.left + extra_l))
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
    except Exception:
        pass
    try:
        max_x1 = max((t.get_window_extent(renderer).x1 for t in ax.texts if t.get_text()), default=0.0)
        if max_x1 > fig_w_px - 8:
            extra_r = (max_x1 - (fig_w_px - 14)) / fig_w_px
            fig.subplots_adjust(right=max(0.76, fig.subplotpars.right - extra_r))
    except Exception:
        pass
    fig.savefig(out_png, dpi=dpi, facecolor=bg_color)
    if trim_footer:
        # Crop only the bottom so the rest of the chart remains unchanged.
        import math
        fig.canvas.draw()
        bottom_px = fig.get_tightbbox(fig.canvas.get_renderer()).y0 * fig.dpi
        scale = dpi / fig.dpi
        with Image.open(out_png) as saved:
            im = saved.copy()
        bottom = min(im.height, math.ceil(im.height - bottom_px * scale + 14 * dpi / 72.0))
        im.crop((0, 0, im.width, bottom)).save(out_png, dpi=(dpi, dpi))
    plt.close(fig)


def build_thumbnail(full_png: str, thumb_jpg: str, max_w: int = 480, max_h: int = 270, max_bytes: int = 20_000) -> int:
    """Build a compressed <=480x270 JPEG thumbnail matching scripts/sheets_thumbs.py."""
    os.makedirs(os.path.dirname(os.path.abspath(thumb_jpg)), exist_ok=True)
    im = Image.open(full_png).convert("RGB")
    im.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
    best = None
    for q in (82, 74, 66, 58, 50, 42):
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=q, optimize=True, progressive=True)
        raw = buf.getvalue()
        best = raw
        if len(raw) <= max_bytes:
            break
    with open(thumb_jpg, "wb") as f:
        f.write(best)
    return len(best)


def write_interactive_json(
    repo: str,
    book: str,
    gid: int,
    n: int,
    chart_id: int,
    title: str,
    tab: str,
    workbook: str,
    source: str,
    categories: Sequence[str],
    y_title: str,
    y_format: str,
    series_list: Sequence[dict],
    chart_type: str = "line",
    y_min: Optional[float] = 0,
    y_log: bool = False,
) -> str:
    """Write static/sheets/data/<book>/<gid>[_<n>].json matching sheets_data.py schema."""
    from scripts.interactive_sources import clean_interactive_source

    now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fname = f"{gid}.json" if n <= 1 else f"{gid}_{n}.json"
    rel = f"sheets/data/{book}/{fname}"
    out_path = os.path.join(repo, "static", rel)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    y_entry = {"title": y_title, "format": y_format, "log": bool(y_log)}
    if y_min is not None:
        y_entry["min"] = y_min

    doc = {
        "version": 1,
        "generated": now_iso,
        "supported": True,
        "book": book,
        "gid": int(gid),
        "n": int(n),
        "chartId": int(chart_id),
        "title": title,
        "subtitle": "",
        "type": chart_type,
        "horizontal": False,
        "stacked": None,
        "connectNulls": False,
        "legend": True,
        "categories": list(categories),
        "x": {"title": ""},
        "y": [y_entry],
        "series": list(series_list),
        "source": clean_interactive_source(source),
        "tab": tab,
        "workbook": workbook,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    index_path = os.path.join(repo, "static", "sheets", "data", "index.json")
    if os.path.isfile(index_path):
        with open(index_path, encoding="utf-8") as f:
            idx = json.load(f)
        charts = idx.get("charts") or []
        entry = {
            "book": book,
            "gid": int(gid),
            "n": int(n),
            "type": chart_type,
            "title": title,
            "tab": tab,
            "supported": True,
            "file": rel,
        }
        updated = False
        for i, row in enumerate(charts):
            if row.get("book") == book and int(row.get("gid")) == int(gid) and int(row.get("n")) == int(n):
                charts[i] = entry
                updated = True
                break
        if not updated:
            charts.append(entry)
        idx["charts"] = charts
        with open(index_path, "w", encoding="utf-8") as f:
            json.dump(idx, f, indent=2)
            f.write("\n")

    return out_path
