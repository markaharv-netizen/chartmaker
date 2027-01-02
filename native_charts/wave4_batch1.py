#!/usr/bin/env python3
"""Wave 4 Batch 1 native Python chart generators: all 18 live-metric bot3 tabs.

bot3 (My Bot's Sheets):
  1.  1045685066  ASST Priced in BTC               Live Yahoo Finance (ASST / BTC-USD)
  2.  1795571477  ASST Avg Purchase Price          Live Yahoo Finance BTC-USD + canonical ASST 8-K cost basis
  3.  426970761   MSTR avg purchase price          Live Yahoo Finance BTC-USD + canonical MSTR 8-K cost basis
  4.  1012263553  Money market funds               Live FRED MMMFFAQ027S (IPv4)
  5.  30369989    US Interest Payments             Live FRED A091RC1Q027SBEA (IPv4)
  6.  586475330   Spending on Interest             Live FRED A091RC1Q027SBEA / FGEXPND * 100 (IPv4)
  7.  1137793313  USD Purchasing Power             Live FRED CPIAUCNS since 1913 (IPv4)
  8.  1936154568  US Income vs Outlays             Live OMB Historical Tables
  9.  2096217393  BTC Missing Best Days            Live Yahoo Finance BTC-USD (trailing 10y daily)
  10. 1231662205  Worst Bitcoin Quarters           Live Yahoo Finance BTC-USD (calendar quarters since 2014)
  11. 1921102868  Share Count Change               Live SEC EDGAR XBRL + canonical CSV seed (incl. SPCX)
  12. 970035917   Buybacks TTM                     Live SEC EDGAR XBRL TTM + canonical CSV fallback
  13. 1120646409  Hyperscaler Net Cash             Live SEC EDGAR XBRL + SpaceX canonical CSV
  14. 1428522791  Debt-to-GDP ratio of countries   Canonical IMF WEO CSV (IMF API Akamai 403)
  15. 708256804   BTC Miner Balance Sheets         Canonical monthly miner BTC holdings CSV + table PNG
  16. 1648750130  BTC Miner Hash Rates             Canonical monthly miner EH/s CSV + table PNG
  17. 1408701012  Waymo vs Tesla Texas             Canonical TX DMV robotaxi fleet CSV
  18. 898949742   MSTR Dividend Obligations        Canonical Strategy 8-K weekly obligations CSV
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import statistics
import subprocess
import sys
import time
from typing import Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DEFAULT = os.path.dirname(SCRIPT_DIR)
if REPO_DEFAULT not in sys.path:
    sys.path.insert(0, REPO_DEFAULT)

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

from native_charts.live_fetchers import (
    fetch_hyperscaler_net_cash_updates,
    fetch_imf_debt_to_gdp,
    fetch_strategy_credit_risk,
    sec_quarterly_shares_by_cyq,
)
from native_charts.pipeline import (
    LineSeries,
    build_thumbnail,
    fetch_fred_csv,
    fetch_yahoo_daily,
    render_minimalist_line_chart,
    write_csv,
)

BOOK = "bot3"
WORKBOOK = "My Bot's Sheets"
SEC_UA = "ChartmakerBot markaharv@gmail.com"
_BTC_DAILY_CACHE: Optional[Dict[str, float]] = None
_SEC_CACHE: Dict[str, dict] = {}


def _csv_p(repo: str, name: str) -> str:
    return os.path.join(repo, "data", "charts", BOOK, f"{name}.csv")


def _png_p(repo: str, gid: int) -> str:
    return os.path.join(repo, "static", "sheets", "full", BOOK, f"{gid}.png")


def _thumb_p(repo: str, gid: int) -> str:
    return os.path.join(repo, "static", "sheets", "thumbs", BOOK, f"{gid}.jpg")


def _json_p(repo: str, gid: int) -> str:
    return os.path.join(repo, "static", "sheets", "data", BOOK, f"{gid}.json")


def _read_csv_rows(path: str) -> Tuple[List[str], List[List[str]]]:
    with open(path, encoding="utf-8", newline="") as f:
        r = list(csv.reader(f))
    return (r[0], r[1:]) if r else ([], [])


def _update_existing_json(
    repo: str,
    gid: int,
    categories: Sequence[str],
    series_data: Sequence[Sequence[Optional[float]]],
    source: str,
    title: Optional[str] = None,
    series_names: Optional[Sequence[str]] = None,
    drop_extra_series: bool = False,
) -> None:
    p = _json_p(repo, gid)
    if not os.path.isfile(p):
        return
    with open(p, encoding="utf-8") as f:
        doc = json.load(f)
    if drop_extra_series and len(doc["series"]) > len(series_data):
        doc["series"] = doc["series"][: len(series_data)]
    assert len(doc["series"]) == len(series_data), (gid, len(doc["series"]), len(series_data))
    doc["categories"] = list(categories)
    for i, (s, vals) in enumerate(zip(doc["series"], series_data)):
        s["data"] = [None if v is None else round(float(v), 6) for v in vals]
        if series_names:
            s["name"] = series_names[i]
    if title:
        doc["title"] = title
    doc["x"] = {"title": ""}
    doc["subtitle"] = ""
    from scripts.interactive_sources import clean_interactive_source
    doc["source"] = clean_interactive_source(source)
    doc["generated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")


def _fetch_btc_daily_full() -> Dict[str, float]:
    """Fetch full daily BTC-USD close history from Yahoo Finance (Sep 2014 - today)."""
    global _BTC_DAILY_CACHE
    if _BTC_DAILY_CACHE is not None:
        return _BTC_DAILY_CACHE
    now = int(time.time()) + 86400
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/BTC-USD?period1=1410912000&period2={now}&interval=1d"
    r = subprocess.run(
        ["curl", "-4", "-sSL", "--max-time", "25", "-H", "User-Agent: Mozilla/5.0", url],
        capture_output=True,
        text=True,
        check=True,
    )
    jd = json.loads(r.stdout)
    res = jd["chart"]["result"][0]
    ts = res["timestamp"]
    closes = res["indicators"]["quote"][0]["close"]
    out: Dict[str, float] = {}
    for t, c in zip(ts, closes):
        if c is None:
            continue
        d = dt.datetime.fromtimestamp(int(t), tz=dt.timezone.utc).strftime("%Y-%m-%d")
        out[d] = float(c)
    _BTC_DAILY_CACHE = out
    return out


def _fetch_sec_facts(cik10: str) -> Optional[dict]:
    if cik10 in _SEC_CACHE:
        return _SEC_CACHE[cik10]
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json"
    try:
        r = subprocess.run(
            ["curl", "-4", "-sSL", "--max-time", "20", "-H", f"User-Agent: {SEC_UA}", url],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(r.stdout)
        _SEC_CACHE[cik10] = data
        return data
    except Exception:
        return None


def _render_bar_chart(
    out_png: str,
    title: str,
    labels: Sequence[str],
    values: Sequence[float],
    y_title: str,
    source_line: str,
    val_fmt,
    color: str = "#F7931A",
    neg_color: str = "#DC2626",
    horizontal: bool = False,
    rotate_x: int = 0,
    figsize: Tuple[float, float] = (12.0, 6.8),
    label_step: int = 1,
) -> None:
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 15})
    fig, ax = plt.subplots(figsize=figsize, dpi=150)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    colors = [neg_color if v < 0 else color for v in values]
    if horizontal:
        y_pos = list(range(len(labels)))[::-1]
        bars = ax.barh(y_pos, values, color=colors, height=0.68, edgecolor="none")
        ax.set_yticks(y_pos)
        ax.set_yticklabels(labels, fontsize=15, color="#1F2937")
        ax.set_xlabel(y_title, fontsize=15, color="#374151", labelpad=8)
        ax.xaxis.grid(True, color="#E5E7EB", linewidth=0.8)
        ax.set_axisbelow(True)
        vmax = max(values) if values else 1
        ax.set_xlim(0, vmax * 1.15)
        for bar, v in zip(bars, values):
            ax.text(
                v + vmax * 0.015,
                bar.get_y() + bar.get_height() / 2,
                val_fmt(v),
                va="center",
                ha="left",
                fontsize=15,
                fontweight="bold",
                color="#111827",
            )
    else:
        x_pos = list(range(len(labels)))
        bars = ax.bar(x_pos, values, color=colors, width=0.62, edgecolor="none")
        ax.set_xticks(x_pos)
        ax.set_xticklabels(labels, fontsize=15, color="#1F2937", rotation=rotate_x, ha="right" if rotate_x else "center")
        ax.set_ylabel(y_title, fontsize=15, color="#374151", labelpad=8)
        ax.yaxis.grid(True, color="#E5E7EB", linewidth=0.8)
        ax.set_axisbelow(True)
        vmin = min(0.0, min(values) if values else 0.0)
        vmax = max(0.0, max(values) if values else 1.0)
        span = max(vmax - vmin, 1e-6)
        ax.set_ylim(vmin - (0.14 * span if vmin < 0 else 0.0), vmax + 0.16 * span)
        if vmin < 0:
            ax.axhline(0, color="#6B7280", linewidth=1.0)
        for idx, (bar, v) in enumerate(zip(bars, values)):
            if label_step > 1 and ((idx % label_step != 0 and idx != len(values) - 1) or idx == len(values) - 2):
                continue
            offset = 0.02 * span if v >= 0 else -0.02 * span
            va = "bottom" if v >= 0 else "top"
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                v + offset,
                val_fmt(v),
                va=va,
                ha="center",
                fontsize=15,
                fontweight="bold",
                color="#111827",
            )

    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color("#D1D5DB")
    ax.tick_params(axis="both", labelsize=15, colors="#374151")
    t_fs = 16.5 if len(title) > 58 else 19
    ax.set_title(title, loc="left", fontsize=t_fs, fontweight="bold", color="#111827", pad=16)
    if not horizontal and max([abs(v) for v in values] or [0]) >= 10000:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: "$" + f"{v/1000:,.0f}K" if v >= 1000 else "$0"))

    fig.text(0.06, 0.018, source_line, fontsize=12, color="#6B7280", ha="left")
    plt.tight_layout(rect=[0.02, 0.05, 0.99, 0.98])
    fig.savefig(out_png, dpi=150, facecolor="white")
    plt.close(fig)


def _render_purple_table(
    out_png: str,
    title: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    source_line: str,
) -> None:
    """Render a centered purple-header table matching Mark's table style."""
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    n_cols = len(headers)
    n_rows = len(rows)
    fig_w = max(10.5, 1.15 * n_cols + 1.8, len(title) * 0.175 + 1.2)
    fig_h = max(5.6, 0.48 * (n_rows + 1) + 1.8)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 15})
    fig = plt.figure(figsize=(fig_w, fig_h), dpi=150, facecolor="white")
    ax = fig.add_axes([0.04, 0.10, 0.92, 0.76])
    ax.set_facecolor("white")
    ax.axis("off")

    w0 = 1.65
    w_other = 1.0
    tot_w = w0 + w_other * (n_cols - 1)
    col_widths = [w0 / tot_w] + [w_other / tot_w] * (n_cols - 1)

    cell_text = [list(r) for r in rows]
    tbl = ax.table(
        cellText=cell_text,
        colLabels=list(headers),
        colWidths=col_widths,
        cellLoc="center",
        colLoc="center",
        loc="center",
        bbox=[0.0, 0.0, 1.0, 1.0],
    )
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(15)

    for (r_idx, c_idx), cell in tbl.get_celld().items():
        cell.set_edgecolor("#E5E7EB")
        cell.set_linewidth(0.8)
        if r_idx == 0:
            cell.set_facecolor("#4C1D95")
            cell.set_text_props(color="white", weight="bold", fontsize=15)
        else:
            cell.set_facecolor("#F5F3FF" if r_idx % 2 == 0 else "white")
            cell.set_text_props(color="#111827", fontsize=15)
            if c_idx == 0:
                cell.set_text_props(ha="left", color="#111827", fontsize=15)

    fig.text(0.04, 0.90, title, fontsize=19, fontweight="bold", color="#111827", ha="left")
    fig.text(0.04, 0.055, source_line, fontsize=12, color="#6B7280", ha="left")
    fig.savefig(out_png, dpi=150, facecolor="white")
    plt.close(fig)


# ---------------------------------------------------------------------------
# 1. bot3/1045685066 — ASST Priced in BTC (Live Yahoo Finance)
# ---------------------------------------------------------------------------
def build_asst_priced_in_btc(repo: str) -> dict:
    gid = 1045685066
    asst = fetch_yahoo_daily("ASST", "2y")
    btc = _fetch_btc_daily_full()
    dates = sorted(d for d in asst if d >= "2025-09-02" and d in btc and btc[d] > 0)
    vals = [round(asst[d]["c"] / btc[d], 6) for d in dates]
    write_csv(_csv_p(repo, str(gid)), ["date", "asst_usd", "btc_usd", "asst_in_btc"],
              [[d, round(asst[d]["c"], 4), round(btc[d], 2), v] for d, v in zip(dates, vals)])
    src = f"Source: Yahoo Finance (ASST / BTC-USD) · Updated {dates[-1]}"
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title="Strive denominated in BTC (ASST/BTC)",
        y_title="ASST / BTC",
        series=[LineSeries("ASST/BTC", dates, vals, color="#2563EB", end_label_fmt=lambda v: f"{v:.5f}")],
        source_line=src,
        y_tick_formatter=lambda v, _: f"{v:.4f}",
        y_min=0.0,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, [vals], src)
    return {"key": f"{BOOK}/{gid}", "tab": "ASST Priced in BTC", "latest": dates[-1], "rows": len(dates)}


# ---------------------------------------------------------------------------
# 2. bot3/1795571477 — ASST Avg Purchase Price (Live BTC + canonical cost basis)
# ---------------------------------------------------------------------------
def build_asst_avg_cost(repo: str) -> dict:
    gid = 1795571477
    btc = _fetch_btc_daily_full()
    _, cb_rows = _read_csv_rows(_csv_p(repo, f"{gid}_cost_basis"))
    cb_map = {r[0]: float(r[1]) for r in cb_rows if r and r[1]}
    dates = sorted(d for d in btc if d >= "2025-09-22")
    btc_vals = [round(btc[d], 2) for d in dates]
    cost_ffill: List[Optional[float]] = []
    cur: Optional[float] = None
    for d in dates:
        if d in cb_map:
            cur = cb_map[d]
        cost_ffill.append(cur)
    write_csv(_csv_p(repo, str(gid)), ["date", "btc_usd", "asst_avg_cost_usd"],
              [[d, b, "" if c is None else round(c, 2)] for d, b, c in zip(dates, btc_vals, cost_ffill)])
    src = f"Source: Yahoo Finance (BTC-USD), Strive SEC 8-K filings · Updated {dates[-1]}"
    c_dates = [d for d, c in zip(dates, cost_ffill) if c is not None]
    c_vals = [c for c in cost_ffill if c is not None]
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title="ASST average cost per Bitcoin (cost basis)",
        y_title="USD per BTC",
        series=[
            LineSeries("Bitcoin", dates, btc_vals, color="#2563EB", end_label_fmt=lambda v: "$" + f"{v:,.0f}"),
            LineSeries("ASST avg cost", c_dates, c_vals, color="#DC2626", end_label_fmt=lambda v: "$" + f"{v:,.0f}"),
        ],
        source_line=src,
        y_tick_formatter=lambda v, _: "$" + f"{v:,.0f}",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, [btc_vals, cost_ffill], src)
    return {"key": f"{BOOK}/{gid}", "tab": "ASST Avg Purchase Price", "latest": dates[-1], "rows": len(dates)}


# ---------------------------------------------------------------------------
# 3. bot3/426970761 — MSTR avg purchase price (Live BTC + canonical cost basis)
# ---------------------------------------------------------------------------
def build_mstr_avg_cost(repo: str) -> dict:
    gid = 426970761
    btc = _fetch_btc_daily_full()
    _, cb_rows = _read_csv_rows(_csv_p(repo, f"{gid}_cost_basis"))
    cb_map = {r[0]: float(r[1]) for r in cb_rows if r and r[1]}
    dates = sorted(d for d in btc if d >= "2020-08-09")
    btc_vals = [round(btc[d], 2) for d in dates]
    cost_ffill: List[Optional[float]] = []
    cur: Optional[float] = None
    for d in dates:
        if d in cb_map:
            cur = cb_map[d]
        cost_ffill.append(cur)
    write_csv(_csv_p(repo, str(gid)), ["date", "btc_usd", "mstr_avg_cost_usd"],
              [[d, b, "" if c is None else round(c, 2)] for d, b, c in zip(dates, btc_vals, cost_ffill)])
    src = f"Source: Yahoo Finance (BTC-USD), Strategy SEC 8-K filings · Updated {dates[-1]}"
    c_dates = [d for d, c in zip(dates, cost_ffill) if c is not None]
    c_vals = [c for c in cost_ffill if c is not None]
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title="MSTR average cost per Bitcoin (cost basis)",
        y_title="USD per BTC",
        series=[
            LineSeries("Bitcoin", dates, btc_vals, color="#2563EB", end_label_fmt=lambda v: "$" + f"{v:,.0f}"),
            LineSeries("MSTR avg cost", c_dates, c_vals, color="#F7931A", end_label_fmt=lambda v: "$" + f"{v:,.0f}"),
        ],
        source_line=src,
        y_tick_formatter=lambda v, _: "$" + f"{v:,.0f}",
        y_min=0.0,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, [btc_vals, cost_ffill], src)
    return {"key": f"{BOOK}/{gid}", "tab": "MSTR avg purchase price", "latest": dates[-1], "rows": len(dates)}


# ---------------------------------------------------------------------------
# 4. bot3/1012263553 — Money market funds (Live FRED MMMFFAQ027S)
# ---------------------------------------------------------------------------
def build_money_market_funds(repo: str) -> dict:
    gid = 1012263553
    fred = fetch_fred_csv("MMMFFAQ027S")
    dates = sorted(d for d in fred if d >= "1990-01-01")
    vals_m = [round(fred[d], 1) for d in dates]
    vals_t = [v / 1_000_000.0 for v in vals_m]
    write_csv(_csv_p(repo, str(gid)), ["date", "mmf_millions_usd"], [[d, v] for d, v in zip(dates, vals_m)])
    src = f"Source: Federal Reserve Z.1 via FRED (MMMFFAQ027S) · Latest {dates[-1]}"
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title="U.S. Money Market Funds",
        y_title="Trillions of USD",
        series=[LineSeries("Money Market Funds", dates, vals_t, color="#111827", end_label_fmt=lambda v: "$" + f"{v:.2f}T")],
        source_line=src,
        y_tick_formatter=lambda v, _: "$" + f"{v:.0f}T",
        y_min=0.0,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, [vals_m], src)
    return {"key": f"{BOOK}/{gid}", "tab": "Money market funds", "latest": dates[-1], "rows": len(dates)}


# ---------------------------------------------------------------------------
# 5. bot3/30369989 — US Interest Payments (Live FRED A091RC1Q027SBEA)
# ---------------------------------------------------------------------------
def build_us_interest_payments(repo: str) -> dict:
    gid = 30369989
    fred = fetch_fred_csv("A091RC1Q027SBEA")
    dates = sorted(d for d in fred if d >= "1947-01-01")
    vals = [round(fred[d], 3) for d in dates]
    write_csv(_csv_p(repo, str(gid)), ["date", "interest_payments_bn_saar"], [[d, v] for d, v in zip(dates, vals)])
    src = f"Source: BEA via FRED (A091RC1Q027SBEA, SAAR) · Latest {dates[-1]}"
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title="Interest Payments on US Public Debt",
        y_title="Billions of USD (SAAR)",
        series=[LineSeries("Interest payments", dates, vals, color="#111827", end_label_fmt=lambda v: "$" + f"{v:,.0f}B")],
        source_line=src,
        y_tick_formatter=lambda v, _: "$" + f"{v:,.0f}B",
        y_min=0.0,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, [vals], src)
    return {"key": f"{BOOK}/{gid}", "tab": "US Interest Payments", "latest": dates[-1], "rows": len(dates)}


# ---------------------------------------------------------------------------
# 6. bot3/586475330 — Spending on Interest (Live FRED A091RC1Q027SBEA / FGEXPND)
# ---------------------------------------------------------------------------
def build_spending_on_interest(repo: str) -> dict:
    gid = 586475330
    intr = fetch_fred_csv("A091RC1Q027SBEA")
    exp = fetch_fred_csv("FGEXPND")
    by_yr: Dict[int, List[float]] = {}
    for d, iv in intr.items():
        if d in exp and exp[d] > 0:
            yr = int(d[:4])
            if yr >= 1972:
                by_yr.setdefault(yr, []).append(iv / exp[d] * 100.0)
    yrs = sorted(by_yr.keys())
    dates = [f"{y}-07-01" for y in yrs]
    cats = [str(y) for y in yrs]
    pcts = [round(sum(by_yr[y]) / len(by_yr[y]), 2) for y in yrs]
    write_csv(_csv_p(repo, str(gid)), ["year", "interest_share_pct"], [[y, p] for y, p in zip(yrs, pcts)])
    src = f"Source: BEA via FRED (A091RC1Q027SBEA / FGEXPND) · Through {yrs[-1]}"
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title="Share of U.S. government spending going to interest payments",
        y_title="% of federal spending",
        series=[LineSeries("Interest share", dates, pcts, color="#7C3AED", end_label_fmt=lambda v: f"{v:.1f}%")],
        source_line=src,
        y_tick_formatter=lambda v, _: f"{v:.0f}%",
        y_min=0.0,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [pcts], src)
    return {"key": f"{BOOK}/{gid}", "tab": "Spending on Interest", "latest": str(yrs[-1]), "rows": len(yrs)}


# ---------------------------------------------------------------------------
# 7. bot3/1137793313 — USD Purchasing Power (Live FRED CPIAUCNS since 1913)
# ---------------------------------------------------------------------------
def build_usd_purchasing_power(repo: str) -> dict:
    gid = 1137793313
    cpi = fetch_fred_csv("CPIAUCNS")
    dates = sorted(d for d in cpi if d >= "1913-01-01" and cpi[d] > 0)
    base = cpi[dates[0]]
    vals = [round(base / cpi[d], 4) for d in dates]
    write_csv(_csv_p(repo, str(gid)), ["date", "cpi_aucns", "purchasing_power_1913_usd"],
              [[d, cpi[d], v] for d, v in zip(dates, vals)])
    src = f"Source: BLS via FRED (CPIAUCNS, Jan 1913 = $1.00) · Latest {dates[-1]}"
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title="Purchasing Power of $1 (1913–Present)",
        y_title="1913 Dollars",
        series=[LineSeries("USD Purchasing Power", dates, vals, color="#16A34A", end_label_fmt=lambda v: "$" + f"{v:.3f}")],
        source_line=src,
        y_tick_formatter=lambda v, _: "$" + f"{v:.2f}",
        y_min=0.0,
        y_max=1.08,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, [vals], src)
    return {"key": f"{BOOK}/{gid}", "tab": "USD Purchasing Power", "latest": dates[-1], "rows": len(dates)}


# ---------------------------------------------------------------------------
# 8. bot3/1936154568 — US Income vs Outlays (OMB Historical Tables)
# ---------------------------------------------------------------------------
def build_us_income_vs_outlays(repo: str) -> dict:
    from native_charts.federal_budget_growth import build
    return build(repo)


# ---------------------------------------------------------------------------
# 9. bot3/2096217393 — BTC Missing Best Days (Live Yahoo Finance BTC-USD 10Y)
# ---------------------------------------------------------------------------
def build_btc_missing_best_days(repo: str) -> dict:
    gid = 2096217393
    btc = _fetch_btc_daily_full()
    all_dates = sorted(btc.keys())
    end_dt = dt.date.fromisoformat(all_dates[-1])
    start_target = dt.date(end_dt.year - 10, end_dt.month, min(end_dt.day, 28)).isoformat()
    dates = [d for d in all_dates if d >= start_target]
    rets = []
    for i in range(1, len(dates)):
        p0, p1 = btc[dates[i - 1]], btc[dates[i]]
        if p0 > 0:
            rets.append((p1 / p0) - 1.0)
    rets_sorted = sorted(rets, reverse=True)
    buckets = [
        ("Fully invested", 0),
        ("Missed 10\nbest days", 10),
        ("Missed 20\nbest days", 20),
        ("Missed 30\nbest days", 30),
        ("Missed 50\nbest days", 50),
    ]
    json_labels = ["Fully invested", "Missed 10 best days", "Missed 20 best days", "Missed 30 best days", "Missed 50 best days"]
    vals = []
    for _, k in buckets:
        rem = rets_sorted[k:]
        val = 10000.0
        for r in rem:
            val *= (1.0 + r)
        vals.append(round(val, 2))
    write_csv(_csv_p(repo, str(gid)), ["scenario", "value_of_10000_usd", "start_date", "end_date"],
              [[lbl, v, dates[0], dates[-1]] for lbl, v in zip(json_labels, vals)])
    s_lbl = dt.date.fromisoformat(dates[0]).strftime("%b %Y")
    e_lbl = end_dt.strftime("%b %Y")
    title = f"Cost of missing the best days: $10,000 in Bitcoin ({s_lbl} – {e_lbl})"
    src = f"Source: Yahoo Finance (BTC-USD daily closes, {dates[0]} to {dates[-1]})"
    _render_bar_chart(
        out_png=_png_p(repo, gid),
        title=title,
        labels=[b[0] for b in buckets],
        values=vals,
        y_title="Ending Value (USD)",
        source_line=src,
        val_fmt=lambda v: "$" + f"{v:,.0f}",
        color="#F7931A",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, json_labels, [vals], src, title=title)
    return {"key": f"{BOOK}/{gid}", "tab": "BTC Missing Best Days", "latest": dates[-1], "rows": len(vals)}


# ---------------------------------------------------------------------------
# 10. bot3/1231662205 — Worst Bitcoin Quarters (Live Yahoo BTC-USD daily closes)
# ---------------------------------------------------------------------------
def build_btc_quarterly_declines(repo: str) -> dict:
    from native_charts.btc_worst_quarters import build
    return build(repo, _fetch_btc_daily_full())


# ---------------------------------------------------------------------------
# 11. bot3/1921102868 — Share Count Change (SEC 10-Q/10-K canonical CSV)
# ---------------------------------------------------------------------------
def build_share_count_change(repo: str) -> dict:
    from copy import deepcopy
    from native_charts import spcx_shares

    gid = 1921102868
    csv_path = _csv_p(repo, str(gid))
    header, rows = _read_csv_rows(csv_path)
    base_tickers = ["MSFT", "AMZN", "GOOGL", "META", "ORCL"]
    tickers = base_tickers + ["SPCX"]
    ciks = {"MSFT": "0000789019", "AMZN": "0001018724", "GOOGL": "0001652044", "META": "0001326801", "ORCL": "0001341439"}
    spcx = spcx_shares.load(repo)
    original_spcx = deepcopy(spcx)

    def _fmt(v: float) -> str:
        return f"{v:.3f}"

    changed = header != ["quarter"] + tickers
    normalized = []
    for r in rows:
        old = dict(zip(header, r))
        nr = [old["quarter"]] + [old.get(t, "") for t in base_tickers]
        sv = old.get("SPCX", "")
        if sv == "" and nr[0] in spcx["observations"]:
            sv = _fmt(spcx_shares.percentage(spcx, nr[0]))
        nr.append(sv)
        normalized.append(nr)
    rows = normalized

    # Extend with any new completed calendar quarter where all 6 companies' SEC filings are live
    try:
        def _q_key(ql: str) -> Tuple[int, int]:
            p = ql.split()
            return (int(p[1]), int(p[0][1:]))

        # Recover a SpaceX value if an already-published quarter is missing it.
        last_known = max(spcx["observations"], key=_q_key)
        missing = [r[0] for r in rows if _q_key(r[0]) > _q_key(last_known) and r[-1] == ""]
        if missing:
            recovered = spcx_shares.fetch_new(spcx, missing)
            for mq in missing:
                if mq not in recovered:
                    break
                value = spcx_shares.add_observation(spcx, recovered[mq])
                for r in rows:
                    if r[0] == mq:
                        r[-1] = _fmt(value)
                        changed = True

        last_q = rows[-1][0]
        last_k = _q_key(last_q)
        sec_map = {t: sec_quarterly_shares_by_cyq(ciks[t]) for t in base_tickers}
        cand_qs = sorted(
            {q for m in sec_map.values() for q in m.keys() if _q_key(q) > last_k},
            key=_q_key,
        )
        eligible = [
            nq for nq in cand_qs
            if all(nq in sec_map[t] for t in base_tickers)
        ]
        new_spcx = {}
        if eligible and rows[-1][-1] != "":
            try:
                new_spcx = spcx_shares.fetch_new(spcx, eligible)
            except Exception as exc:
                spcx_shares.warn(exc)
        for nq in cand_qs:
            if not all(nq in sec_map[t] and last_q in sec_map[t] for t in base_tickers):
                continue
            if nq not in new_spcx or rows[-1][-1] == "":
                break
            new_vals = []
            ok = True
            for idx_t, t in enumerate(base_tickers):
                prev_pct = float(rows[-1][idx_t + 1])
                ratio = sec_map[t][nq] / sec_map[t][last_q]
                if not (0.7 <= ratio <= 1.3):
                    ok = False
                    break
                new_pct = round(((1.0 + prev_pct / 100.0) * ratio - 1.0) * 100.0, 3)
                new_vals.append(f"{new_pct:.3f}")
            if ok:
                try:
                    spcx_value = spcx_shares.add_observation(spcx, new_spcx[nq])
                except Exception as exc:
                    spcx_shares.warn(exc)
                    break
                new_vals.append(_fmt(spcx_value))
                rows.append([nq] + new_vals)
                last_q = nq
                changed = True
    except Exception as exc:
        print(f"Share-count refresh: {exc}", file=sys.stderr)
    if changed:
        if spcx != original_spcx:
            spcx_shares.save(repo, spcx)
        write_csv(csv_path, ["quarter"] + tickers, rows)
    elif spcx != original_spcx:
        spcx_shares.save(repo, spcx)

    quarters = [r[0] for r in rows]
    colors = ["#2563EB", "#DC2626", "#7C3AED", "#16A34A", "#EA580C", "#111827"]
    series_vals: List[List[Optional[float]]] = []
    for i in range(1, len(tickers) + 1):
        series_vals.append([float(r[i]) if r[i] != "" else None for r in rows])

    out_png = _png_p(repo, gid)
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 15})
    fig, ax = plt.subplots(figsize=(13.2, 7.2), dpi=150)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    xs = list(range(len(quarters)))
    labels = []
    for tkr, clr, vals in zip(tickers, colors, series_vals):
        points = [(x, v) for x, v in zip(xs, vals) if v is not None]
        if not points:
            continue
        px, py = zip(*points)
        # Connect disclosed SpaceX observations; markers identify the reported quarters.
        ax.plot(
            px, py, color=clr, linewidth=2.4, label=tkr,
            marker="o" if tkr == "SPCX" else None,
            markersize=5 if tkr == "SPCX" else None,
        )
        text = f"{tkr} {py[-1]:+.1f}%"
        if tkr == "SPCX" and spcx["base_quarter"] != quarters[0]:
            text += f"\nvs {spcx['base_quarter']}"
        if px[-1] != xs[-1]:
            text += f"\n({quarters[px[-1]]})"
        artist = ax.text(xs[-1] + 0.35, py[-1], text, va="center", ha="left",
                         fontsize=15, fontweight="bold", color=clr, linespacing=1.15)
        labels.append({"artist": artist, "x": px[-1], "y": py[-1], "color": clr})
    ax.axhline(0, color="#6B7280", linewidth=1.0, linestyle="--")
    step = max(1, len(quarters) // 6)
    tick_idx = list(range(0, len(quarters), step))
    if tick_idx[-1] != len(quarters) - 1:
        if (len(quarters) - 1) - tick_idx[-1] < max(2, step // 2):
            tick_idx[-1] = len(quarters) - 1
        else:
            tick_idx.append(len(quarters) - 1)
    ax.set_xticks(tick_idx)
    ax.set_xticklabels([quarters[i] for i in tick_idx], fontsize=15, color="#374151")
    ax.set_xlim(-0.25, len(quarters) + 3.4)
    ax.margins(y=0.06)
    ax.set_ylabel("% change since Q1 2021", fontsize=16, color="#374151")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: "0%" if abs(v) < 1e-9 else f"{v:+.0f}%"))
    ax.yaxis.grid(True, color="#E5E7EB", linewidth=0.8)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.tick_params(axis="both", labelsize=15)
    ax.set_title("Hyperscaler share count, % change since Q1 2021", loc="left", fontsize=21, fontweight="bold", color="#111827", pad=14)

    # Mark asked to remove the source line; keep it removed on every refresh.
    src = ""
    plt.tight_layout(rect=[0.02, 0.02, 0.99, 0.98])
    fig.canvas.draw()

    # Reserve enough room on the right for the longest end label.
    renderer = fig.canvas.get_renderer()
    axes_width = ax.get_window_extent(renderer).width
    max_label = max(item["artist"].get_window_extent(renderer).width for item in labels)
    gap_x = 0.35
    span = xs[-1] + gap_x
    available = max(0.45, 1.0 - (max_label + 12) / axes_width)
    ax.set_xlim(-0.25, (span + 0.25) / available - 0.25)

    # Separate end labels vertically in display space, preserving their order.
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    labels.sort(key=lambda item: item["y"])
    heights = [item["artist"].get_window_extent(renderer).height for item in labels]
    desired = [float(ax.transData.transform((item["x"], item["y"]))[1]) for item in labels]
    offsets = [0.0]
    for i in range(1, len(labels)):
        offsets.append(offsets[-1] + (heights[i - 1] + heights[i]) / 2.0 + 16.0)
    clusters = []
    for i, y in enumerate(desired):
        clusters.append([y - offsets[i], 1])
        while len(clusters) > 1 and clusters[-2][0] / clusters[-2][1] > clusters[-1][0] / clusters[-1][1]:
            right = clusters.pop()
            clusters[-1][0] += right[0]
            clusters[-1][1] += right[1]
    placed = []
    for total, count in clusters:
        for _ in range(count):
            placed.append(total / count + offsets[len(placed)])
    bounds = ax.get_window_extent(renderer)
    lower = bounds.y0 + heights[0] / 2.0
    upper = bounds.y1 - heights[-1] / 2.0
    if placed[-1] > upper:
        placed = [y - (placed[-1] - upper) for y in placed]
    if placed[0] < lower:
        placed = [y + (lower - placed[0]) for y in placed]
    for item, y, original in zip(labels, placed, desired):
        data_y = float(ax.transData.inverted().transform((bounds.x0, y))[1])
        item["artist"].set_y(data_y)
        if abs(y - original) > 2 or item["x"] != xs[-1]:
            ax.plot([item["x"], xs[-1] + 0.25], [item["y"], data_y],
                    color=item["color"], linewidth=1.0, clip_on=False)

    fig.savefig(out_png, dpi=150, facecolor="white")
    plt.close(fig)
    build_thumbnail(out_png, _thumb_p(repo, gid))

    jp = _json_p(repo, gid)
    if os.path.isfile(jp):
        with open(jp, encoding="utf-8") as f:
            doc = json.load(f)
        template = doc["series"][0]
        doc["series"] = []
        for t, clr, vals in zip(tickers, colors, series_vals):
            s = deepcopy(template)
            name = f"{t} % chg"
            if t == "SPCX" and spcx["base_quarter"] != quarters[0]:
                name = f"SPCX % chg (vs {spcx['base_quarter']})"
            s.update({"name": name, "color": clr, "data": vals})
            doc["series"].append(s)
        doc["connectNulls"] = True
        doc["source"] = src
        with open(jp, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2)
            f.write("\n")
    _update_existing_json(repo, gid, quarters, series_vals, src)
    return {"key": f"{BOOK}/{gid}", "tab": "Share Count Change", "latest": quarters[-1], "rows": len(quarters)}


# ---------------------------------------------------------------------------
# 12. bot3/970035917 — Buybacks TTM (Live SEC EDGAR XBRL + canonical fallback)
# ---------------------------------------------------------------------------
def _sec_ttm_buybacks_bn(cik10: str) -> Optional[float]:
    data = _fetch_sec_facts(cik10)
    if not data:
        return None
    us_gaap = data.get("facts", {}).get("us-gaap", {})
    items = us_gaap.get("PaymentsForRepurchaseOfCommonStock", {}).get("units", {}).get("USD", [])
    if not items:
        return None
    annuals = []
    ytds = []
    for x in items:
        st, en, val = x.get("start"), x.get("end"), x.get("val")
        if not st or not en or val is None:
            continue
        days = (dt.date.fromisoformat(en) - dt.date.fromisoformat(st)).days
        if x.get("form") == "10-K" and 330 <= days <= 380:
            annuals.append((en, float(val)))
        elif x.get("form") == "10-Q" and 60 <= days <= 300:
            ytds.append((en, days, float(val)))
    if not annuals:
        return None
    annuals.sort()
    last_ann_end, last_ann_val = annuals[-1]
    newer_q = [q for q in ytds if q[0] > last_ann_end]
    if not newer_q:
        return round(last_ann_val / 1e9, 3)
    newer_q.sort()
    q_end, q_days, q_val = newer_q[-1]
    q_dt = dt.date.fromisoformat(q_end)
    prior_matches = [
        p for p in ytds
        if abs((q_dt - dt.date.fromisoformat(p[0])).days - 365) <= 20 and abs(p[1] - q_days) <= 15
    ]
    if prior_matches:
        prior_matches.sort()
        ttm = q_val + last_ann_val - prior_matches[-1][2]
        return round(max(0.0, ttm) / 1e9, 3)
    return round(last_ann_val / 1e9, 3)


def build_buybacks_ttm(repo: str) -> dict:
    gid = 970035917
    csv_path = _csv_p(repo, str(gid))
    _, seed_rows = _read_csv_rows(csv_path)
    vals_map = {r[0]: float(r[1]) for r in seed_rows if r}
    ciks = {
        "AAPL": "0000320193",
        "NVDA": "0001045810",
        "MSFT": "0000789019",
        "GOOGL": "0001652044",
        "META": "0001326801",
        "ORCL": "0001341439",
        "AMZN": "0001018724",
    }
    for tkr, cik in ciks.items():
        v = _sec_ttm_buybacks_bn(cik)
        if v is not None:
            vals_map[tkr] = v
    ordered = sorted(vals_map.items(), key=lambda kv: kv[1], reverse=True)
    labels = [k for k, _ in ordered]
    vals = [round(v, 2) for _, v in ordered]
    write_csv(csv_path, ["ticker", "ttm_buybacks_bn"], [[k, v] for k, v in zip(labels, vals)])
    today = dt.date.today().isoformat()
    src = f"Source: SEC EDGAR XBRL 10-K/10-Q filings · Updated {today}"
    _render_bar_chart(
        out_png=_png_p(repo, gid),
        title="Buybacks, trailing 12 months ($B)",
        labels=labels,
        values=vals,
        y_title="Billions of USD",
        source_line=src,
        val_fmt=lambda v: "$" + f"{v:.1f}B" if v > 0 else "$0",
        color="#F7931A",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, labels, [vals], src)
    return {"key": f"{BOOK}/{gid}", "tab": "Buybacks TTM", "latest": today, "rows": len(labels)}


# ---------------------------------------------------------------------------
# 13. bot3/1120646409 — Hyperscaler Net Cash (Canonical 10-Q/S-1 CSV)
# ---------------------------------------------------------------------------
def build_hyperscaler_net_cash(repo: str) -> dict:
    gid = 1120646409
    csv_path = _csv_p(repo, str(gid))
    _, seed_rows = _read_csv_rows(csv_path)
    by_co = {r[0]: float(r[1]) for r in seed_rows if r}
    latest_end = "latest quarter"
    try:
        live = fetch_hyperscaler_net_cash_updates()
        if len(live) >= 4:
            for co, (end_d, val_bn) in live.items():
                if co in by_co:
                    by_co[co] = val_bn
                    if latest_end == "latest quarter" or end_d > latest_end:
                        latest_end = end_d
    except Exception:
        pass
    ordered = list(by_co.items())
    ordered.sort(key=lambda kv: kv[1], reverse=True)
    labels = [k for k, _ in ordered]
    vals = [round(v, 1) for _, v in ordered]
    write_csv(csv_path, ["company", "net_cash_bn"], [[k, v] for k, v in zip(labels, vals)])
    src = "Source: Company 10-Q/10-K & S-1 filings (Cash & marketable securities minus total debt)"
    _render_bar_chart(
        out_png=_png_p(repo, gid),
        title="Hyperscaler Net Cash ($B, latest quarter)",
        labels=labels,
        values=vals,
        y_title="Net Cash ($B)",
        source_line=src,
        val_fmt=lambda v: ("-$" + f"{abs(v):.1f}B") if v < 0 else ("$" + f"{v:.1f}B"),
        color="#16A34A",
        neg_color="#DC2626",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, labels, [vals], src)
    return {"key": f"{BOOK}/{gid}", "tab": "Hyperscaler Net Cash", "latest": latest_end, "rows": len(labels)}


# ---------------------------------------------------------------------------
# 14. bot3/1428522791 — Debt-to-GDP ratio of countries (Canonical IMF WEO CSV)
# ---------------------------------------------------------------------------
def build_debt_to_gdp_countries(repo: str) -> dict:
    gid = 1428522791
    csv_path = _csv_p(repo, str(gid))
    _, rows = _read_csv_rows(csv_path)
    by_country = {r[0]: float(r[1]) for r in rows if r}
    weo_year = "IMF WEO"
    try:
        live = fetch_imf_debt_to_gdp(list(by_country.keys()))
        if live:
            weo_year, updates = live
            for c, v in updates.items():
                by_country[c] = round(v)
    except Exception:
        pass
    items = list(by_country.items())
    items.sort(key=lambda kv: kv[1], reverse=True)
    labels = [k for k, _ in items]
    vals = [v for _, v in items]
    write_csv(csv_path, ["country", "debt_to_gdp_pct"], [[k, f"{v:.0f}"] for k, v in items])
    src = f"Source: IMF World Economic Outlook ({weo_year}, General Government Gross Debt % of GDP)" if weo_year != "IMF WEO" else "Source: IMF World Economic Outlook (General Government Gross Debt % of GDP)"
    _render_bar_chart(
        out_png=_png_p(repo, gid),
        title="Public Debt-to-GDP ratio by Country",
        labels=labels,
        values=vals,
        y_title="% of GDP",
        source_line=src,
        val_fmt=lambda v: f"{v:.0f}%",
        color="#111827",
        horizontal=True,
        figsize=(11.5, 9.2),
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    return {"key": f"{BOOK}/{gid}", "tab": "Debt-to-GDP ratio of countries", "latest": weo_year, "rows": len(items)}


# ---------------------------------------------------------------------------
# 15. bot3/708256804 — BTC Miner Balance Sheets (Canonical CSV + table PNG)
# ---------------------------------------------------------------------------
def build_btc_miner_balance_sheets(repo: str) -> dict:
    gid = 708256804
    headers, rows = _read_csv_rows(_csv_p(repo, str(gid)))
    disp_rows = []
    for r in rows:
        disp_rows.append([r[0]] + [f"{int(float(x)):,}" if x != "" else "—" for x in r[1:]])
    period = f"{rows[0][0]} – {rows[-1][0]}" if rows else ""
    _render_purple_table(
        out_png=_png_p(repo, gid),
        title=f"Bitcoin miners' BTC holdings, last 12 months ({period})",
        headers=headers,
        rows=disp_rows,
        source_line="Source: Public miner monthly production & SEC filings · — = not reported",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    return {"key": f"{BOOK}/{gid}", "tab": "BTC Miner Balance Sheets", "latest": rows[-1][0] if rows else "", "rows": len(rows)}


# ---------------------------------------------------------------------------
# 16. bot3/1648750130 — BTC Miner Hash Rates (Canonical CSV + table PNG)
# ---------------------------------------------------------------------------
def build_btc_miner_hash_rates(repo: str) -> dict:
    gid = 1648750130
    headers, rows = _read_csv_rows(_csv_p(repo, str(gid)))
    disp_rows = []
    for r in rows:
        disp_rows.append([r[0]] + [x if x != "" else "—" for x in r[1:]])
    period = f"{rows[0][0]} – {rows[-1][0]}" if rows else ""
    _render_purple_table(
        out_png=_png_p(repo, gid),
        title=f"Bitcoin miner hash rates (EH/s), last 12 months ({period})",
        headers=headers,
        rows=disp_rows,
        source_line="Source: Public miner monthly production updates · — = not reported",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    return {"key": f"{BOOK}/{gid}", "tab": "BTC Miner Hash Rates", "latest": rows[-1][0] if rows else "", "rows": len(rows)}


# ---------------------------------------------------------------------------
# 17. bot3/1408701012 — Waymo vs Tesla Texas (Canonical TX DMV CSV)
# ---------------------------------------------------------------------------
def build_waymo_vs_tesla_texas(repo: str) -> dict:
    gid = 1408701012
    _, rows = _read_csv_rows(_csv_p(repo, str(gid)))
    dates = [r[0] for r in rows]
    waymo = [float(r[1]) for r in rows]
    tesla = [float(r[2]) for r in rows]
    src = f"Source: Texas DMV / Robotaxi registry · Latest {dates[-1]}"
    render_minimalist_line_chart(
        out_png=_png_p(repo, gid),
        title="Waymo vs Tesla in Texas",
        y_title="Registered vehicles",
        series=[
            LineSeries("Waymo (Texas)", dates, waymo, color="#2563EB", end_label_fmt=lambda v: f"Waymo {v:,.0f}"),
            LineSeries("Tesla (Texas)", dates, tesla, color="#DC2626", end_label_fmt=lambda v: f"Tesla {v:,.0f}"),
        ],
        source_line=src,
        y_tick_formatter=lambda v, _: f"{v:,.0f}",
        y_min=0.0,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, [waymo, tesla], src)
    return {"key": f"{BOOK}/{gid}", "tab": "Waymo vs Tesla Texas", "latest": dates[-1], "rows": len(dates)}


# ---------------------------------------------------------------------------
# 18. bot3/898949742 — MSTR Dividend Obligations (Canonical 8-K CSV)
# ---------------------------------------------------------------------------
def build_mstr_dividend_obligations(repo: str) -> dict:
    gid = 898949742
    csv_path = _csv_p(repo, str(gid))
    _, rows = _read_csv_rows(csv_path)
    by_date = {r[0]: float(r[1]) for r in rows if r}
    try:
        cr = fetch_strategy_credit_risk()
        if cr:
            fdate = str(cr["filing_reported_date"])
            ann = round(float(cr["total_cum_int_div_mUSD"]), 1)
            if fdate >= max(by_date.keys()) and 100.0 <= ann <= 10000.0:
                by_date[fdate] = ann
                write_csv(csv_path, ["week_date", "annual_int_div_m"], [[d, f"{by_date[d]:.1f}"] for d in sorted(by_date)])
    except Exception:
        pass
    dates = sorted(by_date.keys())
    vals = [by_date[d] for d in dates]
    short_labels = [d[5:] for d in dates]
    src = f"Source: Strategy SEC 8-K weekly filings · Latest {dates[-1]}"
    _render_bar_chart(
        out_png=_png_p(repo, gid),
        title="Strategy annual interest + preferred dividends ($M), by 8-K week",
        labels=short_labels,
        values=vals,
        y_title="Annualized ($M)",
        source_line=src,
        val_fmt=lambda v: "$" + f"{v:,.0f}",
        color="#F7931A",
        rotate_x=45,
        figsize=(14.5, 6.8),
        label_step=2,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, dates, [vals], src)
    return {"key": f"{BOOK}/{gid}", "tab": "MSTR Dividend Obligations", "latest": dates[-1], "rows": len(dates)}


BUILDERS = [
    build_asst_priced_in_btc,
    build_asst_avg_cost,
    build_mstr_avg_cost,
    build_money_market_funds,
    build_us_interest_payments,
    build_spending_on_interest,
    build_usd_purchasing_power,
    build_us_income_vs_outlays,
    build_btc_missing_best_days,
    build_btc_quarterly_declines,
    build_share_count_change,
    build_buybacks_ttm,
    build_hyperscaler_net_cash,
    build_debt_to_gdp_countries,
    build_btc_miner_balance_sheets,
    build_btc_miner_hash_rates,
    build_waymo_vs_tesla_texas,
    build_mstr_dividend_obligations,
]


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    out: List[dict] = []
    for fn in BUILDERS:
        out.append(fn(repo))
    return out


if __name__ == "__main__":
    print(json.dumps(run_all(REPO_DEFAULT), indent=2))
