#!/usr/bin/env python3
"""Two sheetless bot3 charts fed by Strategy's official data MCP (mcp.strategy.com).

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


def run_all(repo: str) -> List[dict]:
    return [run_mnav(repo), run_short_interest(repo)]


if __name__ == "__main__":
    import json
    print(json.dumps(run_all(sys.argv[1] if len(sys.argv) > 1 else REPO_ROOT), indent=2))
