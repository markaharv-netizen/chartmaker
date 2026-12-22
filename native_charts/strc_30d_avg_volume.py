#!/usr/bin/env python3
"""Native Python chart pipeline for STRC 30-day average daily dollar volume (bot2/1333746591).

Data source: Yahoo Finance v8 daily OHLCV for STRC (Nasdaq Global Select Market; first trade 2025-07-30).
Formula:
  daily_dollar_volume = round(volume * (high + low + close) / 3)
  avg_30d_dollar_volume = round(mean(last 30 trading days of daily_dollar_volume))

Outputs:
  - data/charts/bot2/1333746591.csv
  - static/sheets/full/bot2/1333746591.png
  - static/sheets/thumbs/bot2/1333746591.jpg
  - static/sheets/data/bot2/1333746591.json
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import shutil
import sys
import urllib.request
from typing import List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DEFAULT = os.path.dirname(SCRIPT_DIR)
if REPO_DEFAULT not in sys.path:
    sys.path.insert(0, REPO_DEFAULT)

from native_charts.pipeline import (
    LineSeries,
    build_thumbnail,
    render_minimalist_line_chart,
    write_csv,
    write_interactive_json,
)

BOOK = "bot2"
GID = 1333746591
CHART_ID = 1379525162
TAB_NAME = "67 STRC 30d avg volume"
WORKBOOK_NAME = "bot experiments 2"
SERIES_COLOR = "#8B5CF6"
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/STRC?range=5y&interval=1d"


def fetch_yahoo_strc() -> List[Tuple[str, float, int, int]]:
    """Return sorted list of (YYYY-MM-DD, close, volume, daily_dollar_volume)."""
    req = urllib.request.Request(YAHOO_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
    res = payload["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    by_date = {}
    for i, t in enumerate(ts):
        d = dt.datetime.fromtimestamp(t, tz=dt.timezone.utc).strftime("%Y-%m-%d")
        h, l, c, v = q["high"][i], q["low"][i], q["close"][i], q["volume"][i]
        if None in (h, l, c, v) or v <= 0:
            continue
        typ = (float(h) + float(l) + float(c)) / 3.0
        dv = int(round(float(v) * typ))
        by_date[d] = (d, round(float(c), 4), int(v), dv)
    return [by_date[d] for d in sorted(by_date)]


def load_csv(path: str) -> List[Tuple[str, float, int, int]]:
    rows = []
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append((
                r["date"],
                float(r["close"]),
                int(r["volume"]),
                int(r["daily_dollar_volume"]),
            ))
    return rows


def compute_30d_avg(rows: List[Tuple[str, float, int, int]]) -> List[Tuple[str, float, int, int, Optional[int]]]:
    out = []
    dvs = [r[3] for r in rows]
    for i, (d, c, v, dv) in enumerate(rows):
        avg30 = int(round(sum(dvs[i - 29 : i + 1]) / 30.0)) if i >= 29 else None
        out.append((d, c, v, dv, avg30))
    return out


def fmt_millions(val: float, _pos: int = 0) -> str:
    if val == 0:
        return "$0"
    return f"${val / 1e6:.0f}M"


def fmt_end_label(val: float) -> str:
    return f"${val / 1e6:.1f}M"


def run(repo: str, offline_csv: Optional[str] = None, copy_png: Optional[str] = None) -> dict:
    raw = load_csv(offline_csv) if offline_csv else fetch_yahoo_strc()
    computed = compute_30d_avg(raw)

    dates = [r[0] for r in computed]
    avg30s = [r[4] for r in computed]
    latest_date = dates[-1]
    latest_val = avg30s[-1]
    assert latest_val is not None, "Not enough trading days for 30-day average"

    csv_path = os.path.join(repo, "data", "charts", BOOK, f"{GID}.csv")
    write_csv(
        csv_path,
        ["date", "close", "volume", "daily_dollar_volume", "avg_30d_dollar_volume"],
        [[d, f"{c:.4f}", v, dv, "" if a is None else a] for d, c, v, dv, a in computed],
    )

    full_png = os.path.join(repo, "static", "sheets", "full", BOOK, f"{GID}.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", BOOK, f"{GID}.jpg")

    title = "STRC: 30-day average daily dollar volume"
    source_line = f"Source: Yahoo Finance (Nasdaq: STRC), through {latest_date}"

    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="Dollar volume (30-day avg)",
        series=[
            LineSeries(
                name="STRC 30-day avg dollar volume ($)",
                dates=dates,
                values=avg30s,
                color=SERIES_COLOR,
                end_label_fmt=fmt_end_label,
            )
        ],
        source_line=source_line,
        y_tick_formatter=fmt_millions,
        y_min=0.0,
        y_max=500_000_000.0,
    )

    if copy_png:
        os.makedirs(os.path.dirname(os.path.abspath(copy_png)), exist_ok=True)
        shutil.copy2(full_png, copy_png)

    thumb_bytes = build_thumbnail(full_png, thumb_jpg)

    json_path = write_interactive_json(
        repo=repo,
        book=BOOK,
        gid=GID,
        n=1,
        chart_id=CHART_ID,
        title=title,
        tab=TAB_NAME,
        workbook=WORKBOOK_NAME,
        source="Yahoo Finance (Nasdaq: STRC) · native Python pipeline",
        categories=dates,
        y_title="Dollar volume ($, 30-day avg)",
        y_format="integer",
        series_list=[
            {
                "name": "STRC 30-day avg dollar volume ($)",
                "type": "line",
                "axis": "left",
                "color": SERIES_COLOR,
                "data": avg30s,
                "labels": False,
                "smooth": False,
                "step": False,
            }
        ],
        chart_type="line",
        y_min=0,
        y_log=False,
    )

    return {
        "rows": len(computed),
        "first_date": dates[0],
        "latest_date": latest_date,
        "latest_avg_30d": latest_val,
        "csv_path": csv_path,
        "full_png": full_png,
        "thumb_jpg": thumb_jpg,
        "thumb_bytes": thumb_bytes,
        "json_path": json_path,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Refresh STRC 30-day average daily dollar volume chart.")
    ap.add_argument("--repo", default=REPO_DEFAULT, help="Path to Chartmaker repo")
    ap.add_argument("--offline-csv", default=None, help="Read existing CSV instead of fetching Yahoo Finance")
    ap.add_argument("--copy-png", default=None, help="Optional extra path to copy full PNG")
    args = ap.parse_args()
    info = run(args.repo, offline_csv=args.offline_csv, copy_png=args.copy_png)
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
