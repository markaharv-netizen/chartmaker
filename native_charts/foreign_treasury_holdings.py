#!/usr/bin/env python3
"""Sheetless bot3 chart: Foreign Holdings of U.S. Treasuries ($B).

  bot3/9000000028  Foreign Holdings of U.S. Treasuries ($B)
                   One line per country for 12 countries (Japan, United Kingdom,
                   China, Belgium, Cayman Islands, Luxembourg, Canada, Ireland,
                   France, Switzerland, Taiwan, Hong Kong), Jan 2019 onward.
                   No total-foreign line. Canonical CSV:
                   data/charts/bot3/9000000028.csv

Each run pulls the live US Treasury TIC Major Foreign Holders files
(mfhhis01.txt history + slt_table5.txt latest months) and rewrites the
canonical CSV, so the daily native_charts/run_all.py refresh picks up each
mid-month TIC release. If the fetch fails or returns incomplete data, the
chart is re-rendered from the committed canonical CSV.

Styling matches the render Mark approved on 2026-12-29 (Steve's
plot_foreign_treasury_holdings.py). Standard library + matplotlib + pandas
(+ Pillow for thumbnails) only. No Google Sheet.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Dict, List

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, MultipleLocator
import numpy as np
import pandas as pd

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from native_charts.pipeline import build_thumbnail, write_interactive_json  # noqa: E402

BOOK = "bot3"
GID = 9000000028
WORKBOOK = "My Bot's Sheets"
TAB = "Foreign Holdings of U.S. Treasuries ($B)"
TITLE = "Foreign Holdings of U.S. Treasuries ($B)"
START = "2019-01-01"
HIST_URL = "https://ticdata.treasury.gov/Publish/mfhhis01.txt"
LATEST_URL = "https://ticdata.treasury.gov/resource-center/data-chart-center/tic/Documents/slt_table5.txt"
NOTE = ("Note: TIC may attribute holdings to custodians or financial centers, such as Belgium, "
        "Luxembourg and the Cayman Islands.")

# TIC name, CSV column, display name, color
SERIES = [
    ("Japan", "japan_usd_bn", "Japan", "#4B2E83"),
    ("United Kingdom", "united_kingdom_usd_bn", "United Kingdom", "#007F78"),
    ("China, Mainland", "china_usd_bn", "China", "#B23A48"),
    ("Belgium", "belgium_usd_bn", "Belgium", "#38691F"),
    ("Cayman Islands", "cayman_islands_usd_bn", "Cayman Islands", "#C4510C"),
    ("Luxembourg", "luxembourg_usd_bn", "Luxembourg", "#A13D91"),
    ("Canada", "canada_usd_bn", "Canada", "#2856A3"),
    ("Ireland", "ireland_usd_bn", "Ireland", "#8A6200"),
    ("France", "france_usd_bn", "France", "#CC4385"),
    ("Switzerland", "switzerland_usd_bn", "Switzerland", "#53606B"),
    ("Taiwan", "taiwan_usd_bn", "Taiwan", "#0086B3"),
    ("Hong Kong", "hong_kong_usd_bn", "Hong Kong", "#7A4A2E"),
]
TOTAL = ("Grand Total", "total_foreign_usd_bn")  # kept in the CSV, never plotted
COLS = {name: col for name, col, _, _ in SERIES}
COLS[TOTAL[0]] = TOTAL[1]
ALL_COLS = [c for _, c, _, _ in SERIES] + [TOTAL[1]]
MONTHS = {m: i + 1 for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}

BG = "#FAF7F2"
INK = "#24212B"
MUTED = "#55515B"


def _paths(repo: str):
    return (
        os.path.join(repo, "data", "charts", BOOK, "%d.csv" % GID),
        os.path.join(repo, "static", "sheets", "full", BOOK, "%d.png" % GID),
        os.path.join(repo, "static", "sheets", "thumbs", BOOK, "%d.jpg" % GID),
    )


def _number(v):
    try:
        return float(v.strip().replace(",", ""))
    except ValueError:
        return None


def parse_history(text):
    data: Dict[str, Dict[str, float]] = {}
    lines = text.splitlines()
    columns: Dict[int, str] = {}
    for i, line in enumerate(lines):
        parts = line.split(chr(9))
        if parts[0].strip() == "Country":
            prev = lines[i - 1].split(chr(9))
            columns = {}
            for j in range(1, len(parts)):
                y = parts[j].strip()
                m = prev[j].strip() if j < len(prev) else ""
                if y.isdigit() and m in MONTHS:
                    columns[j] = "%04d-%02d-01" % (int(y), MONTHS[m])
            continue
        name = parts[0].strip().strip('"')
        if name in COLS:
            for j, month in columns.items():
                if j < len(parts):
                    value = _number(parts[j])
                    if value is not None:
                        data.setdefault(month, {}).setdefault(COLS[name], value)
    return data


def parse_latest(text):
    data: Dict[str, Dict[str, float]] = {}
    columns: Dict[int, str] = {}
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(chr(9))]
        if parts[0] == "Country":
            columns = {j: p + "-01" for j, p in enumerate(parts[1:], 1)
                       if len(p) == 7 and p[:4].isdigit()}
            continue
        name = parts[0].strip('"')
        if name in COLS:
            for j, month in columns.items():
                if j < len(parts):
                    value = _number(parts[j])
                    if value is not None:
                        data.setdefault(month, {})[COLS[name]] = value
    return data


def _curl(url: str) -> str:
    return subprocess.check_output(
        ["curl", "-4", "-fsSL", "--max-time", "60", url]).decode("utf-8-sig")


def build(history_text: str, latest_text: str) -> pd.DataFrame:
    hist = parse_history(history_text)
    latest = parse_latest(latest_text)
    merged = {m: dict(v) for m, v in hist.items()}
    for m, vals in latest.items():
        for c, v in vals.items():
            merged.setdefault(m, {})[c] = v  # latest release wins on revisions
    end = max(m for m, v in merged.items() if TOTAL[1] in v)
    months = pd.date_range(START, end, freq="MS")
    df = pd.DataFrame([merged.get(m.strftime("%Y-%m-%d"), {}) for m in months],
                      index=months, columns=ALL_COLS)
    if df.isna().any().any():
        raise ValueError("Missing TIC values:" + df[df.isna().any(axis=1)].to_string())
    df.index.name = "month"
    return df


def load_csv(path: str) -> pd.DataFrame:
    return pd.read_csv(path, index_col="month", parse_dates=True)


def refresh(csv_path: str):
    """Return (df, mode). Live TIC first; committed CSV if the fetch fails."""
    saved = load_csv(csv_path) if os.path.exists(csv_path) else None
    try:
        df = build(_curl(HIST_URL), _curl(LATEST_URL))
        if saved is not None and df.index[-1] < saved.index[-1]:
            raise ValueError("live TIC ends %s, before saved %s" % (df.index[-1].date(), saved.index[-1].date()))
        df.to_csv(csv_path, date_format="%Y-%m-%d", float_format="%.1f")
        return load_csv(csv_path), "live US Treasury TIC: mfhhis01.txt (history) + slt_table5.txt (latest months)"
    except Exception as exc:  # noqa: BLE001
        if saved is None:
            raise
        print("WARN bot3/%d: TIC refresh skipped, using committed CSV: %s" % (GID, exc), file=sys.stderr)
        return saved, "canonical CSV (Treasury TIC snapshot; live fetch failed)"


def spread_labels(values, gap, lo, hi):
    """Minimize squared displacement between labels and endpoints, with spacing."""
    blocks = []
    for i, v in enumerate(values):
        blocks.append([-v - i * gap, 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            b = blocks.pop()
            a = blocks.pop()
            n = a[1] + b[1]
            blocks.append([(a[0] * a[1] + b[0] * b[1]) / n, n])
    result = []
    for mean, n in blocks:
        result.extend([mean] * n)
    n = len(result)
    base = np.clip(np.array(result), -hi, -lo - (n - 1) * gap)
    return -(base + np.arange(n) * gap)


def money(v, decimals=0):
    return "$" + format(v, ",." + str(decimals) + "f") + "B"


def render(df: pd.DataFrame, out_png: str) -> None:
    for weight in ("Regular", "Bold"):
        font_path = "/usr/share/fonts/truetype/sand-box/google/Lato/Lato-%s.ttf" % weight
        if os.path.exists(font_path):
            font_manager.fontManager.addfont(font_path)
    plt.rcParams.update({
        "font.family": "Lato",
        "font.size": 17,
        "text.color": INK,
        "axes.labelcolor": INK,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "text.usetex": False,
        "text.parse_math": False,
    })
    fig_h = 11.6
    fig = plt.figure(figsize=(16, fig_h), dpi=120, facecolor=BG)
    ax = fig.add_axes([0.085, 1.45 / fig_h, 0.665, (fig_h - 1.45 - 1.2) / fig_h], facecolor=BG)

    last_date = df.index[-1]
    last = df.iloc[-1]
    fig.text(0.045, 1 - 0.58 / fig_h, TITLE, fontsize=32, fontweight="bold", va="center", color=INK)

    for _, col, label, color in reversed(SERIES):
        major = label in ("Japan", "United Kingdom", "China")
        ax.plot(df.index, df[col], color=color, lw=2.8 if major else 2.1,
                solid_capstyle="round", zorder=3 if major else 2)

    ymax = max(1400, np.ceil(df[[c for _, c, _, _ in SERIES]].max().max() / 200) * 200)
    ax.set_ylim(0, ymax)
    start_x = df.index[0] - pd.Timedelta(days=35)
    end_x = last_date + pd.Timedelta(days=35)
    ax.set_xlim(start_x, end_x)
    ax.set_xticks(pd.date_range("2020-01-01", last_date, freq="YS"))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.yaxis.set_major_locator(MultipleLocator(200))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: money(v)))
    ax.tick_params(axis="both", labelsize=16, length=0, pad=10)
    ax.grid(axis="y", color="#DDD8CF", linewidth=1, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#BDB6AA")
    ax.spines["bottom"].set_linewidth(1)

    ordered = sorted(SERIES, key=lambda s: last[s[1]], reverse=True)
    fig.canvas.draw()
    axes_height_pt = ax.get_position().height * fig.get_figheight() * 72
    gap = 31 / axes_height_pt * ymax
    positions = spread_labels([last[s[1]] for s in ordered], gap, 35, ymax - 35)

    trans = ax.get_yaxis_transform()
    end_frac = (mdates.date2num(last_date) - mdates.date2num(start_x)) / (
        mdates.date2num(end_x) - mdates.date2num(start_x))
    for s, y in zip(ordered, positions):
        _, col, label, color = s
        v = last[col]
        ax.scatter([last_date], [v], s=48, color=color, zorder=5,
                   edgecolor=BG, linewidth=1.2, clip_on=False)
        ax.add_line(Line2D([end_frac, 1.008, 1.045, 1.058], [v, v, y, y],
                           transform=trans, color=color, lw=1.3, clip_on=False, alpha=0.85))
        ax.text(1.069, y, "%s %s" % (label, money(v)), transform=trans,
                ha="left", va="center", fontsize=17, fontweight="bold",
                color=color, clip_on=False)

    fig.text(0.045, 0.66 / fig_h, NOTE, fontsize=15, color=MUTED, va="center")
    fig.text(0.045, 0.31 / fig_h,
             "Source: US Treasury TIC, Major Foreign Holders of Treasury Securities, "
             "through %s" % last_date.strftime("%b %Y"),
             fontsize=15, color=MUTED, va="center")

    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    texts = list(fig.texts) + list(ax.texts) + list(ax.get_xticklabels()) + list(ax.get_yticklabels())
    for labels, axis, lim in [
        (ax.get_xticklabels(), ax.xaxis, ax.get_xlim()),
        (ax.get_yticklabels(), ax.yaxis, ax.get_ylim()),
    ]:
        for loc, lab in zip(axis.get_majorticklocs(), labels):
            if not min(lim) <= loc <= max(lim) and lab in texts:
                texts.remove(lab)
    texts = [t for t in texts if t.get_visible() and t.get_text().strip()]
    boxes = []
    for t in texts:
        if t.get_fontsize() < 15:
            print("SMALL FONT:", t.get_text(), t.get_fontsize(), file=sys.stderr)
        b = t.get_window_extent(renderer)
        if b.x0 < 0 or b.y0 < 0 or b.x1 > fig.bbox.width or b.y1 > fig.bbox.height:
            print("OUT OF BOUNDS:", t.get_text(), b, file=sys.stderr)
        boxes.append((t, b))
    for i, (a, ba) in enumerate(boxes):
        for b, bb in boxes[i + 1:]:
            if ba.overlaps(bb):
                print("OVERLAP:", repr(a.get_text()), repr(b.get_text()), file=sys.stderr)

    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    fig.savefig(out_png, dpi=120, facecolor=BG)
    plt.close(fig)


def run(repo: str) -> dict:
    csv_path, png, thumb = _paths(repo)
    df, mode = refresh(csv_path)
    render(df, png)
    build_thumbnail(png, thumb)
    months = [d.strftime("%Y-%m-%d") for d in df.index]
    series_list = [{
        "name": label, "type": "line", "axis": "left", "color": color,
        "data": [round(float(v), 1) for v in df[col]],
        "labels": False, "smooth": False, "step": False,
    } for _, col, label, color in SERIES]
    write_interactive_json(
        repo=repo, book=BOOK, gid=GID, n=1, chart_id=GID,
        title=TITLE, tab=TAB, workbook=WORKBOOK,
        source="US Treasury TIC Major Foreign Holders of Treasury Securities · native Python pipeline",
        categories=months, y_title="Holdings ($B)", y_format="number",
        series_list=series_list, chart_type="line", y_min=0,
    )
    last = df.iloc[-1]
    top = sorted(SERIES, key=lambda s: last[s[1]], reverse=True)[:3]
    return {
        "key": "%s/%d" % (BOOK, GID), "tab": TAB, "mode": mode,
        "latest": months[-1], "rows": len(months),
        "top": "; ".join("%s $%.1fB" % (s[2], last[s[1]]) for s in top),
    }


def run_all(repo: str) -> List[dict]:
    try:
        return [run(repo)]
    except Exception as e:  # noqa: BLE001
        return [{"error": "foreign_treasury_holdings: %s" % e}]


if __name__ == "__main__":
    print(json.dumps(run_all(sys.argv[1] if len(sys.argv) > 1 else REPO_ROOT), indent=2))
