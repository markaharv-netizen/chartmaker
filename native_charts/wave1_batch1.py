#!/usr/bin/env python3
"""Wave 1 Batch 1 native Python chart generators (3 bot2 detachments + 7 bot3 weekly charts)."""
from __future__ import annotations

import csv
import json
import math
import os
import sys
from typing import Dict, List, Optional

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


def run_bot2_8440843(repo: str, cache: dict) -> dict:
    """99 TSLA per SPCX ratio (Yahoo Finance TSLA / SPCX)."""
    tsla = cache.setdefault("TSLA_2y", fetch_yahoo_daily("TSLA", "2y"))
    spcx = cache.setdefault("SPCX_2y", fetch_yahoo_daily("SPCX", "2y"))
    dates = sorted(d for d in (set(tsla) & set(spcx)) if d >= "2026-06-12")
    ratios = [round(tsla[d]["c"] / spcx[d]["c"], 4) for d in dates]

    write_csv(
        os.path.join(repo, "data", "charts", "bot2", "8440843.csv"),
        ["date", "tsla_close", "spcx_close", "tsla_per_spcx"],
        [[d, f"{tsla[d]['c']:.2f}", f"{spcx[d]['c']:.2f}", f"{r:.4f}"] for d, r in zip(dates, ratios)],
    )
    full_png = os.path.join(repo, "static", "sheets", "full", "bot2", "8440843.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot2", "8440843.jpg")
    title = "TSLA/SPCX price ratio: SPCX shares per 1 TSLA share"
    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="SPCX shares per 1 TSLA share",
        series=[LineSeries("TSLA/SPCX ratio", dates, ratios, color="#6D28D9", end_label_fmt=lambda v: f"{v:.2f}x")],
        source_line=f"Source: Yahoo Finance, through {dates[-1]}",
        y_tick_formatter=lambda v, _: f"{v:.1f}",
        y_min=None,
        bg_color="#F5F3FA",
        annotation=("2026-12-07", "Merger talks ended"),
    )
    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo, book="bot2", gid=8440843, n=1,
        chart_id=_read_existing_chart_id(repo, "bot2", 8440843),
        title=title, tab="99 TSLA per SPCX ratio", workbook="bot experiments 2",
        source="Yahoo Finance · native Python pipeline",
        categories=dates, y_title="SPCX shares per 1 TSLA share", y_format="number",
        series_list=[{"name": "TSLA/SPCX ratio", "type": "line", "axis": "left", "color": "#6D28D9", "data": ratios, "labels": False, "smooth": False, "step": False}],
        y_min=None,
    )
    return {"key": "bot2/8440843", "latest": dates[-1], "val": ratios[-1], "rows": len(dates)}


def run_bot2_2038679142(repo: str, _cache: dict) -> dict:
    """98 ETF buyers paper losses — detach from Google Sheets using canonical CSV in git + native interactive JSON.
    Preserves Steve's style-locked light PNG (KEEP_MANUAL_PNGS) and exact #F7931A / #1F5F6B interactive colors.
    """
    csv_path = os.path.join(repo, "data", "charts", "bot2", "2038679142.csv")
    seed_src = "/workspace/etf_paper_losses_cm/sheet_2026-12-19.csv"
    if not os.path.isfile(csv_path) and os.path.isfile(seed_src):
        rows = []
        with open(seed_src, encoding="utf-8") as f:
            for r in csv.reader(f):
                if r and r[0][:4].isdigit():
                    rows.append([r[0].strip(), float(r[1]), float(r[2])])
        write_csv(csv_path, ["date", "btc_price_usd", "etf_cost_basis_usd"], rows)

    dates, btc_p, cost_b = [], [], []
    with open(csv_path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            dates.append(r["date"])
            btc_p.append(round(float(r["btc_price_usd"]), 2))
            cost_b.append(round(float(r["etf_cost_basis_usd"]), 2))

    write_interactive_json(
        repo=repo, book="bot2", gid=2038679142, n=1,
        chart_id=_read_existing_chart_id(repo, "bot2", 2038679142),
        title="Spot Bitcoin ETF Buyers Are Underwater",
        tab="98 ETF buyers paper losses", workbook="bot experiments 2",
        source="Coinbase / Farside / native CSV pipeline",
        categories=dates, y_title="USD", y_format="number",
        series_list=[
            {"name": "BTC price (Coinbase)", "type": "line", "axis": "left", "color": "#F7931A", "data": btc_p, "labels": False, "smooth": False, "step": False},
            {"name": "ETF cost basis", "type": "line", "axis": "left", "color": "#1F5F6B", "data": cost_b, "labels": False, "smooth": False, "step": False},
        ],
        y_min=0,
    )
    return {"key": "bot2/2038679142", "latest": dates[-1], "val": btc_p[-1], "rows": len(dates)}


def run_bot2_73869283(repo: str, _cache: dict) -> dict:
    """93 BTC treasury buys vs sales — detach from Google Sheets using canonical CSV in git + native interactive JSONs.
    Preserves Steve's Python PNG (KEEP_MANUAL_PNGS).
    """
    csv_path = os.path.join(repo, "data", "charts", "bot2", "73869283.csv")
    if not os.path.isfile(csv_path):
        j1 = json.load(open(os.path.join(repo, "static", "sheets", "data", "bot2", "73869283.json"), encoding="utf-8"))
        j2 = json.load(open(os.path.join(repo, "static", "sheets", "data", "bot2", "73869283_2.json"), encoding="utf-8"))
        cats = j1["categories"]
        bought = j1["series"][0]["data"]
        sold = j1["series"][1]["data"]
        ratio = j2["series"][0]["data"]
        write_csv(
            csv_path,
            ["week_ending", "btc_bought", "btc_sold", "rolling_4wk_ratio"],
            [[d, "" if b is None else b, "" if s is None else s, "" if r is None else r] for d, b, s, r in zip(cats, bought, sold, ratio)],
        )

    dates, bought, sold, ratio = [], [], [], []
    with open(csv_path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            dates.append(r["week_ending"])
            bought.append(None if r["btc_bought"] == "" else float(r["btc_bought"]))
            sold.append(None if r["btc_sold"] == "" else float(r["btc_sold"]))
            ratio.append(None if r["rolling_4wk_ratio"] == "" else float(r["rolling_4wk_ratio"]))

    write_interactive_json(
        repo=repo, book="bot2", gid=73869283, n=1,
        chart_id=_read_existing_chart_id(repo, "bot2", 73869283, 1),
        title="Bitcoin treasury companies: weekly BTC bought vs sold",
        tab="93 BTC treasury buys vs sales", workbook="bot experiments 2",
        source="SEC filings / BitcoinTreasuries · native CSV pipeline",
        categories=dates, y_title="BTC", y_format="number",
        series_list=[
            {"name": "BTC bought", "type": "column", "axis": "left", "color": "#16A34A", "data": bought, "labels": False, "smooth": False, "step": False},
            {"name": "BTC sold", "type": "column", "axis": "left", "color": "#DC2626", "data": sold, "labels": False, "smooth": False, "step": False},
        ],
        chart_type="column", y_min=0,
    )
    write_interactive_json(
        repo=repo, book="bot2", gid=73869283, n=2,
        chart_id=_read_existing_chart_id(repo, "bot2", 73869283, 2),
        title="4-week rolling ratio: BTC bought ÷ BTC sold",
        tab="93 BTC treasury buys vs sales", workbook="bot experiments 2",
        source="SEC filings / BitcoinTreasuries · native CSV pipeline",
        categories=dates, y_title="Ratio", y_format="number",
        series_list=[
            {"name": "4-wk rolling ratio", "type": "line", "axis": "left", "color": "#4285F4", "data": ratio, "labels": False, "smooth": False, "step": False},
        ],
        chart_type="line", y_min=0,
    )
    return {"key": "bot2/73869283", "latest": dates[-1], "val": bought[-1], "rows": len(dates)}


def run_bot3_394809130(repo: str, cache: dict) -> dict:
    """30 Fixed Mortgage Rate (FRED MORTGAGE30US)."""
    mort = cache.setdefault("FRED_MORTGAGE30US", fetch_fred_csv("MORTGAGE30US"))
    dates = sorted(mort)
    vals = [round(mort[d], 2) for d in dates]

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "394809130.csv"),
        ["date", "mortgage_30yr_pct"],
        [[d, f"{v:.2f}"] for d, v in zip(dates, vals)],
    )
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "394809130.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "394809130.jpg")
    title = "30-Year Fixed Mortgage Rate"
    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="Rate (%)",
        series=[LineSeries("30-Year Fixed Mortgage Rate", dates, vals, color="#F59E0B", end_label_fmt=lambda v: f"{v:.2f}%")],
        source_line=f"Source: Freddie Mac via FRED (MORTGAGE30US), through {dates[-1]}",
        y_tick_formatter=lambda v, _: f"{v:.0f}%",
        y_min=0.0,
    )
    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo, book="bot3", gid=394809130, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 394809130),
        title=title, tab="30 Fixed Mortgage Rate", workbook="My Bot's Sheets",
        source="Freddie Mac via FRED (MORTGAGE30US) · native Python pipeline",
        categories=dates, y_title="Rate (%)", y_format="percent",
        series_list=[{"name": "30-Year Fixed Rate Mortgage Average", "type": "line", "axis": "left", "color": "#F59E0B", "data": vals, "labels": False, "smooth": False, "step": False}],
        y_min=0,
    )
    return {"key": "bot3/394809130", "latest": dates[-1], "val": vals[-1], "rows": len(dates)}


def run_bot3_885856590(repo: str, cache: dict) -> dict:
    """Fed Balance Sheet (FRED WALCL in trillions)."""
    walcl = cache.setdefault("FRED_WALCL", fetch_fred_csv("WALCL"))
    dates = sorted(walcl)
    vals = [round(walcl[d] / 1e6, 4) for d in dates]

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "885856590.csv"),
        ["date", "fed_assets_trillions"],
        [[d, f"{v:.4f}"] for d, v in zip(dates, vals)],
    )
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "885856590.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "885856590.jpg")
    title = "Total assets on Fed balance sheet (trillions)"
    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="Total assets ($T)",
        series=[LineSeries("Total Assets (trillions)", dates, vals, color="#111827", end_label_fmt=lambda v: f"${v:.2f}T")],
        source_line=f"Source: Federal Reserve via FRED (WALCL), through {dates[-1]}",
        y_tick_formatter=lambda v, _: f"${v:.0f}T",
        y_min=0.0,
    )
    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo, book="bot3", gid=885856590, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 885856590),
        title=title, tab="Fed Balance Sheet", workbook="My Bot's Sheets",
        source="Federal Reserve via FRED (WALCL) · native Python pipeline",
        categories=dates, y_title="Total Assets ($T)", y_format="number",
        series_list=[{"name": "Total Assets (trillions)", "type": "line", "axis": "left", "color": "#111827", "data": vals, "labels": False, "smooth": False, "step": False}],
        y_min=0,
    )
    return {"key": "bot3/885856590", "latest": dates[-1], "val": vals[-1], "rows": len(dates)}


def run_bot3_644674451(repo: str, cache: dict) -> dict:
    """MSTR priced in BTC (Yahoo Finance MSTR / BTC-USD)."""
    mstr = cache.setdefault("MSTR_10y", fetch_yahoo_daily("MSTR", "10y"))
    btc = cache.setdefault("BTC_10y", fetch_yahoo_daily("BTC-USD", "10y"))
    dates = sorted(d for d in (set(mstr) & set(btc)) if d >= "2020-08-10")
    vals = [round(mstr[d]["c"] / btc[d]["c"], 6) for d in dates]

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "644674451.csv"),
        ["date", "mstr_usd", "btc_usd", "mstr_in_btc"],
        [[d, f"{mstr[d]['c']:.2f}", f"{btc[d]['c']:.2f}", f"{v:.6f}"] for d, v in zip(dates, vals)],
    )
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "644674451.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "644674451.jpg")
    title = "Strategy denominated in BTC (MSTR/BTC)"
    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="BTC per MSTR share",
        series=[LineSeries("MSTR/BTC", dates, vals, color="#111827", end_label_fmt=lambda v: f"{v:.4f} BTC")],
        source_line=f"Source: Yahoo Finance (MSTR, BTC-USD), through {dates[-1]}",
        y_tick_formatter=lambda v, _: f"{v:.4f}",
        y_min=0.0,
        right_pad_frac=0.18,
    )
    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo, book="bot3", gid=644674451, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 644674451),
        title=title, tab="MSTR priced in BTC", workbook="My Bot's Sheets",
        source="Yahoo Finance (MSTR / BTC-USD) · native Python pipeline",
        categories=dates, y_title="BTC per MSTR share", y_format="number",
        series_list=[{"name": "MSTR/BTC", "type": "line", "axis": "left", "color": "#111827", "data": [round(v, 4) for v in vals], "labels": False, "smooth": False, "step": False}],
        y_min=0,
    )
    return {"key": "bot3/644674451", "latest": dates[-1], "val": round(vals[-1], 4), "rows": len(dates)}


def run_bot3_1390662132(repo: str, cache: dict) -> dict:
    """ETH Priced in BTC (Yahoo Finance ETH-USD / BTC-USD)."""
    eth = cache.setdefault("ETH_5y", fetch_yahoo_daily("ETH-USD", "5y"))
    btc = cache.setdefault("BTC_10y", fetch_yahoo_daily("BTC-USD", "10y"))
    dates = sorted(d for d in (set(eth) & set(btc)) if d >= "2022-08-12")
    vals = [round(eth[d]["c"] / btc[d]["c"], 5) for d in dates]

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "1390662132.csv"),
        ["date", "eth_usd", "btc_usd", "eth_in_btc"],
        [[d, f"{eth[d]['c']:.2f}", f"{btc[d]['c']:.2f}", f"{v:.5f}"] for d, v in zip(dates, vals)],
    )
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "1390662132.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "1390662132.jpg")
    title = "ETH/BTC"
    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="BTC per ETH",
        series=[LineSeries("ETH/BTC", dates, vals, color="#111827", end_label_fmt=lambda v: f"{v:.4f}")],
        source_line=f"Source: Yahoo Finance (ETH-USD, BTC-USD), through {dates[-1]}",
        y_tick_formatter=lambda v, _: f"{v:.3f}",
        y_min=0.0,
    )
    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo, book="bot3", gid=1390662132, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 1390662132),
        title=title, tab="ETH Priced in BTC", workbook="My Bot's Sheets",
        source="Yahoo Finance (ETH-USD / BTC-USD) · native Python pipeline",
        categories=dates, y_title="BTC per ETH", y_format="number",
        series_list=[{"name": "ETH / BTC", "type": "line", "axis": "left", "color": "#111827", "data": [round(v, 4) for v in vals], "labels": False, "smooth": False, "step": False}],
        y_min=0,
    )
    return {"key": "bot3/1390662132", "latest": dates[-1], "val": round(vals[-1], 4), "rows": len(dates)}


def run_bot3_1618426207(repo: str, cache: dict) -> dict:
    """ASST 30-Day Average Daily Trading Volume (Yahoo Finance ASST share volume)."""
    asst = cache.setdefault("ASST_5y", fetch_yahoo_daily("ASST", "5y"))
    dates = sorted(d for d in asst if d >= "2023-02-03")
    vols = [asst[d]["v"] for d in dates]
    avg30 = [round(sum(vols[i - 29 : i + 1]) / 30.0, 2) if i >= 29 else None for i in range(len(dates))]

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "1618426207.csv"),
        ["date", "close", "volume", "avg_30d_volume"],
        [[d, f"{asst[d]['c']:.2f}", int(asst[d]["v"]), "" if a is None else f"{a:.2f}"] for d, a in zip(dates, avg30)],
    )
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "1618426207.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "1618426207.jpg")
    title = "ASST 30-Day Average Daily Trading Volume"
    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="Shares (30-day avg)",
        series=[LineSeries("30-Day Average Volume", dates, avg30, color="#2563EB", end_label_fmt=lambda v: f"{v / 1e6:.2f}M")],
        source_line=f"Source: Yahoo Finance (Nasdaq: ASST), through {dates[-1]}",
        y_tick_formatter=lambda v, _: "0" if v == 0 else f"{v / 1e6:.0f}M",
        y_min=0.0,
    )
    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo, book="bot3", gid=1618426207, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 1618426207),
        title=title, tab="ASST 30 Day Avg Volume", workbook="My Bot's Sheets",
        source="Yahoo Finance (Nasdaq: ASST) · native Python pipeline",
        categories=dates, y_title="Shares (30-day avg)", y_format="number",
        series_list=[{"name": "30-Day Average Volume", "type": "line", "axis": "left", "color": "#2563EB", "data": avg30, "labels": False, "smooth": False, "step": False}],
        y_min=0,
    )
    return {"key": "bot3/1618426207", "latest": dates[-1], "val": avg30[-1], "rows": len(dates)}


def run_bot3_1738538915(repo: str, cache: dict) -> dict:
    """A25. S&P 500 + 4-Year SMA (1008 trading days) from Yahoo Finance ^GSPC."""
    gspc = cache.setdefault("GSPC_15y", fetch_yahoo_daily("^GSPC", "15y"))
    all_dates = sorted(gspc)
    all_closes = [gspc[d]["c"] for d in all_dates]
    sma_map = {
        all_dates[i]: round(sum(all_closes[i - 1007 : i + 1]) / 1008.0, 2)
        for i in range(1007, len(all_dates))
    }
    dates = [d for d in all_dates if d >= "2018-09-20"]
    closes = [round(gspc[d]["c"], 2) for d in dates]
    smas = [sma_map.get(d) for d in dates]

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "1738538915.csv"),
        ["date", "sp500_close", "sma_4yr_1008d"],
        [[d, f"{c:.2f}", "" if s is None else f"{s:.2f}"] for d, c, s in zip(dates, closes, smas)],
    )
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "1738538915.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "1738538915.jpg")
    title = "The S&P 500 vs 4-Year Moving Average"
    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="Index level",
        series=[
            LineSeries("S&P 500", dates, closes, color="#2563EB", end_label_fmt=lambda v: f"S&P {v:,.0f}"),
            LineSeries("4-Year SMA (1008)", dates, smas, color="#F59E0B", linewidth=2.4, end_label_fmt=lambda v: f"4Y SMA {v:,.0f}"),
        ],
        source_line=f"Source: Yahoo Finance (^GSPC), through {dates[-1]}",
        y_tick_formatter=lambda v, _: f"{v:,.0f}",
        y_min=None,
        right_pad_frac=0.22,
    )
    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo, book="bot3", gid=1738538915, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 1738538915),
        title="The S&P 500", tab="A25. S&P 500", workbook="My Bot's Sheets",
        source="Yahoo Finance (^GSPC) · native Python pipeline",
        categories=dates, y_title="Index level", y_format="number",
        series_list=[
            {"name": "S&P 500", "type": "line", "axis": "left", "color": "#2563EB", "data": closes, "labels": False, "smooth": False, "step": False},
            {"name": "4-Year SMA (1008)", "type": "line", "axis": "left", "color": "#F59E0B", "data": smas, "labels": False, "smooth": False, "step": False},
        ],
        y_min=None,
    )
    return {"key": "bot3/1738538915", "latest": dates[-1], "val": closes[-1], "rows": len(dates)}


def run_bot3_1491835473(repo: str, cache: dict) -> dict:
    """SPCX and TSLA 30-day rolling daily return correlation (Yahoo Finance TSLA, SPCX)."""
    tsla = cache.setdefault("TSLA_2y", fetch_yahoo_daily("TSLA", "2y"))
    spcx = cache.setdefault("SPCX_2y", fetch_yahoo_daily("SPCX", "2y"))
    common = sorted(set(tsla) & set(spcx))
    ret_dates = common[1:]
    ret_t = [tsla[common[i]]["c"] / tsla[common[i - 1]]["c"] - 1.0 for i in range(1, len(common))]
    ret_s = [spcx[common[i]]["c"] / spcx[common[i - 1]]["c"] - 1.0 for i in range(1, len(common))]
    corr_map = {
        ret_dates[i]: round(_pearson(ret_t[i - 29 : i + 1], ret_s[i - 29 : i + 1]), 4)
        for i in range(29, len(ret_dates))
    }
    dates = [d for d in common if d >= "2026-06-12"]
    vals = [corr_map.get(d) for d in dates]

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "1491835473.csv"),
        ["date", "corr_30d_tsla_spcx"],
        [[d, "" if v is None else f"{v:.4f}"] for d, v in zip(dates, vals)],
    )
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "1491835473.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "1491835473.jpg")
    title = "30-Day Rolling Correlation: TSLA vs SPCX"
    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="30-day return correlation",
        series=[LineSeries("Rolling 30 day correlation", dates, vals, color="#2563EB", end_label_fmt=lambda v: f"{v:+.2f}")],
        source_line=f"Source: Yahoo Finance (TSLA, SPCX), through {dates[-1]}",
        y_tick_formatter=lambda v, _: f"{v:.1f}",
        y_min=-1.0,
        y_max=1.0,
        hline=0.0,
    )
    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo, book="bot3", gid=1491835473, n=1,
        chart_id=_read_existing_chart_id(repo, "bot3", 1491835473),
        title="30-Day rolling Correlation: TSLA vs SPCX",
        tab="SPCX and TSLA Correlation", workbook="My Bot's Sheets",
        source="Yahoo Finance (TSLA, SPCX) · native Python pipeline",
        categories=dates, y_title="30-day return correlation", y_format="number",
        series_list=[{"name": "Rolling 30 day correlation", "type": "line", "axis": "left", "color": "#2563EB", "data": vals, "labels": False, "smooth": False, "step": False}],
        y_min=-1,
    )
    return {"key": "bot3/1491835473", "latest": dates[-1], "val": vals[-1], "rows": len(dates)}


RUNNERS = [
    run_bot2_8440843,
    run_bot2_2038679142,
    run_bot2_73869283,
    run_bot3_394809130,
    run_bot3_885856590,
    run_bot3_644674451,
    run_bot3_1390662132,
    run_bot3_1618426207,
    run_bot3_1738538915,
    run_bot3_1491835473,
]


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    cache: dict = {}
    return [fn(repo, cache) for fn in RUNNERS]


if __name__ == "__main__":
    print(json.dumps(run_all(REPO_DEFAULT), indent=2))
