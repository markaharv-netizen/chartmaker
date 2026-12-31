#!/usr/bin/env python3
"""Wave 4 Batch 5 (FINAL BATCH) native Python chart generators: remaining 26 live-metric bot2 tabs.

bot2 (bot experiments 2):
  1.  82966268    57 EBITDA margin Tesla vs peers        Canonical filings/StockAnalysis LTM EBITDA CSV
  2.  790116244   60 Quarterly net income 8 quarters     Canonical filings/StockAnalysis 8Q net income table PNG
  3.  1913607487  61 AI borrower CDS                     Canonical 5-year CDS spreads (bps) CSV
  4.  1048971421  64 BTC vs altcoins in BTC              Hybrid: canonical weekly CSV + Live Yahoo BTC & altcoins
  5.  54674006    65 US robotaxi fleets by state         Canonical state AV fleet registry CSV (stacked column)
  6.  820312065   68 SATA-STRC volume ratio              Live Yahoo Finance (SATA & STRC 30d avg $ volume ratio)
  7.  1457451809  70 MSTR and STRC ATM proceeds          Canonical Strategy SEC 8-K weekly ATM proceeds CSV
  8.  1639210623  72 BTC dominance ex-stables            Hybrid: canonical weekly CSV + Live CoinGecko /global
  9.  817552047   73 US ETF BTC holdings                 Canonical US spot BTC ETF issuer holdings CSV
  10. 530554790   75 CoreWeave backlog vs revenue        Canonical CoreWeave SEC 10-Q/earnings RPO vs rev CSV
  11. 1793142140  76 Neocloud capex vs revenue           Canonical Q2 2026 neocloud 10-Q capex vs rev CSV
  12. 1479637352  77 Neocloud debt vs cash               Canonical neocloud 10-Q debt vs cash CSV
  13. 247483864   82 BTC $100/month DCA                  Live Coin Metrics Community API (PriceUSD since 2014) table PNG
  14. 978808662   84 STRC buybacks share of volume       Canonical Strategy SEC 8-K weekly STRC buyback share CSV
  15. 549787515   85 IBIT 30d avg dollar volume          Live Yahoo Finance (IBIT 30-day rolling avg $ volume)
  16. 947227357   86 FDA novel drug approvals            Canonical FDA CDER annual novel drug approvals CSV
  17. 185222515   87 Neocloud debt vs market cap         Hybrid: canonical debt CSV + Live Yahoo neocloud prices
  18. 1953355223  88 BTC treasury amplification          Hybrid: canonical debt+pref CSV + Live btctop100 & Yahoo BTC-USD
  19. 1135406116  89 US interest expense                 Canonical US Treasury MTS / OMB FY2018-FY2026 CSV
  20. 956514556   90 Public cos vs US ETFs BTC           Hybrid: canonical quarterly CSV + Live btctop100 public cos BTC
  21. 1146906291  91 Price changes since 2000            Hybrid: canonical BLS Jan 2000-Sep 2026 + Live BLS API v1
  22. 1193697114  92 Data center capacity                Canonical operational data center capacity (GW) CSV
  23. 1373480110  VIX vs S&P 500                         Live Yahoo Finance (^GSPC & ^VIX 10Y weekly dual-axis)
  24. 572335799   95 Tesla revenue by year               Canonical Tesla SEC 10-K actuals + estimates CSV
  25. 818663135   96 SpaceX revenue by year              Canonical SpaceX actuals + estimates CSV
  26. 711535746   97 MSTR position Jun 1 vs now          Hybrid: canonical May 31 & 8-K CSV + Live btctop100 & Yahoo BTC-USD
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import statistics
import subprocess
import sys
import textwrap
import time
from typing import Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DEFAULT = os.path.dirname(SCRIPT_DIR)
if REPO_DEFAULT not in sys.path:
    sys.path.insert(0, REPO_DEFAULT)

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np

from native_charts.live_fetchers import (
    fetch_coreweave_quarterly_rpo_rev,
    fetch_fda_novel_drug_approvals,
    fetch_tesla_annual_revenue_bn,
    fetch_treasury_interest_expense_by_fy,
)
from native_charts.pipeline import (
    LineSeries,
    build_thumbnail,
    render_minimalist_line_chart,
    write_csv,
)

BOOK = "bot2"

_YAHOO_OHLCV_CACHE: Dict[Tuple[str, int], List[Tuple[str, float, float]]] = {}
_CM_PRICE_CACHE: Optional[Dict[str, float]] = None


def _csv_p(repo: str, gid: int) -> str:
    return os.path.join(repo, "data", "charts", BOOK, f"{gid}.csv")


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


def _opt_float(val: str) -> Optional[float]:
    s = (val or "").strip()
    return None if s == "" else float(s)


def _fmt_date_short(d_str: str) -> str:
    d = dt.datetime.strptime(d_str, "%Y-%m-%d")
    return f"{d.strftime('%b')} {d.day}, {d.year}"


def _fetch_yahoo_daily_cv(symbol: str, start_unix: int) -> List[Tuple[str, float, float]]:
    """Return sorted list of (YYYY-MM-DD, close, volume) from Yahoo Finance over IPv4."""
    key = (symbol, start_unix)
    if key in _YAHOO_OHLCV_CACHE:
        return _YAHOO_OHLCV_CACHE[key]
    now = int(time.time()) + 86400
    sym_enc = symbol.replace("^", "%5E").replace("=", "%3D")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym_enc}?period1={start_unix}&period2={now}&interval=1d"
    r = subprocess.run(
        ["curl", "-4", "-sSL", "--max-time", "25", "-H", "User-Agent: Mozilla/5.0", url],
        capture_output=True,
        text=True,
        check=True,
    )
    jd = json.loads(r.stdout)
    res = jd["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    closes = q["close"]
    vols = q.get("volume") or [0] * len(ts)
    by_date: Dict[str, Tuple[float, float]] = {}
    for t, c, v in zip(ts, closes, vols):
        if c is None:
            continue
        d = dt.datetime.fromtimestamp(int(t), tz=dt.timezone.utc).strftime("%Y-%m-%d")
        by_date[d] = (float(c), float(v or 0.0))
    out = [(d, cv[0], cv[1]) for d, cv in sorted(by_date.items())]
    _YAHOO_OHLCV_CACHE[key] = out
    return out


def _fetch_yahoo_closes(symbol: str, start_unix: int) -> Dict[str, float]:
    return {d: c for d, c, _ in _fetch_yahoo_daily_cv(symbol, start_unix)}


def _fetch_btc_daily() -> Dict[str, float]:
    return _fetch_yahoo_closes("BTC-USD", 1583020800)  # 2020-03-01


def _fetch_coinmetrics_btc_price() -> Dict[str, float]:
    global _CM_PRICE_CACHE
    if _CM_PRICE_CACHE is not None:
        return _CM_PRICE_CACHE
    url = (
        "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"
        "?assets=btc&metrics=PriceUSD&start_time=2014-01-01&page_size=10000"
    )
    r = subprocess.run(
        ["curl", "-4", "-sSL", "--max-time", "40", url],
        capture_output=True,
        text=True,
        check=True,
    )
    jd = json.loads(r.stdout)
    _CM_PRICE_CACHE = {
        row["time"][:10]: float(row["PriceUSD"])
        for row in (jd.get("data") or [])
        if row.get("PriceUSD") is not None
    }
    return _CM_PRICE_CACHE


def _load_btctop100(repo: str) -> dict:
    with open(os.path.join(repo, "btctop100.json"), encoding="utf-8") as f:
        return json.load(f)


def _latest_on_or_before(series: Dict[str, float], d_str: str) -> Optional[float]:
    keys = [k for k in series.keys() if k <= d_str]
    return series[max(keys)] if keys else None


def _update_existing_json(
    repo: str,
    gid: int,
    categories: Sequence[str],
    series_data: Sequence[Sequence[Optional[float]]],
    source: str,
    title: Optional[str] = None,
    series_names: Optional[Sequence[str]] = None,
    x_title: str = "",
) -> None:
    p = _json_p(repo, gid)
    if not os.path.isfile(p):
        return
    with open(p, encoding="utf-8") as f:
        doc = json.load(f)
    assert len(doc["series"]) == len(series_data), (gid, len(doc["series"]), len(series_data))
    doc["categories"] = list(categories)
    for i, (s, vals) in enumerate(zip(doc["series"], series_data)):
        s["data"] = [None if v is None else round(float(v), 6) for v in vals]
        if series_names:
            s["name"] = series_names[i]
    if title:
        doc["title"] = title
    doc["x"] = {"title": x_title}
    doc["subtitle"] = ""
    from scripts.interactive_sources import clean_interactive_source
    doc["source"] = clean_interactive_source(source)
    doc["generated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")


def _wrap_title(title: str, width: int = 58) -> str:
    return "\n".join(textwrap.wrap(title, width=width))


def _style_ax(ax: plt.Axes, grid_axis: str = "y") -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    if grid_axis == "y":
        ax.spines["left"].set_visible(False)
        ax.spines["bottom"].set_color("#9CA3AF")
        ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
        ax.grid(axis="x", visible=False)
        ax.tick_params(axis="both", labelsize=15, colors="#374151", length=0, pad=8)
        ax.tick_params(axis="x", length=4, color="#9CA3AF")
    else:
        ax.spines["bottom"].set_visible(False)
        ax.spines["left"].set_color("#9CA3AF")
        ax.grid(axis="x", color="#E5E7EB", linewidth=1.0, zorder=1)
        ax.grid(axis="y", visible=False)
        ax.tick_params(axis="both", labelsize=15, colors="#374151", length=0, pad=8)
    ax.set_axisbelow(True)


def _render_column_chart(
    out_png: str,
    title: str,
    y_title: str,
    categories: Sequence[str],
    series_list: Sequence[Tuple[str, Sequence[Optional[float]], str]],
    source_line: str,
    stacked: bool = False,
    grouped: bool = False,
    y_formatter=None,
    y_min: Optional[float] = 0.0,
    y_max: Optional[float] = None,
    bar_label_fmt=None,
    x_tick_step: int = 1,
    x_rot: int = 0,
    legend: bool = False,
    bottom_pad: float = 0.16,
) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    n = len(categories)
    x = np.arange(n)

    if stacked:
        pos_bot = np.zeros(n)
        neg_bot = np.zeros(n)
        for name, vals, col in series_list:
            arr = np.array([0.0 if v is None else float(v) for v in vals])
            pos = np.where(arr >= 0, arr, 0.0)
            neg = np.where(arr < 0, arr, 0.0)
            if np.any(pos > 0):
                ax.bar(x, pos, bottom=pos_bot, color=col, width=0.68, label=name, zorder=3)
                pos_bot += pos
            if np.any(neg < 0):
                ax.bar(x, neg, bottom=neg_bot, color=col, width=0.68, label=name if not np.any(pos > 0) else None, zorder=3)
                neg_bot += neg
        if bar_label_fmt is not None:
            for i in range(n):
                tot = pos_bot[i] + neg_bot[i]
                if tot != 0:
                    y_pos = pos_bot[i] if pos_bot[i] > 0 else neg_bot[i]
                    va = "bottom" if y_pos >= 0 else "top"
                    off = 5 if y_pos >= 0 else -6
                    ax.annotate(
                        bar_label_fmt(tot),
                        xy=(x[i], y_pos),
                        xytext=(0, off),
                        textcoords="offset points",
                        ha="center",
                        va=va,
                        fontsize=15,
                        fontweight="bold",
                        color="#111827",
                    )
    elif grouped and len(series_list) > 1:
        k = len(series_list)
        w = min(0.38, 0.76 / k)
        offsets = (np.arange(k) - (k - 1) / 2.0) * w
        for idx, (name, vals, col) in enumerate(series_list):
            arr = np.array([np.nan if v is None else float(v) for v in vals])
            ax.bar(x + offsets[idx], arr, width=w * 0.92, color=col, label=name, zorder=3)
            if bar_label_fmt is not None:
                for i, v in enumerate(vals):
                    if v is None:
                        continue
                    lbl = bar_label_fmt(v)
                    if not lbl:
                        continue
                    va = "bottom" if v >= 0 else "top"
                    off = 4 if v >= 0 else -5
                    ax.annotate(
                        lbl,
                        xy=(x[i] + offsets[idx], v),
                        xytext=(0, off),
                        textcoords="offset points",
                        ha="center",
                        va=va,
                        fontsize=15,
                        fontweight="bold",
                        color="#111827",
                    )
    else:
        for name, vals, col in series_list:
            arr = np.array([np.nan if v is None else float(v) for v in vals])
            ax.bar(x, arr, color=col, width=0.66, label=name, zorder=3)
            if bar_label_fmt is not None:
                for i, v in enumerate(vals):
                    if v is None:
                        continue
                    lbl = bar_label_fmt(v)
                    if not lbl:
                        continue
                    va = "bottom" if v >= 0 else "top"
                    off = 5 if v >= 0 else -6
                    ax.annotate(
                        lbl,
                        xy=(x[i], v),
                        xytext=(0, off),
                        textcoords="offset points",
                        ha="center",
                        va=va,
                        fontsize=15,
                        fontweight="bold",
                        color="#111827",
                    )

    if y_min is not None and y_min < 0:
        ax.axhline(0.0, color="#6B7280", linewidth=1.2, zorder=2)

    _style_ax(ax, "y")
    wrapped = _wrap_title(title, 58)
    escaped_dollar = '\\$'
    if escaped_dollar in wrapped:
        # Render currency as literal text even when wrapping separates dollar signs.
        ax.set_title(wrapped.replace(escaped_dollar, "$"), loc="left", fontsize=19,
                     fontweight="bold", color="#111827", pad=16, parse_math=False)
    else:
        ax.set_title(wrapped, loc="left", fontsize=19, fontweight="bold", color="#111827", pad=16)
    if y_title:
        ax.set_ylabel(y_title, fontsize=16, color="#374151", labelpad=10)
    if y_formatter is not None:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(y_formatter))
    if y_min is not None or y_max is not None:
        ax.set_ylim(bottom=y_min, top=y_max)

    tick_idx = list(range(0, n, x_tick_step))
    if (n - 1) not in tick_idx and n > 1 and (n - 1 - tick_idx[-1]) >= max(1, x_tick_step // 2):
        tick_idx.append(n - 1)
    ax.set_xticks(tick_idx)
    ax.set_xticklabels(
        [categories[i] for i in tick_idx],
        fontsize=15,
        rotation=x_rot,
        ha="right" if x_rot else "center",
    )
    if legend and len(series_list) > 1:
        ax.legend(frameon=False, fontsize=15, loc="upper left", ncol=min(4, len(series_list)))

    top_margin = 0.87 if "\n" not in wrapped else 0.83
    fig.text(0.06, 0.022, source_line, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.11, right=0.96, top=top_margin, bottom=bottom_pad)
    fig.savefig(out_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


def _render_hbar_chart(
    out_png: str,
    title: str,
    x_title: str,
    categories: Sequence[str],
    values: Sequence[float],
    source_line: str,
    color: str = "#F7931A",
    val_fmt=None,
    x_formatter=None,
    left_pad: float = 0.28,
    figsize: Tuple[float, float] = (12.8, 7.6),
) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=figsize, dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    n = len(categories)
    y = np.arange(n)
    ax.barh(y, values, color=color, height=0.68, zorder=3)
    ax.invert_yaxis()
    _style_ax(ax, "x")
    ax.set_yticks(y)
    ax.set_yticklabels(categories, fontsize=15, color="#111827")
    vmax = max(values) if values else 1.0
    ax.set_xlim(0, vmax * 1.18)
    if x_formatter is not None:
        ax.xaxis.set_major_formatter(mticker.FuncFormatter(x_formatter))
    if x_title:
        ax.set_xlabel(x_title, fontsize=16, color="#374151", labelpad=8)
    if val_fmt is not None:
        for i, v in enumerate(values):
            ax.annotate(
                val_fmt(v),
                xy=(v, i),
                xytext=(8, 0),
                textcoords="offset points",
                va="center",
                ha="left",
                fontsize=15,
                fontweight="bold",
                color="#111827",
            )
    wrapped = _wrap_title(title, 56)
    ax.set_title(wrapped, loc="left", fontsize=19, fontweight="bold", color="#111827", pad=16)
    top_margin = 0.88 if "\n" not in wrapped else 0.84
    fig.text(0.05, 0.022, source_line, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=left_pad, right=0.95, top=top_margin, bottom=0.14)
    fig.savefig(out_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


def _render_table_png(
    out_png: str,
    title: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    source_line: str,
    col_widths: Optional[Sequence[float]] = None,
    col_aligns: Optional[Sequence[str]] = None,
    figsize: Tuple[float, float] = (12.8, 8.2),
    font_size: int = 15,
    header_font_size: int = 15,
    title_wrap: int = 58,
    has_total_row: bool = False,
) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig = plt.figure(figsize=figsize, dpi=150, facecolor="#FFFFFF")

    n_cols = len(headers)
    if col_widths is None:
        col_widths = [1.0 / n_cols] * n_cols
    else:
        tot_w = sum(col_widths)
        col_widths = [w / tot_w for w in col_widths]

    if col_aligns is None:
        col_aligns = ["left"] + ["center"] * (n_cols - 1)

    wrapped_title = _wrap_title(title, title_wrap)
    title_lines = wrapped_title.count("\n") + 1
    top_y = 0.94
    table_top = top_y - (0.058 * title_lines + 0.025)
    table_bot = 0.10
    table_left = 0.05
    table_width = 0.90

    fig.text(
        table_left,
        top_y,
        wrapped_title,
        fontsize=19,
        fontweight="bold",
        color="#111827",
        ha="left",
        va="top",
    )

    tbl_ax = fig.add_axes([table_left, table_bot, table_width, table_top - table_bot])
    tbl_ax.axis("off")

    tbl = tbl_ax.table(
        cellText=rows,
        colLabels=headers,
        colWidths=col_widths,
        loc="center",
        bbox=[0.0, 0.0, 1.0, 1.0],
    )
    tbl.auto_set_font_size(False)

    n_rows = len(rows)
    header_h = 1.35 / (n_rows + 1.35)
    body_h = (1.0 - header_h) / max(1, n_rows)

    for (r, c), cell in tbl.get_celld().items():
        cell.set_edgecolor("#E5E7EB")
        cell.set_linewidth(0.8)
        cell.get_text().set_ha(col_aligns[c])
        cell.PAD = 0.06
        if r == 0:
            cell.set_facecolor("#4C1D95")
            cell.set_edgecolor("#5B21B6")
            cell.set_height(header_h)
            cell.get_text().set_color("#FFFFFF")
            cell.get_text().set_fontweight("bold")
            cell.get_text().set_fontsize(header_font_size)
        else:
            cell.set_height(body_h)
            if has_total_row and r == n_rows:
                cell.set_facecolor("#FDE6C4")
                cell.get_text().set_fontweight("bold")
            else:
                cell.set_facecolor("#FFFFFF" if r % 2 == 1 else "#F5F3FF")
            cell.get_text().set_color("#111827")
            cell.get_text().set_fontsize(font_size)

    fig.text(
        table_left,
        table_bot - 0.028,
        source_line,
        fontsize=15,
        color="#6B7280",
        ha="left",
        va="top",
    )
    fig.savefig(out_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


# ---------------------------------------------------------------------------
# 1. 82966268 — 57 EBITDA margin Tesla vs peers (canonical CSV)
# ---------------------------------------------------------------------------
def build_ebitda_margin_tesla_vs_peers(repo: str) -> dict:
    gid = 82966268
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    vals = [_opt_float(r[1]) for r in rows]
    title = "EBITDA margin: BYD 15.2%, BMW & Toyota 10.8%, Tesla 10.4%; Rivian −46%"
    src = "Source: Company filings via stockanalysis.com (LTM EBITDA margin %; Lucid −232% omitted)"
    _render_column_chart(
        _png_p(repo, gid),
        title,
        "EBITDA margin, LTM (%)",
        cats,
        [("EBITDA margin, LTM (%)", vals, "#F7931A")],
        src,
        y_formatter=lambda v, _: f"{v:.0f}%",
        y_min=-55.0,
        y_max=22.0,
        x_rot=35,
        bottom_pad=0.23,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "57 EBITDA margin Tesla vs peers", "mode": "canonical", "latest": f"BYD={vals[0]}%"}


# ---------------------------------------------------------------------------
# 2. 790116244 — 60 Quarterly net income 8 quarters (canonical table PNG)
# ---------------------------------------------------------------------------
def build_quarterly_net_income_8q(repo: str) -> dict:
    gid = 790116244
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    headers = ["Company", "Q3 '24", "Q4 '24", "Q1 '25", "Q2 '25", "Q3 '25", "Q4 '25", "Q1 '26", "Q2 '26"]
    tbl_rows = []
    for r in rows:
        fmt_r = [r[0]]
        for x in r[1:]:
            v = float(x)
            fmt_r.append(f"−{abs(v):.2f}" if v < 0 else f"{v:.2f}")
        tbl_rows.append(fmt_r)
    title = "Net income, last eight quarters ($B): Tesla, BYD & Toyota profitable every quarter"
    src = "Source: Company filings via stockanalysis.com (USD billions; Stellantis halves split)"
    _render_table_png(
        _png_p(repo, gid),
        title,
        headers,
        tbl_rows,
        src,
        col_widths=[1.7] + [1.0] * 8,
        col_aligns=["left"] + ["center"] * 8,
        figsize=(13.2, 8.2),
        font_size=15,
        header_font_size=15,
        title_wrap=62,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    return {"gid": gid, "tab": "60 Quarterly net income 8 quarters", "mode": "canonical_table", "latest": f"{len(rows)} automakers"}


# ---------------------------------------------------------------------------
# 3. 1913607487 — 61 AI borrower CDS (canonical CSV)
# ---------------------------------------------------------------------------
def build_ai_borrower_cds(repo: str) -> dict:
    gid = 1913607487
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    vals = [float(r[1]) for r in rows]
    title = "Cost to insure AI borrowers' debt: 5-year CDS (bps)"
    src = "Source: ICE Data / Bloomberg 5-year CDS spreads (basis points)"
    _render_hbar_chart(
        _png_p(repo, gid),
        title,
        "5-year CDS spread (bps)",
        cats,
        vals,
        src,
        val_fmt=lambda v: f"{v:,.0f} bps",
        x_formatter=lambda v, _: f"{v:,.0f}",
        left_pad=0.30,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "61 AI borrower CDS", "mode": "canonical", "latest": f"Oracle={vals[0]:.0f} bps"}


# ---------------------------------------------------------------------------
# 4. 1048971421 — 64 BTC vs altcoins in BTC (Hybrid LIVE: canonical + Yahoo Finance)
# ---------------------------------------------------------------------------
def build_btc_vs_altcoins_in_btc(repo: str) -> dict:
    gid = 1048971421
    csv_p = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_p)
    base_end = "2026-12-07"
    keep = [r for r in rows if r[0] <= base_end]
    cats = [r[0] for r in keep]
    btc_idx = [_opt_float(r[1]) for r in keep]
    med_alt = [_opt_float(r[2]) for r in keep]
    p25_alt = [_opt_float(r[3]) for r in keep]
    p75_alt = [_opt_float(r[4]) for r in keep]

    try:
        btc = _fetch_btc_daily()
        alts = ["ETH-USD", "XRP-USD", "LTC-USD", "BCH-USD", "ADA-USD", "LINK-USD", "XLM-USD", "TRX-USD", "DOGE-USD", "BNB-USD"]
        alt_maps = {}
        for sym in alts:
            try:
                alt_maps[sym] = _fetch_yahoo_closes(sym, 1583020800)
            except Exception:
                pass
        btc_base_anchor = _latest_on_or_before(btc, base_end)
        if btc_base_anchor and btc_idx[-1] and len(alt_maps) >= 5:
            last_btc_date = max(btc.keys())
            cur = dt.date.fromisoformat(base_end) + dt.timedelta(days=7)
            end_d = dt.date.fromisoformat(last_btc_date)
            ext = []
            while cur <= end_d:
                ext.append(cur.isoformat())
                cur += dt.timedelta(days=7)
            if not ext or ext[-1] < last_btc_date:
                ext.append(last_btc_date)
            base_ratios = {}
            for sym, mp in alt_maps.items():
                ap = _latest_on_or_before(mp, base_end)
                if ap:
                    base_ratios[sym] = ap / btc_base_anchor
            k_btc = _opt_float(keep[-1][1]) or 951.18
            k_med = _opt_float(keep[-1][2]) or 11.26
            k_p25 = _opt_float(keep[-1][3]) or 3.26
            k_p75 = _opt_float(keep[-1][4]) or 58.54
            for ds in ext:
                bp = _latest_on_or_before(btc, ds)
                if not bp:
                    continue
                rels = []
                for sym, br in base_ratios.items():
                    ap = _latest_on_or_before(alt_maps[sym], ds)
                    if ap and br > 0:
                        rels.append((ap / bp) / br)
                if len(rels) >= 5:
                    rels.sort()
                    cats.append(ds)
                    btc_idx.append(round(k_btc * (bp / btc_base_anchor), 2))
                    med_alt.append(round(k_med * statistics.median(rels), 2))
                    p25_alt.append(round(k_p25 * float(np.percentile(rels, 25)), 2))
                    p75_alt.append(round(k_p75 * float(np.percentile(rels, 75)), 2))
    except Exception as exc:
        print(f"[wave4_batch5] WARN {gid}: live append skipped: {exc}", file=sys.stderr)

    write_csv(
        csv_p,
        ["week_date", "btc_usd_idx", "median_alt_in_btc_idx", "p25_alt_in_btc_idx", "p75_alt_in_btc_idx"],
        [[c, b, m, p25, p75] for c, b, m, p25, p75 in zip(cats, btc_idx, med_alt, p25_alt, p75_alt)],
    )

    title = "Since the COVID low (Mar 2020): Bitcoin up, altcoins down in BTC"
    src = f"Source: Yahoo Finance (16 Mar 2020 = 100; through {cats[-1]})"
    os.makedirs(os.path.dirname(_png_p(repo, gid)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    dts = [dt.datetime.strptime(c, "%Y-%m-%d") for c in cats]
    ax.fill_between(dts, p25_alt, p75_alt, color="#C4B5FD", alpha=0.35, zorder=2)
    ax.plot(dts, btc_idx, color="#F7931A", linewidth=2.8, zorder=4)
    ax.plot(dts, med_alt, color="#8B5CF6", linewidth=2.6, zorder=4)
    ax.scatter([dts[-1], dts[-1]], [btc_idx[-1], med_alt[-1]], color=["#F7931A", "#8B5CF6"], s=50, zorder=5)
    ax.axhline(100.0, color="#9CA3AF", linewidth=1.2, linestyle="--", zorder=2)
    ax.set_yscale("log")
    _style_ax(ax, "y")
    ax.set_title(_wrap_title(title, 58), loc="left", fontsize=19, fontweight="bold", color="#111827", pad=16)
    ax.set_ylabel("Index (16 Mar 2020 = 100, log)", fontsize=16, color="#374151", labelpad=10)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}" if v >= 1 else f"{v:.1f}"))
    span = (dts[-1] - dts[0]).days
    ax.set_xlim(dts[0], dts[-1] + dt.timedelta(days=int(span * 0.36)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.annotate(f"BTC (USD): {btc_idx[-1]:,.0f}", xy=(dts[-1], btc_idx[-1]), xytext=(8, 0),
                textcoords="offset points", va="center", ha="left", fontsize=15, fontweight="bold", color="#F7931A")
    ax.annotate(f"Median alt (in BTC): {med_alt[-1]:.1f}", xy=(dts[-1], med_alt[-1]), xytext=(8, 0),
                textcoords="offset points", va="center", ha="left", fontsize=15, fontweight="bold", color="#8B5CF6")
    fig.text(0.06, 0.022, src, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.11, right=0.96, top=0.86, bottom=0.14)
    fig.savefig(_png_p(repo, gid), dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [btc_idx, med_alt, p25_alt, p75_alt], src, title=title)
    return {"gid": gid, "tab": "64 BTC vs altcoins in BTC", "mode": "hybrid_live", "latest": f"BTC={btc_idx[-1]} ({cats[-1]})"}


# ---------------------------------------------------------------------------
# 5. 54674006 — 65 US robotaxi fleets by state (canonical CSV)
# ---------------------------------------------------------------------------
def build_us_robotaxi_fleets_by_state(repo: str) -> dict:
    gid = 54674006
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    disp_cats = ["Others" if c.startswith("Others") else c for c in cats]
    cols = [
        ("California", [_opt_float(r[1]) for r in rows], "#F7931A"),
        ("Texas", [_opt_float(r[2]) for r in rows], "#8B5CF6"),
        ("Arizona", [_opt_float(r[3]) for r in rows], "#FBC98A"),
        ("Florida", [_opt_float(r[4]) for r in rows], "#C4B5FD"),
        ("Georgia", [_opt_float(r[5]) for r in rows], "#B86A0C"),
        ("Nevada", [_opt_float(r[6]) for r in rows], "#5B34C4"),
        ("Other", [_opt_float(r[7]) for r in rows], "#D9D9D9"),
    ]
    title = "US robotaxi fleets by state"
    src = "Source: State DMV / AV fleet disclosures (CA CPUC, TX DMV, AZ/FL/GA/NV)"
    _render_column_chart(
        _png_p(repo, gid),
        title,
        "Registered AV vehicles",
        disp_cats,
        cols,
        src,
        stacked=True,
        y_formatter=lambda v, _: f"{v:,.0f}",
        y_max=5900.0,
        bar_label_fmt=lambda v: f"{v:,.0f}",
        legend=True,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [c[1] for c in cols], src, title=title)
    return {"gid": gid, "tab": "65 US robotaxi fleets by state", "mode": "canonical", "latest": f"Waymo={sum(x or 0 for x in [c[1][0] for c in cols]):,.0f}"}


# ---------------------------------------------------------------------------
# 6. 820312065 — 68 SATA-STRC volume ratio (LIVE Yahoo Finance)
# ---------------------------------------------------------------------------
def build_sata_strc_volume_ratio(repo: str) -> dict:
    gid = 820312065
    sata_cv = _fetch_yahoo_daily_cv("SATA", 1756684800)  # 2025-09-01
    strc_cv = _fetch_yahoo_daily_cv("STRC", 1756684800)
    sata_dv = {d: c * v for d, c, v in sata_cv if v > 0}
    strc_dv = {d: c * v for d, c, v in strc_cv if v > 0}
    common = sorted(set(sata_dv.keys()) & set(strc_dv.keys()))

    cats: List[str] = []
    ratios: List[float] = []
    for i in range(29, len(common)):
        win = common[i - 29 : i + 1]
        avg_sata = sum(sata_dv[d] for d in win) / 30.0
        avg_strc = sum(strc_dv[d] for d in win) / 30.0
        if avg_strc > 0:
            cats.append(common[i])
            ratios.append(round(avg_sata / avg_strc, 4))

    write_csv(_csv_p(repo, gid), ["date", "sata_strc_30d_vol_ratio"], [[c, r] for c, r in zip(cats, ratios)])
    title = f"SATA vs STRC: ratio of 30-day average dollar volume ({ratios[-1]:.2f}x)"
    src = f"Source: Yahoo Finance (SATA & STRC 30-day rolling avg dollar volume, through {cats[-1]})"
    render_minimalist_line_chart(
        _png_p(repo, gid),
        title,
        "SATA ÷ STRC",
        [LineSeries("SATA/STRC ratio", cats, ratios, color="#F7931A", end_label_fmt=lambda v: f"{v:.2f}x")],
        src,
        y_tick_formatter=lambda v, _: f"{v:.2f}x",
        y_min=0.0,
        y_max=max(ratios) * 1.18,
        right_pad_frac=0.14,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [ratios], src, title=title)
    return {"gid": gid, "tab": "68 SATA-STRC volume ratio", "mode": "live", "latest": f"{ratios[-1]:.4f} ({cats[-1]})"}


# ---------------------------------------------------------------------------
# 7. 1457451809 — 70 MSTR and STRC ATM proceeds (canonical SEC 8-K CSV)
# ---------------------------------------------------------------------------
def build_mstr_and_strc_atm_proceeds(repo: str) -> dict:
    gid = 1457451809
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    mstr_m = [_opt_float(r[1]) for r in rows]
    strc_m = [_opt_float(r[2]) for r in rows]
    title = "MSTR and STRC weekly ATM proceeds ($M)"
    src = f"Source: Strategy SEC Form 8-K filings (through {cats[-1]})"
    _render_column_chart(
        _png_p(repo, gid),
        title,
        "$ millions",
        cats,
        [("MSTR", mstr_m, "#F7931A"), ("STRC", strc_m, "#8B5CF6")],
        src,
        stacked=True,
        y_formatter=lambda v, _: f"${v:,.0f}M",
        x_tick_step=7,
        x_rot=30,
        legend=True,
        bottom_pad=0.20,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [mstr_m, strc_m], src, title=title)
    return {"gid": gid, "tab": "70 MSTR and STRC ATM proceeds", "mode": "canonical", "latest": f"{cats[-1]}"}


# ---------------------------------------------------------------------------
# 8. 1639210623 — 72 BTC dominance ex-stables (Hybrid LIVE: canonical + CoinGecko /global)
# ---------------------------------------------------------------------------
def build_btc_dominance_ex_stables(repo: str) -> dict:
    gid = 1639210623
    csv_p = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_p)
    base_end = "2026-12-14"
    keep = [r for r in rows if r[0] <= base_end]
    cats = [r[0] for r in keep]
    vals = [float(r[1]) for r in keep]

    try:
        r = subprocess.run(
            ["curl", "-4", "-sSL", "--max-time", "15", "https://api.coingecko.com/api/v3/global"],
            capture_output=True,
            text=True,
            check=True,
        )
        mcp = json.loads(r.stdout).get("data", {}).get("market_cap_percentage", {})
        btc_p = float(mcp["btc"])
        usdt_p = float(mcp.get("usdt", 0.0))
        usdc_p = float(mcp.get("usdc", 0.0))
        live_dom = round(btc_p / (100.0 - usdt_p - usdc_p) * 100.0, 2)
        today_str = dt.date.today().isoformat()
        if today_str > cats[-1]:
            cats.append(today_str)
            vals.append(live_dom)
    except Exception as exc:
        print(f"[wave4_batch5] WARN {gid}: CoinGecko /global skipped: {exc}", file=sys.stderr)

    write_csv(csv_p, ["week_date", "btc_dom_ex_stables_pct"], [[c, v] for c, v in zip(cats, vals)])
    title = f"Bitcoin dominance ex-stablecoins ({vals[-1]:.1f}%)"
    src = f"Source: CoinGecko market cap dominance ex-USDT/USDC (through {cats[-1]})"
    os.makedirs(os.path.dirname(_png_p(repo, gid)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    dts = [dt.datetime.strptime(c, "%Y-%m-%d") for c in cats]
    ax.fill_between(dts, 38.0, vals, color="#F7931A", alpha=0.22, zorder=2)
    ax.plot(dts, vals, color="#F7931A", linewidth=2.6, zorder=4)
    ax.scatter([dts[-1]], [vals[-1]], color="#F7931A", s=54, zorder=5)
    _style_ax(ax, "y")
    ax.set_title(title, loc="left", fontsize=19, fontweight="bold", color="#111827", pad=16)
    ax.set_ylabel("BTC dominance ex-stablecoins (%)", fontsize=16, color="#374151", labelpad=10)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.set_ylim(38.0, 78.0)
    span = (dts[-1] - dts[0]).days
    ax.set_xlim(dts[0], dts[-1] + dt.timedelta(days=int(span * 0.14)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.annotate(f"{vals[-1]:.1f}%", xy=(dts[-1], vals[-1]), xytext=(8, 0),
                textcoords="offset points", va="center", ha="left", fontsize=15, fontweight="bold", color="#F7931A")
    fig.text(0.06, 0.022, src, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.11, right=0.96, top=0.88, bottom=0.14)
    fig.savefig(_png_p(repo, gid), dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "72 BTC dominance ex-stables", "mode": "hybrid_live", "latest": f"{vals[-1]:.2f}% ({cats[-1]})"}


# ---------------------------------------------------------------------------
# 9. 817552047 — 73 US ETF BTC holdings (canonical CSV)
# ---------------------------------------------------------------------------
def build_us_etf_btc_holdings(repo: str) -> dict:
    gid = 817552047
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    vals = [float(r[1]) for r in rows]
    tot = sum(vals)
    title = f"U.S. spot Bitcoin ETF holdings ({tot / 1e6:.2f}M BTC total)"
    src = "Source: US spot Bitcoin ETF issuer daily holdings disclosures"
    _render_hbar_chart(
        _png_p(repo, gid),
        title,
        "BTC held",
        cats,
        vals,
        src,
        val_fmt=lambda v: f"{v:,.0f}",
        x_formatter=lambda v, _: f"{v / 1000:.0f}K" if v > 0 else "0",
        left_pad=0.30,
        figsize=(12.8, 8.2),
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "73 US ETF BTC holdings", "mode": "canonical", "latest": f"total={tot:,.0f} BTC"}


# ---------------------------------------------------------------------------
# 10. 530554790 — 75 CoreWeave backlog vs revenue (canonical CSV)
# ---------------------------------------------------------------------------
def build_coreweave_backlog_vs_revenue(repo: str) -> dict:
    gid = 530554790
    csv_path = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_path)
    try:
        live = fetch_coreweave_quarterly_rpo_rev()
        if live and rows:
            def _qk(q: str) -> Tuple[int, int]:
                p = q.split()
                return (int(p[1]), int(p[0][1:]))
            by_q = {r[0]: r for r in rows}
            last_k = _qk(rows[-1][0])
            changed = False
            for ql, rpo_b, rev_b in live:
                if _qk(ql) > last_k:
                    by_q[ql] = [ql, f"{rpo_b:g}", f"{rev_b:g}"]
                    changed = True
            if changed:
                rows = [by_q[q] for q in sorted(by_q, key=_qk)]
                write_csv(csv_path, ["quarter", "backlog_rpo_usd_b", "quarterly_revenue_usd_b"], rows)
    except Exception:
        pass
    cats = [r[0] for r in rows]
    backlog = [float(r[1]) for r in rows]
    rev = [float(r[2]) for r in rows]
    title = rf"CoreWeave: backlog (\${backlog[-1]:.1f}B) vs quarterly revenue (\${rev[-1]:.2f}B)"
    src = "Source: CoreWeave SEC 10-Q/10-K filings & earnings releases (USD billions)"
    _render_column_chart(
        _png_p(repo, gid),
        title,
        "USD billions",
        cats,
        [("Backlog (RPO)", backlog, "#F7931A"), ("Quarterly revenue", rev, "#8B5CF6")],
        src,
        grouped=True,
        y_formatter=lambda v, _: f"${v:.0f}B",
        y_max=max(backlog) * 1.18,
        bar_label_fmt=lambda v: f"${v:.1f}B" if v >= 10 else f"${v:.2f}B",
        legend=True,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [backlog, rev], src, title=title.replace("\\$", "$"))
    return {"gid": gid, "tab": "75 CoreWeave backlog vs revenue", "mode": "canonical", "latest": f"RPO=${backlog[-1]}B"}


# ---------------------------------------------------------------------------
# 11. 1793142140 — 76 Neocloud capex vs revenue (canonical CSV)
# ---------------------------------------------------------------------------
def build_neocloud_capex_vs_revenue(repo: str) -> dict:
    gid = 1793142140
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    capex = [float(r[1]) for r in rows]
    rev = [float(r[2]) for r in rows]
    title = "Neocloud capex vs revenue, Q2 2026 ($M)"
    src = "Source: Company Q2 2026 SEC 10-Q filings & earnings releases (USD millions)"
    _render_column_chart(
        _png_p(repo, gid),
        title,
        "USD millions",
        cats,
        [("Capex", capex, "#F7931A"), ("Revenue", rev, "#8B5CF6")],
        src,
        grouped=True,
        y_formatter=lambda v, _: f"${v:,.0f}M",
        y_max=max(capex) * 1.18,
        bar_label_fmt=lambda v: f"${v:,.0f}M",
        legend=True,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [capex, rev], src, title=title)
    return {"gid": gid, "tab": "76 Neocloud capex vs revenue", "mode": "canonical", "latest": f"CRWV capex=${capex[0]:,.0f}M"}


# ---------------------------------------------------------------------------
# 12. 1479637352 — 77 Neocloud debt vs cash (canonical CSV)
# ---------------------------------------------------------------------------
def build_neocloud_debt_vs_cash(repo: str) -> dict:
    gid = 1479637352
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    debt = [float(r[1]) for r in rows]
    cash = [float(r[2]) for r in rows]
    title = "Neocloud debt vs cash ($B)"
    src = "Source: Company SEC 10-Q balance sheets (USD billions)"
    _render_column_chart(
        _png_p(repo, gid),
        title,
        "USD billions",
        cats,
        [("Debt", debt, "#F7931A"), ("Cash", cash, "#8B5CF6")],
        src,
        grouped=True,
        y_formatter=lambda v, _: f"${v:.0f}B",
        y_max=max(debt) * 1.18,
        bar_label_fmt=lambda v: f"${v:.1f}B",
        legend=True,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [debt, cash], src, title=title)
    return {"gid": gid, "tab": "77 Neocloud debt vs cash", "mode": "canonical", "latest": f"CRWV debt=${debt[0]:.1f}B"}


# ---------------------------------------------------------------------------
# 13. 247483864 — 82 BTC $100/month DCA (LIVE Coin Metrics table PNG)
# ---------------------------------------------------------------------------
def build_btc_100_month_dca(repo: str) -> dict:
    gid = 247483864
    prices = _fetch_coinmetrics_btc_price()
    latest_cm = max(prices.keys())
    today = dt.date.fromisoformat(latest_cm)

    btc_held = 0.0
    invested = 0.0
    monthly_snaps: List[Tuple[str, float, float, float, float]] = []
    y, m = 2014, 1
    while dt.date(y, m, 1) <= today:
        ds = f"{y:04d}-{m:02d}-01"
        px = _latest_on_or_before(prices, ds)
        if px and px > 0:
            btc_held += 100.0 / px
            invested += 100.0
            val = btc_held * px
            monthly_snaps.append((ds, px, btc_held, invested, val))
        m += 1
        if m == 13:
            m = 1
            y += 1

    write_csv(
        _csv_p(repo, gid),
        ["date", "btc_price_usd", "btc_held", "amount_invested_usd", "portfolio_value_usd"],
        [[d, round(px, 2), round(bh, 6), int(inv), round(val, 2)] for d, px, bh, inv, val in monthly_snaps],
    )

    by_d = {r[0]: r for r in monthly_snaps}
    pick_dates = [f"{yr}-01-01" for yr in range(2014, today.year + 1) if f"{yr}-01-01" in by_d]
    if "2025-10-01" in by_d and "2025-10-01" not in pick_dates:
        pick_dates.append("2025-10-01")
    latest_m_date = monthly_snaps[-1][0]
    if latest_m_date not in pick_dates:
        pick_dates.append(latest_m_date)
    pick_dates.sort()

    tbl_rows = []
    for ds in pick_dates:
        _, px, bh, inv, val = by_d[ds]
        d_obj = dt.date.fromisoformat(ds)
        lbl = f"{d_obj.strftime('%b')} {d_obj.day} {d_obj.year}"
        tbl_rows.append([lbl, f"${px:,.2f}", f"{bh:.6f}", f"${inv:,.0f}", f"${val:,.0f}"])

    last_d, last_px, last_bh, last_inv, last_val = monthly_snaps[-1]
    title = "If you invested $100/month in Bitcoin since 2014 and never sold"
    src = f"Source: Coin Metrics BTC daily closes; $100 bought on the 1st of each month; latest = {_fmt_date_short(last_d)}"
    _render_table_png(
        _png_p(repo, gid),
        title,
        ["Date", "BTC price", "BTC held", "Amount\ninvested", "Portfolio\nvalue"],
        tbl_rows,
        src,
        col_widths=[1.4, 1.35, 1.35, 1.3, 1.4],
        col_aligns=["left", "center", "center", "center", "center"],
        figsize=(11.8, 9.2),
        font_size=15,
        header_font_size=15,
        title_wrap=52,
        has_total_row=True,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    return {"gid": gid, "tab": "82 BTC $100/month DCA", "mode": "live_table", "latest": f"${last_val:,.0f} on {last_d}"}


# ---------------------------------------------------------------------------
# 14. 978808662 — 84 STRC buybacks share of volume (canonical CSV)
# ---------------------------------------------------------------------------
def build_strc_buybacks_share_of_volume(repo: str) -> dict:
    gid = 978808662
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    vals = [float(r[1]) for r in rows]
    pcts = [v * 100.0 for v in vals]
    title = f"Strategy's STRC buybacks as a share of weekly STRC volume (latest: {pcts[-1]:.1f}%)"
    src = f"Source: Strategy SEC Form 8-K filings & Nasdaq STRC volume (through {cats[-1]})"
    _render_column_chart(
        _png_p(repo, gid),
        title,
        "Buyback share of weekly volume (%)",
        cats,
        [("Buyback share", pcts, "#F7931A")],
        src,
        y_formatter=lambda v, _: f"{v:.0f}%",
        y_max=max(pcts) * 1.18,
        x_tick_step=2,
        x_rot=30,
        bottom_pad=0.20,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "84 STRC buybacks share of volume", "mode": "canonical", "latest": f"{pcts[-1]:.1f}%"}


# ---------------------------------------------------------------------------
# 15. 549787515 — 85 IBIT 30d avg dollar volume (LIVE Yahoo Finance)
# ---------------------------------------------------------------------------
def build_ibit_30d_avg_dollar_volume(repo: str) -> dict:
    gid = 549787515
    cv = _fetch_yahoo_daily_cv("IBIT", 1704067200)  # 2024-01-01
    dvs = [(d, c * v / 1e6) for d, c, v in cv if v > 0]
    all_dates: List[str] = []
    all_vals: List[float] = []
    for i in range(29, len(dvs)):
        avg_m = sum(x[1] for x in dvs[i - 29 : i + 1]) / 30.0
        all_dates.append(dvs[i][0])
        all_vals.append(round(avg_m, 1))

    cats = all_dates[::5]
    vals = all_vals[::5]
    if cats[-1] != all_dates[-1]:
        cats.append(all_dates[-1])
        vals.append(all_vals[-1])

    write_csv(_csv_p(repo, gid), ["date", "ibit_30d_avg_dollar_vol_usd_m"], [[c, v] for c, v in zip(cats, vals)])
    title = f"IBIT 30-day average daily trading volume (${vals[-1] / 1000:.2f}B)"
    src = f"Source: Yahoo Finance (IBIT close × volume, 30-day rolling avg, through {cats[-1]})"
    render_minimalist_line_chart(
        _png_p(repo, gid),
        title,
        "30-day avg daily volume",
        [LineSeries("IBIT 30d avg", cats, vals, color="#4285F4", end_label_fmt=lambda v: f"${v / 1000:.2f}B")],
        src,
        y_tick_formatter=lambda v, _: f"${v / 1000:.1f}B" if v >= 1000 else f"${v:.0f}M",
        y_min=0.0,
        y_max=max(vals) * 1.16,
        right_pad_frac=0.14,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "85 IBIT 30d avg dollar volume", "mode": "live", "latest": f"${vals[-1]:,.1f}M ({cats[-1]})"}


# ---------------------------------------------------------------------------
# 16. 947227357 — 86 FDA novel drug approvals (canonical CSV)
# ---------------------------------------------------------------------------
def build_fda_novel_drug_approvals(repo: str) -> dict:
    gid = 947227357
    csv_path = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_path)
    cur_yr = dt.date.today().year
    try:
        cnt = fetch_fda_novel_drug_approvals(cur_yr)
        if cnt is not None:
            ytd_label = f"{cur_yr} YTD"
            if rows and rows[-1][0].startswith(str(cur_yr)):
                rows[-1] = [ytd_label, str(cnt)]
            else:
                # Finalize previous year label if it still says YTD
                if rows and rows[-1][0].endswith(" YTD"):
                    prev_yr = int(rows[-1][0].split()[0])
                    prev_cnt = fetch_fda_novel_drug_approvals(prev_yr)
                    rows[-1] = [str(prev_yr), str(prev_cnt if prev_cnt is not None else rows[-1][1])]
                rows.append([ytd_label, str(cnt)])
            write_csv(csv_path, ["year", "approvals"], rows)
    except Exception:
        pass
    cats = [r[0] for r in rows]
    vals = [float(r[1]) for r in rows]
    title = f"FDA novel drug approvals by year ({cats[-1]}: {vals[-1]:.0f})"
    src = f"Source: U.S. FDA CDER Novel Drug Approvals annual reports ({cats[0]}–{cats[-1]})"
    _render_column_chart(
        _png_p(repo, gid),
        title,
        "Novel drug approvals",
        cats,
        [("Approvals", vals, "#F7931A")],
        src,
        y_formatter=lambda v, _: f"{v:.0f}",
        y_max=max(vals) * 1.15,
        x_tick_step=5,
        x_rot=30,
        bottom_pad=0.20,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "86 FDA novel drug approvals", "mode": "canonical", "latest": f"2026 YTD={vals[-1]:.0f}"}


# ---------------------------------------------------------------------------
# 17. 185222515 — 87 Neocloud debt vs market cap (Hybrid LIVE: canonical debt + Yahoo prices)
# ---------------------------------------------------------------------------
def build_neocloud_debt_vs_market_cap(repo: str) -> dict:
    gid = 185222515
    csv_p = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_p)
    start_u = int(time.time()) - 86400 * 30
    updated_rows = []
    items = []
    asof = ""
    for r in rows:
        comp, sym, debt_b, base_mcap_b, base_px, base_d = r[0], r[1], float(r[2]), float(r[3]), float(r[4]), r[5]
        old_pct = float(r[6])
        try:
            mp = _fetch_yahoo_closes(sym, start_u)
            ld = max(mp.keys())
            if ld > asof:
                asof = ld
            live_mcap_b = base_mcap_b * (mp[ld] / base_px)
            pct = round(debt_b / live_mcap_b * 100.0, 1)
        except Exception as exc:
            print(f"[wave4_batch5] WARN {gid} {sym}: {exc}", file=sys.stderr)
            pct = old_pct
        items.append((pct, comp, sym, debt_b, base_mcap_b, base_px, base_d))

    items.sort(key=lambda x: x[0], reverse=True)
    for pct, comp, sym, debt_b, base_mcap_b, base_px, base_d in items:
        updated_rows.append([comp, sym, debt_b, base_mcap_b, base_px, base_d, pct])
    write_csv(
        csv_p,
        ["company", "ticker", "debt_usd_b", "base_mcap_usd_b", "base_price_usd", "base_date", "debt_pct_mcap"],
        updated_rows,
    )
    cats = [x[1] for x in items]
    vals = [x[0] for x in items]
    asof_lbl = _fmt_date_short(asof) if asof else "latest"
    title = f"Neocloud debt as % of market cap ({asof_lbl})"
    src = f"Source: SEC 10-Q balance sheet debt & Yahoo Finance market cap ({asof_lbl})"
    _render_hbar_chart(
        _png_p(repo, gid),
        title,
        "Debt ÷ Market Cap (%)",
        cats,
        vals,
        src,
        val_fmt=lambda v: f"{v:.1f}%",
        x_formatter=lambda v, _: f"{v:.0f}%",
        left_pad=0.24,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "87 Neocloud debt vs market cap", "mode": "hybrid_live", "latest": f"{cats[0]}={vals[0]}% ({asof})"}


# ---------------------------------------------------------------------------
# 18. 1953355223 — 88 BTC treasury amplification (Hybrid LIVE: canonical oblig + btctop100 & Yahoo BTC)
# ---------------------------------------------------------------------------
def build_btc_treasury_amplification(repo: str) -> dict:
    gid = 1953355223
    csv_p = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_p)
    btc_map = _fetch_btc_daily()
    asof = max(btc_map.keys())
    btc_px = btc_map[asof]
    b100 = _load_btctop100(repo)
    by_tk = {c.get("ticker"): float(c["btc"]) for c in (b100.get("companies") or []) if c.get("ticker")}

    items = []
    for r in rows:
        comp, tk, oblig_b, old_btc = r[0], r[1], float(r[2]), float(r[3])
        btc_held = by_tk.get(tk, old_btc)
        amp = round((oblig_b * 1e9) / (btc_held * btc_px) * 100.0, 2)
        items.append((amp, comp, tk, oblig_b, int(round(btc_held))))

    items.sort(key=lambda x: x[0], reverse=True)
    write_csv(
        csv_p,
        ["company", "ticker", "debt_plus_pref_usd_b", "btc_held", "amplification_pct"],
        [[comp, tk, oblig_b, bh, amp] for amp, comp, tk, oblig_b, bh in items],
    )
    cats = [x[1] for x in items]
    vals = [x[0] for x in items]
    title = f"Bitcoin treasury amplification ({_fmt_date_short(asof)})"
    src = f"Source: SEC/TSE/RNS filings, btctop100.json & Yahoo BTC-USD (${btc_px:,.0f}); formula: (debt + pref) ÷ BTC value"
    _render_column_chart(
        _png_p(repo, gid),
        title,
        "Amplification (%)",
        cats,
        [("Amplification %", vals, "#F7931A")],
        src,
        y_formatter=lambda v, _: f"{v:.0f}%",
        y_max=max(vals) * 1.18,
        bar_label_fmt=lambda v: f"{v:.1f}%",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "88 BTC treasury amplification", "mode": "hybrid_live", "latest": f"{cats[0]}={vals[0]}% ({asof})"}


# ---------------------------------------------------------------------------
# 19. 1135406116 — 89 US interest expense (canonical US Treasury CSV)
# ---------------------------------------------------------------------------
def build_us_interest_expense(repo: str) -> dict:
    gid = 1135406116
    csv_path = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_path)
    try:
        live = fetch_treasury_interest_expense_by_fy(min_fy=2018)
        if live:
            by_fy = {r[0]: float(r[1]) for r in rows if r}
            for fy, v in live.items():
                by_fy[fy] = v
            rows = [[fy, f"{by_fy[fy]:g}"] for fy in sorted(by_fy.keys())]
            write_csv(csv_path, ["fiscal_year", "interest_expense_usd_b"], rows)
    except Exception:
        pass
    cats = [r[0] for r in rows]
    vals = [float(r[1]) for r in rows]
    title = f"US interest expense on federal debt: ${vals[-1]:,.0f}B in {cats[-1]}"
    src = "Source: U.S. Treasury Monthly Treasury Statement (gross interest on Treasury debt securities, fiscal years)"
    _render_column_chart(
        _png_p(repo, gid),
        title,
        "USD billions (fiscal year)",
        cats,
        [("Interest expense ($B)", vals, "#F7931A")],
        src,
        y_formatter=lambda v, _: f"${v:,.0f}B",
        y_max=max(vals) * 1.16,
        bar_label_fmt=lambda v: f"${v:,.0f}B",
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "89 US interest expense", "mode": "canonical", "latest": f"{cats[-1]}=${vals[-1]}B"}


# ---------------------------------------------------------------------------
# 20. 956514556 — 90 Public cos vs US ETFs BTC (Hybrid LIVE: canonical + btctop100.json)
# ---------------------------------------------------------------------------
def build_public_cos_vs_us_etfs_btc(repo: str) -> dict:
    gid = 956514556
    csv_p = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_p)
    hist = [r for r in rows if not r[0].startswith("Today")]
    etf_latest_fallback = float(rows[-1][1])
    try:
        _, etf_rows = _read_csv_rows(_csv_p(repo, 817552047))
        etf_latest = sum(float(r[1]) for r in etf_rows)
    except Exception:
        etf_latest = etf_latest_fallback

    b100 = _load_btctop100(repo)
    pub_latest = sum(float(c.get("btc") or 0.0) for c in (b100.get("companies") or []))
    today_lbl = f"Today ({dt.date.today().strftime('%m/%d/%y').lstrip('0').replace('/0', '/')})"

    out_rows = hist + [[today_lbl, int(round(etf_latest)), int(round(pub_latest))]]
    write_csv(csv_p, ["date_label", "us_spot_etfs_btc", "public_companies_btc"], out_rows)

    cats = [r[0] for r in out_rows]
    etf_s = [float(r[1]) for r in out_rows]
    pub_s = [float(r[2]) for r in out_rows]

    os.makedirs(os.path.dirname(_png_p(repo, gid)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    x = np.arange(len(cats))
    ax.plot(x, etf_s, color="#4285F4", linewidth=2.8, marker="o", markersize=5, zorder=4)
    ax.plot(x, pub_s, color="#EA4335", linewidth=2.8, marker="o", markersize=5, zorder=4)
    _style_ax(ax, "y")
    title = "Bitcoin held: public companies vs US spot ETFs"
    ax.set_title(title, loc="left", fontsize=19, fontweight="bold", color="#111827", pad=16)
    ax.set_ylabel("BTC held", fontsize=16, color="#374151", labelpad=10)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v / 1e6:.2f}M" if v >= 1e6 else f"{v / 1e3:.0f}K"))
    ax.set_ylim(0, max(max(etf_s), max(pub_s)) * 1.16)
    ax.set_xlim(-0.3, len(cats) + 2.1)
    tick_idx = list(range(0, len(cats), 2))
    if (len(cats) - 1) not in tick_idx:
        tick_idx.append(len(cats) - 1)
    ax.set_xticks(tick_idx)
    ax.set_xticklabels([cats[i] for i in tick_idx], fontsize=15, rotation=25, ha="right")

    y_etf, y_pub = etf_s[-1], pub_s[-1]
    gap = max(max(etf_s), max(pub_s)) * 0.08
    if abs(y_etf - y_pub) < gap:
        if y_etf >= y_pub:
            y_etf += gap * 0.5
            y_pub -= gap * 0.5
        else:
            y_pub += gap * 0.5
            y_etf -= gap * 0.5
    ax.annotate(f"US ETFs: {etf_s[-1] / 1e6:.2f}M", xy=(x[-1], y_etf), xytext=(8, 0),
                textcoords="offset points", va="center", ha="left", fontsize=15, fontweight="bold", color="#4285F4")
    ax.annotate(f"Public cos: {pub_s[-1] / 1e6:.2f}M", xy=(x[-1], y_pub), xytext=(8, 0),
                textcoords="offset points", va="center", ha="left", fontsize=15, fontweight="bold", color="#EA4335")

    src = f"Source: btctop100.json & US spot ETF issuer disclosures ({today_lbl})"
    fig.text(0.06, 0.022, src, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.11, right=0.96, top=0.88, bottom=0.19)
    fig.savefig(_png_p(repo, gid), dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [etf_s, pub_s], src, title=title)
    return {"gid": gid, "tab": "90 Public cos vs US ETFs BTC", "mode": "hybrid_live", "latest": f"Pub={pub_latest:,.0f} ETF={etf_latest:,.0f}"}


# ---------------------------------------------------------------------------
# 21. 1146906291 — 91 Price changes since 2000 (Hybrid LIVE: canonical BLS + Live BLS API v1)
# ---------------------------------------------------------------------------
def build_price_changes_since_2000(repo: str) -> dict:
    gid = 1146906291
    csv_p = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_p)
    base_end = "2026-09-01"
    keep = [r for r in rows if r[0] <= base_end]
    cats = [r[0] for r in keep]
    s_hosp = [_opt_float(r[1]) for r in keep]
    s_tuit = [_opt_float(r[2]) for r in keep]
    s_wage = [_opt_float(r[3]) for r in keep]
    s_cpi = [_opt_float(r[4]) for r in keep]
    s_tv = [_opt_float(r[5]) for r in keep]

    BLS_BASE = {
        "CUUR0000SEMD01": 112.6,   # Hospital Services
        "CUUR0000SEEB01": 326.0,   # College Tuition and Fees
        "CES0500000008": 13.74,    # Average Hourly Wages (production & nonsupervisory, SA)
        "CUUR0000SA0": 168.8,      # Overall Inflation (CPI-U NSA)
        "CUUR0000SERA01": 5115.9,  # Televisions
    }
    try:
        cur_year = dt.date.today().year
        r = subprocess.run(
            [
                "curl", "-4", "-sSL", "--max-time", "20",
                "-H", "Content-Type: application/json",
                "-d", json.dumps({
                    "seriesid": list(BLS_BASE.keys()),
                    "startyear": "2026",
                    "endyear": str(cur_year),
                }),
                "https://api.bls.gov/publicAPI/v1/timeseries/data/",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        jd = json.loads(r.stdout)
        if jd.get("status") == "REQUEST_SUCCEEDED":
            by_sid: Dict[str, Dict[str, float]] = {}
            for s in jd.get("Results", {}).get("series", []):
                sid = s["seriesID"]
                b = BLS_BASE[sid]
                mp: Dict[str, float] = {}
                for obs in s.get("data", []):
                    per = obs.get("period", "")
                    if per.startswith("M") and per != "M13":
                        d_str = f"{obs['year']}-{per[1:]}-01"
                        mp[d_str] = round((float(obs["value"]) / b - 1.0) * 100.0, 2)
                by_sid[sid] = mp
            common_new = sorted(
                set.intersection(*(set(m.keys()) for m in by_sid.values()))
            )
            for ds in common_new:
                if ds <= base_end:
                    continue
                cats.append(ds)
                s_hosp.append(by_sid["CUUR0000SEMD01"][ds])
                s_tuit.append(by_sid["CUUR0000SEEB01"][ds])
                s_wage.append(by_sid["CES0500000008"][ds])
                s_cpi.append(by_sid["CUUR0000SA0"][ds])
                s_tv.append(by_sid["CUUR0000SERA01"][ds])
    except Exception as exc:
        print(f"[wave4_batch5] WARN {gid}: BLS API v1 skipped: {exc}", file=sys.stderr)

    write_csv(
        csv_p,
        ["month_date", "hospital_services_pct", "college_tuition_pct", "avg_hourly_wages_pct", "overall_inflation_pct", "tvs_pct"],
        [[c, "" if h is None else h, "" if t is None else t, "" if w is None else w, "" if o is None else o, "" if tv is None else tv] for c, h, t, w, o, tv in zip(cats, s_hosp, s_tuit, s_wage, s_cpi, s_tv)],
    )
    title = "US price changes since Jan. 2000 (%)"
    src = f"Source: U.S. Bureau of Labor Statistics (CPI-U & CES hourly wages, Jan 2000–{cats[-1][:7]})"
    render_minimalist_line_chart(
        _png_p(repo, gid),
        title,
        "Change since Jan 2000 (%)",
        [
            LineSeries("Hospital Services", cats, s_hosp, color="#4285F4", end_label_fmt=lambda v: f"Hospital: +{v:.0f}%"),
            LineSeries("College Tuition", cats, s_tuit, color="#EA4335", end_label_fmt=lambda v: f"Tuition: +{v:.0f}%"),
            LineSeries("Hourly Wages", cats, s_wage, color="#D97706", end_label_fmt=lambda v: f"Wages: +{v:.0f}%"),
            LineSeries("Overall CPI", cats, s_cpi, color="#16A34A", end_label_fmt=lambda v: f"CPI: +{v:.0f}%"),
            LineSeries("TVs", cats, s_tv, color="#7C3AED", end_label_fmt=lambda v: f"TVs: {v:.0f}%"),
        ],
        src,
        y_tick_formatter=lambda v, _: f"{v:+.0f}%" if v != 0 else "0%",
        y_min=-115.0,
        y_max=max(v for v in s_hosp if v is not None) * 1.12,
        hline=0.0,
        right_pad_frac=0.22,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [s_hosp, s_tuit, s_wage, s_cpi, s_tv], src, title=title)
    return {"gid": gid, "tab": "91 Price changes since 2000", "mode": "hybrid_live", "latest": f"Hosp={s_hosp[-1]}% ({cats[-1]})"}


# ---------------------------------------------------------------------------
# 22. 1193697114 — 92 Data center capacity (canonical CSV)
# ---------------------------------------------------------------------------
def build_data_center_capacity(repo: str) -> dict:
    gid = 1193697114
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    vals = [float(r[1]) for r in rows]
    title = f"Operational data center capacity by country (US: {vals[0]:.1f} GW)"
    src = "Source: Global operational data center capacity tracker (GW)"
    _render_hbar_chart(
        _png_p(repo, gid),
        title,
        "Operational capacity (GW)",
        cats,
        vals,
        src,
        val_fmt=lambda v: f"{v:.2f} GW",
        x_formatter=lambda v, _: f"{v:.0f}",
        left_pad=0.24,
        figsize=(12.8, 8.6),
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [vals], src, title=title)
    return {"gid": gid, "tab": "92 Data center capacity", "mode": "canonical", "latest": f"US={vals[0]} GW"}


# ---------------------------------------------------------------------------
# 23. 1373480110 — VIX vs S&P 500 (LIVE Yahoo Finance ^GSPC & ^VIX 10Y weekly)
# ---------------------------------------------------------------------------
def build_vix_vs_sp500(repo: str) -> dict:
    gid = 1373480110
    start_d = dt.date.today() - dt.timedelta(days=3652)
    start_u = int(dt.datetime(start_d.year, start_d.month, start_d.day, tzinfo=dt.timezone.utc).timestamp())
    gspc = _fetch_yahoo_closes("^GSPC", start_u)
    vix = _fetch_yahoo_closes("^VIX", start_u)
    common = sorted(set(gspc.keys()) & set(vix.keys()))

    by_week: Dict[Tuple[int, int], str] = {}
    for d in common:
        iso = dt.date.fromisoformat(d).isocalendar()
        by_week[(iso[0], iso[1])] = d
    wk_dates = [by_week[k] for k in sorted(by_week.keys())]
    sp_vals = [round(gspc[d], 2) for d in wk_dates]
    vix_vals = [round(vix[d], 2) for d in wk_dates]

    write_csv(_csv_p(repo, gid), ["week_date", "sp500_close", "vix_close"], [[d, s, v] for d, s, v in zip(wk_dates, sp_vals, vix_vals)])

    os.makedirs(os.path.dirname(_png_p(repo, gid)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax1 = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax1.set_facecolor("#FFFFFF")
    dts = [dt.datetime.strptime(d, "%Y-%m-%d") for d in wk_dates]
    ax1.plot(dts, sp_vals, color="#4285F4", linewidth=2.6, label="S&P 500", zorder=4)
    _style_ax(ax1, "y")
    ax1.set_ylabel("S&P 500", fontsize=16, color="#4285F4", fontweight="bold", labelpad=10)
    ax1.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax1.tick_params(axis="y", colors="#4285F4")

    ax2 = ax1.twinx()
    ax2.plot(dts, vix_vals, color="#EA4335", linewidth=1.8, alpha=0.85, label="VIX", zorder=3)
    ax2.spines["top"].set_visible(False)
    ax2.spines["left"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.spines["bottom"].set_visible(False)
    ax2.set_ylabel("VIX", fontsize=16, color="#EA4335", fontweight="bold", labelpad=10)
    ax2.tick_params(axis="y", labelsize=15, colors="#EA4335", length=0, pad=8)
    ax2.set_ylim(0, max(vix_vals) * 1.15)

    span = (dts[-1] - dts[0]).days
    ax1.set_xlim(dts[0], dts[-1] + dt.timedelta(days=int(span * 0.24)))
    ax1.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax1.annotate(f"S&P: {sp_vals[-1]:,.0f}", xy=(dts[-1], sp_vals[-1]), xytext=(8, 0),
                 textcoords="offset points", va="center", ha="left", fontsize=15, fontweight="bold", color="#4285F4")
    ax2.annotate(f"VIX: {vix_vals[-1]:.1f}", xy=(dts[-1], vix_vals[-1]), xytext=(8, 0),
                 textcoords="offset points", va="center", ha="left", fontsize=15, fontweight="bold", color="#EA4335")

    title = f"VIX ({vix_vals[-1]:.1f}) vs S&P 500 ({sp_vals[-1]:,.0f}), trailing 10 years"
    src = f"Source: Yahoo Finance (^GSPC & ^VIX weekly closes, through {wk_dates[-1]})"
    ax1.set_title(title, loc="left", fontsize=19, fontweight="bold", color="#111827", pad=16)
    fig.text(0.06, 0.022, src, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.11, right=0.90, top=0.88, bottom=0.14)
    fig.savefig(_png_p(repo, gid), dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, wk_dates, [sp_vals, vix_vals], src, title=title)
    return {"gid": gid, "tab": "VIX vs S&P 500", "mode": "live", "latest": f"SPX={sp_vals[-1]} VIX={vix_vals[-1]} ({wk_dates[-1]})"}


# ---------------------------------------------------------------------------
# 24. 572335799 — 95 Tesla revenue by year (canonical CSV)
# ---------------------------------------------------------------------------
def build_tesla_revenue_by_year(repo: str) -> dict:
    gid = 572335799
    csv_path = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_path)
    try:
        live = fetch_tesla_annual_revenue_bn()
        if live and rows:
            changed = False
            for r in rows:
                yr = int(float(r[0]))
                if yr in live and (r[1] == "" or abs(float(r[1]) - live[yr]) > 0.05):
                    r[1] = f"{live[yr]:g}"
                    r[2] = ""
                    changed = True
            if changed:
                write_csv(csv_path, ["year", "actual_usd_b", "estimate_usd_b"], rows)
    except Exception:
        pass
    cats = [r[0] for r in rows]
    disp_cats = [str(int(float(c))) for c in cats]
    actual = [_opt_float(r[1]) for r in rows]
    est = [_opt_float(r[2]) for r in rows]
    title = "Tesla revenue by year: actuals (2010–2025) & estimates (2026–2028)"
    src = "Source: Tesla SEC Form 10-K filings (2010–2025) & consensus estimates (2026–2028)"
    _render_column_chart(
        _png_p(repo, gid),
        title,
        "Revenue ($B)",
        disp_cats,
        [("Actual ($B)", actual, "#F7931A"), ("Estimate ($B)", est, "#8B5CF6")],
        src,
        y_formatter=lambda v, _: f"${v:.0f}B",
        y_max=max(v for v in (actual + est) if v is not None) * 1.15,
        x_tick_step=2,
        x_rot=30,
        legend=True,
        bottom_pad=0.19,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [actual, est], src, title=title)
    return {"gid": gid, "tab": "95 Tesla revenue by year", "mode": "canonical", "latest": f"2028E=${est[-1]:.1f}B"}


# ---------------------------------------------------------------------------
# 25. 818663135 — 96 SpaceX revenue by year (canonical CSV)
# ---------------------------------------------------------------------------
def build_spacex_revenue_by_year(repo: str) -> dict:
    gid = 818663135
    _, rows = _read_csv_rows(_csv_p(repo, gid))
    cats = [r[0] for r in rows]
    disp_cats = [str(int(float(c))) for c in cats]
    actual = [_opt_float(r[1]) for r in rows]
    est = [_opt_float(r[2]) for r in rows]
    title = "SpaceX revenue by year: actuals (2023–2025) & estimates (2026–2028)"
    src = "Source: SpaceX 424B4 prospectus (SEC); analyst consensus avg: Yahoo Finance & Koyfin, Dec 24, 2026"
    _render_column_chart(
        _png_p(repo, gid),
        title,
        "Revenue ($B)",
        disp_cats,
        [("Actual ($B)", actual, "#F7931A"), ("Estimate ($B)", est, "#8B5CF6")],
        src,
        y_formatter=lambda v, _: f"${v:.0f}B",
        y_max=max(v for v in (actual + est) if v is not None) * 1.16,
        bar_label_fmt=lambda v: f"${v:.1f}B",
        legend=True,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [actual, est], src, title=title)
    return {"gid": gid, "tab": "96 SpaceX revenue by year", "mode": "canonical", "latest": f"2028E=${est[-1]:.1f}B"}


# ---------------------------------------------------------------------------
# 26. 711535746 — 97 MSTR position Jun 1 vs now (Hybrid LIVE: canonical + btctop100 & Yahoo BTC-USD)
# ---------------------------------------------------------------------------
def build_mstr_position_jun1_vs_now(repo: str) -> dict:
    gid = 711535746
    csv_p = _csv_p(repo, gid)
    _, rows = _read_csv_rows(csv_p)
    cats = [r[0] for r in rows]
    may31 = [float(r[1]) for r in rows]
    latest = [float(r[2]) for r in rows]

    btc_map = _fetch_btc_daily()
    asof = max(btc_map.keys())
    btc_px = btc_map[asof]
    b100 = _load_btctop100(repo)
    mstr_btc = next((float(c["btc"]) for c in (b100.get("companies") or []) if c.get("ticker") == "MSTR"), 855000.0)
    latest[0] = round(mstr_btc * btc_px / 1e9, 4)

    write_csv(csv_p, ["metric", "may_31_2026_usd_b", "latest_usd_b"], [[c, m, l] for c, m, l in zip(cats, may31, latest)])
    asof_lbl = _fmt_date_short(asof)
    title = f"Strategy balance sheet ($B): May 31 vs {asof_lbl}"
    src = f"Source: Strategy SEC 8-K filings, btctop100.json ({mstr_btc:,.0f} BTC) & Yahoo BTC-USD (${btc_px:,.0f})"
    _render_column_chart(
        _png_p(repo, gid),
        title,
        "USD billions",
        cats,
        [("May 31, 2026", may31, "#9CA3AF"), (asof_lbl, latest, "#F7931A")],
        src,
        grouped=True,
        y_formatter=lambda v, _: f"${v:.0f}B",
        y_max=max(max(may31), max(latest)) * 1.18,
        bar_label_fmt=lambda v: f"${v:.1f}B",
        legend=True,
    )
    build_thumbnail(_png_p(repo, gid), _thumb_p(repo, gid))
    _update_existing_json(repo, gid, cats, [may31, latest], src, title=title, series_names=["May 31, 2026", asof_lbl])
    return {"gid": gid, "tab": "97 MSTR position Jun 1 vs now", "mode": "hybrid_live", "latest": f"BTC=${latest[0]:.2f}B ({asof})"}


BUILDERS = [
    build_ebitda_margin_tesla_vs_peers,
    build_quarterly_net_income_8q,
    build_ai_borrower_cds,
    build_btc_vs_altcoins_in_btc,
    build_us_robotaxi_fleets_by_state,
    build_sata_strc_volume_ratio,
    build_mstr_and_strc_atm_proceeds,
    build_btc_dominance_ex_stables,
    build_us_etf_btc_holdings,
    build_coreweave_backlog_vs_revenue,
    build_neocloud_capex_vs_revenue,
    build_neocloud_debt_vs_cash,
    build_btc_100_month_dca,
    build_strc_buybacks_share_of_volume,
    build_ibit_30d_avg_dollar_volume,
    build_fda_novel_drug_approvals,
    build_neocloud_debt_vs_market_cap,
    build_btc_treasury_amplification,
    build_us_interest_expense,
    build_public_cos_vs_us_etfs_btc,
    build_price_changes_since_2000,
    build_data_center_capacity,
    build_vix_vs_sp500,
    build_tesla_revenue_by_year,
    build_spacex_revenue_by_year,
    build_mstr_position_jun1_vs_now,
]


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    results = []
    for fn in BUILDERS:
        info = fn(repo)
        results.append(info)
        print(f"[wave4_batch5] OK {info['gid']} ({info['tab']}): {info}")
    return results


if __name__ == "__main__":
    run_all(REPO_DEFAULT)
