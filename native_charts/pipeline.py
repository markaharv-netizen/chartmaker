#!/usr/bin/env python3
"""Shared minimalist chart renderer, CSV writer, thumbnail builder, and interactive JSON exporter.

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
from dataclasses import dataclass
from typing import Callable, Iterable, List, Optional, Sequence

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
    figsize: tuple[float, float] = (12.8, 7.2),
    dpi: int = 150,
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

    fig, ax = plt.subplots(figsize=figsize, dpi=dpi, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")

    all_dates = []
    all_vals = []
    end_points = []

    for s in series:
        xs = []
        ys = []
        for d_str, v in zip(s.dates, s.values):
            if v is None:
                continue
            d_obj = dt.datetime.strptime(d_str, "%Y-%m-%d")
            xs.append(d_obj)
            ys.append(float(v))
        if not xs:
            continue
        all_dates.extend(xs)
        all_vals.extend(ys)
        ax.plot(xs, ys, color=s.color, linewidth=s.linewidth, solid_capstyle="round", zorder=3)
        ax.scatter([xs[-1]], [ys[-1]], color=s.color, s=56, zorder=4)
        label_txt = s.end_label_fmt(ys[-1]) if s.end_label_fmt else f"{ys[-1]:,.0f}"
        end_points.append((xs[-1], ys[-1], label_txt, s.color))

    # Spines & minimalist horizontal gridlines only
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color("#9CA3AF")
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.grid(axis="x", visible=False)
    ax.set_axisbelow(True)

    # Title (bold, left-aligned, >= 20pt, NO subtitle)
    ax.set_title(title, loc="left", fontsize=22, fontweight="bold", color="#111827", pad=22)

    # Y axis
    ax.set_ylabel(y_title, fontsize=16, fontweight="normal", color="#374151", labelpad=14)
    if y_tick_formatter is not None:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(y_tick_formatter))
    if y_min is not None or y_max is not None:
        lo = y_min if y_min is not None else min(all_vals) * 0.95
        hi = y_max if y_max is not None else max(all_vals) * 1.15
        ax.set_ylim(lo, hi)

    # X axis (no time-label title)
    if x_title:
        ax.set_xlabel(x_title, fontsize=15, color="#374151", labelpad=10)
    if all_dates:
        min_d, max_d = min(all_dates), max(all_dates)
        span_days = max(1, (max_d - min_d).days)
        pad_right = dt.timedelta(days=max(14, int(span_days * 0.14)))
        pad_left = dt.timedelta(days=max(5, int(span_days * 0.02)))
        ax.set_xlim(min_d - pad_left, max_d + pad_right)
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))

    # All tick labels >= 15pt
    ax.tick_params(axis="both", labelsize=15, colors="#374151", length=0, pad=8)
    ax.tick_params(axis="x", length=4, color="#9CA3AF")

    # End labels (>= 15pt, bold, right of last point)
    for x_end, y_end, txt, col in end_points:
        ax.annotate(
            txt,
            xy=(x_end, y_end),
            xytext=(10, 0),
            textcoords="offset points",
            va="center",
            ha="left",
            fontsize=16,
            fontweight="bold",
            color=col,
            zorder=5,
        )

    # Source line (bottom-left, understated gray, still >= 15pt per Mark's font-size floor)
    fig.text(0.06, 0.03, source_line, fontsize=15, color="#6B7280", ha="left", va="bottom")

    fig.subplots_adjust(left=0.11, right=0.96, top=0.88, bottom=0.15)
    fig.savefig(out_png, dpi=dpi, facecolor="#FFFFFF")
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
        "source": source,
        "tab": tab,
        "workbook": workbook,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    # Ensure index.json contains/updates this entry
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
