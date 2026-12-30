#!/usr/bin/env python3
"""Sheetless bot3 chart: S&P 500 Forward P/E.

  bot3/9000000029  S&P 500 Forward P/E
                   Forward 12-month P/E of the S&P 500 (index level divided by
                   consensus operating EPS for the next twelve months),
                   Jun 1990 onward. Canonical CSV:
                   data/charts/bot3/9000000029.csv
                   The CSV keeps the full history. The chart and interactive
                   data start at Jan 1, 2008 (Mark, 2026-12-30), and the
                   average covers only that displayed window.

Data: History of Market (historyofmarket.com), the same public JSON the
existing Nasdaq-100 Forward P/E chart (bot3/922821390) is built from:
  https://historyofmarket.com/api/sp500/forward-pe.json
  * "forward":    weekly 12-month forward consensus P/E, 1990-06-29 to
                  2026-08-05 (quarterly observations before Aug 1998).
  * "forwardOwn": daily blended forward 12-month P/E (consensus net income for
                  the current and next fiscal year, blended to twelve months),
                  used from 2026-08-06 onward, exactly as the Nasdaq-100 chart
                  splices the two series.
S&P Dow Jones Indices discontinued its public sp-500-eps-est.xlsx in Jan 2026
(and spglobal.com refuses scripted downloads), so it cannot feed a refresh.

Each run fetches the live JSON and rewrites the canonical CSV. If the fetch
fails or the data looks broken, the chart is re-rendered from the committed
CSV. Standard library + matplotlib + pandas (+ Pillow for thumbnails).
"""
from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from datetime import date, datetime
from typing import List

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib import font_manager
from matplotlib.ticker import FuncFormatter, MultipleLocator
import pandas as pd

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from native_charts.pipeline import build_thumbnail, write_interactive_json  # noqa: E402

BOOK = "bot3"
GID = 9000000029
WORKBOOK = "My Bot's Sheets"
TAB = "S&P 500 Forward P/E"
TITLE = "S&P 500 Forward P/E"
URL = "https://historyofmarket.com/api/sp500/forward-pe.json"
DISPLAY_START = "2008-01-01"
WEEKLY_END = "2026-08-05"  # last weekly consensus observation; daily blended after
SOURCE = "History of Market (historyofmarket.com) S&P 500 forward P/E · native Python pipeline"

BG = "#FAF7F2"
INK = "#24212B"
MUTED = "#55515B"
LINE = "#2856A3"
AVG = "#8A8478"
PEAK = "#B23A48"


def _paths(repo: str):
    return (
        os.path.join(repo, "data", "charts", BOOK, "%d.csv" % GID),
        os.path.join(repo, "static", "sheets", "full", BOOK, "%d.png" % GID),
        os.path.join(repo, "static", "sheets", "thumbs", BOOK, "%d.jpg" % GID),
    )


def _curl(url: str) -> str:
    return subprocess.check_output(
        ["curl", "-4", "-fsSL", "--max-time", "60", "-A",
         "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
         url]).decode("utf-8-sig")


def build(text: str) -> pd.DataFrame:
    j = json.loads(text)
    rows = []
    for x in j["forward"]:
        if x["date"] <= WEEKLY_END:
            rows.append((x["date"], float(x["value"]), "weekly_consensus"))
    for x in j.get("forwardOwn") or []:
        if x["date"] > WEEKLY_END:
            rows.append((x["date"], float(x["value"]), "daily_blended"))
    df = pd.DataFrame(rows, columns=["date", "forward_pe", "series"])
    df["date"] = pd.to_datetime(df["date"])
    df = df.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
    validate(df)
    return df


def validate(df: pd.DataFrame) -> None:
    if len(df) < 1400:
        raise ValueError("too few rows: %d" % len(df))
    if df["date"].iloc[0] > pd.Timestamp("1990-12-31"):
        raise ValueError("history starts late: %s" % df["date"].iloc[0].date())
    if not df["date"].is_monotonic_increasing:
        raise ValueError("dates not increasing")
    v = df["forward_pe"]
    if v.isna().any() or v.min() < 5 or v.max() > 40:
        raise ValueError("forward P/E out of range: %s..%s" % (v.min(), v.max()))
    if df["date"].iloc[-1] < pd.Timestamp("2026-12-01"):
        raise ValueError("series ends early: %s" % df["date"].iloc[-1].date())


def load_csv(path: str) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["date"])
    return df


def refresh(csv_path: str):
    saved = load_csv(csv_path) if os.path.exists(csv_path) else None
    try:
        df = build(_curl(URL))
        if saved is not None and df["date"].iloc[-1] < saved["date"].iloc[-1]:
            raise ValueError("live data ends %s, before saved %s" % (
                df["date"].iloc[-1].date(), saved["date"].iloc[-1].date()))
        df.to_csv(csv_path, index=False, date_format="%Y-%m-%d", float_format="%.2f")
        return load_csv(csv_path), "live History of Market sp500/forward-pe.json"
    except Exception as exc:  # noqa: BLE001
        if saved is None:
            raise
        print("WARN bot3/%d: refresh skipped, using committed CSV: %s" % (GID, exc), file=sys.stderr)
        return saved, "canonical CSV (History of Market snapshot; live fetch failed)"


def time_weighted_mean(df: pd.DataFrame) -> float:
    """Average weighted by the days each observation stands for (frequency changes over time)."""
    d = df["date"].tolist()
    v = df["forward_pe"].tolist()
    tot = w = 0.0
    for i in range(len(d) - 1):
        days = (d[i + 1] - d[i]).days
        tot += v[i] * days
        w += days
    return tot / w if w else float(sum(v) / len(v))


def displayed(df: pd.DataFrame) -> pd.DataFrame:
    return df.loc[df["date"] >= pd.Timestamp(DISPLAY_START)].reset_index(drop=True)


def render(df: pd.DataFrame, out_png: str) -> dict:
    df = displayed(df)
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
    fig = plt.figure(figsize=(16, 9), dpi=120, facecolor=BG)
    ax = fig.add_axes([0.075, 0.10, 0.835, 0.76], facecolor=BG)

    dates = df["date"]
    vals = df["forward_pe"]
    last_date = dates.iloc[-1]
    last_val = float(vals.iloc[-1])
    avg = time_weighted_mean(df)

    fig.text(0.045, 0.925, TITLE, fontsize=34, fontweight="bold", va="center", color=INK)

    ax.plot(dates, vals, color=LINE, lw=2.4, solid_capstyle="round", zorder=3)
    ax.axhline(avg, color=AVG, lw=2.0, ls=(0, (6, 5)), zorder=2)

    ymin = min(8, 4 * int(vals.min() // 4))
    ymax = max(25, float(vals.max()) + 1.5)
    ax.set_ylim(ymin, ymax)
    start_x = pd.Timestamp(DISPLAY_START)
    span_days = (last_date - start_x).days
    end_x = last_date + pd.Timedelta(days=int(span_days * 0.075))
    ax.set_xlim(start_x, end_x)
    ax.set_xticks(pd.date_range(DISPLAY_START, last_date, freq="2YS"))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.get_xticklabels()[0].set_horizontalalignment("left")
    ax.yaxis.set_major_locator(MultipleLocator(4))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: "%dx" % v))
    ax.tick_params(axis="both", labelsize=17, length=0, pad=10)
    ax.set_ylabel("Forward P/E (x)", fontsize=19, labelpad=12)
    ax.grid(axis="y", color="#DDD8CF", linewidth=1, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#BDB6AA")
    ax.spines["bottom"].set_linewidth(1)

    # End labels to the right of the plot: latest value and long-run average.
    trans = ax.get_yaxis_transform()
    lab_latest, lab_avg = last_val, avg
    gap = 1.25 * (ymax - ymin) / 20
    if abs(lab_latest - lab_avg) < gap:
        mid = (lab_latest + lab_avg) / 2
        if last_val >= avg:
            lab_latest, lab_avg = mid + gap / 2, mid - gap / 2
        else:
            lab_latest, lab_avg = mid - gap / 2, mid + gap / 2
    ax.scatter([last_date], [last_val], s=60, color=LINE, zorder=5, edgecolor=BG, linewidth=1.2, clip_on=False)
    if abs(lab_latest - last_val) > 0.05:
        ax.plot([1.0, 1.012], [last_val, lab_latest], transform=trans, color=LINE, lw=1.3, clip_on=False)
    ax.text(1.016, lab_latest, "%.1fx" % last_val, transform=trans, ha="left", va="center",
            fontsize=19, fontweight="bold", color=LINE, clip_on=False)
    if abs(lab_avg - avg) > 0.05:
        ax.plot([1.0, 1.012], [avg, lab_avg], transform=trans, color=AVG, lw=1.3, clip_on=False)
    ax.text(1.016, lab_avg, "Avg %.1fx" % avg, transform=trans, ha="left", va="center",
            fontsize=17, fontweight="bold", color="#5E594F", clip_on=False)

    # 2008 financial-crisis low.
    crisis = df.loc[df["date"].dt.year == 2008]
    low = crisis.loc[crisis["forward_pe"].idxmin()] if len(crisis) else df.loc[vals.idxmin()]
    ax.scatter([low["date"]], [low["forward_pe"]], s=45, color=PEAK, zorder=6, edgecolor=BG, linewidth=1.2)
    ax.annotate("%.1fx, %s" % (low["forward_pe"], low["date"].strftime("%b %Y")),
                xy=(low["date"], low["forward_pe"]),
                xytext=(pd.Timestamp("2010-06-01"), 9.6), textcoords="data",
                ha="left", va="center", fontsize=16, color=PEAK, fontweight="bold",
                arrowprops=dict(arrowstyle="-", color=PEAK, lw=1.2, shrinkA=4, shrinkB=5))

    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    texts = list(fig.texts) + list(ax.texts) + list(ax.get_xticklabels()) + list(ax.get_yticklabels())
    texts += [ax.yaxis.label]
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
    return {"avg": avg, "latest": last_val, "low": (low["date"], float(low["forward_pe"]))}


def run(repo: str) -> dict:
    csv_path, png, thumb = _paths(repo)
    df, mode = refresh(csv_path)
    df = displayed(df)
    info = render(df, png)
    build_thumbnail(png, thumb)
    cats = [d.strftime("%Y-%m-%d") for d in df["date"]]
    avg = info["avg"]
    write_interactive_json(
        repo=repo, book=BOOK, gid=GID, n=1, chart_id=GID,
        title=TITLE, tab=TAB, workbook=WORKBOOK,
        source=SOURCE,
        categories=cats, y_title="Forward P/E (x)", y_format="number",
        series_list=[
            {"name": "Forward P/E", "type": "line", "axis": "left", "color": LINE,
             "data": [round(float(v), 2) for v in df["forward_pe"]],
             "labels": False, "smooth": False, "step": False},
            {"name": "Avg %.1fx" % avg, "type": "line", "axis": "left", "color": AVG,
             "data": [round(avg, 2) for _ in cats],
             "labels": False, "smooth": False, "step": False},
        ],
        chart_type="line", y_min=None,
    )
    return {
        "key": "%s/%d" % (BOOK, GID), "tab": TAB, "mode": mode,
        "latest": cats[-1], "val": round(info["latest"], 2), "avg": round(avg, 2),
        "low": "%s %.2f" % (info["low"][0].date(), info["low"][1]), "rows": len(cats),
    }


def run_all(repo: str) -> List[dict]:
    try:
        return [run(repo)]
    except Exception as e:  # noqa: BLE001
        return [{"error": "sp500_forward_pe: %s" % e}]


if __name__ == "__main__":
    print(json.dumps(run_all(sys.argv[1] if len(sys.argv) > 1 else REPO_ROOT), indent=2, default=str))
