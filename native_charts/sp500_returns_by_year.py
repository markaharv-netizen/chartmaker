#!/usr/bin/env python3
"""Sheetless bot3/9000000030: S&P 500 Returns By Year.

Annual price returns of the S&P 500 (^GSPC, excluding dividends), from 2010
through the current year to date. Year Start is the prior year's last close;
Year End is that year's last close, or the latest completed daily close for
the current year. Only closes after 16:15 ET on the trading day are used.

The table is drawn by the same renderer as Bitcoin Returns By Year
(bot3/819961031). If the live fetch fails, the committed CSV is reused.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import os
import sys
from decimal import Decimal, ROUND_HALF_UP
from typing import List
from zoneinfo import ZoneInfo

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from native_charts.pipeline import build_thumbnail, write_csv, write_interactive_json  # noqa: E402

BOOK = "bot3"
GID = 9000000030
TITLE = "S&P 500 Returns By Year"
TAB = TITLE
FIRST_YEAR = 2010
FIELDS = ["year", "start_date", "year_start", "end_date", "year_end", "pct_change"]


def _round(v: float) -> int:
    return int(Decimal(str(v)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _final_trading_day(year: int) -> str:
    day = dt.date(year, 12, 31)
    while day.weekday() >= 5:
        day -= dt.timedelta(days=1)
    return day.isoformat()


def _is_final(row: dict, now: dt.datetime) -> bool:
    final_day = _final_trading_day(row["year"])
    closed_at = dt.datetime.combine(dt.date.fromisoformat(final_day), dt.time(16, 15),
                                    tzinfo=ZoneInfo("America/New_York"))
    return now >= closed_at and row["end_date"] == final_day


def build_rows(series: dict, now: dt.datetime | None = None,
               saved: List[dict] | None = None) -> List[dict]:
    now = now or dt.datetime.now(dt.timezone.utc)
    et = now.astimezone(ZoneInfo("America/New_York"))
    today = et.date()
    closed = (et.hour, et.minute) >= (16, 15)
    cutoff = (today if closed else today - dt.timedelta(days=1)).isoformat()
    frozen = {r["year"]: dict(r) for r in (saved or [])
              if r["year"] >= FIRST_YEAR and _is_final(r, now)}
    series = dict(series)
    # Completed years are immutable, even if a later fetch omits or revises them.
    for y in sorted(frozen):
        r = frozen[y]
        if y - 1 not in frozen:
            series[r["start_date"]] = {"c": r["year_start"]}
        series = {d: v for d, v in series.items()
                  if not (int(d[:4]) == y and d > r["end_date"])}
        series[r["end_date"]] = {"c": r["year_end"]}
    ends = {}
    for d in sorted(series):
        c = float(series[d]["c"])
        if d <= cutoff and math.isfinite(c) and c > 0:
            ends[int(d[:4])] = (d, round(c, 2))
    if FIRST_YEAR - 1 not in ends:
        raise ValueError("Missing %d year-end close" % (FIRST_YEAR - 1))
    last_year = max(ends)
    if last_year < today.year - 1:
        raise ValueError("S&P 500 data is stale: %s" % ends[last_year][0])
    rows = []
    for y in range(FIRST_YEAR, last_year + 1):
        if y not in ends or y - 1 not in ends:
            raise ValueError("Missing S&P 500 closes for %d" % y)
        sd, s = ends[y - 1]
        ed, e = ends[y]
        if sd[5:7] != "12" or int(sd[8:]) < 24:
            raise ValueError("Incomplete year-end close: %s" % sd)
        if y in frozen:
            rows.append(frozen[y])
        else:
            rows.append({"year": y, "start_date": sd, "year_start": s, "end_date": ed,
                         "year_end": e, "pct_change": round((e / s - 1) * 100, 4)})
    return rows


def load_csv(path: str) -> List[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return [{
            "year": int(r["year"]), "start_date": r["start_date"],
            "year_start": float(r["year_start"]), "end_date": r["end_date"],
            "year_end": float(r["year_end"]), "pct_change": float(r["pct_change"]),
        } for r in csv.DictReader(f)]


def refresh(path: str):
    saved = load_csv(path) if os.path.exists(path) else None
    try:
        from native_charts.wave1_batch3 import _fetch_yahoo_period
        rows = build_rows(_fetch_yahoo_period("^GSPC", start_year=FIRST_YEAR - 1), saved=saved)
        if saved and rows[-1]["end_date"] < saved[-1]["end_date"]:
            raise ValueError("live data ends before saved data")
        write_csv(path, FIELDS, [[r[k] for k in FIELDS] for r in rows])
        return load_csv(path), "live ^GSPC"
    except Exception as exc:  # noqa: BLE001
        if saved is None:
            raise
        print("WARN bot3/%d: refresh skipped, using committed CSV: %s" % (GID, exc), file=sys.stderr)
        return saved, "canonical CSV (live fetch failed)"


def run(repo: str) -> dict:
    from native_charts.wave1_batch3 import _render_btc_returns_by_year

    csv_path = os.path.join(repo, "data", "charts", BOOK, "%d.csv" % GID)
    png = os.path.join(repo, "static", "sheets", "full", BOOK, "%d.png" % GID)
    thumb = os.path.join(repo, "static", "sheets", "thumbs", BOOK, "%d.jpg" % GID)
    rows, mode = refresh(csv_path)
    current_year = dt.datetime.now(ZoneInfo("America/New_York")).year
    cells = []
    returns = []
    for r in rows:
        pct = (r["year_end"] / r["year_start"] - 1.0) * 100.0
        n = _round(pct)
        change = "-%s%%" % format(abs(n), ",") if n < 0 else "+%s%%" % format(n, ",")
        if n == 0:
            change = "0%"
        label = "%d YTD" % r["year"] if r["year"] == current_year else str(r["year"])
        cells.append([label, format(_round(r["year_start"]), ","),
                      format(_round(r["year_end"]), ","), change])
        returns.append(round(pct, 2))

    columns = ["Year", "Year Start", "Year End", "% Change"]
    os.makedirs(os.path.dirname(png), exist_ok=True)
    _render_btc_returns_by_year(out_png=png, title=TITLE, col_labels=columns, cell_rows=cells)
    build_thumbnail(png, thumb)

    out = write_interactive_json(
        repo=repo, book=BOOK, gid=GID, n=1, chart_id=GID,
        title=TITLE, tab=TAB, workbook="My Bot's Sheets", source="",
        categories=[c[0] for c in cells], y_title="Price return (%)", y_format="number",
        series_list=[{
            "name": "% Change", "type": "column", "axis": "left", "color": "#1A365D",
            "data": returns, "labels": False, "smooth": False, "step": False,
        }],
        chart_type="column", y_min=None,
    )
    with open(out, encoding="utf-8") as f:
        doc = json.load(f)
    doc["table"] = {"columns": columns, "rows": cells}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return {"key": "%s/%d" % (BOOK, GID), "mode": mode, "latest": rows[-1]["end_date"],
            "val": cells[-1][3], "rows": len(rows)}


def run_all(repo: str) -> List[dict]:
    try:
        return [run(repo)]
    except Exception as e:  # noqa: BLE001
        return [{"error": "sp500_returns_by_year: %s" % e}]


if __name__ == "__main__":
    print(json.dumps(run_all(sys.argv[1] if len(sys.argv) > 1 else REPO_ROOT), indent=2))
