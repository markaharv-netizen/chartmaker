#!/usr/bin/env python3
"""Coinbase-style 90-day rolling correlations of daily returns (Mark, 2026-12-26).

  bot1/497665546   Is Bitcoin digital gold? 90-day correlation of daily returns
                   (was "52-week correlation of weekly returns"; rebuilt in place)
  bot3/9000000027  Bitcoin vs. Nasdaq-100: 90-day correlation of daily returns

Methodology (matches Coinbase Institutional "2027 Crypto Market Outlook", Chart 5,
"90-day correlation of daily returns", sources Glassnode, Yahoo Finance, Coinbase):
- Daily closes: Yahoo Finance BTC-USD (UTC days), GC=F (COMEX gold futures) and
  ^NDX (Nasdaq-100).
- Calendar-day grid: every calendar day from the first common date through the last
  completed UTC day. Gold / Nasdaq-100 closes are carried forward on weekends and
  US market holidays, so bitcoin's weekend moves are part of the daily returns.
- Simple daily percent returns on that grid; Pearson correlation over the trailing
  90 calendar-day returns (window ends on the plotted day).
- Plotted from Jan 1 2022.
Benchmarks reproduced with this definition (Yahoo BTC-USD + GC=F):
  mid-Sep 2026 peak 0.599 (Sep 13) vs Coinbase ~0.60; Dec 1 2026 0.395 vs ~0.39;
  Dec 6 2026 0.130 vs ~0.13. BTC vs ^NDX: Jan 2022 ~0.32, mid-2022 peak ~0.63,
  early-2024 trough ~-0.06, Dec 6 2026 ~0.41.

Each run pulls fresh data and rewrites the canonical CSV under data/charts/. If a
live fetch fails, the chart is re-rendered from the committed canonical CSV.
Standard library + matplotlib (+ Pillow for thumbnails) only.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import os
import sys
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DEFAULT = os.path.dirname(SCRIPT_DIR)
if REPO_DEFAULT not in sys.path:
    sys.path.insert(0, REPO_DEFAULT)

from native_charts.pipeline import build_thumbnail, write_csv
from native_charts.wave2_batch1 import _yahoo, render_chart, _S

WINDOW = 90
PLOT_START = "2022-01-01"

GOLD = {
    "book": "bot1", "gid": 497665546,
    "title": "Is Bitcoin digital gold? 90-day correlation of daily returns",
    "other_sym": "GC=F", "other_col": "gold_usd", "corr_col": "corr_90d_btc_gold",
    "series": "90-day corr BTC vs gold (daily returns)", "color": "#F7931A",
    "source_names": "BTC-USD, GC=F",
}
NDX = {
    "book": "bot3", "gid": 9000000027,
    "title": "Bitcoin vs. Nasdaq-100: 90-day correlation of daily returns",
    "other_sym": "^NDX", "other_col": "nasdaq100", "corr_col": "corr_90d_btc_nasdaq100",
    "series": "90-day corr BTC vs Nasdaq-100 (daily returns)", "color": "#2563EB",
    "source_names": "BTC-USD, ^NDX",
    "tab": "Bitcoin vs. Nasdaq-100: 90-day correlation of daily returns",
}
METHOD = "90-calendar-day correlation of daily returns, weekends/holidays carried forward"


def _pearson(xs: List[float], ys: List[float]) -> Optional[float]:
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return num / den if den else None


def _last_complete_utc_day(now: Optional[dt.datetime] = None) -> dt.date:
    now = now or dt.datetime.now(dt.timezone.utc)
    return now.date() - dt.timedelta(days=1)


def compute(btc: Dict[str, float], other: Dict[str, float], end: dt.date) -> List[Tuple[str, float, float, Optional[float]]]:
    """Rows (date, btc close, other close carried forward, 90d corr) on a calendar grid."""
    start = max(min(btc), min(other))
    d = dt.date.fromisoformat(start)
    rows: List[Tuple[str, float, float, Optional[float]]] = []
    last_o: Optional[float] = None
    last_b: Optional[float] = None
    while d <= end:
        k = d.isoformat()
        if k in other:
            last_o = other[k]
        if k in btc:
            last_b = btc[k]
        if last_o is not None and last_b is not None:
            rows.append((k, last_b, last_o, None))
        d += dt.timedelta(days=1)
    rb = [rows[i][1] / rows[i - 1][1] - 1.0 for i in range(1, len(rows))]
    ro = [rows[i][2] / rows[i - 1][2] - 1.0 for i in range(1, len(rows))]
    out = []
    for i in range(len(rows)):
        c = None
        if i >= WINDOW:  # returns index i-1 ends at row i; needs WINDOW returns
            c = _pearson(rb[i - WINDOW:i], ro[i - WINDOW:i])
        out.append((rows[i][0], rows[i][1], rows[i][2], c))
    return out


def _csv_path(repo: str, spec: dict) -> str:
    return os.path.join(repo, "data", "charts", spec["book"], "%d.csv" % spec["gid"])


def _read_csv(path: str, spec: dict):
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            c = r[spec["corr_col"]]
            rows.append((r["date"], float(r["btc_usd"]), float(r[spec["other_col"]]), None if c == "" else float(c)))
    return rows


def _paths(repo: str, spec: dict):
    b, g = spec["book"], spec["gid"]
    return (
        os.path.join(repo, "static", "sheets", "full", b, "%d.png" % g),
        os.path.join(repo, "static", "sheets", "thumbs", b, "%d.jpg" % g),
        os.path.join(repo, "static", "sheets", "data", b, "%d.json" % g),
    )


def _write_json(repo: str, spec: dict, dates: List[str], vals: List[Optional[float]], source: str) -> None:
    _, _, p = _paths(repo, spec)
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            doc = json.load(f)
    else:
        doc = {
            "version": 1, "supported": True, "book": spec["book"], "gid": spec["gid"], "n": 1,
            "chartId": spec["gid"], "type": "line", "horizontal": False, "stacked": None,
            "connectNulls": False, "legend": True,
            "tab": spec.get("tab", spec["title"]), "workbook": "My Bot's Sheets",
        }
    doc["title"] = spec["title"]
    doc["subtitle"] = ""
    doc["categories"] = list(dates)
    doc["x"] = {"title": ""}
    doc["y"] = [{"title": "Correlation", "format": "number", "log": False}]
    doc["series"] = [{
        "name": spec["series"], "type": "line", "axis": "left", "color": spec["color"],
        "data": [None if v is None else round(v, 3) for v in vals],
    }]
    from scripts.interactive_sources import clean_interactive_source
    doc["source"] = clean_interactive_source(source)
    doc["generated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")


def run_chart(repo: str, spec: dict, cache: Optional[dict] = None) -> dict:
    cache = {} if cache is None else cache
    csvp = _csv_path(repo, spec)
    mode = "live Yahoo Finance"
    try:
        btc, _ = _yahoo(cache, "BTC-USD")
        other, _ = _yahoo(cache, spec["other_sym"])
        rows = compute(btc, other, _last_complete_utc_day())
        if os.path.isfile(csvp) and spec["corr_col"] in open(csvp, encoding="utf-8").readline():
            old = _read_csv(csvp, spec)
            if old and rows[-1][0] < old[-1][0]:
                raise RuntimeError("live data ends before the committed CSV")
        write_csv(csvp, ["date", "btc_usd", spec["other_col"], spec["corr_col"]],
                  [[d, f"{b:.2f}", f"{o:.2f}", "" if c is None else f"{c:.4f}"] for d, b, o, c in rows])
    except Exception as exc:  # noqa: BLE001 - offline / CI fallback
        mode = "fallback canonical CSV (live error: %s)" % exc
        rows = _read_csv(csvp, spec)
    plot = [r for r in rows if r[0] >= PLOT_START and r[3] is not None]
    dates = [r[0] for r in plot]
    vals = [r[3] for r in plot]
    png, thumb, _ = _paths(repo, spec)
    src_line = (f"Source: Yahoo Finance ({spec['source_names']}), 90-calendar-day correlation of daily returns, "
                f"through {dates[-1]}")
    render_chart(png, spec["title"], "Correlation",
                 [_S(spec["series"], dates, vals, spec["color"], lambda v: f"{v:+.2f}")],
                 src_line, left_fmt=lambda v: f"{v:.1f}", hline=0.0)
    build_thumbnail(png, thumb)
    _write_json(repo, spec, dates, vals, f"Yahoo Finance {spec['source_names']} · {METHOD} · native Python pipeline")
    return {"key": f"{spec['book']}/{spec['gid']}", "latest": dates[-1], "val": round(vals[-1], 3),
            "rows": len(dates), "mode": mode}


def run_gold(repo: str = REPO_DEFAULT, cache: Optional[dict] = None) -> dict:
    return run_chart(repo, GOLD, cache)


def run_ndx(repo: str = REPO_DEFAULT, cache: Optional[dict] = None) -> dict:
    return run_chart(repo, NDX, cache)


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    cache: dict = {}
    return [run_gold(repo, cache), run_ndx(repo, cache)]


if __name__ == "__main__":
    print(json.dumps(run_all(sys.argv[1] if len(sys.argv) > 1 else REPO_DEFAULT), indent=2))
