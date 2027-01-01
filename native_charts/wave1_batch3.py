#!/usr/bin/env python3
"""Wave 1 Batch 3 native Python pipelines (14 bot3 charts).

Live automated pipelines (11):
  1. bot3/819961031  — BTC Returns by Year (table PNG, Yahoo Finance BTC-USD)
  2. bot3/797114604  — NASDAQ Returns by Year (table PNG, Yahoo Finance ^IXIC)
  3. bot3/133433935  — 10 Year comparisons (table PNG, 18 Yahoo Finance assets)
  4. bot3/161117315  — BTC Market Cap (historical CSV + live BTC-USD * circulating supply)
  5. bot3/2017072406 — Major Bitcoin Cycles (4 historical cycles + live Current Cycle)
  6. bot3/222613956  — A3. Bitcoin Return Data (4 charts: price buckets, 200W MA, 4Y/5Y CAGR)
  7. bot3/1099402183 — Power Law (3 charts + 10Y return table PNG)
  8. bot3/247561209  — SATA Volume Over 100 (Yahoo Finance SATA daily OHLCV)
  9. bot3/37354382   — YTD Performance of Bitcoin treasury companies (14 Yahoo Finance tickers)
 10. bot3/1898876351 — Bitcoin ETF Inflows and Outflows (Farside Investors daily net flows)
 11. bot3/1608741572 — Bitcoin ETFs Weekly Flows (Farside weekly net flows + BTC-USD Friday close)

Canonical CSV-in-Git pipelines (3):
 12. bot3/1913107481 — ASST BTC per share (2 charts: Strive BTC holdings + Q/Q % change)
 13. bot3/1396309136 — MSTR vs IBIT (MSTR vs IBIT Bitcoin holdings)
 14. bot3/564681563  — GPU Rental Prices (on-demand $/GPU-hour across 5 GPUs)
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import os
import re
import subprocess
import urllib.parse
import urllib.request
from typing import Dict, List, Optional, Sequence, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
from bs4 import BeautifulSoup

from native_charts.pipeline import (
    LineSeries,
    build_thumbnail,
    fetch_yahoo_daily,
    render_minimalist_line_chart,
    write_csv,
    write_interactive_json,
)

REPO_DEFAULT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _fetch_yahoo_period(symbol: str, start_year: int = 2015, live_meta: Optional[dict] = None) -> Dict[str, dict]:
    """Fetch daily OHLCV from start_year-01-01 to today using period1/period2 (never falls back to monthly)."""
    p1 = int(dt.datetime(start_year, 1, 1, tzinfo=dt.timezone.utc).timestamp())
    p2 = int(dt.datetime.now(tz=dt.timezone.utc).timestamp()) + 86400
    sym_enc = urllib.parse.quote(symbol, safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym_enc}?period1={p1}&period2={p2}&interval=1d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
    res = payload["chart"]["result"][0]
    if live_meta is not None:
        meta = res.get("meta") or {}
        live_meta["price"] = meta.get("regularMarketPrice")
        live_meta["time"] = meta.get("regularMarketTime")
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    out: Dict[str, dict] = {}
    for i, t in enumerate(ts):
        c = q["close"][i]
        if c is None:
            continue
        d = dt.datetime.fromtimestamp(t, tz=dt.timezone.utc).strftime("%Y-%m-%d")
        cf = float(c)
        out[d] = {
            "c": cf,
            "h": float(q["high"][i]) if q["high"][i] is not None else cf,
            "l": float(q["low"][i]) if q["low"][i] is not None else cf,
            "v": float(q["volume"][i] or 0),
        }
    return out


def _get_yahoo(cache: dict, sym: str, range_str: str = "10y") -> Dict[str, dict]:
    k = f"y:{sym}:{range_str}"
    if k not in cache:
        cache[k] = fetch_yahoo_daily(sym, range_str)
    return cache[k]


def _get_btc_full_series(repo: str, cache: dict) -> List[Tuple[str, float]]:
    """Return full daily BTC-USD series from 2010-07-18 through today (history CSV + live Yahoo Finance)."""
    if "btc_full" in cache:
        return cache["btc_full"]
    hist_path = os.path.join(repo, "data", "charts", "bot3", "btc_daily_history.csv")
    by_date: Dict[str, float] = {}
    with open(hist_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            by_date[row["date"]] = float(row["close_usd"])
    live = _get_yahoo(cache, "BTC-USD", "1y")
    for d, rec in live.items():
        if d > "2026-12-14":
            by_date[d] = round(rec["c"], 4)
    series = sorted(by_date.items())
    cache["btc_full"] = series
    return series


def _get_farside_daily(cache: dict) -> List[Tuple[str, float]]:
    """Fetch and parse Farside Investors US Spot Bitcoin ETF daily net flows ($M).

    Skips unpublished/blank rows where no individual ETF has reported a numeric flow.
    """
    if "farside" in cache:
        return cache["farside"]
    url = "https://farside.co.uk/bitcoin-etf-flow-all-data/"
    r = subprocess.run(
        ["curl", "-4", "-fsSL", "--max-time", "25", "-A", "Mozilla/5.0", url],
        capture_output=True,
        text=True,
        check=True,
    )
    soup = BeautifulSoup(r.stdout, "html.parser")
    rows: List[Tuple[str, float]] = []
    for tbl in soup.find_all("table"):
        for tr in tbl.find_all("tr"):
            tds = [td.get_text(strip=True) for td in tr.find_all(["td", "th"])]
            if len(tds) >= 5 and re.match(r"^\d{2}\s+[A-Za-z]{3}\s+\d{4}$", tds[0]):
                etf_cells = tds[1:-1]
                # Require at least one reported non-blank ETF cell so unpublished days don't appear as 0.0
                has_data = any(
                    re.search(r"\d", c) is not None and c.strip() not in ("-", "")
                    for c in etf_cells
                )
                if not has_data:
                    continue
                tot_s = tds[-1].replace(",", "").strip()
                if not tot_s or tot_s in ("-", ""):
                    continue
                neg = tot_s.startswith("(") and tot_s.endswith(")")
                val = float(tot_s.strip("()")) * (-1.0 if neg else 1.0)
                d_iso = dt.datetime.strptime(tds[0], "%d %b %Y").strftime("%Y-%m-%d")
                rows.append((d_iso, round(val, 2)))
    rows.sort(key=lambda x: x[0])
    cache["farside"] = rows
    return rows


def _render_centered_table_png(
    out_png: str,
    title: str,
    col_labels: Sequence[str],
    cell_rows: Sequence[Sequence[str]],
    source_line: str,
    col_widths: Optional[Sequence[float]] = None,
    header_bg: str = "#0B3B66",
    stripe_bg: str = "#F3F4F6",
    highlight_row_idx: Optional[int] = None,
    highlight_bg: str = "#FDE8CD",
    color_pct_col: Optional[int] = None,
    left_align_cols: Sequence[int] = (),
    figsize: Tuple[float, float] = (10.5, 11.5),
    fontsize: int = 15,
) -> None:
    """Render a clean centered table PNG obeying Mark's table rules:
    - Table centered with even margins on all sides.
    - Title & source line left-justified to the table's left edge.
    - Source line tucked directly beneath the table.
    - All fonts >= 15 pt.
    """
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=figsize, dpi=150, facecolor="#FFFFFF")
    ax.axis("off")

    left_x = 0.08
    width = 0.84
    top_y = 0.88
    bottom_y = 0.09
    height = top_y - bottom_y

    # Title left-aligned to table left edge
    fig.text(left_x, top_y + 0.035, title, fontsize=21, fontweight="bold", color="#0F172A", ha="left", va="bottom")

    tbl = ax.table(
        cellText=cell_rows,
        colLabels=col_labels,
        colWidths=list(col_widths) if col_widths else None,
        loc="center",
        bbox=[0.0, 0.0, 1.0, 1.0],
    )
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(fontsize)

    n_rows = len(cell_rows)
    for (r, c), cell in tbl.get_celld().items():
        cell.set_edgecolor("#CBD5E1")
        cell.set_linewidth(0.8)
        ha = "left" if c in left_align_cols else "center"
        if r == 0:
            cell.set_facecolor(header_bg)
            cell.set_text_props(color="#FFFFFF", fontweight="bold", ha=ha)
        else:
            row_i = r - 1
            is_hl = highlight_row_idx is not None and row_i == highlight_row_idx
            bg = highlight_bg if is_hl else ("#FFFFFF" if row_i % 2 == 0 else stripe_bg)
            cell.set_facecolor(bg)
            txt = str(cell_rows[row_i][c])
            color = "#111827"
            weight = "bold" if (c == 0 or is_hl) else "normal"
            if color_pct_col is not None and c == color_pct_col:
                weight = "bold"
                if txt.startswith("+"):
                    color = "#15803D"
                elif txt.startswith("-"):
                    color = "#B91C1C"
            cell.set_text_props(color=color, fontweight=weight, ha=ha)
        cell.PAD = 0.08

    # Position axes strictly centered horizontally with even margins
    ax.set_position([left_x, bottom_y, width, height])

    # Source tucked right under table, left-aligned to table left edge
    fig.text(left_x, bottom_y - 0.018, source_line, fontsize=15, color="#64748B", ha="left", va="top")

    fig.savefig(out_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


def _render_btc_returns_by_year(
    out_png: str,
    title: str,
    col_labels: Sequence[str],
    cell_rows: Sequence[Sequence[str]],
) -> None:
    """Render the Bitcoin yearly returns table with its title inside the outer border."""
    from matplotlib import font_manager
    from matplotlib.patches import Rectangle

    try:
        font_manager.findfont("Liberation Sans", fallback_to_default=False)
        family = "Liberation Sans"
    except ValueError:
        family = "DejaVu Sans"

    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    margin = 16.0
    width = 700.0 if family == "Liberation Sans" else 800.0
    title_h, head_h, row_h = 58.0, 42.0, 38.0
    height = title_h + head_h + row_h * len(cell_rows)
    fig_w, fig_h = width + 2 * margin, height + 2 * margin
    navy = "#1A365D"
    grid = "#D9D9D9"

    fig = plt.figure(figsize=(fig_w / 72.0, fig_h / 72.0), dpi=150, facecolor="#FFFFFF")
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, fig_w)
    ax.set_ylim(fig_h, 0)
    ax.axis("off")

    def rect(x, y, w, h, color):
        ax.add_patch(Rectangle((x, y), w, h, facecolor=color, edgecolor="none", zorder=1))

    def text(x, y, value, size, color, bold=False):
        ax.text(x, y, value, fontsize=size, color=color, fontfamily=family,
                fontweight="bold" if bold else "normal", ha="center", va="center", zorder=4)

    left = top = margin
    right, bottom = margin + width, margin + height
    ratios = [0.235, 0.270, 0.270, 0.225] if family == "Liberation Sans" else [0.23, 0.26, 0.26, 0.25]
    edges = [left]
    for ratio in ratios:
        edges.append(edges[-1] + width * ratio)

    text(left + width / 2, top + title_h / 2, title, 31, navy, True)
    header_top = top + title_h
    body_top = header_top + head_h
    rect(left, header_top, width, head_h, navy)
    for c, label in enumerate(col_labels):
        text((edges[c] + edges[c + 1]) / 2, header_top + head_h / 2, label, 21, "#FFFFFF", True)

    for r, row in enumerate(cell_rows):
        y = body_top + r * row_h
        rect(left, y, width, row_h, "#FFFFFF" if r % 2 == 0 else "#EFEFEF")
        for c, value in enumerate(row):
            color = "#000000"
            if c == 3:
                color = "#000000" if value == "0%" else ("#C0392B" if value.startswith("-") else "#6AA84F")
            text((edges[c] + edges[c + 1]) / 2, y + row_h / 2, value, 21, color,
                 c in (0, 3))

    ax.plot([left, right], [header_top, header_top], color=grid, linewidth=0.9, zorder=3)
    for r in range(1, len(cell_rows)):
        y = body_top + r * row_h
        ax.plot([left, right], [y, y], color=grid, linewidth=0.8, zorder=3)
    for x in edges[1:-1]:
        ax.plot([x, x], [header_top, body_top], color="#8A98AA", linewidth=0.9, zorder=3)
        ax.plot([x, x], [body_top, bottom], color=grid, linewidth=0.8, zorder=3)
    ax.plot([left, right], [body_top, body_top], color="#F4A340", linewidth=1.4, zorder=3)
    ax.add_patch(Rectangle((left, top), width, height, fill=False, edgecolor="#CFCFCF",
                           linewidth=1.1, zorder=5, clip_on=False))

    fig.savefig(out_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


def _annual_rows_since_2026(repo: str, cache: dict, symbol: str, gid: int,
                            hist: Sequence[Tuple[int, float, float]], crypto: bool = False):
    """Preserve completed years and start a new annual return row each year."""
    from zoneinfo import ZoneInfo

    series = dict(_get_yahoo(cache, symbol, "1y"))
    if not series:
        raise ValueError(f"No price data for {symbol}")
    latest_d = max(series)
    latest_c = series[latest_d]["c"]
    last_year = int(latest_d[:4])
    if last_year < 2026:
        raise ValueError(f"Stale annual return data for {symbol}: {latest_d}")

    if last_year > 2026:
        full = _fetch_yahoo_period(symbol, start_year=2026)
        full = dict(full)
        full.update(series)
        series = full

    now = dt.datetime.now(dt.timezone.utc)
    # Yahoo's daily feed omitted Bitcoin's Dec 31, 2026 close after midnight UTC.
    # Fallback is the final Yahoo one-minute close for Dec 31, 2026 (23:59 UTC).
    if (crypto and symbol == "BTC-USD"
            and now >= dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc)
            and "2026-12-31" not in series):
        series["2026-12-31"] = {"c": 49315.76}
        if latest_d < "2026-12-31":
            latest_d = "2026-12-31"
            latest_c = series[latest_d]["c"]

    ends: Dict[int, Tuple[str, float]] = {}
    for d in sorted(series):
        ends[int(d[:4])] = (d, float(series[d]["c"]))

    rows = list(hist)
    labels: Dict[int, str] = {int(y): str(int(y)) for y, _, _ in hist}
    et = now.astimezone(ZoneInfo("America/New_York"))
    start = float(hist[-1][2])
    for yr in range(2026, last_year + 1):
        if yr not in ends:
            raise ValueError(f"Missing {yr} annual return data for {symbol}")
        end_d, end = ends[yr]
        if crypto:
            final_day = dt.date(yr, 12, 31)
            completed_at = dt.datetime(yr + 1, 1, 1, tzinfo=dt.timezone.utc)
            final = now >= completed_at and end_d == final_day.isoformat()
            historical_ok = end_d == final_day.isoformat()
        else:
            final_day = dt.date(yr, 12, 31)
            while final_day.weekday() >= 5:
                final_day -= dt.timedelta(days=1)
            completed_at = dt.datetime.combine(final_day, dt.time(16, 15), tzinfo=ZoneInfo("America/New_York"))
            final = et >= completed_at and end_d == final_day.isoformat()
            historical_ok = end_d >= f"{yr}-12-24"

        if yr < last_year and not historical_ok:
            raise ValueError(f"Incomplete {yr} year-end data for {symbol}: {end_d}")
        rows.append((yr, start, end))
        labels[yr] = str(yr) if yr < last_year or final else f"{yr} YTD"
        start = round(end, 2)
    return rows, labels, latest_d, latest_c


# ---------------------------------------------------------------------------
# 1. bot3/819961031 — BTC Returns by Year (table PNG)
# ---------------------------------------------------------------------------
def run_bot3_819961031(repo: str, cache: dict) -> dict:
    hist = [
        (2011, 0.30, 5.00),
        (2012, 5.00, 14.00),
        (2013, 14.00, 730.00),
        (2014, 730.00, 320.00),
        (2015, 320.00, 431.00),
        (2016, 431.00, 964.00),
        (2017, 964.00, 14156.00),
        (2018, 14156.00, 3743.00),
        (2019, 3743.00, 7194.00),
        (2020, 7194.00, 29002.00),
        (2021, 29002.00, 46306.00),
        (2022, 46306.00, 16547.00),
        (2023, 16547.00, 42265.00),
        (2024, 42265.00, 93429.00),
        (2025, 93429.00, 87509.00),
    ]
    rows_data, labels, latest_d, latest_c = _annual_rows_since_2026(
        repo, cache, "BTC-USD", 819961031, hist, crypto=True)

    csv_rows = []
    cell_rows = []
    for yr, s, e in rows_data:
        pct = (e / s - 1.0) * 100.0
        csv_rows.append((yr, round(s, 2), round(e, 2), round(pct, 2)))
        fmt_p = lambda p: f"${p:,.1f}" if p < 1 else f"${p:,.0f}"
        sign = "+" if pct >= 0 else ""
        year_label = labels[yr]
        cell_rows.append([year_label, fmt_p(s), fmt_p(e), f"{sign}{pct:,.0f}%"])

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "819961031.csv"),
        ["year", "year_start_usd", "year_end_usd", "pct_change"],
        csv_rows,
    )

    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "819961031.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "819961031.jpg")
    _render_btc_returns_by_year(
        out_png=full_png,
        title="Bitcoin Returns By Year",
        col_labels=["Year", "Year Start", "Year End", "% Change"],
        cell_rows=cell_rows,
    )
    build_thumbnail(full_png, thumb_jpg)
    latest_pct = csv_rows[-1][3]
    return {"key": "bot3/819961031", "latest": latest_d, "val": f"{labels[rows_data[-1][0]]} {latest_pct:+.1f}% (${latest_c:,.0f})", "rows": len(csv_rows)}


# ---------------------------------------------------------------------------
# 2. bot3/797114604 — NASDAQ Returns by Year (table PNG)
# ---------------------------------------------------------------------------
def run_bot3_797114604(repo: str, cache: dict) -> dict:
    hist = [
        (2011, 2653.0, 2605.0),
        (2012, 2605.0, 3020.0),
        (2013, 3020.0, 4177.0),
        (2014, 4177.0, 4736.0),
        (2015, 4736.0, 5007.0),
        (2016, 5007.0, 5383.0),
        (2017, 5383.0, 6903.0),
        (2018, 6903.0, 6635.0),
        (2019, 6635.0, 8973.0),
        (2020, 8973.0, 12888.0),
        (2021, 12888.0, 15645.0),
        (2022, 15645.0, 10466.0),
        (2023, 10466.0, 15011.0),
        (2024, 15011.0, 19311.0),
        (2025, 19311.0, 23242.0),
    ]
    rows_data, labels, latest_d, latest_c = _annual_rows_since_2026(
        repo, cache, "^IXIC", 797114604, hist)

    csv_rows = []
    cell_rows = []
    for yr, s, e in rows_data:
        pct = (e / s - 1.0) * 100.0
        csv_rows.append((yr, round(s, 2), round(e, 2), round(pct, 2)))
        sign = "+" if pct >= 0 else ""
        cell_rows.append([str(yr), f"{s:,.0f}", f"{e:,.0f}", f"{sign}{pct:,.0f}%"])

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "797114604.csv"),
        ["year", "year_start", "year_end", "pct_change"],
        csv_rows,
    )

    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "797114604.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "797114604.jpg")
    _render_centered_table_png(
        out_png=full_png,
        title="NASDAQ Returns By Year",
        col_labels=["Year", "Year Start", "Year End", "% Change"],
        cell_rows=cell_rows,
        source_line=f"{labels[rows_data[-1][0]]} through {latest_d}. @thepowerfulHRV",
        col_widths=[0.18, 0.28, 0.28, 0.26],
        header_bg="#0B3B66",
        color_pct_col=3,
        figsize=(10.5, 11.2 + 0.6 * max(0, len(cell_rows) - 16)),
        fontsize=15,
    )
    build_thumbnail(full_png, thumb_jpg)
    latest_pct = csv_rows[-1][3]
    return {"key": "bot3/797114604", "latest": latest_d, "val": f"{labels[rows_data[-1][0]]} {latest_pct:+.1f}% ({latest_c:,.0f})", "rows": len(csv_rows)}


# ---------------------------------------------------------------------------
# 3. bot3/133433935 — 10 Year comparisons (table PNG, 18 Yahoo Finance assets)
# ---------------------------------------------------------------------------
def _render_ten_year_cagr_png(out_png: str, rows: Sequence[Tuple], title: str) -> None:
    from matplotlib import font_manager
    from matplotlib.patches import Rectangle

    available = {f.name for f in font_manager.fontManager.ttflist}
    family = "Liberation Sans" if "Liberation Sans" in available else "DejaVu Sans"
    navy, orange = "#0B1F3A", "#F7931A"
    text, grid = "#111827", "#D1D5DB"
    green, red = "#16A34A", "#DC2626"

    width = 8.4
    top_margin, title_space = 0.35, 0.70
    header_h, row_h = 0.57, 0.49
    bottom_margin = 0.39
    table_h = header_h + len(rows) * row_h
    height = top_margin + title_space + table_h + bottom_margin

    with plt.rc_context({"font.family": family}):
        fig = plt.figure(figsize=(width, height), dpi=160, facecolor="#FFFFFF")
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(0, width)
        ax.set_ylim(height, 0)
        ax.axis("off")

        left, right = 0.40, width - 0.40
        split = left + (right - left) * 0.59
        pad = 0.14
        top = top_margin + title_space
        bottom = top + table_h

        ax.text(left, top - 0.22, title, fontsize=25, fontweight="bold", color=navy, ha="left", va="bottom")
        ax.add_patch(Rectangle((left, top), right-left, header_h, facecolor=navy, edgecolor="none"))
        mid = top + header_h / 2
        ax.text(left+pad, mid, "Entity/Asset", fontsize=19, fontweight="bold", color="#FFFFFF", ha="left", va="center")
        ax.text(right-pad, mid, "10-Year CAGR", fontsize=19, fontweight="bold", color="#FFFFFF", ha="right", va="center")

        for i, row in enumerate(rows):
            label, cagr = row[0], row[7]
            y = top + header_h + i * row_h
            ax.add_patch(Rectangle((left, y), right-left, row_h, facecolor="#FFFFFF", edgecolor=grid, linewidth=0.8))
            ax.plot([split, split], [y, y+row_h], color=grid, linewidth=0.8)
            ax.text(left+pad, y+row_h/2, label, fontsize=19, color=text, ha="left", va="center")
            displayed = float(f"{cagr:.1f}")
            if displayed == 0:
                value, color = "+0.0%", green
            elif displayed > 0:
                value, color = f"+{displayed:,.1f}%", green
            else:
                value, color = f"{displayed:,.1f}%", red
            ax.text(right-pad, y+row_h/2, value, fontsize=19, fontweight="bold", color=color, ha="right", va="center")

        ax.plot([left, right], [top+header_h, top+header_h], color=orange, linewidth=2.4, solid_capstyle="butt", zorder=5)
        os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
        fig.savefig(out_png, dpi=160, facecolor="#FFFFFF")
        plt.close(fig)


def run_bot3_133433935(repo: str, cache: dict) -> dict:
    assets = [
        ("NVIDIA", "NVDA"),
        ("Bitcoin", "BTC-USD"),
        ("AMD", "AMD"),
        ("Comfort Systems", "FIX"),
        ("Micron", "MU"),
        ("Celsius", "CELH"),
        ("Arista Networks", "ANET"),
        ("Lam Research", "LRCX"),
        ("Seagate", "STX"),
        ("Tesla", "TSLA"),
        ("Broadcom", "AVGO"),
        ("Axon Enterprise", "AXON"),
        ("Apple", "AAPL"),
        ("Sterling Infrastructure", "STRL"),
        ("Natera", "NTRA"),
        ("FTAI Aviation", "FTAI"),
        ("S&P 500", "^GSPC"),
        ("Gold", "GC=F"),
    ]
    from zoneinfo import ZoneInfo

    now_utc = dt.datetime.now(dt.timezone.utc)
    now_et = now_utc.astimezone(ZoneInfo("America/New_York"))
    today = now_et.date()

    computed = []
    latest_dates = []
    for label, sym in assets:
        intraday = sym in ("BTC-USD", "GC=F")
        live_meta: dict = {}
        if intraday:
            series = dict(_fetch_yahoo_period(sym, start_year=today.year - 11, live_meta=live_meta))
            # Bitcoin and gold use the latest available price as of today's ET date.
            cutoff = today
        else:
            series = _fetch_yahoo_period(sym, start_year=today.year - 11)
            # US stocks close at 16:00 ET (allow 15 minutes).
            closed = (now_et.hour, now_et.minute) >= (16, 15)
            cutoff = today if closed else today - dt.timedelta(days=1)
        ds = sorted(
            d for d, rec in series.items()
            if d <= cutoff.isoformat() and math.isfinite(rec["c"]) and rec["c"] > 0
        )
        if not ds:
            raise RuntimeError(f"No {'intraday prices' if intraday else 'completed closes'} for {sym}")
        d_now = ds[-1]
        if intraday:
            quote = live_meta.get("price")
            quote_time = live_meta.get("time")
            live_price = None
            if quote is not None and quote_time is not None:
                candidate = float(quote)
                quote_date = dt.datetime.fromtimestamp(float(quote_time), tz=ZoneInfo("America/New_York")).date()
                if math.isfinite(candidate) and candidate > 0:
                    # Bitcoin's UTC candle rolls over at 19:00/20:00 ET; keep the ET date.
                    if quote_date == today:
                        live_price = candidate
            if live_price is None and sym == "BTC-USD":
                # Fall back to the newest Bitcoin daily candle through the current UTC day.
                btc_days = sorted(
                    d for d, rec in series.items()
                    if d <= now_utc.date().isoformat() and math.isfinite(rec["c"]) and rec["c"] > 0
                )
                if btc_days and btc_days[-1] >= today.isoformat():
                    live_price = float(series[btc_days[-1]]["c"])
            if live_price is not None:
                d_now = today.isoformat()
                series[d_now] = {**series.get(d_now, {}), "c": live_price}
                ds = sorted(set(ds + [d_now]))
        latest_dates.append(d_now)
        end = dt.date.fromisoformat(d_now)
        try:
            target_10y = end.replace(year=end.year - 10).isoformat()
        except ValueError:  # February 29, ten years earlier was not a leap year
            target_10y = end.replace(year=end.year - 10, day=28).isoformat()
        # Nearest trading day on or before target_10y
        prior = [d for d in ds if d <= target_10y]
        if not prior:
            raise RuntimeError(f"No 10-year starting close for {sym}")
        d_10y = prior[-1]
        p_10y = series[d_10y]["c"]
        p_now = series[d_now]["c"]
        yrs = max((dt.date.fromisoformat(d_now) - dt.date.fromisoformat(d_10y)).days / 365.25, 1.0)
        tot_ret = (p_now / p_10y - 1.0) * 100.0
        cagr = ((p_now / p_10y) ** (1.0 / yrs) - 1.0) * 100.0
        computed.append((label, sym, d_10y, p_10y, d_now, p_now, tot_ret, cagr))

    computed.sort(key=lambda x: x[7], reverse=True)
    as_of = max(latest_dates)

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "133433935.csv"),
        ["entity", "ticker", "date_10y_ago", "price_10y_ago", "date_latest", "price_latest", "return_10y_pct", "cagr_10y_pct"],
        [(a, b, c, round(d, 4), e, round(f, 4), round(g, 2), round(h, 2)) for a, b, c, d, e, f, g, h in computed],
    )

    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "133433935.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "133433935.jpg")
    _render_ten_year_cagr_png(
        out_png=full_png,
        rows=computed,
        title="10-Year Compound Annual Growth Rate",
    )
    build_thumbnail(full_png, thumb_jpg)
    top = computed[0]
    btc_row = next((row for row in computed if row[1] == "BTC-USD"), top)
    return {"key": "bot3/133433935", "latest": as_of, "val": f"#1 {top[0]} {top[7]:.1f}% | BTC {btc_row[7]:.1f}%", "rows": len(computed)}


# ---------------------------------------------------------------------------
# 4. bot3/161117315 — BTC Market Cap (billions)
# ---------------------------------------------------------------------------
def run_bot3_161117315(repo: str, cache: dict) -> dict:
    hist_path = os.path.join(repo, "data", "charts", "bot3", "161117315_history.csv")
    by_date: Dict[str, float] = {}
    with open(hist_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            by_date[row["date"]] = float(row["market_cap_b"])

    # Anchor circulating supply on 2026-12-16 (20,107,324 BTC) + 450 BTC/day post-4th-halving issuance
    anchor_date = dt.date(2026, 12, 16)
    anchor_supply = 20_107_324.0
    btc = _get_yahoo(cache, "BTC-USD", "1y")
    for d, rec in sorted(btc.items()):
        if d > "2026-12-16":
            delta_days = (dt.date.fromisoformat(d) - anchor_date).days
            supply = anchor_supply + 450.0 * delta_days
            by_date[d] = round(rec["c"] * supply / 1e9, 4)

    rows = sorted(by_date.items())
    dates = [r[0] for r in rows]
    vals = [r[1] for r in rows]

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "161117315.csv"),
        ["date", "market_cap_billions_usd"],
        rows,
    )

    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "161117315.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "161117315.jpg")
    title = "Bitcoin market cap (billions)"
    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="Market Cap ($ Billions)",
        series=[
            LineSeries(
                name="Market Cap",
                dates=dates,
                values=vals,
                color="#F7931A",
                end_label_fmt=lambda v: f"${v:,.0f}B",
                linewidth=2.4,
            )
        ],
        source_line=f"Source: Yahoo Finance (BTC-USD) & Bitcoin issuance schedule. Latest {dates[-1]}: ${vals[-1]:,.1f}B",
        y_tick_formatter=lambda v, _: f"${v:,.0f}B",
        y_min=0.0,
    )
    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo,
        book="bot3",
        gid=161117315,
        n=1,
        chart_id=427434289,
        title=title,
        tab="BTC Market Cap",
        workbook="My Bot's Sheets",
        source="Yahoo Finance (BTC-USD) & Bitcoin issuance schedule",
        categories=dates,
        y_title="Market Cap ($ Billions)",
        y_format="number",
        series_list=[{"name": "Market Cap", "type": "line", "axis": "left", "color": "#F7931A", "data": vals, "labels": False, "smooth": False, "step": False}],
        chart_type="line",
        y_min=0,
    )
    return {"key": "bot3/161117315", "latest": dates[-1], "val": f"${vals[-1]:,.1f}B", "rows": len(rows)}


def _place_btc_cycle_callout(fig, ax, day: int, val: float):
    """Place the current-value callout in the nearest clear area beside or above its endpoint."""
    import numpy as np

    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    text = f"Current: {val:.1f}% (Day {day})"
    scale = fig.dpi / 72.0
    probe = ax.text(0, 0, text, fontsize=15, fontweight="bold")
    tb = probe.get_window_extent(renderer)
    probe.remove()
    w, h = tb.width, tb.height

    fw, fh = fig.canvas.get_width_height()
    mask = np.zeros((int(fh) + 1, int(fw) + 1), dtype=np.int32)
    for line in ax.lines:
        if line.get_transform() is not ax.transData:
            continue
        pts = ax.transData.transform(np.column_stack((line.get_xdata(), line.get_ydata())).astype(float))
        if len(pts) == 0:
            continue
        samples = [pts[:1]]
        if len(pts) > 1:
            start, end = pts[:-1], pts[1:]
            counts = np.maximum(1, np.ceil(np.hypot(*(end - start).T) / 2.0).astype(int))
            idx = np.repeat(np.arange(len(counts)), counts)
            offsets = np.arange(counts.sum()) - np.repeat(np.cumsum(counts) - counts, counts)
            samples.append(start[idx] + (end[idx] - start[idx]) * (offsets / counts[idx])[:, None])
        samples.append(pts[-1:])
        p = np.concatenate(samples)
        p = p[np.isfinite(p).all(axis=1)]
        if len(p):
            xs = np.clip(np.rint(p[:, 0]).astype(int), 0, fw)
            ys = np.clip(np.rint(p[:, 1]).astype(int), 0, fh)
            mask[ys, xs] = 1

    # Keep the callout below the dashed peak line as well.
    zero_y = ax.transData.transform((0, 0))[1]
    bounds = ax.get_window_extent(renderer)
    integral = np.pad(mask, ((1, 0), (1, 0))).cumsum(axis=0).cumsum(axis=1)

    def hits(x0, y0, x1, y1):
        ix0, iy0 = max(0, int(math.floor(x0))), max(0, int(math.floor(y0)))
        ix1, iy1 = min(int(fw) + 1, int(math.ceil(x1)) + 1), min(int(fh) + 1, int(math.ceil(y1)) + 1)
        if ix1 <= ix0 or iy1 <= iy0:
            return 0
        return int(integral[iy1, ix1] - integral[iy0, ix1] - integral[iy1, ix0] + integral[iy0, ix0])

    ex, ey = ax.transData.transform((day, val))
    pad = 7.0 * scale
    best = None
    step = max(4, int(round(4 * scale)))
    xmin, xmax = bounds.x0 + pad, bounds.x1 - w - pad
    ymin, ymax = bounds.y0 + pad, zero_y - h - pad
    for y0 in range(int(math.ceil(ymin)), int(math.floor(ymax)) + 1, step):
        for x0 in range(int(math.ceil(xmin)), int(math.floor(xmax)) + 1, step):
            # Nearest point of the label box to the endpoint.
            nx = min(max(ex, x0), x0 + w)
            ny = min(max(ey, y0), y0 + h)
            dist = math.hypot(nx - ex, ny - ey)
            if dist < 12 * scale:
                continue
            cx, cy = x0 + w / 2.0, y0 + h / 2.0
            center_dist = math.hypot(cx - ex, cy - ey)
            # Prefer the right-hand side and the area above the endpoint.
            penalty = 0.0
            if nx < ex and x0 + w < ex:
                penalty += 100 * scale
            if y0 + h < ey:
                penalty += 120 * scale
            cost = dist + 0.35 * center_dist + penalty
            if best is not None and cost >= best[0]:
                continue
            if hits(x0 - pad, y0 - pad, x0 + w + pad, y0 + h + pad):
                continue
            # Penalize a connecting line that crosses plotted data.
            crossings = 0
            if dist > 28 * scale:
                for t in np.linspace(0.08, 0.92, 40):
                    px, py = ex + (cx - ex) * t, ey + (cy - ey) * t
                    if x0 - pad <= px <= x0 + w + pad and y0 - pad <= py <= y0 + h + pad:
                        continue
                    ix, iy = int(round(px)), int(round(py))
                    if mask[max(0, iy - 3):iy + 4, max(0, ix - 3):ix + 4].any():
                        crossings += 1
                cost += min(crossings, 12) * 12 * scale
            if best is None or cost < best[0]:
                best = (cost, x0, y0, dist)

    if best is None:
        # Extremely dense data should not stop a daily refresh.
        candidates = (
            (hits(x0 - pad, y0 - pad, x0 + w + pad, y0 + h + pad), x0, y0)
            for y0 in range(int(math.ceil(ymin)), int(math.floor(ymax)) + 1, step * 3)
            for x0 in range(int(math.ceil(xmin)), int(math.floor(xmax)) + 1, step * 3)
        )
        _, fx, fy = min(candidates)
        best = (0, fx, fy, 0)
    _, x0, y0, dist = best
    # Anchor at the left-center of the text using pixel offsets from the endpoint.
    offset = ((x0 - ex) / scale, (y0 + h / 2.0 - ey) / scale)
    arrow = None
    if dist > 28 * scale:
        arrow = dict(arrowstyle="-", color="#D97706", linewidth=1.2, shrinkA=5, shrinkB=8,
                     relpos=(0.5, 0.0) if y0 > ey else (0.0, 0.5))
    return ax.annotate(
        text,
        xy=(day, val),
        xytext=offset,
        textcoords="offset points",
        fontsize=15,
        fontweight="bold",
        color="#D97706",
        ha="left",
        va="center",
        arrowprops=arrow,
        zorder=6,
    )


# ---------------------------------------------------------------------------
# 5. bot3/2017072406 — Major Bitcoin Cycles
# ---------------------------------------------------------------------------
def run_bot3_2017072406(repo: str, cache: dict) -> dict:
    hist_path = os.path.join(repo, "data", "charts", "bot3", "2017072406_cycles_history.csv")
    days: List[int] = []
    c1: List[Optional[float]] = []
    c2: List[Optional[float]] = []
    c3: List[Optional[float]] = []
    c4: List[Optional[float]] = []
    with open(hist_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            days.append(int(row["day"]))
            for arr, col in ((c1, "cycle1_pct"), (c2, "cycle2_pct"), (c3, "cycle3_pct"), (c4, "cycle4_pct")):
                arr.append(None if row[col] in ("", "None") else float(row[col]))

    btc = _get_yahoo(cache, "BTC-USD", "2y")
    peak_date = dt.date(2025, 10, 6)
    peak_price = btc["2025-10-06"]["c"]
    latest_d = max(btc)
    max_day = (dt.date.fromisoformat(latest_d) - peak_date).days

    cur: List[Optional[float]] = []
    last_cur_val = 0.0
    last_cur_day = 0
    for d_idx in days:
        if d_idx <= max_day:
            iso = (peak_date + dt.timedelta(days=d_idx)).isoformat()
            if iso in btc:
                dd = round((btc[iso]["c"] / peak_price - 1.0) * 100.0, 4)
                cur.append(dd)
                last_cur_val = dd
                last_cur_day = d_idx
            else:
                cur.append(None)
        else:
            cur.append(None)

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "2017072406.csv"),
        ["day", "cycle1_pct", "cycle2_pct", "cycle3_pct", "cycle4_pct", "current_cycle_pct"],
        zip(days, c1, c2, c3, c4, cur),
    )

    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "2017072406.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "2017072406.jpg")
    title = "Bitcoin Cycle Drawdowns: Peak-to-Trough Recovery Patterns"

    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.edgecolor": "#D1D5DB", "axes.linewidth": 1.0})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")

    specs = [
        ("1st Cycle (6/8/2011 - 2/19/2013)", c1, "#94A3B8", 1.8, 0.75),
        ("2nd Cycle (12/4/2013 - 1/4/2017)", c2, "#60A5FA", 1.8, 0.8),
        ("3rd Cycle (12/16/2017 - 11/30/2020)", c3, "#34D399", 1.8, 0.8),
        ("4th Cycle (11/8/2021 - 3/4/2024)", c4, "#A78BFA", 2.0, 0.85),
        ("Current Cycle (10/6/2025 - Today)", cur, "#F7931A", 3.2, 1.0),
    ]
    for name, vals, color, lw, alpha in specs:
        xs = [d for d, v in zip(days, vals) if v is not None]
        ys = [v for v in vals if v is not None]
        ax.plot(xs, ys, label=name, color=color, linewidth=lw, alpha=alpha, zorder=4 if "Current" in name else 3)

    ax.scatter([last_cur_day], [last_cur_val], color="#F7931A", s=65, zorder=5)

    ax.axhline(0, color="#6B7280", linewidth=1.1, linestyle="--", zorder=2)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color("#9CA3AF")
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.set_title(title, loc="left", fontsize=20, fontweight="bold", color="#111827", pad=20)
    ax.set_xlabel("Days Since Cycle Peak", fontsize=15, color="#374151", labelpad=10)
    ax.set_ylabel("Drawdown from Peak (%)", fontsize=15, color="#374151", labelpad=10)
    ax.set_ylim(-100, 5)
    ax.set_xlim(0, 1180)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.tick_params(axis="both", labelsize=15, colors="#374151")
    # Legend sits outside the plotting area, below the x-axis title.
    handles, _ = ax.get_legend_handles_labels()
    legend_labels = [
        "1st (2011–13)",
        "2nd (2013–17)",
        "3rd (2017–20)",
        "4th (2021–24)",
        "Current (2025–today)",
    ]
    fig.subplots_adjust(left=0.09, right=0.96, top=0.88, bottom=0.16)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    scale = fig.dpi / 72.0
    legend_kw = dict(
        loc="upper center", frameon=False, fontsize=15,
        handlelength=1.4, handletextpad=0.5, columnspacing=1.1,
        borderaxespad=0, borderpad=0,
    )
    legend = fig.legend(handles=handles, labels=legend_labels, ncol=5,
                        bbox_to_anchor=(0.525, 0.0), **legend_kw)
    fig.canvas.draw()
    lbb = legend.get_window_extent(renderer)
    if lbb.width > fig.bbox.width - 40 * scale:
        legend.remove()
        # Arrange three entries on the first row and two on the second.
        order = [0, 3, 1, 4, 2]
        legend = fig.legend(handles=[handles[i] for i in order],
                            labels=[legend_labels[i] for i in order],
                            ncol=3, bbox_to_anchor=(0.525, 0.0), **legend_kw)

    # Preserve the original plot size and add only the space the legend needs.
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    plot_bb = ax.get_window_extent(renderer)
    xaxis_bb = ax.xaxis.get_tightbbox(renderer)
    lbb = legend.get_window_extent(renderer)
    width_in = fig.get_figwidth()
    top_in = 7.2 * (1 - 0.88)
    plot_in = 7.2 * (0.88 - 0.16)
    bottom_in = ((plot_bb.y0 - xaxis_bb.y0) / fig.dpi
                 + 12 / 72.0 + lbb.height / fig.dpi + 16 / 72.0)
    height_in = top_in + plot_in + bottom_in
    fig.set_size_inches(width_in, height_in, forward=True)
    fig.subplots_adjust(left=0.09, right=0.96,
                        top=1 - top_in / height_in,
                        bottom=bottom_in / height_in)
    legend.set_bbox_to_anchor((0.525, (bottom_in - (plot_bb.y0 - xaxis_bb.y0) / fig.dpi - 12 / 72.0) / height_in),
                              transform=fig.transFigure)

    _place_btc_cycle_callout(fig, ax, last_cur_day, last_cur_val)

    fig.savefig(full_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)

    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo,
        book="bot3",
        gid=2017072406,
        n=1,
        chart_id=239998242,
        title=title,
        tab="Major Bitcoin Cycles",
        workbook="My Bot's Sheets",
        source="Yahoo Finance (BTC-USD)",
        categories=[str(d) for d in days],
        y_title="Drawdown (%)",
        y_format="percent",
        series_list=[
            {"name": name, "type": "line", "axis": "left", "color": color, "data": vals, "labels": False, "smooth": False, "step": False}
            for name, vals, color, _, _ in specs
        ],
        chart_type="line",
        y_min=-100,
    )
    return {"key": "bot3/2017072406", "latest": latest_d, "val": f"Day {last_cur_day}: {last_cur_val:.1f}%", "rows": len(days)}


# ---------------------------------------------------------------------------
# 6. bot3/222613956 — A3. Bitcoin Return Data (4 charts)
# ---------------------------------------------------------------------------
def run_bot3_222613956(repo: str, cache: dict) -> dict:
    btc_full = _get_btc_full_series(repo, cache)
    dates = [d for d, _ in btc_full]
    closes = [c for _, c in btc_full]
    close_map = dict(btc_full)
    latest_d, latest_c = dates[-1], closes[-1]

    # Compute 200-week (1400-day) rolling SMA
    ma1400: List[Optional[float]] = []
    running = 0.0
    for i, c in enumerate(closes):
        running += c
        if i >= 1400:
            running -= closes[i - 1400]
            ma1400.append(round(running / 1400.0, 4))
        elif i == 1399:
            ma1400.append(round(running / 1400.0, 4))
        else:
            # Matches sheet: cumulative average before 1400 days
            ma1400.append(round(running / (i + 1), 4))

    # Compute 4Y (1461d) and 5Y (1826d) rolling CAGRs from 2021-11-02 onward
    cagr_dates: List[str] = []
    cagr4: List[Optional[float]] = []
    cagr5: List[Optional[float]] = []
    for d, c in btc_full:
        if d < "2021-11-02":
            continue
        dt_obj = dt.date.fromisoformat(d)
        d4 = (dt_obj - dt.timedelta(days=1461)).isoformat()
        d5 = (dt_obj - dt.timedelta(days=1826)).isoformat()
        cagr_dates.append(d)
        cagr4.append(round(((c / close_map[d4]) ** 0.25 - 1.0) * 100.0, 4) if d4 in close_map else None)
        cagr5.append(round(((c / close_map[d5]) ** 0.20 - 1.0) * 100.0, 4) if d5 in close_map else None)

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "222613956.csv"),
        ["date", "close_usd", "ma_200w_usd"],
        zip(dates, closes, ma1400),
    )

    # Chart 1: Days Bitcoin was between $10-20K ... $100K+
    buckets = [
        ("$10-20K", 10_000, 20_000),
        ("$20-30K", 20_000, 30_000),
        ("$30-40K", 30_000, 40_000),
        ("$40-50K", 40_000, 50_000),
        ("$50-60K", 50_000, 60_000),
        ("$60-70K", 60_000, 70_000),
        ("$70-80K", 70_000, 80_000),
        ("$80-90K", 80_000, 90_000),
        ("$90-100K", 90_000, 100_000),
        ("$100K+", 100_000, 10**12),
    ]
    counts = [sum(1 for c in closes if lo <= c < hi) for _, lo, hi in buckets]
    cur_idx = next((i for i, (_, lo, hi) in enumerate(buckets) if lo <= latest_c < hi), -1)
    other_s = [None if i == cur_idx else cnt for i, cnt in enumerate(counts)]
    cur_s = [cnt if i == cur_idx else None for i, cnt in enumerate(counts)]

    png1 = os.path.join(repo, "static", "sheets", "full", "bot3", "222613956.png")
    thumb1 = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "222613956.jpg")
    t1 = "The number of days Bitcoin was between..."
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    y_pos = list(range(len(buckets)))
    colors = ["#F79319" if i == cur_idx else "#6B7A8E" for i in range(len(buckets))]
    ax.barh(y_pos, counts, color=colors, height=0.68, zorder=3)
    for i, cnt in enumerate(counts):
        ax.text(cnt + 6, i, f"{cnt:,}", va="center", ha="left", fontsize=15, fontweight="bold" if i == cur_idx else "normal", color="#D97706" if i == cur_idx else "#374151")
    ax.set_yticks(y_pos)
    ax.set_yticklabels([b[0] for b in buckets], fontsize=15, color="#111827")
    ax.invert_yaxis()
    ax.set_xlim(0, max(counts) * 1.15)
    ax.set_xlabel("Number of Days", fontsize=15, color="#374151", labelpad=8)
    ax.set_title(t1, loc="left", fontsize=21, fontweight="bold", color="#111827", pad=18)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["bottom"].set_color("#9CA3AF")
    ax.grid(axis="x", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.tick_params(axis="x", labelsize=15, colors="#374151")
    fig.text(0.11, 0.015, f"Source: Yahoo Finance (BTC-USD). Current range highlighted in orange ({latest_d}: ${latest_c:,.0f}).", fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.14, right=0.95, top=0.88, bottom=0.16)
    fig.savefig(png1, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    build_thumbnail(png1, thumb1)

    write_interactive_json(
        repo=repo, book="bot3", gid=222613956, n=1, chart_id=646610522,
        title=t1, tab="A3. Bitcoin Return Data", workbook="My Bot's Sheets",
        source="Yahoo Finance (BTC-USD)", categories=[b[0] for b in buckets],
        y_title="Days", y_format="number",
        series_list=[
            {"name": "Other ranges", "type": "bar", "axis": "left", "color": "#6B7A8E", "data": other_s, "labels": False, "smooth": False, "step": False},
            {"name": "Current range", "type": "bar", "axis": "left", "color": "#F79319", "data": cur_s, "labels": False, "smooth": False, "step": False},
        ],
        chart_type="bar", y_min=0,
    )

    # Chart 2: Bitcoin vs 200-Week Moving Average (log scale)
    png2 = os.path.join(repo, "static", "sheets", "full", "bot3", "222613956_2.png")
    t2 = "Bitcoin vs 200-Week Moving Average"
    xs2 = [dt.datetime.strptime(d, "%Y-%m-%d") for d in dates]
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.plot(xs2, closes, color="#F7931A", linewidth=2.0, label="BTC Close", zorder=3)
    ax.plot(xs2, ma1400, color="#1D4ED8", linewidth=2.5, label="200-Week MA", zorder=4)
    ax.set_yscale("log")
    ax.scatter([xs2[-1], xs2[-1]], [closes[-1], ma1400[-1]], color=["#F7931A", "#1D4ED8"], s=50, zorder=5)
    ax.annotate(f"BTC ${closes[-1]:,.0f}", xy=(xs2[-1], closes[-1]), xytext=(10, -4), textcoords="offset points", fontsize=15, fontweight="bold", color="#D97706", va="center")
    ax.annotate(f"200W MA ${ma1400[-1]:,.0f}", xy=(xs2[-1], ma1400[-1]), xytext=(10, 6), textcoords="offset points", fontsize=15, fontweight="bold", color="#1D4ED8", va="center")
    ax.set_title(t2, loc="left", fontsize=21, fontweight="bold", color="#111827", pad=18)
    ax.set_ylabel("Price (USD, log scale)", fontsize=15, color="#374151", labelpad=10)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"${v:,.0f}" if v >= 1 else f"${v:.2f}"))
    ax.xaxis.set_major_locator(mdates.YearLocator(2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.set_xlim(xs2[0], xs2[-1] + dt.timedelta(days=1500))
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.tick_params(axis="both", labelsize=15, colors="#374151")
    fig.text(0.11, 0.015, f"Source: Yahoo Finance (BTC-USD). Latest {latest_d}: BTC ${latest_c:,.0f} vs 200W MA ${ma1400[-1]:,.0f}.", fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.145, right=0.96, top=0.88, bottom=0.13)
    fig.savefig(png2, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)

    write_interactive_json(
        repo=repo, book="bot3", gid=222613956, n=2, chart_id=808977701,
        title=t2, tab="A3. Bitcoin Return Data", workbook="My Bot's Sheets",
        source="Yahoo Finance (BTC-USD)", categories=dates,
        y_title="Price (USD)", y_format="currency",
        series_list=[
            {"name": "Close", "type": "line", "axis": "left", "color": "#F7931A", "data": closes, "labels": False, "smooth": False, "step": False},
            {"name": "200 Week Moving Average", "type": "line", "axis": "left", "color": "#1D4ED8", "data": ma1400, "labels": False, "smooth": False, "step": False},
        ],
        chart_type="line", y_min=None, y_log=True,
    )

    # Chart 3: Rolling 4-Year CAGR
    png3 = os.path.join(repo, "static", "sheets", "full", "bot3", "222613956_3.png")
    t3 = "Bitcoin: Rolling 4-Year compound annual growth rate (CAGR)"
    render_minimalist_line_chart(
        out_png=png3, title=t3, y_title="4-Year CAGR (%)",
        series=[LineSeries(name="4-Year CAGR", dates=cagr_dates, values=cagr4, color="#F7931A", end_label_fmt=lambda v: f"{v:.1f}%", linewidth=2.6)],
        source_line="",
        y_tick_formatter=lambda v, _: f"{v:.0f}%", y_min=None, hline=0.0,
        trim_footer=True,
    )
    write_interactive_json(
        repo=repo, book="bot3", gid=222613956, n=3, chart_id=1609380048,
        title=t3, tab="A3. Bitcoin Return Data", workbook="My Bot's Sheets",
        source="Yahoo Finance (BTC-USD)", categories=cagr_dates,
        y_title="4-Year CAGR (%)", y_format="percent",
        series_list=[{"name": "4-Year CAGR", "type": "line", "axis": "left", "color": "#F7931A", "data": cagr4, "labels": False, "smooth": False, "step": False}],
        chart_type="line", y_min=None,
    )

    # Chart 4: Rolling 5-Year CAGR
    png4 = os.path.join(repo, "static", "sheets", "full", "bot3", "222613956_4.png")
    t4 = "Bitcoin: Rolling 5-Year compound annual growth rate (CAGR)"
    render_minimalist_line_chart(
        out_png=png4, title=t4, y_title="5-Year CAGR (%)",
        series=[LineSeries(name="5-Year CAGR", dates=cagr_dates, values=cagr5, color="#8B5CF6", end_label_fmt=lambda v: f"{v:.1f}%", linewidth=2.6)],
        source_line=f"Source: Yahoo Finance (BTC-USD). Latest {latest_d}: {cagr5[-1]:.1f}%",
        y_tick_formatter=lambda v, _: f"{v:.0f}%", y_min=None, hline=0.0,
    )
    write_interactive_json(
        repo=repo, book="bot3", gid=222613956, n=4, chart_id=2019815868,
        title=t4, tab="A3. Bitcoin Return Data", workbook="My Bot's Sheets",
        source="Yahoo Finance (BTC-USD)", categories=cagr_dates,
        y_title="5-Year CAGR (%)", y_format="percent",
        series_list=[{"name": "5-Year CAGR", "type": "line", "axis": "left", "color": "#8B5CF6", "data": cagr5, "labels": False, "smooth": False, "step": False}],
        chart_type="line", y_min=None,
    )

    return {"key": "bot3/222613956", "latest": latest_d, "val": f"200W MA ${ma1400[-1]:,.0f} | 4Y {cagr4[-1]:.1f}% | 5Y {cagr5[-1]:.1f}%", "rows": len(dates)}


# ---------------------------------------------------------------------------
# 7. bot3/1099402183 — Power Law (3 charts + 10Y Return Table PNG _9)
# ---------------------------------------------------------------------------
def _power_law_price(d: dt.date) -> float:
    days = (d - dt.date(2009, 1, 4)).days
    return (10.0 ** -1.779) * ((days / 365.25) ** 5.566)


def run_bot3_1099402183(repo: str, cache: dict) -> dict:
    btc_full = _get_btc_full_series(repo, cache)
    dates = [d for d, _ in btc_full]
    closes = [c for _, c in btc_full]
    latest_d, latest_c = dates[-1], closes[-1]

    days_list = [(dt.date.fromisoformat(d) - dt.date(2009, 1, 4)).days for d in dates]
    trend = [round(_power_law_price(dt.date.fromisoformat(d)), 4) for d in dates]
    lower = [round(t * 0.5, 4) for t in trend]
    upper = [round(t * 3.0, 4) for t in trend]
    dev = [round((c / t - 1.0) * 100.0, 4) for c, t in zip(closes, trend)]

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "1099402183.csv"),
        ["date", "days_since_genesis", "btc_usd", "power_law_usd", "lower_05x_usd", "upper_3x_usd", "deviation_pct"],
        zip(dates, days_list, closes, trend, lower, upper, dev),
    )

    # Chart 1: Log-Log Power Law (Days vs Price)
    png1 = os.path.join(repo, "static", "sheets", "full", "bot3", "1099402183.png")
    thumb1 = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "1099402183.jpg")
    t1 = "Bitcoin Power Law"
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.plot(days_list, upper, color="#EF4444", linewidth=1.6, linestyle="--", label="Upper Band (3x)")
    ax.plot(days_list, trend, color="#2563EB", linewidth=2.4, label="Power Law Trend")
    ax.plot(days_list, lower, color="#16A34A", linewidth=1.6, linestyle="--", label="Lower Band (0.5x)")
    ax.plot(days_list, closes, color="#F7931A", linewidth=1.8, label="Bitcoin", zorder=4)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_title(t1, loc="left", fontsize=21, fontweight="bold", color="#111827", pad=18)
    ax.set_xlabel("Days Since Genesis (log scale)", fontsize=15, color="#374151", labelpad=8)
    ax.set_ylabel("Price (USD, log scale)", fontsize=15, color="#374151", labelpad=10)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"${v:,.0f}" if v >= 1 else f"${v:.2f}"))
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(True, which="major", color="#E5E7EB", linewidth=1.0)
    ax.tick_params(axis="both", labelsize=15, colors="#374151")
    ax.legend(loc="upper left", frameon=True, facecolor="#FFFFFF", edgecolor="#E5E7EB", fontsize=15)
    fig.text(0.11, 0.015, f"Source: Yahoo Finance (BTC-USD). Trend = 10^(-1.779)*(Days/365.25)^5.566. Latest {latest_d}: ${latest_c:,.0f} vs ${trend[-1]:,.0f}", fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.11, right=0.96, top=0.88, bottom=0.15)
    fig.savefig(png1, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    build_thumbnail(png1, thumb1)

    write_interactive_json(
        repo=repo, book="bot3", gid=1099402183, n=1, chart_id=782992447,
        title=t1, tab="Power Law", workbook="My Bot's Sheets",
        source="Yahoo Finance (BTC-USD) & Power Law formula",
        categories=[str(d) for d in days_list], y_title="Price (USD)", y_format="currency",
        series_list=[
            {"name": "Bitcoin", "type": "line", "axis": "left", "color": "#F7931A", "data": closes, "labels": False, "smooth": False, "step": False},
            {"name": "Power Law = 10^(-1.779)*(Days/365.25)^5.566", "type": "line", "axis": "left", "color": "#2563EB", "data": trend, "labels": False, "smooth": False, "step": False},
            {"name": "Lower Band (0.5x)", "type": "line", "axis": "left", "color": "#16A34A", "data": lower, "labels": False, "smooth": False, "step": False},
            {"name": "Upper Band (3x)", "type": "line", "axis": "left", "color": "#EF4444", "data": upper, "labels": False, "smooth": False, "step": False},
        ],
        chart_type="line", y_min=None, y_log=True,
    )

    # Chart 2: 10-Year Power Law (2016-11-02 onward, log y)
    i10 = next(i for i, d in enumerate(dates) if d >= "2016-11-02")
    d10, c10, tr10, lo10, up10 = dates[i10:], closes[i10:], trend[i10:], lower[i10:], upper[i10:]
    png2 = os.path.join(repo, "static", "sheets", "full", "bot3", "1099402183_2.png")
    t2 = "Bitcoin power law"
    xs10 = [dt.datetime.strptime(d, "%Y-%m-%d") for d in d10]
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.plot(xs10, up10, color="#EF4444", linewidth=1.6, linestyle="--", label="Upper (3x)")
    ax.plot(xs10, tr10, color="#2563EB", linewidth=2.4, label="Power Law")
    ax.plot(xs10, lo10, color="#16A34A", linewidth=1.6, linestyle="--", label="Lower (0.5x)")
    ax.plot(xs10, c10, color="#F7931A", linewidth=2.0, label="Bitcoin", zorder=4)
    ax.set_yscale("log")
    end_labels = []
    end_labels.append((c10[-1], ax.annotate(f"BTC ${c10[-1]:,.0f}", xy=(xs10[-1], c10[-1]), xytext=(8, 0), textcoords="offset points", fontsize=15, fontweight="bold", color="#D97706", va="center")))
    end_labels.append((tr10[-1], ax.annotate(f"Trend ${tr10[-1]:,.0f}", xy=(xs10[-1], tr10[-1]), xytext=(8, 0), textcoords="offset points", fontsize=15, fontweight="bold", color="#2563EB", va="center")))
    end_labels.append((up10[-1], ax.annotate(f"Upper band ${up10[-1]:,.0f}", xy=(xs10[-1], up10[-1]), xytext=(8, 0), textcoords="offset points", fontsize=15, fontweight="bold", color="#EF4444", va="center")))
    end_labels.append((lo10[-1], ax.annotate(f"Lower band ${lo10[-1]:,.0f}", xy=(xs10[-1], lo10[-1]), xytext=(8, 0), textcoords="offset points", fontsize=15, fontweight="bold", color="#16A34A", va="center")))
    ax.set_title(t2, loc="left", fontsize=21, fontweight="bold", color="#111827", pad=18)
    ax.set_ylabel("Price (USD, log scale)", fontsize=15, color="#374151", labelpad=10)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"${v:,.0f}"))
    ax.xaxis.set_major_locator(mdates.YearLocator(2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.set_xlim(xs10[0], xs10[-1] + dt.timedelta(days=620))
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0)
    ax.tick_params(axis="both", labelsize=15, colors="#374151")
    fig.text(0.11, 0.015, f"Source: Yahoo Finance (BTC-USD). Latest {latest_d}: BTC ${latest_c:,.0f} ({dev[-1]:+.1f}% vs trend)", fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.145, right=0.96, top=0.88, bottom=0.13)
    # Leave enough room for the longest end label and separate nearby labels.
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    end_x = ax.transData.transform((mdates.date2num(xs10[-1]), c10[-1]))[0]
    boxes = [label.get_window_extent(renderer) for _, label in end_labels]
    edge = fig.bbox.width - 16 * fig.dpi / 100.0
    overflow = max(box.x1 for box in boxes) - edge
    if overflow > 0:
        target_x = end_x - overflow - 8 * fig.dpi / 100.0
        fraction = (target_x - ax.bbox.x0) / ax.bbox.width
        span = (xs10[-1] - xs10[0]).total_seconds() / 86400.0
        ax.set_xlim(xs10[0], xs10[0] + dt.timedelta(days=span / fraction))
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()

    ordered = sorted(end_labels, key=lambda item: item[0], reverse=True)
    gap = max(label.get_window_extent(renderer).height for _, label in ordered) + 5 * fig.dpi / 72.0
    clusters = []
    for i, (value, label) in enumerate(ordered):
        y = ax.transData.transform((mdates.date2num(xs10[-1]), value))[1]
        clusters.append({"indices": [i], "total": y + i * gap})
        while len(clusters) > 1:
            prev, cur = clusters[-2], clusters[-1]
            if prev["total"] / len(prev["indices"]) >= cur["total"] / len(cur["indices"]):
                break
            clusters.pop()
            prev["indices"].extend(cur["indices"])
            prev["total"] += cur["total"]
    for cluster in clusters:
        adjusted = cluster["total"] / len(cluster["indices"])
        for i in cluster["indices"]:
            value, label = ordered[i]
            y = ax.transData.transform((mdates.date2num(xs10[-1]), value))[1]
            shift = adjusted - i * gap - y
            if abs(shift) > 0.01:
                label.xyann = (8, shift * 72.0 / fig.dpi)
    fig.savefig(png2, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)

    write_interactive_json(
        repo=repo, book="bot3", gid=1099402183, n=2, chart_id=943696227,
        title=t2, tab="Power Law", workbook="My Bot's Sheets",
        source="Yahoo Finance (BTC-USD) & Power Law formula",
        categories=d10, y_title="Price (USD)", y_format="currency",
        series_list=[
            {"name": "Bitcoin", "type": "line", "axis": "left", "color": "#F7931A", "data": c10, "labels": False, "smooth": False, "step": False},
            {"name": "Power Law = 10^(-1.779)*(Days/365.25)^5.566", "type": "line", "axis": "left", "color": "#2563EB", "data": tr10, "labels": False, "smooth": False, "step": False},
            {"name": "Lower Band (0.5x)", "type": "line", "axis": "left", "color": "#16A34A", "data": lo10, "labels": False, "smooth": False, "step": False},
            {"name": "Upper Band (3x)", "type": "line", "axis": "left", "color": "#EF4444", "data": up10, "labels": False, "smooth": False, "step": False},
        ],
        chart_type="line", y_min=None, y_log=True,
    )

    # Chart 3: Deviation from Power Law Trend (2011-11-02 onward)
    idv = next(i for i, d in enumerate(dates) if d >= "2011-11-02")
    ddv, vdv = dates[idv:], dev[idv:]
    png3 = os.path.join(repo, "static", "sheets", "full", "bot3", "1099402183_3.png")
    t3 = "Bitcoin Deviation from Power Law Trend"
    xs3 = [dt.datetime.strptime(d, "%Y-%m-%d") for d in ddv]
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.fill_between(xs3, vdv, 0, where=[v >= 0 for v in vdv], interpolate=True, color="#16A34A", alpha=0.35)
    ax.fill_between(xs3, vdv, 0, where=[v < 0 for v in vdv], interpolate=True, color="#DC2626", alpha=0.35)
    ax.plot(xs3, vdv, color="#1F2937", linewidth=1.3)
    ax.axhline(0, color="#4B5563", linewidth=1.2, linestyle="--")
    ax.scatter([xs3[-1]], [vdv[-1]], color="#DC2626" if vdv[-1] < 0 else "#16A34A", s=55, zorder=5)
    ax.annotate(f"{vdv[-1]:+.1f}%", xy=(xs3[-1], vdv[-1]), xytext=(8, 0), textcoords="offset points", fontsize=15, fontweight="bold", color="#DC2626" if vdv[-1] < 0 else "#16A34A", va="center")
    ax.set_title(t3, loc="left", fontsize=21, fontweight="bold", color="#111827", pad=18)
    ax.set_ylabel("Deviation from Trend (%)", fontsize=15, color="#374151", labelpad=10)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}%"))
    ax.xaxis.set_major_locator(mdates.YearLocator(2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.set_xlim(xs3[0], xs3[-1] + dt.timedelta(days=520))
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0)
    ax.tick_params(axis="both", labelsize=15, colors="#374151")
    fig.text(0.11, 0.015, f"Source: Yahoo Finance (BTC-USD). Latest {latest_d}: {vdv[-1]:+.1f}% vs Power Law trend.", fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.11, right=0.95, top=0.88, bottom=0.13)
    fig.savefig(png3, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)

    write_interactive_json(
        repo=repo, book="bot3", gid=1099402183, n=3, chart_id=191768810,
        title=t3, tab="Power Law", workbook="My Bot's Sheets",
        source="Yahoo Finance (BTC-USD) & Power Law formula",
        categories=ddv, y_title="Deviation (%)", y_format="percent",
        series_list=[
            {"name": "Deviation from power law", "type": "area", "axis": "left", "color": "#16A34A", "data": [v if v >= 0 else 0.0 for v in vdv], "labels": False, "smooth": False, "step": False},
            {"name": "Below trend", "type": "area", "axis": "left", "color": "#EA4335", "data": [v if v < 0 else 0.0 for v in vdv], "labels": False, "smooth": False, "step": False},
        ],
        chart_type="area", y_min=-100,
    )

    # Chart 9: "Bitcoin Return to Power-Law Trend" 10-year projection table PNG
    png9 = os.path.join(repo, "static", "sheets", "full", "bot3", "1099402183_9.png")
    base_d = dt.date.fromisoformat(latest_d)
    tbl_rows = []
    for yr in range(1, 11):
        fut_d = dt.date(base_d.year + yr, base_d.month, min(base_d.day, 28))
        pl_p = _power_law_price(fut_d)
        cagr = ((pl_p / latest_c) ** (1.0 / yr) - 1.0) * 100.0
        tot = (pl_p / latest_c - 1.0) * 100.0
        tbl_rows.append([str(yr), fut_d.strftime("%b-%Y"), f"${pl_p:,.0f}", f"{cagr:.0f}%", f"{tot:,.0f}%"])

    _render_centered_table_png(
        out_png=png9,
        title="Bitcoin Return to Power-Law Trend",
        col_labels=["Year", "Date", "Power Law", "CAGR", "Total Return"],
        cell_rows=tbl_rows,
        source_line=f"Source: Yahoo Finance (BTC-USD ${latest_c:,.0f} on {latest_d}). @thepowerfulHRV",
        col_widths=[0.13, 0.22, 0.24, 0.18, 0.23],
        header_bg="#4B5563",
        stripe_bg="#F9FAFB",
        figsize=(10.5, 9.2),
        fontsize=15,
    )

    return {"key": "bot3/1099402183", "latest": latest_d, "val": f"BTC ${latest_c:,.0f} vs Trend ${trend[-1]:,.0f} ({dev[-1]:+.1f}%)", "rows": len(dates)}


# ---------------------------------------------------------------------------
# 8. bot3/247561209 — SATA Volume Over 100
# ---------------------------------------------------------------------------
def run_bot3_247561209(repo: str, cache: dict) -> dict:
    sata = _get_yahoo(cache, "SATA", "6mo")
    dates = sorted(d for d in sata if d >= "2026-10-21")
    over100 = [int(round(sata[d]["v"])) if sata[d]["h"] >= 100.0 else 0 for d in dates]
    under100 = [0 if sata[d]["h"] >= 100.0 else int(round(sata[d]["v"])) for d in dates]

    # Count trailing consecutive trading days trading above $100
    streak = 0
    for d in reversed(dates):
        if sata[d]["h"] >= 100.0:
            streak += 1
        else:
            break

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "247561209.csv"),
        ["date", "high_usd", "close_usd", "volume", "vol_over_100", "vol_under_100"],
        [(d, round(sata[d]["h"], 4), round(sata[d]["c"], 4), int(round(sata[d]["v"])), o, u) for d, o, u in zip(dates, over100, under100)],
    )

    title = (
        f"SATA Daily Volume: Traded Above $100 for {streak} consecutive trading days"
        if streak > 0
        else "SATA Daily Trading Volume (Over vs Under $100)"
    )
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "247561209.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "247561209.jpg")

    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    xs = list(range(len(dates)))
    ax.bar(xs, [v / 1e3 for v in over100], color="#16A34A", label="Traded >= $100", zorder=3)
    ax.bar(xs, [v / 1e3 for v in under100], color="#64748B", label="Traded < $100", zorder=3)
    step = max(1, len(dates) // 8)
    ax.set_xticks(xs[::step])
    ax.set_xticklabels([dates[i][5:] for i in xs[::step]], fontsize=15, color="#374151")
    ax.set_ylabel("Share Volume (Thousands)", fontsize=15, color="#374151", labelpad=10)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}K"))
    ax.set_title(title, loc="left", fontsize=20, fontweight="bold", color="#111827", pad=18)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.tick_params(axis="y", labelsize=15, colors="#374151")
    ax.legend(loc="upper right", frameon=True, facecolor="#FFFFFF", edgecolor="#E5E7EB", fontsize=15)
    latest_d = dates[-1]
    fig.text(0.10, 0.015, f"Source: Yahoo Finance (SATA). Latest {latest_d}: close ${sata[latest_d]['c']:.2f}, vol {int(sata[latest_d]['v']):,}.", fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.10, right=0.96, top=0.88, bottom=0.14)
    fig.savefig(full_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    build_thumbnail(full_png, thumb_jpg)

    write_interactive_json(
        repo=repo, book="bot3", gid=247561209, n=1, chart_id=1062846493,
        title=title, tab="SATA Volume Over 100", workbook="My Bot's Sheets",
        source="Yahoo Finance (SATA)", categories=dates,
        y_title="Volume (Shares)", y_format="number",
        series_list=[
            {"name": "Volume over $100", "type": "column", "axis": "left", "color": "#16A34A", "data": over100, "labels": False, "smooth": False, "step": False},
            {"name": "Volume under $100", "type": "column", "axis": "left", "color": "#64748B", "data": under100, "labels": False, "smooth": False, "step": False},
        ],
        chart_type="column", y_min=0,
    )
    return {"key": "bot3/247561209", "latest": latest_d, "val": f"close ${sata[latest_d]['c']:.2f}, vol {int(sata[latest_d]['v']):,}", "rows": len(dates)}


# ---------------------------------------------------------------------------
# 9. bot3/37354382 — YTD Performance of Bitcoin treasury companies
# ---------------------------------------------------------------------------
def run_bot3_37354382(repo: str, cache: dict) -> dict:
    companies = [
        ("Strive", "ASST"),
        ("The Smarter Web Company", "3M8.F"),
        ("H100 Group", "GS9.F"),
        ("Oranjebtc", "OBTC3.SA"),
        ("Capital B", "ALCPB.PA"),
        ("MARA", "MARA"),
        ("Strategy", "MSTR"),
        ("Bullish", "BLSH"),
        ("Twenty One Capital", "XXI"),
        ("Metaplanet", "3350.T"),
        ("Trump Media", "DJT"),
        ("Nakamoto", "NAKA"),
        ("American Bitcoin", "ABTC"),
        ("DDC Enterprise", "DDC"),
    ]
    rows = []
    latest_dates = []
    prices = {}
    for name, sym in companies:
        d = dict(_get_yahoo(cache, sym, "1y"))
        if not d:
            raise ValueError(f"No price data for {sym}")
        prices[sym] = d
    # Use the year of the latest available close, including completed-year
    # returns before the first trading session of the new year.
    year = max(int(max(d)[:4]) for d in prices.values())
    if year < 2026:
        raise ValueError(f"Stale Bitcoin treasury company data: {year}")
    for name, sym in companies:
        d = prices[sym]
        if not any(x.startswith(f"{year - 1}-") for x in d):
            merged = _fetch_yahoo_period(sym, start_year=year - 1)
            merged.update(d)
            d = merged
        ds = sorted(d)
        base_dates = [x for x in ds if x.startswith(f"{year - 1}-")]
        if not base_dates:
            raise ValueError(f"Missing {year - 1} year-end price data for {sym}")
        base_date = base_dates[-1]
        base_close = d[base_date]["c"]
        dn = ds[-1]
        cn = d[dn]["c"]
        ytd = round((cn / base_close - 1.0) * 100.0, 2)
        rows.append((name, sym, base_date, round(base_close, 4), dn, round(cn, 4), ytd))
        latest_dates.append(dn)

    rows.sort(key=lambda x: x[6], reverse=True)
    as_of = max(latest_dates)

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "37354382.csv"),
        ["company", "ticker", f"base_date_{year - 1}", "base_close", "latest_date", "latest_close", "ytd_pct"],
        rows,
    )

    names = [r[0] for r in rows]
    ytds = [r[6] for r in rows]
    title = f"Bitcoin Treasury Companies: {year} Return YTD"
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "37354382.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "37354382.jpg")

    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=(13.0, 7.8), dpi=150, facecolor="#FFFFFF")
    y_pos = list(range(len(names)))
    colors = ["#16A34A" if v >= 0 else "#DC2626" for v in ytds]
    ax.barh(y_pos, ytds, color=colors, height=0.68, zorder=3)
    for i, v in enumerate(ytds):
        ha = "left" if v >= 0 else "right"
        pad = 1.5 if v >= 0 else -1.5
        ax.text(v + pad, i, f"{v:+.1f}%", va="center", ha=ha, fontsize=15, fontweight="bold", color="#15803D" if v >= 0 else "#B91C1C")
    ax.set_yticks(y_pos)
    ax.set_yticklabels(names, fontsize=15, color="#111827")
    ax.invert_yaxis()
    ax.axvline(0, color="#6B7280", linewidth=1.1)
    lo_x = min(min(ytds) - 18, -100)
    hi_x = max(max(ytds) + 18, 10)
    ax.set_xlim(lo_x, hi_x)
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.set_xlabel(f"{year} YTD Return (%)", fontsize=15, color="#374151", labelpad=8)
    ax.set_title(title, loc="left", fontsize=21, fontweight="bold", color="#111827", pad=18)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="x", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.tick_params(axis="x", labelsize=15, colors="#374151")
    fig.text(0.24, 0.015, f"Source: Yahoo Finance. {year} YTD returns through {as_of}.", fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.24, right=0.96, top=0.89, bottom=0.14)
    fig.savefig(full_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    build_thumbnail(full_png, thumb_jpg)

    write_interactive_json(
        repo=repo, book="bot3", gid=37354382, n=1, chart_id=1408819537,
        title=title, tab="YTD Performance of Bitcoin treasury companies", workbook="My Bot's Sheets",
        source="Yahoo Finance", categories=names,
        y_title="YTD Return (%)", y_format="percent",
        series_list=[{"name": "YTD %Chg", "type": "column", "axis": "left", "color": "#DC2626", "data": ytds, "labels": False, "smooth": False, "step": False}],
        chart_type="column", y_min=-100,
    )
    return {"key": "bot3/37354382", "latest": as_of, "val": f"Best {names[0]} {ytds[0]:+.1f}% | Worst {names[-1]} {ytds[-1]:+.1f}%", "rows": len(rows)}


# ---------------------------------------------------------------------------
# 10. bot3/1898876351 — Bitcoin ETF Inflows and Outflows (Farside daily)
# ---------------------------------------------------------------------------
def run_bot3_1898876351(repo: str, cache: dict) -> dict:
    all_rows = _get_farside_daily(cache)
    recent = all_rows[-30:]
    dates = [r[0] for r in recent]
    inflows = [r[1] if r[1] > 0 else 0.0 for r in recent]
    outflows = [r[1] if r[1] < 0 else 0.0 for r in recent]

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "1898876351.csv"),
        ["date", "net_flow_millions_usd"],
        all_rows,
    )

    title = "US Spot Bitcoin ETF Daily Net Flows ($ millions)"
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "1898876351.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "1898876351.jpg")

    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    xs = list(range(len(dates)))
    ax.bar(xs, inflows, color="#16A34A", width=0.72, label="Net Inflow", zorder=3)
    ax.bar(xs, outflows, color="#DC2626", width=0.72, label="Net Outflow", zorder=3)
    ax.axhline(0, color="#6B7280", linewidth=1.1, zorder=2)
    step = max(1, len(dates) // 6)
    ax.set_xticks(xs[::step])
    ax.set_xticklabels([dates[i][5:] for i in xs[::step]], fontsize=15, color="#374151")
    ax.set_ylabel("Net Flow ($ Millions)", fontsize=15, color="#374151", labelpad=10)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"${v:,.0f}M"))
    ax.set_title(title, loc="left", fontsize=21, fontweight="bold", color="#111827", pad=18)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.tick_params(axis="y", labelsize=15, colors="#374151")
    ax.legend(loc="upper right", frameon=True, facecolor="#FFFFFF", edgecolor="#E5E7EB", fontsize=15)
    latest_d, latest_v = recent[-1]
    fig.text(0.11, 0.015, f"Source: Farside Investors. Last 30 trading days through {latest_d}: {latest_v:+,.1f}M.", fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.11, right=0.96, top=0.88, bottom=0.14)
    fig.savefig(full_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    build_thumbnail(full_png, thumb_jpg)

    write_interactive_json(
        repo=repo, book="bot3", gid=1898876351, n=1, chart_id=1722807976,
        title=title, tab="Bitcoin ETF Inflows and Outflows", workbook="My Bot's Sheets",
        source="Farside Investors", categories=dates,
        y_title="Net Flow ($M)", y_format="number",
        series_list=[
            {"name": "Inflows", "type": "column", "axis": "left", "color": "#16A34A", "data": inflows, "labels": False, "smooth": False, "step": False},
            {"name": "Outflows", "type": "column", "axis": "left", "color": "#DC2626", "data": outflows, "labels": False, "smooth": False, "step": False},
        ],
        chart_type="column", y_min=None,
    )
    return {"key": "bot3/1898876351", "latest": latest_d, "val": f"{latest_v:+,.1f}M", "rows": len(all_rows)}


# ---------------------------------------------------------------------------
# 11. bot3/1608741572 — Bitcoin ETFs Weekly Flows (2-panel PNG)
# ---------------------------------------------------------------------------
def run_bot3_1608741572(repo: str, cache: dict) -> dict:
    all_rows = _get_farside_daily(cache)
    btc = _get_yahoo(cache, "BTC-USD", "2y")

    # Group Mon–Fri into week-ending Friday; keep complete weeks from Aug 2025 onward
    weekly: Dict[str, float] = {}
    for d_iso, val in all_rows:
        d = dt.date.fromisoformat(d_iso)
        # Friday of that ISO week (weekday 4)
        fri = d + dt.timedelta(days=(4 - d.weekday()))
        fri_iso = fri.isoformat()
        weekly[fri_iso] = round(weekly.get(fri_iso, 0.0) + val, 2)

    today_iso = dt.date.today().isoformat()
    # Keep completed weeks (Friday <= latest reported Farside date or <= today)
    last_farside_d = all_rows[-1][0]
    weeks = [
        (fri, flow, btc[fri]["c"])
        for fri, flow in sorted(weekly.items())
        if fri >= "2025-08-08" and fri <= last_farside_d and fri in btc
    ]

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", "1608741572.csv"),
        ["week_ending_friday", "weekly_net_flow_millions_usd", "btc_friday_close_usd"],
        [(w, f, round(p, 2)) for w, f, p in weeks],
    )

    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "1608741572.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "1608741572.jpg")

    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12.8, 8.2), dpi=150, sharex=True, facecolor="#FFFFFF", gridspec_kw={"height_ratios": [1.0, 1.0], "hspace": 0.22})
    xs = [dt.datetime.strptime(w, "%Y-%m-%d") for w, _, _ in weeks]
    prices = [p for _, _, p in weeks]
    flows = [f for _, f, _ in weeks]

    # Top panel: BTC Price
    ax1.plot(xs, prices, color="#0F172A", linewidth=2.4, zorder=3)
    ax1.scatter([xs[-1]], [prices[-1]], color="#0F172A", s=55, zorder=4)
    ax1.annotate(f"${prices[-1]:,.0f}", xy=(xs[-1], prices[-1]), xytext=(10, 0), textcoords="offset points", fontsize=15, fontweight="bold", color="#0F172A", va="center")
    ax1.set_ylabel("BTC Price (USD)", fontsize=15, color="#374151", labelpad=10)
    ax1.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"${v/1000:,.0f}k"))
    ax1.set_title("Bitcoin Price & Weekly Spot ETF Net Flows", loc="left", fontsize=21, fontweight="bold", color="#111827", pad=16)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.spines["left"].set_visible(False)
    ax1.grid(axis="y", color="#E5E7EB", linewidth=1.0)
    ax1.tick_params(axis="y", labelsize=15, colors="#374151")

    # Bottom panel: Weekly ETF Net Flows
    colors = ["#0D9488" if f >= 0 else "#E11D48" for f in flows]
    ax2.bar(xs, flows, width=4.6, color=colors, zorder=3)
    ax2.axhline(0, color="#6B7280", linewidth=1.1, zorder=2)
    ax2.annotate(f"{flows[-1]:+,.1f}M", xy=(xs[-1], flows[-1]), xytext=(10, 0), textcoords="offset points", fontsize=15, fontweight="bold", color="#0D9488" if flows[-1] >= 0 else "#E11D48", va="center")
    ax2.set_ylabel("Weekly Flow ($M)", fontsize=15, color="#374151", labelpad=10)
    ax2.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"${v:,.0f}M"))
    ax2.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax2.set_xlim(xs[0] - dt.timedelta(days=10), xs[-1] + dt.timedelta(days=52))
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.spines["left"].set_visible(False)
    ax2.grid(axis="y", color="#E5E7EB", linewidth=1.0)
    ax2.tick_params(axis="both", labelsize=15, colors="#374151")

    last_w, last_f, last_p = weeks[-1]
    fig.text(0.14, 0.015, f"Sources: Farside Investors (ETF net flows) & Yahoo Finance (BTC-USD). Complete weeks through {last_w}.", fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.14, right=0.90, top=0.91, bottom=0.11)
    fig.savefig(full_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    build_thumbnail(full_png, thumb_jpg)
    return {"key": "bot3/1608741572", "latest": last_w, "val": f"Flow {last_f:+,.1f}M | BTC ${last_p:,.0f}", "rows": len(weeks)}


# ---------------------------------------------------------------------------
# 12. bot3/1913107481 — ASST BTC per share (2 charts, canonical CSV)
# ---------------------------------------------------------------------------
def run_bot3_1913107481(repo: str, cache: dict) -> dict:
    csv_path = os.path.join(repo, "data", "charts", "bot3", "1913107481.csv")
    quarters: List[str] = []
    btc_vals: List[float] = []
    qq_vals: List[Optional[float]] = []
    with open(csv_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            quarters.append(row["quarter"])
            btc_vals.append(float(row["btc_on_balance_sheet"]))
            qq_vals.append(None if row["qq_change_pct"] in ("", "None") else float(row["qq_change_pct"]))

    # Chart 1: Strive bitcoin on balance sheet
    png1 = os.path.join(repo, "static", "sheets", "full", "bot3", "1913107481.png")
    thumb1 = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "1913107481.jpg")
    t1 = "Strive bitcoin on balance sheet"
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    xs = list(range(len(quarters)))
    ax.bar(xs, btc_vals, color="#F7931A", width=0.58, zorder=3)
    for i, v in enumerate(btc_vals):
        ax.text(i, v + max(btc_vals) * 0.02, f"{v:,.0f}", ha="center", va="bottom", fontsize=15, fontweight="bold", color="#111827")
    ax.set_xticks(xs)
    ax.set_xticklabels(quarters, fontsize=15, color="#374151")
    ax.set_ylabel("Bitcoin Held (BTC)", fontsize=15, color="#374151", labelpad=10)
    ax.set_ylim(0, max(btc_vals) * 1.15)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.set_title(t1, loc="left", fontsize=21, fontweight="bold", color="#111827", pad=18)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.tick_params(axis="y", labelsize=15, colors="#374151")
    fig.text(0.11, 0.015, "Source: Strive (ASST) filings & disclosures.", fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.11, right=0.96, top=0.88, bottom=0.13)
    fig.savefig(png1, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    build_thumbnail(png1, thumb1)

    write_interactive_json(
        repo=repo, book="bot3", gid=1913107481, n=1, chart_id=222692364,
        title=t1, tab="ASST BTC per share", workbook="My Bot's Sheets",
        source="Strive (ASST) filings", categories=quarters,
        y_title="BTC Held", y_format="number",
        series_list=[{"name": "BTC on balance Sheet", "type": "column", "axis": "left", "color": "#F7931A", "data": btc_vals, "labels": False, "smooth": False, "step": False}],
        chart_type="column", y_min=0,
    )

    # Chart 2: Strive BTC Holdings Q/Q change
    png2 = os.path.join(repo, "static", "sheets", "full", "bot3", "1913107481_2.png")
    t2 = "Strive BTC Holdings Q/Q change"
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    plot_vals = [v if v is not None else 0.0 for v in qq_vals]
    ax.bar(xs, plot_vals, color="#8B5CF6", width=0.58, zorder=3)
    for i, v in enumerate(qq_vals):
        if v is not None:
            ax.text(i, v + max(plot_vals) * 0.02, f"+{v:.1f}%", ha="center", va="bottom", fontsize=15, fontweight="bold", color="#5B21B6")
    ax.set_xticks(xs)
    ax.set_xticklabels(quarters, fontsize=15, color="#374151")
    ax.set_ylabel("Q/Q Change (%)", fontsize=15, color="#374151", labelpad=10)
    ax.set_ylim(0, max(plot_vals) * 1.18)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.set_title(t2, loc="left", fontsize=21, fontweight="bold", color="#111827", pad=18)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.tick_params(axis="y", labelsize=15, colors="#374151")
    fig.text(0.11, 0.015, "Source: Strive (ASST) filings & disclosures.", fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.11, right=0.96, top=0.88, bottom=0.13)
    fig.savefig(png2, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)

    write_interactive_json(
        repo=repo, book="bot3", gid=1913107481, n=2, chart_id=1640353355,
        title=t2, tab="ASST BTC per share", workbook="My Bot's Sheets",
        source="Strive (ASST) filings", categories=quarters,
        y_title="Q/Q Change (%)", y_format="percent",
        series_list=[{"name": "Q/Q change", "type": "column", "axis": "left", "color": "#8B5CF6", "data": qq_vals, "labels": False, "smooth": False, "step": False}],
        chart_type="column", y_min=0,
    )
    return {"key": "bot3/1913107481", "latest": quarters[-1], "val": f"{btc_vals[-1]:,.1f} BTC (+{qq_vals[-1]:.1f}% Q/Q)", "rows": len(quarters)}


# ---------------------------------------------------------------------------
# 13. bot3/1396309136 — MSTR vs IBIT Bitcoin holdings (canonical CSV)
# ---------------------------------------------------------------------------
def run_bot3_1396309136(repo: str, cache: dict) -> dict:
    csv_path = os.path.join(repo, "data", "charts", "bot3", "1396309136.csv")
    dates: List[str] = []
    ibit: List[float] = []
    mstr: List[float] = []
    with open(csv_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            dates.append(row["date"])
            ibit.append(float(row["ibit_btc"]))
            mstr.append(float(row["mstr_btc"]))

    title = "MSTR vs IBIT Bitcoin holdings"
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "1396309136.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "1396309136.jpg")
    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="Bitcoin Holdings (BTC)",
        series=[
            LineSeries(name="MSTR", dates=dates, values=mstr, color="#F7931A", end_label_fmt=lambda v: f"MSTR {v:,.0f}", linewidth=3.0),
            LineSeries(name="IBIT", dates=dates, values=ibit, color="#2563EB", end_label_fmt=lambda v: f"IBIT {v:,.0f}", linewidth=3.0),
        ],
        source_line=f"Sources: Strategy SEC filings & BlackRock IBIT disclosures. Latest {dates[-1]}.",
        y_tick_formatter=lambda v, _: f"{v/1000:,.0f}K",
        y_min=0.0,
        right_pad_frac=0.22,
    )
    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo, book="bot3", gid=1396309136, n=1, chart_id=1854954100,
        title=title, tab="MSTR vs IBIT", workbook="My Bot's Sheets",
        source="Strategy SEC filings & BlackRock IBIT disclosures", categories=dates,
        y_title="BTC Holdings", y_format="number",
        series_list=[
            {"name": "IBIT", "type": "line", "axis": "left", "color": "#2563EB", "data": ibit, "labels": False, "smooth": False, "step": False},
            {"name": "MSTR", "type": "line", "axis": "left", "color": "#F7931A", "data": mstr, "labels": False, "smooth": False, "step": False},
        ],
        chart_type="line", y_min=0,
    )
    return {"key": "bot3/1396309136", "latest": dates[-1], "val": f"MSTR {mstr[-1]:,.0f} vs IBIT {ibit[-1]:,.0f}", "rows": len(dates)}


# ---------------------------------------------------------------------------
# 14. bot3/564681563 — GPU Rental Prices (canonical CSV)
# ---------------------------------------------------------------------------
def run_bot3_564681563(repo: str, cache: dict) -> dict:
    csv_path = os.path.join(repo, "data", "charts", "bot3", "564681563.csv")
    dates: List[str] = []
    cols = ["H100 SXM", "H100 PCIe", "H200 SXM", "B200", "A100 SXM 80GB"]
    series_data: Dict[str, List[float]] = {c: [] for c in cols}
    with open(csv_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            dates.append(row["date"])
            for c in cols:
                series_data[c].append(float(row[c]))

    colors = {
        "B200": "#8B5CF6",
        "H200 SXM": "#2563EB",
        "H100 SXM": "#F7931A",
        "H100 PCIe": "#16A34A",
        "A100 SXM 80GB": "#64748B",
    }
    title = "GPU rental prices, on-demand ($/GPU-hour)"
    full_png = os.path.join(repo, "static", "sheets", "full", "bot3", "564681563.png")
    thumb_jpg = os.path.join(repo, "static", "sheets", "thumbs", "bot3", "564681563.jpg")
    render_minimalist_line_chart(
        out_png=full_png,
        title=title,
        y_title="USD per GPU-Hour",
        series=[
            LineSeries(
                name=c,
                dates=dates,
                values=series_data[c],
                color=colors[c],
                end_label_fmt=lambda v, lbl=c: f"{lbl} ${v:.2f}",
                linewidth=2.4,
            )
            for c in ["B200", "H200 SXM", "H100 SXM", "H100 PCIe", "A100 SXM 80GB"]
        ],
        source_line=f"Source: On-demand cloud GPU rental index. Latest {dates[-1]}.",
        y_tick_formatter=lambda v, _: f"${v:.2f}",
        y_min=0.0,
        right_pad_frac=0.28,
    )
    build_thumbnail(full_png, thumb_jpg)
    write_interactive_json(
        repo=repo, book="bot3", gid=564681563, n=1, chart_id=61082168,
        title=title, tab="GPU Rental Prices", workbook="My Bot's Sheets",
        source="On-demand cloud GPU rental index", categories=dates,
        y_title="USD / GPU-Hour", y_format="currency",
        series_list=[
            {"name": c, "type": "line", "axis": "left", "color": colors[c], "data": series_data[c], "labels": False, "smooth": False, "step": False}
            for c in cols
        ],
        chart_type="line", y_min=0,
    )
    return {"key": "bot3/564681563", "latest": dates[-1], "val": f"B200 ${series_data['B200'][-1]:.2f} | H100 SXM ${series_data['H100 SXM'][-1]:.2f}", "rows": len(dates)}


def run_bot3_9000000069(repo: str, cache: dict) -> dict:
    from native_charts import btc_yearly_candles
    return btc_yearly_candles.run(repo, cache)


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    cache: dict = {}
    runners = [
        run_bot3_819961031,
        run_bot3_9000000069,
        run_bot3_797114604,
        run_bot3_133433935,
        run_bot3_161117315,
        run_bot3_2017072406,
        run_bot3_222613956,
        run_bot3_1099402183,
        run_bot3_247561209,
        run_bot3_37354382,
        run_bot3_1898876351,
        run_bot3_1608741572,
        run_bot3_1913107481,
        run_bot3_1396309136,
        run_bot3_564681563,
    ]
    out = []
    for fn in runners:
        out.append(fn(repo, cache))
    return out


if __name__ == "__main__":
    print(json.dumps(run_all(REPO_DEFAULT), indent=2))
