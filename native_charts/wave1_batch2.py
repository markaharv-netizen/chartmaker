#!/usr/bin/env python3
"""Wave 1 Batch 2 native Python chart generators (3 bot3 Python-PNG detachments + 9 bot3 live Yahoo/FRED charts)."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import math
import os
import sys
from typing import Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DEFAULT = os.path.dirname(SCRIPT_DIR)
if REPO_DEFAULT not in sys.path:
    sys.path.insert(0, REPO_DEFAULT)

from native_charts.pipeline import (
    LineSeries,
    build_thumbnail,
    fetch_fred_csv,
    fetch_yahoo_daily,
    render_minimalist_line_chart,
    write_csv,
    write_interactive_json,
)


def _pearson(xs: List[float], ys: List[float]) -> float:
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return num / den if den else 0.0


def _read_existing_chart_id(repo: str, book: str, gid: int, n: int = 1) -> int:
    fname = f"{gid}.json" if n <= 1 else f"{gid}_{n}.json"
    p = os.path.join(repo, "static", "sheets", "data", book, fname)
    if os.path.isfile(p):
        try:
            return int(json.load(open(p, encoding="utf-8")).get("chartId") or gid)
        except Exception:
            pass
    return gid


def _rolling_dollar_vol_avg(data: Dict[str, dict], window: int = 30, scale: float = 1e6) -> Tuple[List[str], List[float]]:
    dates = sorted(data.keys())
    dvs = [data[d]["c"] * data[d]["v"] / scale for d in dates]
    out_d, out_v = [], []
    for i, d in enumerate(dates):
        if i + 1 < window:
            continue
        out_d.append(d)
        out_v.append(round(sum(dvs[i - window + 1 : i + 1]) / window, 4))
    return out_d, out_v


# ---------------------------------------------------------------------------
# Group A: 3 bot3 Python-PNG detachments (preserve style-locked PNGs)
# ---------------------------------------------------------------------------

def run_bot3_197035552(repo: str, _cache: dict) -> dict:
    """Waymo vs Tesla Robotaxi Fleets — detach from Sheets via canonical CSV + native JSON."""
    csv_path = os.path.join(repo, "data", "charts", "bot3", "197035552.csv")
    if not os.path.isfile(csv_path):
        j = json.load(open(os.path.join(repo, "static", "sheets", "data", "bot3", "197035552.json"), encoding="utf-8"))
        cats = j["categories"]
        waymo = j["series"][0]["data"]
        tesla = j["series"][1]["data"]
        write_csv(
            csv_path,
            ["date", "waymo_fleet", "tesla_fleet"],
            [[d, "" if w is None else int(round(w)), "" if t is None else int(round(t))] for d, w, t in zip(cats, waymo, tesla)],
        )

    dates, waymo, tesla = [], [], []
    with open(csv_path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            dates.append(r["date"])
            waymo.append(None if r["waymo_fleet"] == "" else int(float(r["waymo_fleet"])))
            tesla.append(None if r["tesla_fleet"] == "" else int(float(r["tesla_fleet"])))

    write_interactive_json(
        repo=repo, book="bot3", gid=197035552, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 197035552),
        title="Waymo vs Tesla: Fully Autonomous Taxi Fleets",
        tab="Waymo vs Tesla Robotaxi Fleets", workbook="My Bot's Sheets",
        source="Company reports / TX DMV / native CSV pipeline",
        categories=dates, y_title="Vehicles", y_format="integer",
        series_list=[
            {"name": "Waymo", "type": "line", "axis": "left", "color": "#4285F4", "data": waymo, "labels": False, "smooth": False, "step": False},
            {"name": "Tesla", "type": "line", "axis": "left", "color": "#EA4335", "data": tesla, "labels": False, "smooth": False, "step": False},
        ],
        y_min=0,
    )
    last_t = next((v for v in reversed(tesla) if v is not None), None)
    return {"key": "bot3/197035552", "latest": dates[-1], "val": last_t, "rows": len(dates)}


def run_bot3_922821390(repo: str, _cache: dict) -> dict:
    """Nasdaq-100 Forward PE — detach from Sheets via canonical CSV + native JSON."""
    csv_path = os.path.join(repo, "data", "charts", "bot3", "922821390.csv")
    if not os.path.isfile(csv_path):
        j = json.load(open(os.path.join(repo, "static", "sheets", "data", "bot3", "922821390.json"), encoding="utf-8"))
        cats = j["categories"]
        pe = j["series"][0]["data"]
        write_csv(
            csv_path,
            ["date", "forward_pe"],
            [[d, "" if v is None else f"{float(v):.2f}"] for d, v in zip(cats, pe)],
        )

    dates, pe = [], []
    with open(csv_path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            dates.append(r["date"])
            pe.append(None if r["forward_pe"] == "" else round(float(r["forward_pe"]), 2))

    last_pe = next((v for v in reversed(pe) if v is not None), None)
    cur_line = [last_pe for _ in dates]

    write_interactive_json(
        repo=repo, book="bot3", gid=922821390, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 922821390),
        title="Nasdaq-100 Forward P/E Ratio",
        tab="Nasdaq-100 Forward PE", workbook="My Bot's Sheets",
        source="HistoryOfMarket / native CSV pipeline",
        categories=dates, y_title="Forward P/E", y_format="number",
        series_list=[
            {"name": "Forward P/E", "type": "line", "axis": "left", "color": "#4285F4", "data": pe, "labels": False, "smooth": False, "step": False},
            {"name": "Current level", "type": "line", "axis": "left", "color": "#EA4335", "data": cur_line, "labels": False, "smooth": False, "step": False},
        ],
        y_min=None,
    )
    return {"key": "bot3/922821390", "latest": dates[-1], "val": last_pe, "rows": len(dates)}


def run_bot3_1831652715(repo: str, _cache: dict) -> dict:
    """BTC Rating — HTML-rendered table synced by scripts/sync_btc_rating.py; detach from Sheets."""
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "1831652715.png")
    meta_path = os.path.join(repo, "data", "charts", "bot3", "1831652715.json")
    os.makedirs(os.path.dirname(meta_path), exist_ok=True)
    raw = open(full_png, "rb").read()
    sha = hashlib.sha256(raw).hexdigest()[:16]
    mtime_iso = dt.datetime.fromtimestamp(os.path.getmtime(full_png), tz=dt.timezone.utc).strftime("%Y-%m-%d")
    meta = {
        "book": "bot3",
        "gid": 1831652715,
        "tab": "BTC Rating",
        "kind": "style_locked_html_table",
        "sync_script": "scripts/sync_btc_rating.py",
        "png_sha256_16": sha,
        "png_bytes": len(raw),
        "updated_date": mtime_iso,
    }
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
        f.write("\n")
    return {"key": "bot3/1831652715", "latest": mtime_iso, "val": f"sha:{sha}", "rows": 1}


# ---------------------------------------------------------------------------
# Group B: 9 live Yahoo Finance / FRED native Python charts
# ---------------------------------------------------------------------------

def run_bot3_2017231620(repo: str, cache: dict) -> dict:
    """BTC and NASDAQ Correlation (30-day rolling daily-return Pearson correlation, BTC-USD vs ^IXIC)."""
    btc = cache.setdefault("BTC_10y", fetch_yahoo_daily("BTC-USD", "10y"))
    ixic = cache.setdefault("IXIC_5y", fetch_yahoo_daily("^IXIC", "5y"))
    common = sorted(set(btc) & set(ixic))
    rets_b = [(btc[common[i]]["c"] / btc[common[i - 1]]["c"] - 1.0) for i in range(1, len(common))]
    rets_i = [(ixic[common[i]]["c"] / ixic[common[i - 1]]["c"] - 1.0) for i in range(1, len(common))]

    dates, corrs = [], []
    for k in range(30, len(common)):
        d = common[k]
        if d < "2024-10-15":
            continue
        c = round(_pearson(rets_b[k - 30 : k], rets_i[k - 30 : k]), 4)
        dates.append(d)
        corrs.append(c)

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "2017231620.csv"),
        ["date", "btc_close", "nasdaq_close", "corr_30d"],
        [[d, f"{btc[d]['c']:.2f}", f"{ixic[d]['c']:.2f}", f"{c:.4f}"] for d, c in zip(dates, corrs)],
    )
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "2017231620.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "2017231620.jpg")
    title = "30-Day Rolling Correlation: BTC vs NASDAQ"
    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="30-day correlation",
        series=[LineSeries("Rolling 30-day correlation", dates, corrs, color="#2563EB", end_label_fmt=lambda v: f"{v:+.2f}")],
        source_line=f"Source: Yahoo Finance (BTC-USD, ^IXIC), through {dates[-1]}",
        y_tick_formatter=lambda v, _: f"{v:.1f}",
        y_min=-1.0,
        y_max=1.0,
        hline=0.0,
    )
    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo, book="bot3", gid=2017231620, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 2017231620),
        title=title, tab="BTC and NASDAQ Correlation", workbook="My Bot's Sheets",
        source="Yahoo Finance (BTC-USD, ^IXIC) · native Python pipeline",
        categories=dates, y_title="30-day correlation", y_format="number",
        series_list=[{"name": "Rolling 30 day correlation", "type": "line", "axis": "left", "color": "#2563EB", "data": corrs, "labels": False, "smooth": False, "step": False}],
        y_min=-1.0,
    )
    return {"key": "bot3/2017231620", "latest": dates[-1], "val": corrs[-1], "rows": len(dates)}


def run_bot3_1835154494(repo: str, cache: dict) -> dict:
    """BTC and Gold Correlation (30-day rolling daily-return Pearson correlation, BTC-USD vs GC=F)."""
    btc = cache.setdefault("BTC_10y", fetch_yahoo_daily("BTC-USD", "10y"))
    gc = cache.setdefault("GCF_10y", fetch_yahoo_daily("GC=F", "10y"))
    common = sorted(set(btc) & set(gc))
    rets_b = [(btc[common[i]]["c"] / btc[common[i - 1]]["c"] - 1.0) for i in range(1, len(common))]
    rets_g = [(gc[common[i]]["c"] / gc[common[i - 1]]["c"] - 1.0) for i in range(1, len(common))]

    dates, corrs = [], []
    for k in range(30, len(common)):
        d = common[k]
        if d < "2024-10-15":
            continue
        c = round(_pearson(rets_b[k - 30 : k], rets_g[k - 30 : k]), 4)
        dates.append(d)
        corrs.append(c)

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "1835154494.csv"),
        ["date", "btc_close", "gold_close", "corr_30d"],
        [[d, f"{btc[d]['c']:.2f}", f"{gc[d]['c']:.2f}", f"{c:.4f}"] for d, c in zip(dates, corrs)],
    )
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "1835154494.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "1835154494.jpg")
    title = "30-Day Rolling Correlation: BTC vs Gold"
    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="30-day correlation",
        series=[LineSeries("Rolling 30-day correlation", dates, corrs, color="#D97706", end_label_fmt=lambda v: f"{v:+.2f}")],
        source_line=f"Source: Yahoo Finance (BTC-USD, GC=F), through {dates[-1]}",
        y_tick_formatter=lambda v, _: f"{v:.1f}",
        y_min=-1.0,
        y_max=1.0,
        hline=0.0,
    )
    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo, book="bot3", gid=1835154494, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 1835154494),
        title=title, tab="BTC and Gold Correlation", workbook="My Bot's Sheets",
        source="Yahoo Finance (BTC-USD, GC=F) · native Python pipeline",
        categories=dates, y_title="30-day correlation", y_format="number",
        series_list=[{"name": "Rolling 30 day correlation", "type": "line", "axis": "left", "color": "#D97706", "data": corrs, "labels": False, "smooth": False, "step": False}],
        y_min=-1.0,
    )
    return {"key": "bot3/1835154494", "latest": dates[-1], "val": corrs[-1], "rows": len(dates)}


def run_bot3_1638568075(repo: str, cache: dict) -> dict:
    """US Bond Yields (FRED DGS2, DGS10, DGS30 over IPv4 — 2 charts)."""
    dgs2 = cache.setdefault("FRED_DGS2", fetch_fred_csv("DGS2"))
    dgs10 = cache.setdefault("FRED_DGS10", fetch_fred_csv("DGS10"))
    dgs30 = cache.setdefault("FRED_DGS30", fetch_fred_csv("DGS30"))
    dates = sorted(d for d in (set(dgs10) | set(dgs2) | set(dgs30)) if d >= "1980-01-02")
    y2 = [round(dgs2[d], 2) if d in dgs2 else None for d in dates]
    y10 = [round(dgs10[d], 2) if d in dgs10 else None for d in dates]
    y30 = [round(dgs30[d], 2) if d in dgs30 else None for d in dates]

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "1638568075.csv"),
        ["date", "dgs2_pct", "dgs10_pct", "dgs30_pct"],
        [[d, "" if a is None else f"{a:.2f}", "" if b is None else f"{b:.2f}", "" if c is None else f"{c:.2f}"] for d, a, b, c in zip(dates, y2, y10, y30)],
    )

    # Chart 1: 2Y, 10Y, 30Y (1980-present)
    full1 = os.path.join(repo, "static", "sheets", "full", "bot3", "1638568075.png")
    thumb1 = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "1638568075.jpg")
    t1 = f"US Treasury Yields: 2Y, 10Y & 30Y (1980–{dates[-1][:4]})"
    render_minimalist_line_chart(
        out_png=full1,
        title=t1,
        y_title="Yield (%)",
        series=[
            LineSeries("30Y", dates, y30, color="#D97706", linewidth=2.0, end_label_fmt=lambda v: f"30Y {v:.2f}%"),
            LineSeries("10Y", dates, y10, color="#2563EB", linewidth=2.4, end_label_fmt=lambda v: f"10Y {v:.2f}%"),
            LineSeries("2Y", dates, y2, color="#6B7280", linewidth=1.8, end_label_fmt=lambda v: f"2Y {v:.2f}%"),
        ],
        source_line=f"Source: FRED (DGS2, DGS10, DGS30), through {dates[-1]}",
        y_tick_formatter=lambda v, _: f"{v:.0f}%",
        y_min=0.0,
        right_pad_frac=0.18,
    )
    build_thumbnail(full1, thumb1)
    write_interactive_json(
        repo=repo, book="bot3", gid=1638568075, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 1638568075, 1),
        title=t1, tab="US Bond Yields", workbook="My Bot's Sheets",
        source="FRED (DGS2, DGS10, DGS30) · native Python pipeline",
        categories=dates, y_title="Yield (%)", y_format="number",
        series_list=[
            {"name": "2 Year (%)", "type": "line", "axis": "left", "color": "#6B7280", "data": y2, "labels": False, "smooth": False, "step": False},
            {"name": "10 Year (%)", "type": "line", "axis": "left", "color": "#2563EB", "data": y10, "labels": False, "smooth": False, "step": False},
            {"name": "30 Year (%)", "type": "line", "axis": "left", "color": "#D97706", "data": y30, "labels": False, "smooth": False, "step": False},
        ],
        y_min=0.0,
    )

    # Chart 2: 10Y Treasury Yield (2000-present)
    d2000 = [d for d in dates if d >= "2000-01-03" and d in dgs10]
    v2000 = [round(dgs10[d], 2) for d in d2000]
    full2 = os.path.join(repo, "static", "sheets", "full", "bot3", "1638568075_2.png")
    thumb2 = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "1638568075_2.jpg")
    t2 = "10-Year U.S. Treasury Yield"
    render_minimalist_line_chart(
        out_png=full2,
        title=t2,
        y_title="Yield (%)",
        series=[LineSeries("10Y Yield", d2000, v2000, color="#2563EB", linewidth=2.4, end_label_fmt=lambda v: f"{v:.2f}%")],
        source_line=f"Source: FRED (DGS10), through {d2000[-1]}",
        y_tick_formatter=lambda v, _: f"{v:.0f}%",
        y_min=0.0,
    )
    build_thumbnail(full2, thumb2)
    write_interactive_json(
        repo=repo, book="bot3", gid=1638568075, n=2,
        chart_id=_read_existing_chart_id(repo, "bot3", 1638568075, 2),
        title=t2, tab="US Bond Yields", workbook="My Bot's Sheets",
        source="FRED (DGS10) · native Python pipeline",
        categories=d2000, y_title="Yield (%)", y_format="number",
        series_list=[{"name": "10 Year (%)", "type": "line", "axis": "left", "color": "#2563EB", "data": v2000, "labels": False, "smooth": False, "step": False}],
        y_min=0.0,
    )
    return {"key": "bot3/1638568075", "latest": d2000[-1], "val": v2000[-1], "rows": len(dates)}


def run_bot3_1536200109(repo: str, cache: dict) -> dict:
    """Gold Priced in BTC (Bitcoin denominated in Gold: oz of gold per 1 BTC)."""
    btc = cache.setdefault("BTC_10y", fetch_yahoo_daily("BTC-USD", "10y"))
    gc = cache.setdefault("GCF_10y", fetch_yahoo_daily("GC=F", "10y"))
    dates = sorted(d for d in (set(btc) & set(gc)) if d >= "2020-01-02")
    ratios = [round(btc[d]["c"] / gc[d]["c"], 4) for d in dates]

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "1536200109.csv"),
        ["date", "btc_usd", "gold_usd_oz", "btc_per_gold_oz"],
        [[d, f"{btc[d]['c']:.2f}", f"{gc[d]['c']:.2f}", f"{r:.4f}"] for d, r in zip(dates, ratios)],
    )
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "1536200109.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "1536200109.jpg")
    title = "Bitcoin Denominated in Gold (oz of Gold per BTC)"
    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="Ounces of gold per BTC",
        series=[LineSeries("Bitcoin / Gold", dates, ratios, color="#D97706", end_label_fmt=lambda v: f"{v:.1f} oz")],
        source_line=f"Source: Yahoo Finance (BTC-USD / GC=F), through {dates[-1]}",
        y_tick_formatter=lambda v, _: f"{v:.0f}",
        y_min=0.0,
    )
    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo, book="bot3", gid=1536200109, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 1536200109, 1),
        title=title, tab="Gold Priced in BTC", workbook="My Bot's Sheets",
        source="Yahoo Finance (BTC-USD / GC=F) · native Python pipeline",
        categories=dates, y_title="Ounces of gold per BTC", y_format="number",
        series_list=[{"name": "Bitcoin/Gold", "type": "line", "axis": "left", "color": "#D97706", "data": ratios, "labels": False, "smooth": False, "step": False}],
        y_min=0.0,
    )
    d2 = [d for d in dates if d >= "2024-11-29"]
    r2 = [round(btc[d]["c"] / gc[d]["c"], 4) for d in d2]
    write_interactive_json(
        repo=repo, book="bot3", gid=1536200109, n=2,
        chart_id=_read_existing_chart_id(repo, "bot3", 1536200109, 2),
        title=title, tab="Gold Priced in BTC", workbook="My Bot's Sheets",
        source="Yahoo Finance (BTC-USD / GC=F) · native Python pipeline",
        categories=d2, y_title="Ounces of gold per BTC", y_format="number",
        series_list=[{"name": "Bitcoin/Gold", "type": "line", "axis": "left", "color": "#2563EB", "data": r2, "labels": False, "smooth": False, "step": False}],
        y_min=None,
    )
    return {"key": "bot3/1536200109", "latest": dates[-1], "val": ratios[-1], "rows": len(dates)}


def run_bot3_1210324154(repo: str, cache: dict) -> dict:
    """IBIT Volume — 30-trading-day average daily dollar volume ($M)."""
    ibit = cache.setdefault("IBIT_5y", fetch_yahoo_daily("IBIT", "5y"))
    dates, avgs = _rolling_dollar_vol_avg(ibit, window=30, scale=1e6)

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "1210324154.csv"),
        ["date", "close", "volume_shares", "dollar_vol_m", "avg_30d_dollar_vol_m"],
        [
            [d, f"{ibit[d]['c']:.2f}", int(ibit[d]["v"]), f"{ibit[d]['c']*ibit[d]['v']/1e6:.2f}", f"{a:.2f}"]
            for d, a in zip(dates, avgs)
        ],
    )
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "1210324154.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "1210324154.jpg")
    title = "IBIT 30-Day Average Daily Trading Volume"
    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="30-day avg daily volume ($M)",
        series=[LineSeries("30-day avg volume ($M)", dates, avgs, color="#2563EB", end_label_fmt=lambda v: f"${v/1000:.2f}B" if v >= 1000 else f"${v:,.0f}M")],
        source_line=f"Source: Yahoo Finance (IBIT), through {dates[-1]}",
        y_tick_formatter=lambda v, _: f"${v/1000:.1f}B" if v >= 1000 else f"${v:.0f}M",
        y_min=0.0,
    )
    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo, book="bot3", gid=1210324154, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 1210324154),
        title=title, tab="IBIT Volume", workbook="My Bot's Sheets",
        source="Yahoo Finance (IBIT) · native Python pipeline",
        categories=dates, y_title="30-day avg daily volume ($M)", y_format="number",
        series_list=[{"name": "30-day trailing avg. volume", "type": "line", "axis": "left", "color": "#2563EB", "data": avgs, "labels": False, "smooth": False, "step": False}],
        y_min=0.0,
    )
    return {"key": "bot3/1210324154", "latest": dates[-1], "val": avgs[-1], "rows": len(dates)}


def run_bot3_1187650332(repo: str, cache: dict) -> dict:
    """MSTR Volume — 2 charts: MSTR 30-day avg daily dollar volume ($B) + STRC/MSTR daily volume ratio."""
    mstr = cache.setdefault("MSTR_10y", fetch_yahoo_daily("MSTR", "10y"))
    strc = cache.setdefault("STRC_2y", fetch_yahoo_daily("STRC", "2y"))
    all_d, all_avgs = _rolling_dollar_vol_avg(mstr, window=30, scale=1e9)
    pairs = [(d, a) for d, a in zip(all_d, all_avgs) if d >= "2021-05-06"]
    dates = [p[0] for p in pairs]
    avgs_b = [p[1] for p in pairs]

    sm_dates = sorted(d for d in (set(mstr) & set(strc)) if d >= "2025-07-30")
    sm_ratios = [round((strc[d]["c"] * strc[d]["v"]) / (mstr[d]["c"] * mstr[d]["v"]), 4) for d in sm_dates]
    sm_map = dict(zip(sm_dates, sm_ratios))

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "1187650332.csv"),
        ["date", "mstr_close", "mstr_volume", "mstr_30d_avg_vol_b", "strc_mstr_daily_vol_ratio"],
        [
            [d, f"{mstr[d]['c']:.2f}", int(mstr[d]["v"]), f"{a:.4f}", "" if d not in sm_map else f"{sm_map[d]:.4f}"]
            for d, a in zip(dates, avgs_b)
        ],
    )

    full1 = os.path.join(repo, "static", "sheets", "full", "bot3", "1187650332.png")
    thumb1 = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "1187650332.jpg")
    t1 = "MSTR 30-Day Average Daily Trading Volume ($B)"
    render_minimalist_line_chart(
        out_png=full1,
        title=t1,
        y_title="30-day avg daily volume ($B)",
        series=[LineSeries("30-Day Average", dates, avgs_b, color="#2563EB", end_label_fmt=lambda v: f"${v:.2f}B")],
        source_line=f"Source: Yahoo Finance (MSTR), through {dates[-1]}",
        y_tick_formatter=lambda v, _: f"${v:.0f}B",
        y_min=0.0,
    )
    build_thumbnail(full1, thumb1)
    write_interactive_json(
        repo=repo, book="bot3", gid=1187650332, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 1187650332, 1),
        title=t1, tab="MSTR Volume", workbook="My Bot's Sheets",
        source="Yahoo Finance (MSTR) · native Python pipeline",
        categories=dates, y_title="30-day avg daily volume ($B)", y_format="number",
        series_list=[{"name": "30-Day Average", "type": "line", "axis": "left", "color": "#2563EB", "data": avgs_b, "labels": False, "smooth": False, "step": False}],
        y_min=0.0,
    )

    full2 = os.path.join(repo, "static", "sheets", "full", "bot3", "1187650332_2.png")
    thumb2 = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "1187650332_2.jpg")
    t2 = "STRC / MSTR Daily Trading Volume Ratio"
    sm_pct = [round(r * 100, 2) for r in sm_ratios]
    render_minimalist_line_chart(
        out_png=full2,
        title=t2,
        y_title="STRC volume as % of MSTR",
        series=[LineSeries("STRC/MSTR volume", sm_dates, sm_pct, color="#7C3AED", end_label_fmt=lambda v: f"{v:.1f}%")],
        source_line=f"Source: Yahoo Finance (STRC, MSTR), through {sm_dates[-1]}",
        y_tick_formatter=lambda v, _: f"{v:.0f}%",
        y_min=0.0,
    )
    build_thumbnail(full2, thumb2)
    write_interactive_json(
        repo=repo, book="bot3", gid=1187650332, n=2,
        chart_id=_read_existing_chart_id(repo, "bot3", 1187650332, 2),
        title=t2, tab="MSTR Volume", workbook="My Bot's Sheets",
        source="Yahoo Finance (STRC, MSTR) · native Python pipeline",
        categories=sm_dates, y_title="STRC/MSTR ratio", y_format="number",
        series_list=[{"name": "STRC/MSTR volume", "type": "line", "axis": "left", "color": "#7C3AED", "data": sm_ratios, "labels": False, "smooth": False, "step": False}],
        y_min=0.0,
    )
    return {"key": "bot3/1187650332", "latest": dates[-1], "val": avgs_b[-1], "rows": len(dates)}


def run_bot3_200127853(repo: str, cache: dict) -> dict:
    """Preferred volumes comparison — SATA as % of STRC Trading Volume (30-Day Average)."""
    sata = cache.setdefault("SATA_2y", fetch_yahoo_daily("SATA", "2y"))
    strc = cache.setdefault("STRC_2y", fetch_yahoo_daily("STRC", "2y"))
    sa_d, sa_v = _rolling_dollar_vol_avg(sata, window=30, scale=1e6)
    st_d, st_v = _rolling_dollar_vol_avg(strc, window=30, scale=1e6)
    sa_map = dict(zip(sa_d, sa_v))
    st_map = dict(zip(st_d, st_v))
    dates = sorted(set(sa_map) & set(st_map))
    pcts = [round(100.0 * sa_map[d] / st_map[d], 2) for d in dates]

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "200127853.csv"),
        ["date", "sata_30d_avg_vol_m", "strc_30d_avg_vol_m", "sata_pct_of_strc"],
        [[d, f"{sa_map[d]:.2f}", f"{st_map[d]:.2f}", f"{p:.2f}"] for d, p in zip(dates, pcts)],
    )
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "200127853.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "200127853.jpg")
    title = "SATA as % of STRC Trading Volume (30-Day Average)"
    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="SATA % of STRC volume",
        series=[LineSeries("SATA / STRC", dates, pcts, color="#0284C7", end_label_fmt=lambda v: f"{v:.1f}%")],
        source_line=f"Source: Yahoo Finance (SATA, STRC), through {dates[-1]}",
        y_tick_formatter=lambda v, _: f"{v:.0f}%",
        y_min=0.0,
    )
    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo, book="bot3", gid=200127853, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 200127853),
        title=title, tab="Preferred volumes comparison", workbook="My Bot's Sheets",
        source="Yahoo Finance (SATA, STRC) · native Python pipeline",
        categories=dates, y_title="SATA % of STRC volume", y_format="percent",
        series_list=[{"name": "SATA as % of STRC", "type": "line", "axis": "left", "color": "#0284C7", "data": pcts, "labels": False, "smooth": False, "step": False}],
        y_min=0.0,
    )
    return {"key": "bot3/200127853", "latest": dates[-1], "val": pcts[-1], "rows": len(dates)}


def run_bot3_731953139(repo: str, cache: dict) -> dict:
    """Bitcoin YoY — Year-over-Year Performance (%) + BTC Price (seeded pre-2016 + live Yahoo BTC-USD)."""
    csv_path = os.path.join(repo, "data", "charts", "bot3", "731953139.csv")
    hist: Dict[str, float] = {}
    fallback_yoy: Dict[str, float] = {}
    if os.path.isfile(csv_path):
        with open(csv_path, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["btc_price"]:
                    hist[r["date"]] = float(r["btc_price"])
                if r["yoy_pct"] != "":
                    fallback_yoy[r["date"]] = float(r["yoy_pct"])
    else:
        j = json.load(open(os.path.join(repo, "static", "sheets", "data", "bot3", "731953139.json"), encoding="utf-8"))
        for d, p in zip(j["categories"], j["series"][2]["data"]):
            if p is not None:
                hist[d] = float(p)
        fallback_yoy = {d: v for d, v in zip(j["categories"], j["series"][0]["data"]) if v is not None}

    btc = cache.setdefault("BTC_10y", fetch_yahoo_daily("BTC-USD", "10y"))
    for d, row in btc.items():
        hist[d] = row["c"]

    dates = sorted(d for d in hist if d >= "2013-09-24")
    prices, yoys = [], []
    for d in dates:
        p = round(hist[d], 4)
        prices.append(p)
        d_obj = dt.date.fromisoformat(d)
        try:
            prev_d = d_obj.replace(year=d_obj.year - 1).isoformat()
        except ValueError:
            prev_d = f"{d_obj.year - 1}-02-28"
        if prev_d in hist and hist[prev_d] > 0:
            yoys.append(round(100.0 * (hist[d] / hist[prev_d] - 1.0), 4))
        elif d in fallback_yoy:
            yoys.append(round(fallback_yoy[d], 4))
        else:
            yoys.append(None)

    write_csv(
        csv_path,
        ["date", "btc_price", "yoy_pct"],
        [[d, f"{p:.4f}", "" if y is None else f"{y:.4f}"] for d, p, y in zip(dates, prices, yoys)],
    )

    plot_pairs = [(dt.datetime.strptime(d, "%Y-%m-%d"), y, p) for d, y, p in zip(dates, yoys, prices) if y is not None and d >= "2015-01-01"]
    xs = [x[0] for x in plot_pairs]
    ys = [x[1] for x in plot_pairs]
    ps = [x[2] for x in plot_pairs]

    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "731953139.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "731953139.jpg")
    title = "Bitcoin Year-over-Year Performance"

    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.edgecolor": "#D1D5DB", "axes.linewidth": 1.0})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    ax.fill_between(xs, ys, 0, where=[v >= 0 for v in ys], interpolate=True, color="#16A34A", alpha=0.22, zorder=2)
    ax.fill_between(xs, ys, 0, where=[v < 0 for v in ys], interpolate=True, color="#DC2626", alpha=0.28, zorder=2)
    ax.plot(xs, ys, color="#1F2937", linewidth=1.8, zorder=3)
    ax.axhline(0, color="#6B7280", linewidth=1.2, linestyle="--", zorder=2)
    ax.scatter([xs[-1]], [ys[-1]], color="#DC2626" if ys[-1] < 0 else "#16A34A", s=54, zorder=4)

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color("#9CA3AF")
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.grid(axis="x", visible=False)
    ax.set_title(title, loc="left", fontsize=21, fontweight="bold", color="#111827", pad=22)
    ax.set_ylabel("Year-over-Year Return (%)", fontsize=16, color="#374151", labelpad=12)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}%"))
    ax.xaxis.set_major_locator(mdates.YearLocator(2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.set_xlim(xs[0] - dt.timedelta(days=60), xs[-1] + dt.timedelta(days=520))
    ax.tick_params(axis="both", labelsize=15, colors="#374151", length=0, pad=8)
    ax.tick_params(axis="x", length=4, color="#9CA3AF")

    ax.annotate(
        f"{ys[-1]:+.1f}%",
        xy=(xs[-1], ys[-1]),
        xytext=(10, 0),
        textcoords="offset points",
        va="center",
        ha="left",
        fontsize=15,
        fontweight="bold",
        color="#DC2626" if ys[-1] < 0 else "#16A34A",
        zorder=5,
    )

    fig.text(0.06, 0.03, f"Source: Yahoo Finance (BTC-USD), through {dates[-1]} (latest BTC: ${ps[-1]:,.0f})", fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.12, right=0.96, top=0.88, bottom=0.15)
    fig.savefig(full_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)

    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo, book="bot3", gid=731953139, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 731953139),
        title=title, tab="Bitcoin YoY", workbook="My Bot's Sheets",
        source="Yahoo Finance (BTC-USD) · native Python pipeline",
        categories=dates, y_title="Year-Over-Year Return", y_format="percent",
        series_list=[
            {"name": "YoY change %", "type": "line", "axis": "left", "color": "#16A34A", "data": yoys, "labels": False, "smooth": False, "step": False},
            {"name": "BTC Price", "type": "line", "axis": "right", "color": "#F7931A", "data": prices, "labels": False, "smooth": False, "step": False},
        ],
        y_min=None,
    )
    return {"key": "bot3/731953139", "latest": dates[-1], "val": round(yoys[-1], 2), "rows": len(dates)}


def run_bot3_401131720(repo: str, cache: dict) -> dict:
    """STRC price buckets — centered minimalist table of daily STRC closing price ranges."""
    strc = cache.setdefault("STRC_2y", fetch_yahoo_daily("STRC", "2y"))
    dates = sorted(strc.keys())
    closes = [round(strc[d]["c"], 2) for d in dates]
    total = len(closes)

    buckets = [
        ("$99+", sum(1 for c in closes if c >= 99.0)),
        ("$95 - $99", sum(1 for c in closes if 95.0 <= c < 99.0)),
        ("$90 - $95", sum(1 for c in closes if 90.0 <= c < 95.0)),
        ("$80 - $90", sum(1 for c in closes if 80.0 <= c < 90.0)),
        ("less than $80", sum(1 for c in closes if c < 80.0)),
    ]

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "401131720.csv"),
        ["date", "strc_close"],
        [[d, f"{c:.2f}"] for d, c in zip(dates, closes)],
    )

    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "401131720.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "401131720.jpg")
    latest_d = dt.datetime.strptime(dates[-1], "%Y-%m-%d").strftime("%b %d, %Y").replace(" 0", " ")

    plt.rcParams.update({"font.family": "DejaVu Sans", "text.parse_math": False})
    fig, ax = plt.subplots(figsize=(10.0, 7.6), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    ax.axis("off")

    fig.text(
        0.14, 0.90,
        f"STRC closing price by range: {total} trading\ndays through {latest_d}",
        fontsize=22, fontweight="bold", color="#111827", ha="left", va="top", linespacing=1.25,
    )

    cell_text = [[lbl, str(cnt), f"{100.0 * cnt / total:.1f}%"] for lbl, cnt in buckets]
    col_labels = ["Closing price", "Days", "Share of\ndays"]

    tbl = ax.table(
        cellText=cell_text,
        colLabels=col_labels,
        colWidths=[0.46, 0.22, 0.32],
        loc="center",
        bbox=[0.06, 0.14, 0.88, 0.64],
    )
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(16)

    for (r, c), cell in tbl.get_celld().items():
        cell.set_edgecolor("#E5E7EB")
        cell.set_linewidth(0.9)
        if r == 0:
            cell.set_facecolor("#511991")
            cell.set_text_props(color="#FFFFFF", fontweight="bold", ha="left" if c == 0 else "center")
            cell.set_height(0.18)
        else:
            cell.set_facecolor("#FFFFFF" if r % 2 == 1 else "#F5F3FF")
            cell.set_text_props(color="#111827", ha="left" if c == 0 else "center")
            cell.set_height(0.13)
        cell.PAD = 0.08

    fig.text(
        0.14, 0.11,
        f"Source: Yahoo Finance (STRC). Latest close {latest_d}: ${closes[-1]:.2f}",
        fontsize=15, color="#6B7280", ha="left", va="top",
    )

    fig.subplots_adjust(left=0.08, right=0.92, top=0.84, bottom=0.06)
    fig.savefig(full_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)

    build_thumbnail(full_png, thumb_jpg)
    return {"key": "bot3/401131720", "latest": dates[-1], "val": f"${closes[-1]:.2f} ({total}d)", "rows": total}


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    cache: dict = {}
    runners = [
        run_bot3_197035552,
        run_bot3_922821390,
        run_bot3_1831652715,
        run_bot3_2017231620,
        run_bot3_1835154494,
        run_bot3_1638568075,
        run_bot3_1536200109,
        run_bot3_1210324154,
        run_bot3_1187650332,
        run_bot3_200127853,
        run_bot3_731953139,
        run_bot3_401131720,
    ]
    out = []
    for fn in runners:
        out.append(fn(repo, cache))
    return out


if __name__ == "__main__":
    print(json.dumps(run_all(REPO_DEFAULT), indent=2))
