#!/usr/bin/env python3
"""Wave 1 Batch 4: final 15 bot3 (My Bot's Sheets) tabs migrated off Google Sheets.

Live-API automated (6):
  1. bot3/1770358701 — STRC Volume (4 charts: MoM, 30d avg, Market Cap $B, daily vol $M)
  2. bot3/1608508815 — SATA Volume (5 charts: MoM %, 30d avg, Market Cap $M, daily vol $M, Vol/Mcap)
  3. bot3/349949205  — Cash on Balance Sheets (canonical cash/BTC CSV + live BTC-USD price)
  4. bot3/1310881550 — BTC Company Flipping (live Yahoo prices scaled from calibrated shares + BTC-USD + SpaceX)
  5. bot3/1757954198 — Mag7 Plus (live Yahoo prices scaled from calibrated shares + BTC-USD + SpaceX)
  6. bot3/1832638460 — Global 10-Year Bonds (canonical 6-country weekly CSV + live FRED DGS10; 2 charts)

Canonical CSV/JSON-in-git (8):
  7. bot3/73825060   — BTCTC Top 100 (from btctop100.json -> centered table PNG + CSV)
  8. bot3/1469908655 — M0 by country and Bitcoin (from CSV -> centered table PNG)
  9. bot3/564771202  — mNAV Comparisons (from CSV -> centered table PNG)
 10. bot3/1145735379 — MSTR Debt (5 charts + 5 interactive JSONs from canonical CSVs)
 11. bot3/729377719  — MSTR Debt recording (charts 2 and 3 + 2 interactive JSONs from canonical CSV)
 12. bot3/1358850029 — SATA ATM (from CSV -> centered table PNG)
 13. bot3/771002940  — SATA BTC Purchase Estimates (from CSV -> centered table PNG)
 14. bot3/996995418  — STRC ATM (table-only: canonical CSV in git, NO PNG/thumb)
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import os
import sys
from typing import Dict, List, Optional, Sequence, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np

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
)

WORKBOOK = "My Bot's Sheets"


def _usd(v: float, fmt: str = ",.0f", suffix: str = "") -> str:
    return "$" + format(v, fmt) + suffix


def _read_existing_chart_id(repo: str, book: str, gid: int, n: int = 1) -> int:
    fname = f"{gid}.json" if n <= 1 else f"{gid}_{n}.json"
    path = os.path.join(repo, "static", "sheets", "data", book, fname)
    try:
        with open(path, encoding="utf-8") as f:
            return int(json.load(f).get("chartId", gid + n))
    except Exception:
        return int(gid) + int(n)


def _get_yahoo(cache: dict, sym: str, range_str: str = "2y") -> Dict[str, dict]:
    key = (sym, range_str)
    if key not in cache:
        cache[key] = fetch_yahoo_daily(sym, range_str)
    return cache[key]


def _latest_yahoo_close(cache: dict, sym: str) -> Tuple[str, float]:
    data = _get_yahoo(cache, sym, "1mo")
    if not data:
        raise RuntimeError(f"No Yahoo Finance data for {sym}")
    d = max(data.keys())
    return d, float(data[d]["c"])


def _write_json_full(
    repo: str,
    book: str,
    gid: int,
    n: int,
    chart_id: int,
    title: str,
    tab: str,
    categories: Sequence[str],
    y_axes: Sequence[dict],
    series_list: Sequence[dict],
    chart_type: str = "line",
    horizontal: bool = False,
    stacked: Optional[str] = None,
    x_title: str = "",
) -> str:
    now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fname = f"{gid}.json" if n <= 1 else f"{gid}_{n}.json"
    rel = f"sheets/data/{book}/{fname}"
    out_path = os.path.join(repo, "static", rel)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    doc = {
        "version": 1,
        "generated": now_iso,
        "supported": True,
        "book": book,
        "gid": int(gid),
        "n": int(n),
        "chartId": int(chart_id),
        "title": title,
        "subtitle": "",
        "type": chart_type,
        "horizontal": bool(horizontal),
        "stacked": stacked,
        "connectNulls": False,
        "legend": True,
        "categories": list(categories),
        "x": {"title": x_title},
        "y": list(y_axes),
        "series": list(series_list),
        "source": f"{WORKBOOK} · {tab}",
        "tab": tab,
        "workbook": WORKBOOK,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
    return rel


def _render_centered_table_png(
    out_png: str,
    title: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    source_line: str,
    col_widths: Optional[Sequence[float]] = None,
    col_align: Optional[Sequence[str]] = None,
    highlight_rows: Optional[Dict[int, str]] = None,
    fig_width: float = 13.5,
    row_height: float = 0.42,
    font_size: int = 15,
    header_font_size: int = 15,
) -> None:
    """Centered table PNG: even margins, left-justified title & tucked source line."""
    n_rows = len(rows)
    n_cols = len(headers)
    if col_widths is None:
        col_widths = [1.0 / n_cols] * n_cols
    else:
        s = sum(col_widths)
        col_widths = [w / s for w in col_widths]
    if col_align is None:
        col_align = ["left"] + ["right"] * (n_cols - 1)

    table_h = (n_rows + 1) * row_height
    top_pad = 0.95
    bot_pad = 0.60
    fig_h = max(4.2, table_h + top_pad + bot_pad)

    fig = plt.figure(figsize=(fig_width, fig_h), dpi=130)
    fig.patch.set_facecolor("white")
    margin_x = 0.05
    ax_left = margin_x
    ax_w = 1.0 - 2 * margin_x
    ax_bot = bot_pad / fig_h
    ax_h = table_h / fig_h
    ax = fig.add_axes([ax_left, ax_bot, ax_w, ax_h])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, n_rows + 1)
    ax.axis("off")

    fig.text(
        ax_left,
        (bot_pad + table_h + 0.25) / fig_h,
        title,
        fontsize=20,
        fontweight="bold",
        color="#111111",
        ha="left",
        va="bottom",
    )

    fig.text(
        ax_left,
        (bot_pad - 0.14) / fig_h,
        source_line,
        fontsize=11,
        color="#666666",
        ha="left",
        va="top",
    )

    y_hdr = n_rows
    ax.add_patch(plt.Rectangle((0, y_hdr), 1.0, 1.0, facecolor="#1F2937", edgecolor="none"))
    x_pos = 0.0
    for j, h in enumerate(headers):
        w = col_widths[j]
        al = col_align[j]
        tx = x_pos + (0.008 if al == "left" else (w - 0.008 if al == "right" else w / 2))
        ax.text(
            tx, y_hdr + 0.5, str(h),
            fontsize=header_font_size, fontweight="bold", color="white",
            ha=al, va="center", clip_on=True,
        )
        x_pos += w

    for i, r in enumerate(rows):
        y = n_rows - 1 - i
        bg = "#FFFFFF" if i % 2 == 0 else "#F8FAFC"
        if highlight_rows and i in highlight_rows:
            bg = highlight_rows[i]
        ax.add_patch(plt.Rectangle((0, y), 1.0, 1.0, facecolor=bg, edgecolor="none"))
        ax.plot([0, 1], [y, y], color="#E5E7EB", linewidth=0.7)
        x_pos = 0.0
        is_bold = bool(highlight_rows and i in highlight_rows)
        for j in range(n_cols):
            w = col_widths[j]
            al = col_align[j]
            val = str(r[j]) if j < len(r) else ""
            tx = x_pos + (0.008 if al == "left" else (w - 0.008 if al == "right" else w / 2))
            ax.text(
                tx, y + 0.5, val,
                fontsize=font_size, fontweight=("bold" if is_bold else "normal"),
                color="#111111", ha=al, va="center", clip_on=True,
            )
            x_pos += w

    ax.add_patch(plt.Rectangle((0, 0), 1.0, n_rows + 1, fill=False, edgecolor="#CBD5E1", linewidth=1.0))
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    fig.savefig(out_png, dpi=130, facecolor="white")
    plt.close(fig)


def _render_hbar_chart(
    out_png: str,
    title: str,
    labels: Sequence[str],
    values: Sequence[float],
    colors: Sequence[str],
    val_fmt,
    x_label: str,
    source_line: str,
) -> None:
    fig, ax = plt.subplots(figsize=(12.5, max(6.8, 0.48 * len(labels) + 2.0)), dpi=130)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    y_pos = np.arange(len(labels))
    bars = ax.barh(y_pos, values, color=colors, height=0.68, edgecolor="none")
    ax.set_yticks(y_pos)
    ax.set_yticklabels(labels, fontsize=15, color="#111111")
    ax.invert_yaxis()

    vmax = max(values) if values else 1.0
    ax.set_xlim(0, vmax * 1.18)
    for bar, v in zip(bars, values):
        ax.text(
            bar.get_width() + vmax * 0.015,
            bar.get_y() + bar.get_height() / 2,
            val_fmt(v),
            va="center", ha="left", fontsize=15, fontweight="bold", color="#111111",
        )

    ax.set_title(title, fontsize=20, fontweight="bold", color="#111111", loc="left", pad=16)
    if x_label:
        ax.set_xlabel(x_label, fontsize=15, color="#333333", labelpad=8)
    ax.tick_params(axis="x", labelsize=15, colors="#444444")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CCCCCC")
    ax.spines["bottom"].set_color("#CCCCCC")
    ax.xaxis.grid(True, linestyle="-", alpha=0.22, color="#AAAAAA")
    ax.set_axisbelow(True)

    fig.text(0.01, 0.01, source_line, fontsize=11, color="#666666", ha="left", va="bottom")
    plt.tight_layout(rect=[0.0, 0.04, 1.0, 1.0])
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    fig.savefig(out_png, dpi=130, facecolor="white")
    plt.close(fig)


def _render_stacked_hbar_chart(
    out_png: str,
    title: str,
    labels: Sequence[str],
    s1_vals: Sequence[float],
    s2_vals: Sequence[float],
    s1_name: str,
    s2_name: str,
    s1_color: str,
    s2_color: str,
    val_fmt,
    x_label: str,
    source_line: str,
) -> None:
    fig, ax = plt.subplots(figsize=(12.5, max(7.0, 0.50 * len(labels) + 2.1)), dpi=130)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    y_pos = np.arange(len(labels))
    a1 = np.array(s1_vals, dtype=float)
    a2 = np.array(s2_vals, dtype=float)
    ax.barh(y_pos, a1, color=s1_color, height=0.66, label=s1_name)
    ax.barh(y_pos, a2, left=a1, color=s2_color, height=0.66, label=s2_name)
    ax.set_yticks(y_pos)
    ax.set_yticklabels(labels, fontsize=15, color="#111111")
    ax.invert_yaxis()

    totals = a1 + a2
    vmax = float(np.max(totals)) if len(totals) else 1.0
    ax.set_xlim(0, vmax * 1.18)
    for y, tot in zip(y_pos, totals):
        ax.text(
            tot + vmax * 0.015, y, val_fmt(tot),
            va="center", ha="left", fontsize=15, fontweight="bold", color="#111111",
        )

    ax.set_title(title, fontsize=20, fontweight="bold", color="#111111", loc="left", pad=16)
    if x_label:
        ax.set_xlabel(x_label, fontsize=15, color="#333333", labelpad=8)
    ax.tick_params(axis="x", labelsize=15, colors="#444444")
    ax.legend(frameon=False, fontsize=15, loc="lower right")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CCCCCC")
    ax.spines["bottom"].set_color("#CCCCCC")
    ax.xaxis.grid(True, linestyle="-", alpha=0.22, color="#AAAAAA")
    ax.set_axisbelow(True)

    fig.text(0.01, 0.01, source_line, fontsize=11, color="#666666", ha="left", va="bottom")
    plt.tight_layout(rect=[0.0, 0.04, 1.0, 1.0])
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    fig.savefig(out_png, dpi=130, facecolor="white")
    plt.close(fig)


def _render_column_chart(
    out_png: str,
    title: str,
    categories: Sequence[str],
    values: Sequence[Optional[float]],
    colors: Sequence[str] | str,
    y_label: str,
    y_formatter,
    source_line: str,
    bar_label_fmt=None,
    rotate_x: int = 35,
    max_xticks: int = 12,
) -> None:
    fig, ax = plt.subplots(figsize=(12.5, 6.8), dpi=130)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    x = np.arange(len(categories))
    ys = [0.0 if v is None else float(v) for v in values]
    bars = ax.bar(x, ys, color=colors, width=0.68, edgecolor="none")

    if bar_label_fmt and len(categories) <= 16:
        vmax = max((abs(v) for v in ys), default=1.0)
        for bar, v in zip(bars, values):
            if v is None:
                continue
            y_pos = v + vmax * 0.02 if v >= 0 else v - vmax * 0.02
            va = "bottom" if v >= 0 else "top"
            ax.text(
                bar.get_x() + bar.get_width() / 2, y_pos, bar_label_fmt(v),
                ha="center", va=va, fontsize=13, fontweight="bold", color="#111111",
            )

    if min(ys, default=0.0) < 0:
        ax.axhline(0, color="#666666", linewidth=1.0)

    step = max(1, math.ceil(len(categories) / max_xticks))
    tick_idx = list(range(0, len(categories), step))
    if tick_idx[-1] != len(categories) - 1:
        tick_idx.append(len(categories) - 1)
    ax.set_xticks(tick_idx)
    ax.set_xticklabels([categories[i] for i in tick_idx], fontsize=15, rotation=rotate_x, ha="right" if rotate_x else "center", color="#333333")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: y_formatter(v)))
    ax.tick_params(axis="y", labelsize=15, colors="#444444")
    if y_label:
        ax.set_ylabel(y_label, fontsize=15, color="#333333", labelpad=8)
    ax.set_title(title, fontsize=20, fontweight="bold", color="#111111", loc="left", pad=16)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CCCCCC")
    ax.spines["bottom"].set_color("#CCCCCC")
    ax.yaxis.grid(True, linestyle="-", alpha=0.22, color="#AAAAAA")
    ax.set_axisbelow(True)

    fig.text(0.01, 0.01, source_line, fontsize=11, color="#666666", ha="left", va="bottom")
    plt.tight_layout(rect=[0.0, 0.04, 1.0, 1.0])
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    fig.savefig(out_png, dpi=130, facecolor="white")
    plt.close(fig)


def _render_area_chart(
    out_png: str,
    title: str,
    dates: Sequence[str],
    values: Sequence[Optional[float]],
    color: str,
    y_label: str,
    y_formatter,
    end_fmt,
    source_line: str,
    y_min: Optional[float] = 0.0,
    y_max: Optional[float] = None,
) -> None:
    fig, ax = plt.subplots(figsize=(12.5, 6.8), dpi=130)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    pts = [(dt.date.fromisoformat(d), float(v)) for d, v in zip(dates, values) if v is not None]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    ax.plot(xs, ys, color=color, linewidth=2.6)
    base = y_min if y_min is not None else min(ys) * 0.95
    ax.fill_between(xs, base, ys, color=color, alpha=0.14)

    if xs:
        ax.scatter([xs[-1]], [ys[-1]], color=color, s=46, zorder=5)
        ax.annotate(
            f"  {end_fmt(ys[-1])}",
            xy=(xs[-1], ys[-1]),
            xytext=(6, 0),
            textcoords="offset points",
            fontsize=15, fontweight="bold", color=color, va="center", ha="left",
        )

    if y_min is not None or y_max is not None:
        ax.set_ylim(bottom=y_min, top=y_max)

    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: y_formatter(v)))
    ax.tick_params(axis="both", labelsize=15, colors="#444444")
    if y_label:
        ax.set_ylabel(y_label, fontsize=15, color="#333333", labelpad=8)
    ax.set_title(title, fontsize=20, fontweight="bold", color="#111111", loc="left", pad=16)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CCCCCC")
    ax.spines["bottom"].set_color("#CCCCCC")
    ax.yaxis.grid(True, linestyle="-", alpha=0.22, color="#AAAAAA")
    ax.set_axisbelow(True)
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=8))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b '%y"))

    fig.text(0.01, 0.01, source_line, fontsize=11, color="#666666", ha="left", va="bottom")
    plt.tight_layout(rect=[0.0, 0.04, 0.92, 1.0])
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    fig.savefig(out_png, dpi=130, facecolor="white")
    plt.close(fig)


# =====================================================================
# 1. bot3/1770358701 — STRC Volume (4 charts, live Yahoo + seed shares)
# =====================================================================
def run_bot3_1770358701(repo: str, cache: dict) -> dict:
    gid = 1770358701
    tab = "STRC Volume"
    seed_path = os.path.join(repo, "data", "charts", "bot3", f"{gid}_seed.csv")
    seed: Dict[str, dict] = {}
    with open(seed_path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            d = r["date"]
            seed[d] = {
                "close": float(r["close"]) if r["close"] else None,
                "volume": float(r["volume"]) if r["volume"] else None,
                "shares_sold": float(r["shares_sold"]) if r["shares_sold"] else None,
                "market_cap_b": float(r["market_cap_b"]) if r["market_cap_b"] else None,
            }

    yahoo = _get_yahoo(cache, "STRC", "2y")
    all_dates = sorted(set(seed.keys()) | set(yahoo.keys()))

    last_implied_shares = 66_775_800.0
    for d in sorted(seed.keys()):
        s = seed[d]
        if s["close"] and s["market_cap_b"] and s["close"] > 0:
            last_implied_shares = (s["market_cap_b"] * 1e9) / s["close"]

    rows = []
    vol_m_hist: List[float] = []
    for d in all_dates:
        y = yahoo.get(d)
        s = seed.get(d)
        close = float(y["c"]) if y else (s["close"] if s else None)
        vol = float(y["v"]) if y else (s["volume"] if s else None)
        if close is None or vol is None or vol <= 0:
            continue
        vol_m = (close * vol) / 1e6
        vol_m_hist.append(vol_m)
        avg30 = sum(vol_m_hist[-30:]) / len(vol_m_hist[-30:]) if len(vol_m_hist) >= 30 else None
        if s and s["market_cap_b"]:
            mcap_b = s["market_cap_b"]
            if close > 0:
                last_implied_shares = (mcap_b * 1e9) / close
        else:
            mcap_b = (last_implied_shares * close) / 1e9
        rows.append((d, round(close, 4), int(round(vol)), round(vol_m, 4), round(avg30, 4) if avg30 is not None else "", round(mcap_b, 4)))

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", f"{gid}.csv"),
        ["date", "close", "volume", "volume_usd_m", "avg_30d_m", "market_cap_b"],
        rows,
    )

    by_ym: Dict[str, Tuple[str, float]] = {}
    for d, _, _, _, avg30, _ in rows:
        if avg30 != "":
            by_ym[d[:7]] = (d, float(avg30))
    yms = sorted(by_ym.keys())
    mom_dates, mom_pos, mom_neg, mom_all = [], [], [], []
    for i in range(1, len(yms)):
        prev_v = by_ym[yms[i - 1]][1]
        cur_d, cur_v = by_ym[yms[i]]
        if prev_v > 0:
            pct = (cur_v / prev_v - 1.0) * 100.0
            mom_dates.append(cur_d)
            mom_all.append(round(pct, 2))
            mom_pos.append(round(pct, 2) if pct >= 0 else None)
            mom_neg.append(round(pct, 2) if pct < 0 else None)
    mom_dates = mom_dates[-12:]
    mom_pos = mom_pos[-12:]
    mom_neg = mom_neg[-12:]
    mom_all = mom_all[-12:]

    src = f"Source: Yahoo Finance (STRC), Strategy filings · through {rows[-1][0]}"

    p1 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}.png")
    cols1 = ["#1D9D59" if v >= 0 else "#D54540" for v in mom_all]
    _render_column_chart(
        p1, "STRC 30-day average trading volume, month over month",
        [d[:7] for d in mom_dates], mom_all, cols1,
        y_label="MoM Change (%)", y_formatter=lambda v: f"{v:+.0f}%",
        source_line=src, bar_label_fmt=lambda v: f"{v:+.1f}%", rotate_x=35,
    )
    build_thumbnail(p1, os.path.join(repo, "static", "sheets", "thumbs", "bot3", f"{gid}.jpg"))
    _write_json_full(
        repo, "bot3", gid, 1, _read_existing_chart_id(repo, "bot3", gid, 1),
        "STRC 30-day average trading volume, month over month", tab,
        mom_dates, [{"title": "MoM Change (%)", "format": "percent", "log": False}],
        [
            {"name": "Positive", "type": "column", "color": "#1D9D59", "data": mom_pos},
            {"name": "Negative", "type": "column", "color": "#D54540", "data": mom_neg},
        ],
        chart_type="column", stacked="stacked",
    )

    p2 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}_2.png")
    a_dates = [r[0] for r in rows if r[4] != ""]
    a_vals = [float(r[4]) for r in rows if r[4] != ""]
    _render_area_chart(
        p2, "STRC 30-Day Average Daily Trading Volume",
        a_dates, a_vals, "#F7931A",
        y_label="USD Millions", y_formatter=lambda v: _usd(v, ",.0f", "M"),
        end_fmt=lambda v: _usd(v, ",.1f", "M"), source_line=src, y_min=0,
    )
    _write_json_full(
        repo, "bot3", gid, 2, _read_existing_chart_id(repo, "bot3", gid, 2),
        "STRC 30-Day Average Daily Trading Volume", tab,
        a_dates, [{"title": "USD Millions", "format": "number", "log": False, "min": 0}],
        [{"name": "30-day trailing avg. volume", "type": "area", "color": "#F7931A", "data": a_vals}],
        chart_type="area",
    )

    p3 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}_3.png")
    mc_dates = [r[0] for r in rows]
    mc_vals = [float(r[5]) for r in rows]
    _render_area_chart(
        p3, "STRC Market Cap (billions)",
        mc_dates, mc_vals, "#1D9D59",
        y_label="USD Billions", y_formatter=lambda v: _usd(v, ",.1f", "B"),
        end_fmt=lambda v: _usd(v, ",.2f", "B"), source_line=src, y_min=0,
    )
    _write_json_full(
        repo, "bot3", gid, 3, _read_existing_chart_id(repo, "bot3", gid, 3),
        "STRC Market Cap (billions)", tab,
        mc_dates, [{"title": "USD Billions", "format": "number", "log": False, "min": 0}],
        [{"name": "Market Cap", "type": "area", "color": "#1D9D59", "data": mc_vals}],
        chart_type="area",
    )

    p4 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}_4.png")
    rec = rows[-45:]
    d4_dates = [r[0] for r in rec]
    d4_vals = [float(r[3]) for r in rec]
    _render_column_chart(
        p4, "STRC daily volume (millions)",
        d4_dates, d4_vals, "#111111",
        y_label="USD Millions", y_formatter=lambda v: _usd(v, ",.0f", "M"),
        source_line=src, rotate_x=40, max_xticks=10,
    )
    _write_json_full(
        repo, "bot3", gid, 4, _read_existing_chart_id(repo, "bot3", gid, 4),
        "STRC daily volume (millions)", tab,
        d4_dates, [{"title": "USD Millions", "format": "number", "log": False, "min": 0}],
        [{"name": "Volume $", "type": "column", "color": "#111111", "data": d4_vals}],
        chart_type="column",
    )
    return {"key": f"bot3/{gid}", "tab": tab, "mode": "live-yahoo", "latest": rows[-1][0], "charts": 4, "rows": len(rows)}


# =====================================================================
# 2. bot3/1608508815 — SATA Volume (5 charts, live Yahoo + seed shares)
# =====================================================================
def run_bot3_1608508815(repo: str, cache: dict) -> dict:
    gid = 1608508815
    tab = "SATA Volume"
    seed_path = os.path.join(repo, "data", "charts", "bot3", f"{gid}_seed.csv")
    seed: Dict[str, dict] = {}
    with open(seed_path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            seed[r["date"]] = {
                "close": float(r["close"]) if r["close"] else None,
                "volume": float(r["volume"]) if r["volume"] else None,
                "shares": float(r["shares"]) if r["shares"] else None,
                "market_cap_m": float(r["market_cap_m"]) if r["market_cap_m"] else None,
            }

    yahoo = _get_yahoo(cache, "SATA", "2y")
    all_dates = sorted(set(seed.keys()) | set(yahoo.keys()))

    last_shares = 14_030_176.0
    rows = []
    vol_m_hist: List[float] = []
    for d in all_dates:
        y = yahoo.get(d)
        s = seed.get(d)
        close = float(y["c"]) if y else (s["close"] if s else None)
        vol = float(y["v"]) if y else (s["volume"] if s else None)
        if close is None or vol is None or vol <= 0:
            continue
        if s and s["shares"]:
            last_shares = s["shares"]
        vol_m = (close * vol) / 1e6
        vol_m_hist.append(vol_m)
        avg30 = sum(vol_m_hist[-30:]) / len(vol_m_hist[-30:]) if len(vol_m_hist) >= 30 else None
        mcap_m = (last_shares * close) / 1e6
        vm_pct = (vol_m / mcap_m * 100.0) if mcap_m > 0 else 0.0
        rows.append((d, round(close, 4), int(round(vol)), round(vol_m, 4), round(avg30, 4) if avg30 is not None else "", int(round(last_shares)), round(mcap_m, 2), round(vm_pct, 4)))

    write_csv(
        os.path.join(repo, "data", "charts", "bot3", f"{gid}.csv"),
        ["date", "close", "volume", "volume_usd_m", "avg_30d_m", "shares", "market_cap_m", "vol_to_mcap_pct"],
        rows,
    )

    by_ym: Dict[str, Tuple[str, float]] = {}
    for r in rows:
        if r[4] != "":
            by_ym[r[0][:7]] = (r[0], float(r[4]))
    yms = sorted(by_ym.keys())
    mom_labels, mom_vals = [], []
    for i in range(1, len(yms)):
        prev_v = by_ym[yms[i - 1]][1]
        cur_d, cur_v = by_ym[yms[i]]
        if prev_v > 0:
            mom_labels.append(dt.date.fromisoformat(cur_d).strftime("%b '%y"))
            mom_vals.append(round((cur_v / prev_v - 1.0) * 100.0, 2))
    mom_labels = mom_labels[-12:]
    mom_vals = mom_vals[-12:]

    src = f"Source: Yahoo Finance (SATA), Strive filings · through {rows[-1][0]}"

    p1 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}.png")
    cols1 = ["#1D9D59" if v >= 0 else "#D54540" for v in mom_vals]
    _render_column_chart(
        p1, "SATA 30-Day Average Volume: Month-over-Month % Change",
        mom_labels, mom_vals, cols1,
        y_label="MoM Change (%)", y_formatter=lambda v: f"{v:+.0f}%",
        source_line=src, bar_label_fmt=lambda v: f"{v:+.1f}%", rotate_x=35,
    )
    build_thumbnail(p1, os.path.join(repo, "static", "sheets", "thumbs", "bot3", f"{gid}.jpg"))
    _write_json_full(
        repo, "bot3", gid, 1, _read_existing_chart_id(repo, "bot3", gid, 1),
        "SATA 30-Day Average Volume: Month-over-Month % Change", tab,
        mom_labels, [{"title": "MoM Change (%)", "format": "percent", "log": False}],
        [{"name": "MoM % Change", "type": "column", "color": "#1D9D59", "data": mom_vals}],
        chart_type="column",
    )

    p2 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}_2.png")
    a_dates = [r[0] for r in rows if r[4] != ""]
    a_vals = [float(r[4]) for r in rows if r[4] != ""]
    _render_area_chart(
        p2, "SATA 30-Day Average Daily Trading Volume",
        a_dates, a_vals, "#111111",
        y_label="USD Millions", y_formatter=lambda v: _usd(v, ",.0f", "M"),
        end_fmt=lambda v: _usd(v, ",.1f", "M"), source_line=src, y_min=0,
    )
    _write_json_full(
        repo, "bot3", gid, 2, _read_existing_chart_id(repo, "bot3", gid, 2),
        "SATA 30-Day Average Daily Trading Volume", tab,
        a_dates, [{"title": "USD Millions", "format": "number", "log": False, "min": 0}],
        [{"name": "30-day trailing avg. volume", "type": "area", "color": "#111111", "data": a_vals}],
        chart_type="area",
    )

    p3 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}_3.png")
    mc_dates = [r[0] for r in rows]
    mc_vals = [float(r[6]) for r in rows]
    _render_area_chart(
        p3, "SATA Market Cap (millions)",
        mc_dates, mc_vals, "#F7931A",
        y_label="USD Millions", y_formatter=lambda v: _usd(v, ",.0f", "M"),
        end_fmt=lambda v: _usd(v, ",.0f", "M"), source_line=src, y_min=0,
    )
    _write_json_full(
        repo, "bot3", gid, 3, _read_existing_chart_id(repo, "bot3", gid, 3),
        "SATA Market Cap (millions)", tab,
        mc_dates, [{"title": "USD Millions", "format": "number", "log": False, "min": 0}],
        [{"name": "Market cap", "type": "area", "color": "#F7931A", "data": mc_vals}],
        chart_type="area",
    )

    p4 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}_4.png")
    rec = rows[-155:]
    d4_dates = [r[0] for r in rec]
    d4_vals = [float(r[3]) for r in rec]
    _render_column_chart(
        p4, "SATA daily trading volume (millions)",
        d4_dates, d4_vals, "#F7931A",
        y_label="USD Millions", y_formatter=lambda v: _usd(v, ",.0f", "M"),
        source_line=src, rotate_x=40, max_xticks=10,
    )
    _write_json_full(
        repo, "bot3", gid, 4, _read_existing_chart_id(repo, "bot3", gid, 4),
        "SATA daily trading volume (millions)", tab,
        d4_dates, [{"title": "USD Millions", "format": "number", "log": False, "min": 0}],
        [{"name": "Volume $", "type": "column", "color": "#F7931A", "data": d4_vals}],
        chart_type="column",
    )

    p5 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}_5.png")
    vm_vals = [float(r[7]) for r in rows]
    render_minimalist_line_chart(
        out_png=p5,
        title="SATA Volume / Market Cap (%)",
        series=[LineSeries(name="Volume/Market Cap", dates=mc_dates, values=vm_vals, color="#2563EB", end_label_fmt=lambda v: f"{v:.2f}%")],
        y_title="% of Market Cap",
        source_line=src,
        y_min=0,
        y_tick_formatter=lambda v, _: f"{v:.0f}%",
    )
    _write_json_full(
        repo, "bot3", gid, 5, _read_existing_chart_id(repo, "bot3", gid, 5),
        "SATA Volume/Market cap", tab,
        mc_dates, [{"title": "% of Market Cap", "format": "number", "log": False, "min": 0}],
        [{"name": "Volume/market cap", "type": "line", "color": "#2563EB", "data": vm_vals}],
        chart_type="line",
    )
    return {"key": f"bot3/{gid}", "tab": tab, "mode": "live-yahoo", "latest": rows[-1][0], "charts": 5, "rows": len(rows)}


# =====================================================================
# 3. bot3/349949205 — Cash on Balance Sheets (CSV + live BTC-USD)
# =====================================================================
def run_bot3_349949205(repo: str, cache: dict) -> dict:
    gid = 349949205
    tab = "Cash on Balance Sheets"
    btc_date, btc_px = _latest_yahoo_close(cache, "BTC-USD")
    csv_path = os.path.join(repo, "data", "charts", "bot3", f"{gid}.csv")
    entries = []
    with open(csv_path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            comp = r["company"].strip()
            cash_b = float(r["cash_billions"])
            btc_cnt = float(r["btc_holdings"])
            btc_b = round(btc_cnt * btc_px / 1e9, 3)
            entries.append((comp, round(cash_b, 3), btc_b, round(cash_b + btc_b, 3)))
    entries.sort(key=lambda x: x[3], reverse=True)

    labels = [e[0] for e in entries]
    cash_vals = [e[1] for e in entries]
    btc_vals = [e[2] for e in entries]

    p1 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}.png")
    src = "Source: Company SEC filings, Yahoo Finance BTC-USD (" + _usd(btc_px, ",.0f") + f") · as of {btc_date}"
    _render_stacked_hbar_chart(
        p1, "Cash and BTC Holdings (billions)",
        labels, cash_vals, btc_vals,
        s1_name="Cash", s2_name="Bitcoin",
        s1_color="#94A3B8", s2_color="#F7931A",
        val_fmt=lambda v: _usd(v, ",.1f", "B"),
        x_label="USD Billions", source_line=src,
    )
    build_thumbnail(p1, os.path.join(repo, "static", "sheets", "thumbs", "bot3", f"{gid}.jpg"))
    _write_json_full(
        repo, "bot3", gid, 1, _read_existing_chart_id(repo, "bot3", gid, 1),
        "Cash and BTC Holdings (billions)", tab,
        labels, [{"title": "USD Billions", "format": "number", "log": False}],
        [
            {"name": "Cash", "type": "bar", "color": "#94A3B8", "data": cash_vals},
            {"name": "Bitcoin", "type": "bar", "color": "#F7931A", "data": btc_vals},
        ],
        chart_type="bar", horizontal=True, stacked="stacked",
    )
    return {"key": f"bot3/{gid}", "tab": tab, "mode": "hybrid-csv-live-btc", "latest": btc_date, "rows": len(entries)}


# =====================================================================
# 4. bot3/1310881550 — BTC Company Flipping (live Yahoo + SpaceX)
# =====================================================================
_YAHOO_SYM_MAP = {
    "NVDA": "NVDA", "AAPL": "AAPL", "GOOG": "GOOG", "MSFT": "MSFT",
    "AMZN": "AMZN", "AVGO": "AVGO", "TSM": "TSM", "Meta": "META",
    "META": "META", "TSLA": "TSLA", "MU": "MU", "BRK.B": "BRK-B",
    "TADAWUL:2222": "2222.SR", "KRX:005930": "005930.KS", "BTCUSD": "BTC-USD",
}
_REF_DATE = "2026-12-18"
_BTC_CIRC_SUPPLY = 19_965_000.0


def _live_scaled_mcap_t(cache: dict, ticker: str, seed_mcap_t: float) -> Tuple[str, float]:
    sym = _YAHOO_SYM_MAP.get(ticker)
    if not sym:
        return _REF_DATE, seed_mcap_t
    if sym == "BTC-USD":
        d, px = _latest_yahoo_close(cache, sym)
        return d, (px * _BTC_CIRC_SUPPLY) / 1e12
    try:
        hist = _get_yahoo(cache, sym, "1mo")
        if not hist:
            return _REF_DATE, seed_mcap_t
        dates = sorted(hist.keys())
        latest_d = dates[-1]
        ref_dates = [d for d in dates if d <= _REF_DATE]
        ref_d = ref_dates[-1] if ref_dates else dates[0]
        ref_px = float(hist[ref_d]["c"])
        cur_px = float(hist[latest_d]["c"])
        if ref_px > 0:
            return latest_d, seed_mcap_t * (cur_px / ref_px)
    except Exception:
        pass
    return _REF_DATE, seed_mcap_t


def run_bot3_1310881550(repo: str, cache: dict) -> dict:
    gid = 1310881550
    tab = "BTC Company Flipping"
    seed_path = os.path.join(repo, "data", "charts", "bot3", f"{gid}_seed.csv")
    items = []
    latest_date = _REF_DATE
    with open(seed_path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            tkr = r["ticker"].strip()
            comp = r["company"].strip()
            seed_t = float(r["market_cap_t"])
            d, live_t = _live_scaled_mcap_t(cache, tkr, seed_t)
            if d > latest_date:
                latest_date = d
            items.append((tkr, comp, round(live_t, 4)))

    items.sort(key=lambda x: x[2], reverse=True)
    ranked_rows = [(i + 1, tkr, comp, val) for i, (tkr, comp, val) in enumerate(items)]
    write_csv(
        os.path.join(repo, "data", "charts", "bot3", f"{gid}.csv"),
        ["rank", "ticker", "company", "market_cap_t"],
        ranked_rows,
    )

    labels = [f"{r[0]}. {r[2]}" for r in ranked_rows]
    vals = [r[3] for r in ranked_rows]
    colors = ["#F7931A" if r[1] == "BTCUSD" else "#1E293B" for r in ranked_rows]

    p1 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}.png")
    src = f"Source: Yahoo Finance, SpaceX valuation, BTC circulating supply · as of {latest_date}"
    _render_hbar_chart(
        p1, "Bitcoin Market Cap vs. Top Companies (Trillions USD)",
        labels, vals, colors,
        val_fmt=lambda v: _usd(v, ".2f", "T"), x_label="Market Cap ($ Trillions)", source_line=src,
    )
    build_thumbnail(p1, os.path.join(repo, "static", "sheets", "thumbs", "bot3", f"{gid}.jpg"))
    _write_json_full(
        repo, "bot3", gid, 1, _read_existing_chart_id(repo, "bot3", gid, 1),
        "Bitcoin Market Cap vs. Top Companies (Trillions USD)", tab,
        labels, [{"title": "Trillions USD", "format": "number", "log": False}],
        [{"name": "Market Cap ($T)", "type": "bar", "color": "#1E293B", "data": vals}],
        chart_type="bar", horizontal=True,
    )
    return {"key": f"bot3/{gid}", "tab": tab, "mode": "live-yahoo", "latest": latest_date, "rows": len(ranked_rows)}


# =====================================================================
# 5. bot3/1757954198 — Mag7 Plus (live Yahoo + SpaceX)
# =====================================================================
def run_bot3_1757954198(repo: str, cache: dict) -> dict:
    gid = 1757954198
    tab = "Mag7 Plus"
    seed_path = os.path.join(repo, "data", "charts", "bot3", f"{gid}_seed.csv")
    items = []
    latest_date = _REF_DATE
    with open(seed_path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            tkr = r["ticker"].strip()
            seed_t = float(r["market_cap_t"])
            map_tkr = "BTCUSD" if tkr == "BTC" else tkr
            d, live_t = _live_scaled_mcap_t(cache, map_tkr, seed_t)
            if d > latest_date:
                latest_date = d
            items.append((tkr, round(live_t, 3)))

    items.sort(key=lambda x: x[1], reverse=True)
    total_t = sum(x[1] for x in items)
    write_csv(
        os.path.join(repo, "data", "charts", "bot3", f"{gid}.csv"),
        ["ticker", "market_cap_t"],
        items,
    )

    labels = [x[0] for x in items]
    vals = [x[1] for x in items]
    colors = ["#F7931A" if t == "BTC" else "#1E293B" for t in labels]
    date_lbl = dt.date.fromisoformat(latest_date).strftime("%b %d, %Y").replace(" 0", " ")
    title = "Mag7 + SPCX + Bitcoin = " + _usd(total_t, ".2f", "T") + f" combined ({date_lbl})"

    p1 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}.png")
    src = f"Source: Yahoo Finance, SpaceX valuation, BTC circulating supply · as of {latest_date}"
    _render_hbar_chart(
        p1, title, labels, vals, colors,
        val_fmt=lambda v: _usd(v, ".2f", "T"), x_label="Market Cap ($T)", source_line=src,
    )
    build_thumbnail(p1, os.path.join(repo, "static", "sheets", "thumbs", "bot3", f"{gid}.jpg"))
    _write_json_full(
        repo, "bot3", gid, 1, _read_existing_chart_id(repo, "bot3", gid, 1),
        title, tab,
        labels, [{"title": "Market Cap ($T)", "format": "number", "log": False}],
        [{"name": "Market Cap ($T)", "type": "bar", "color": "#F7931A", "data": vals}],
        chart_type="bar", horizontal=True, x_title="Market Cap ($T)",
    )
    return {"key": f"bot3/{gid}", "tab": tab, "mode": "live-yahoo", "latest": latest_date, "total_t": round(total_t, 2)}


# =====================================================================
# 6. bot3/1832638460 — Global 10-Year Bonds (2 charts, CSV + live FRED US)
# =====================================================================
def run_bot3_1832638460(repo: str, cache: dict) -> dict:
    gid = 1832638460
    tab = "Global 10-Year Bonds"
    csv_path = os.path.join(repo, "data", "charts", "bot3", f"{gid}.csv")
    rows = []
    with open(csv_path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append(r)

    try:
        if "FRED_DGS10" not in cache:
            cache["FRED_DGS10"] = fetch_fred_csv("DGS10")
        us_fred = cache["FRED_DGS10"]
        if us_fred and rows:
            last_d = rows[-1]["date"]
            if rows[-1]["us"] == "" and last_d in us_fred:
                rows[-1]["us"] = f"{us_fred[last_d]:.4f}"
    except Exception:
        pass

    dates = [r["date"] for r in rows]
    def col(k: str) -> List[Optional[float]]:
        return [round(float(r[k]), 4) if r.get(k) not in (None, "") else None for r in rows]

    jp, de, uk, fr, us = col("japan"), col("germany"), col("uk"), col("france"), col("us")
    src = f"Source: MOF Japan, Bundesbank, Bank of England, Banque de France, FRED (DGS10) · through {dates[-1]}"

    p1 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}.png")
    render_minimalist_line_chart(
        out_png=p1,
        title="10-Year Government Bond Yields",
        series=[
            LineSeries("UK", dates, uk, "#0D9488", lambda v: f"UK {v:.2f}%"),
            LineSeries("US", dates, us, "#7C3AED", lambda v: f"US {v:.2f}%"),
            LineSeries("France", dates, fr, "#CC0000", lambda v: f"France {v:.2f}%"),
            LineSeries("Germany", dates, de, "#D97706", lambda v: f"Germany {v:.2f}%"),
            LineSeries("Japan", dates, jp, "#EC4899", lambda v: f"Japan {v:.2f}%"),
        ],
        y_title="Yield (%)",
        source_line=src,
        y_min=-1.0,
        y_tick_formatter=lambda v, _: f"{v:.1f}%",
    )
    build_thumbnail(p1, os.path.join(repo, "static", "sheets", "thumbs", "bot3", f"{gid}.jpg"))
    _write_json_full(
        repo, "bot3", gid, 1, _read_existing_chart_id(repo, "bot3", gid, 1),
        "10-Year Government Bond Yields", tab,
        dates, [{"title": "Yield (%)", "format": "number", "log": False, "min": -1.0}],
        [
            {"name": "Japan", "type": "line", "color": "#EC4899", "data": jp},
            {"name": "Germany", "type": "line", "color": "#D97706", "data": de},
            {"name": "UK", "type": "line", "color": "#0D9488", "data": uk},
            {"name": "US", "type": "line", "color": "#7C3AED", "data": us},
            {"name": "France", "type": "line", "color": "#CC0000", "data": fr},
        ],
        chart_type="line",
    )

    last_fr = next((v for v in reversed(fr) if v is not None), 0.0)
    p2 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}_2.png")
    t2 = f"France 10 Year Bond: {last_fr:.2f}%"
    render_minimalist_line_chart(
        out_png=p2,
        title=t2,
        series=[LineSeries("France", dates, fr, "#0284C7", lambda v: f"{v:.2f}%")],
        y_title="Yield (%)",
        source_line=src,
        y_min=-1.0,
        y_tick_formatter=lambda v, _: f"{v:.1f}%",
    )
    _write_json_full(
        repo, "bot3", gid, 2, _read_existing_chart_id(repo, "bot3", gid, 2),
        t2, tab,
        dates, [{"title": "Yield (%)", "format": "number", "log": False, "min": -1.0}],
        [{"name": "France", "type": "line", "color": "#0284C7", "data": fr}],
        chart_type="line",
    )
    return {"key": f"bot3/{gid}", "tab": tab, "mode": "csv-plus-fred", "latest": dates[-1], "charts": 2, "rows": len(rows)}


# =====================================================================
# 7. bot3/73825060 — BTCTC Top 100 (canonical btctop100.json -> table PNG)
# =====================================================================
def run_bot3_73825060(repo: str, _cache: dict) -> dict:
    gid = 73825060
    tab = "BTCTC Top 100"
    src_json = os.path.join(repo, "btctop100.json")
    with open(src_json, encoding="utf-8") as f:
        data = json.load(f)
    comps = data.get("companies", [])
    csv_rows = [
        [c.get("rank"), c.get("name"), c.get("ticker"), c.get("country"), c.get("change", ""), c.get("btc"), c.get("asOf", ""), c.get("sourceLabel", ""), c.get("source", "")]
        for c in comps
    ]
    write_csv(
        os.path.join(repo, "data", "charts", "bot3", f"{gid}.csv"),
        ["rank", "company", "ticker", "country", "change", "btc", "as_of", "source_label", "source"],
        csv_rows,
    )

    top = comps[:25]
    tbl_rows = []
    for c in top:
        btc_val = float(c.get("btc") or 0)
        tbl_rows.append([
            str(c.get("rank", "")),
            str(c.get("name", ""))[:30],
            str(c.get("ticker", "")),
            str(c.get("country", "")),
            str(c.get("change", "") or "—"),
            f"{btc_val:,.0f}",
            str(c.get("asOf", "")),
        ])
    as_of = str(data.get("fetchedAt", ""))[:10]
    p1 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}.png")
    _render_centered_table_png(
        p1,
        "Corporate Bitcoin Treasury Holdings (Top 25 of 100)",
        ["Rank", "Company", "Ticker", "Country", "Change", "BTC Holdings", "As-of"],
        tbl_rows,
        source_line=f"Source: Primary SEC/exchange filings (btctop100.json, 100 companies) · updated {as_of}",
        col_widths=[0.07, 0.30, 0.12, 0.09, 0.11, 0.16, 0.15],
        col_align=["center", "left", "left", "center", "right", "right", "right"],
        highlight_rows={0: "#FFF7ED"},
        fig_width=13.5, row_height=0.40, font_size=14, header_font_size=15,
    )
    build_thumbnail(p1, os.path.join(repo, "static", "sheets", "thumbs", "bot3", f"{gid}.jpg"))
    return {"key": f"bot3/{gid}", "tab": tab, "mode": "canonical-json", "latest": as_of, "rows": len(comps)}


# =====================================================================
# 8. bot3/1469908655 — M0 by country and Bitcoin (canonical CSV -> table PNG)
# =====================================================================
def run_bot3_1469908655(repo: str, _cache: dict) -> dict:
    gid = 1469908655
    tab = "M0 by country and Bitcoin"
    csv_path = os.path.join(repo, "data", "charts", "bot3", f"{gid}.csv")
    rows = []
    hi = {}
    with open(csv_path, encoding="utf-8") as f:
        for i, r in enumerate(csv.DictReader(f)):
            usd = float(r["usd_trillions"]) if r["usd_trillions"] else 0.0
            rows.append([
                r["rank"], r["top_money"], r["iso"], r["native_value"], _usd(usd, ",.2f", "T"), r["issuer"], r["data_date"].split(" (")[0].strip()
            ])
            if "bitcoin" in r["top_money"].lower():
                hi[i] = "#FFF7ED"
    p1 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}.png")
    _render_centered_table_png(
        p1,
        "M0 Monetary Base by Country, Gold, and Bitcoin",
        ["Rank", "Asset / Country", "ISO", "Native Value", "USD ($T)", "Issuer", "Data Date"],
        rows,
        source_line="Source: Central bank primary releases (PBOC, Fed, ECB, BOJ, RBI, BOE, etc.) & WGC · rebuilt Dec 2026",
        col_widths=[0.06, 0.19, 0.07, 0.18, 0.11, 0.24, 0.15],
        col_align=["center", "left", "center", "right", "right", "left", "right"],
        highlight_rows=hi,
        fig_width=14.0, row_height=0.46, font_size=14, header_font_size=15,
    )
    build_thumbnail(p1, os.path.join(repo, "static", "sheets", "thumbs", "bot3", f"{gid}.jpg"))
    return {"key": f"bot3/{gid}", "tab": tab, "mode": "canonical-csv", "latest": "2026-12-13", "rows": len(rows)}


# =====================================================================
# 9. bot3/564771202 — mNAV Comparisons (canonical CSV -> table PNG)
# =====================================================================
def run_bot3_564771202(repo: str, _cache: dict) -> dict:
    gid = 564771202
    tab = "mNAV Comparisons"
    csv_path = os.path.join(repo, "data", "charts", "bot3", f"{gid}.csv")
    rows = []
    hi = {}
    with open(csv_path, encoding="utf-8") as f:
        for i, r in enumerate(csv.DictReader(f)):
            def fmt_m(s: str) -> str:
                if not s:
                    return "$0"
                v = float(s)
                if abs(v) >= 1e9:
                    return _usd(v / 1e9, ",.2f", "B")
                if abs(v) >= 1e6:
                    return _usd(v / 1e6, ",.1f", "M")
                return _usd(v, ",.0f")
            btc = float(r["btc"]) if r["btc"] else 0.0
            mnav = float(r["ev_mnav"]) if r["ev_mnav"] else 0.0
            rows.append([
                r["company"][:28], r["ticker"], f"{btc:,.0f}",
                fmt_m(r["btc_nav"]), fmt_m(r["market_cap"]), fmt_m(r["enterprise_value"]), f"{mnav:.2f}x"
            ])
            if r["ticker"] in ("MSTR", "ASST"):
                hi[i] = "#FFF7ED"
    p1 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}.png")
    _render_centered_table_png(
        p1,
        "Bitcoin Treasury Companies — Enterprise Value mNAV Comparisons",
        ["Company", "Ticker", "BTC", "BTC NAV", "Market Cap", "Enterprise Value", "EV mNAV"],
        rows,
        source_line="Source: Company filings & BitcoinTreasuries · @thepowerfulHRV",
        col_widths=[0.25, 0.09, 0.10, 0.12, 0.13, 0.19, 0.12],
        col_align=["left", "left", "right", "right", "right", "right", "right"],
        highlight_rows=hi,
        fig_width=15.5, row_height=0.38, font_size=13, header_font_size=15,
    )
    build_thumbnail(p1, os.path.join(repo, "static", "sheets", "thumbs", "bot3", f"{gid}.jpg"))
    return {"key": f"bot3/{gid}", "tab": tab, "mode": "canonical-csv", "latest": "2026-12-18", "rows": len(rows)}


def _short_date(iso: str) -> str:
    """'2020-09-30' -> '9/30/20' (reference-chart style)."""
    d = dt.date.fromisoformat(iso)
    return f"{d.month}/{d.day}/{d.year % 100:02d}"


def _boxes_overlap(a, b, pad: float = 2.0) -> bool:
    return not (a.x1 + pad < b.x0 or b.x1 + pad < a.x0 or a.y1 + pad < b.y0 or b.y1 + pad < a.y0)


def render_mstr_mcap_vs_btc(png: str, dates, mcap, btc_res, ratio, source_line: str = "") -> list:
    """MSTR Market Cap vs. BTC Reserve Value, reference style.

    Grouped bars (red = MSTR market cap, orange = value of BTC) on the left $B axis,
    black ratio line with round markers on the right axis, an "x.xxX" label on every
    line point, a date label for every period, legend centered at the top.
    Returns the placed label texts (for tests).
    """
    from matplotlib.transforms import Bbox

    n = len(dates)
    x = np.arange(n)
    fig_w = max(16.0, 0.62 * n + 2.6)
    fig, ax = plt.subplots(figsize=(fig_w, 8.6), dpi=130)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    w = 0.40
    b1 = ax.bar(x - w / 2, [v / 1e9 for v in mcap], width=w, color="#FF0000", label="MSTR Market Cap", zorder=2)
    b2 = ax.bar(x + w / 2, [v / 1e9 for v in btc_res], width=w, color="#FFA500", label="Value of BTC", zorder=2)
    ax2 = ax.twinx()
    (line,) = ax2.plot(
        x, ratio, color="#000000", linewidth=2.2, marker="o", markersize=9,
        markerfacecolor="#000000", markeredgecolor="#000000",
        label="MSTR Market Cap/Value of BTC", zorder=5,
    )

    # Left axis: $B, headroom above the tallest bar.
    top_bar = max([v / 1e9 for v in mcap] + [v / 1e9 for v in btc_res] + [0.0])
    ax.set_ylim(0, top_bar * 1.12 if top_bar > 0 else 1.0)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: _usd(v, ",.0f", "B")))
    # Right axis: 0.00X, room above the highest point and below the lowest for labels.
    r_vals = [r for r in ratio if r is not None and np.isfinite(r)]
    r_hi = max(r_vals + [0.0])
    r_lo = min(r_vals + [0.0])
    span = max(r_hi - r_lo, 0.5)
    ax2.set_ylim(min(0.0, r_lo - 0.12 * span), r_hi + 0.16 * span)
    ax2.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:.2f}X"))

    ax.set_xlim(-0.6, n - 0.4)
    ax.set_xticks(x)
    ax.set_xticklabels([_short_date(d) for d in dates], fontsize=15, rotation=45, ha="right",
                       rotation_mode="anchor", color="#222222")
    ax.tick_params(axis="y", labelsize=16, colors="#222222")
    ax2.tick_params(axis="y", labelsize=16, colors="#222222")
    ax.tick_params(axis="x", length=0)
    for a in (ax, ax2):
        a.spines["top"].set_visible(False)
    ax.spines["left"].set_color("#BBBBBB")
    ax.spines["bottom"].set_color("#BBBBBB")
    ax2.spines["right"].set_color("#BBBBBB")
    ax.yaxis.grid(True, linestyle="-", linewidth=0.8, color="#E3E3E3")
    ax.set_axisbelow(True)

    handles = [b1, b2, line]
    fig.legend(handles, [h.get_label() for h in handles], frameon=False, fontsize=17,
               loc="upper center", bbox_to_anchor=(0.5, 0.995), ncol=3, handlelength=1.6,
               columnspacing=2.2)
    ax2.tick_params(axis="x", labelbottom=False)
    fig.tight_layout(rect=[0.0, 0.045 if source_line else 0.0, 1.0, 0.925])
    if source_line:
        fig.text(0.01, 0.012, source_line, fontsize=15, color="#666666", ha="left", va="bottom")

    # Data labels on every line point, placed to avoid other labels, markers and bar tops.
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    axes_box = ax.get_window_extent(renderer)
    obstacles = []
    for i in range(n):
        px, py = ax2.transData.transform((x[i], ratio[i]))
        obstacles.append(Bbox.from_extents(px - 7, py - 7, px + 7, py + 7))
    for bars in (b1, b2):
        for rect in bars:
            bb = rect.get_window_extent(renderer)
            obstacles.append(Bbox.from_extents(bb.x0, bb.y1 - 3, bb.x1, bb.y1 + 3))
    # Line segments between markers, so labels never sit on the line itself.
    pts = [ax2.transData.transform((x[i], ratio[i])) for i in range(n)]
    for i in range(n - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        steps = max(2, int(max(abs(x1 - x0), abs(y1 - y0)) / 3))
        for k in range(steps + 1):
            f = k / steps
            sx, sy = x0 + f * (x1 - x0), y0 + f * (y1 - y0)
            obstacles.append(Bbox.from_extents(sx - 2, sy - 2, sx + 2, sy + 2))

    cands = []
    for dist in (12, 24, 38, 54, 72):
        cands.append((0, dist, "center", "bottom"))
        cands.append((0, -dist, "center", "top"))
    for dist in (14, 28, 44):
        for dx, ha in ((10, "left"), (-10, "right")):
            cands.append((dx, dist, ha, "bottom"))
            cands.append((dx, -dist, ha, "top"))

    placed = []
    texts = []
    for i in range(n):
        r = ratio[i]
        if r is None or not np.isfinite(r):
            continue
        label = f"{r:.2f}X"
        chosen = None
        for dx, dy, ha, va in cands:
            t = ax2.annotate(
                label, (x[i], r), textcoords="offset points", xytext=(dx, dy),
                ha=ha, va=va, fontsize=15, fontweight="bold", color="#000000", zorder=6,
                bbox=dict(boxstyle="round,pad=0.12", facecolor="white", edgecolor="none", alpha=0.78),
            )
            bb = t.get_window_extent(renderer)
            # Stay inside the axes, and left of the right spine so a label never
            # runs into the right-axis tick labels or off the figure.
            inside = (bb.x0 >= axes_box.x0 - 4 and bb.x1 <= axes_box.x1 - 2
                      and bb.y0 >= axes_box.y0 and bb.y1 <= axes_box.y1 + 2)
            hit = any(_boxes_overlap(bb, p) for p in placed) or any(_boxes_overlap(bb, o, pad=0.5) for o in obstacles)
            if inside and not hit:
                chosen = (t, bb)
                break
            t.remove()
        if chosen is None:
            t = ax2.annotate(label, (x[i], r), textcoords="offset points", xytext=(0, 12),
                             ha="center", va="bottom", fontsize=15, fontweight="bold", color="#000000", zorder=6)
            chosen = (t, t.get_window_extent(renderer))
        placed.append(chosen[1])
        texts.append(chosen[0])

    fig.savefig(png, dpi=130, facecolor="white")
    plt.close(fig)
    return [t.get_text() for t in texts]


def _strategy_btc_label(value: float) -> str:
    """Compact holdings label: 0, 38k, 253k, 1M, 1.25M."""
    from decimal import Decimal, ROUND_HALF_UP

    def rounded(v: float, places: int) -> Decimal:
        return Decimal(str(abs(v))).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)

    a = abs(float(value))
    sign = "-" if value < 0 else ""
    if a < 1000:
        whole = rounded(a, 0)
        if whole < 1000:
            return "0" if whole == 0 else f"{sign}{whole:.0f}"
    thousands = rounded(a / 1000, 0)
    if thousands < 1000:
        return f"{sign}{thousands:.0f}k"
    millions = f"{rounded(a / 1e6, 2):.2f}".rstrip("0").rstrip(".")
    return f"{sign}{millions}M"


def _strategy_btc_axis(v: float) -> str:
    if abs(v) < 0.5:
        return "0k"
    sign = "-" if v < 0 else ""
    return f"{sign}{abs(v) / 1e3:,.0f}k"


def _strategy_quarter_label(iso: str) -> str:
    """Derive the quarter from the date, including partial quarters marked QTD in the CSV."""
    d = dt.date.fromisoformat(str(iso)[:10])
    return f"Q{(d.month - 1) // 3 + 1} '{d.year % 100:02d}"


def render_strategy_btc_balance_sheet(out_png: str, dates: Sequence[str], values: Sequence[Optional[float]],
                                      source_line: str) -> None:
    """Strategy BTC holdings with a value label and quarter label for every column."""
    n = len(dates)
    if n == 0:
        raise ValueError("Strategy bitcoin balance sheet chart needs at least one data point")
    ys = [0.0 if v is None else float(v) for v in values]
    if not all(math.isfinite(v) for v in ys):
        raise ValueError("Strategy bitcoin holdings must be finite numbers")

    # Keep the familiar proportions and grow with the number of quarters so 15pt labels still fit.
    fig_w = max(14.0, 1.6 + 0.46 * (n + 0.2))
    fig, ax = plt.subplots(figsize=(fig_w, 7.8), dpi=130)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    x = np.arange(n)
    ax.bar(x, ys, color="#F7931A", width=0.66, edgecolor="none")
    ax.set_xlim(-0.6, n - 0.4)

    quarters = [_strategy_quarter_label(d) for d in dates]
    ax.set_xticks(x)
    ax.set_xticklabels([q.replace(" ", "\n") for q in quarters], fontsize=15,
                       ha="center", color="#333333", linespacing=1.15)
    ax.tick_params(axis="x", length=0, pad=7)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: _strategy_btc_axis(v)))
    ax.tick_params(axis="y", labelsize=15, colors="#444444")
    ax.set_ylabel("BTC Holdings", fontsize=16, color="#333333", labelpad=8)
    ax.set_title("Strategy bitcoin on balance sheet", fontsize=22, fontweight="bold",
                 color="#111111", loc="left", pad=16)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CCCCCC")
    ax.spines["bottom"].set_color("#CCCCCC")
    ax.yaxis.grid(True, linestyle="-", alpha=0.22, color="#AAAAAA")
    ax.set_axisbelow(True)
    if min(ys) < 0:
        ax.axhline(0, color="#666666", linewidth=1.0)

    fig.text(0.01, 0.012, source_line, fontsize=15, color="#666666", ha="left", va="bottom")

    lo = min(0.0, min(ys))
    hi = max(0.0, max(ys))
    if lo == hi:
        hi = 1.0
    ax.set_ylim(lo, hi)
    fig.tight_layout(rect=[0.0, 0.05, 1.0, 1.0])
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()

    # Use horizontal value labels when they fit; otherwise rotate them upward within each column.
    slot = ax.get_window_extent(renderer).width / (n + 0.2)
    labels = [None if v is None else _strategy_btc_label(float(v)) for v in values]
    widths = []
    for label in labels:
        if label is not None:
            probe = fig.text(0, 0, label, fontsize=15, fontweight="bold")
            widths.append(probe.get_window_extent(renderer).width)
            probe.remove()
    vertical = bool(widths) and max(widths) + 6 > slot

    annotations = []
    for i, label in enumerate(labels):
        if label is None:
            continue
        v = ys[i]
        positive = v >= 0
        annotations.append(ax.annotate(
            label, (x[i], v), xytext=(0, 5 if positive else -5),
            textcoords="offset points", ha="center", va="bottom" if positive else "top",
            rotation=90 if vertical else 0,
            fontsize=15, fontweight="bold",
            color="#111111", zorder=5, annotation_clip=False,
            bbox=dict(boxstyle="square,pad=0.05", facecolor="white", edgecolor="none", alpha=0.85),
        ))

    # Reserve enough room in pixels for the labels, including a new high in the latest column.
    height = ax.get_window_extent(renderer).height
    label_extent = max((t.get_window_extent(renderer).height for t in annotations), default=0.0)
    pad_px = (5 + 8) * fig.dpi / 72.0
    top_frac = (label_extent + pad_px) / height
    bottom_frac = top_frac if min(ys) < 0 else 0.0
    span = (hi - lo) / max(0.2, 1.0 - top_frac - bottom_frac)
    ax.set_ylim(lo - bottom_frac * span if lo < 0 else 0.0, hi + top_frac * span)

    fig.tight_layout(rect=[0.0, 0.05, 1.0, 1.0])
    os.makedirs(os.path.dirname(out_png) or ".", exist_ok=True)
    fig.savefig(out_png, dpi=130, facecolor="white")
    plt.close(fig)


# =====================================================================
# 10. bot3/1145735379 — MSTR Debt (5 charts + 5 JSONs from canonical CSV)
# =====================================================================
def run_bot3_1145735379(repo: str, _cache: dict) -> dict:
    gid = 1145735379
    tab = "MSTR Debt"
    q_path = os.path.join(repo, "data", "charts", "bot3", f"{gid}.csv")
    m_path = os.path.join(repo, "data", "charts", "bot3", f"{gid}_mnav.csv")
    q_rows = list(csv.DictReader(open(q_path, encoding="utf-8")))
    m_rows = list(csv.DictReader(open(m_path, encoding="utf-8")))

    dates = [r["date"] for r in q_rows]
    btc_bal = [float(r["btc_holdings"]) for r in q_rows]
    qq_cats = [r["quarter"] for r in q_rows[1:]]
    qq_vals = [float(r["qq_change_pct"]) if r["qq_change_pct"] != "" else None for r in q_rows[1:]]
    sats_basic = [float(r["btc_per_share_basic_sats"]) if r["btc_per_share_basic_sats"] != "" else None for r in q_rows]
    sats_dil = [float(r["btc_per_share_diluted_sats"]) if r["btc_per_share_diluted_sats"] != "" else None for r in q_rows]
    mcap = [float(r["mstr_market_cap"]) for r in q_rows]
    btc_res = [float(r["btc_reserve"]) for r in q_rows]
    ratio = [float(r["mcap_to_btc_ratio"]) for r in q_rows]

    src = f"Source: Strategy SEC filings (10-Q/10-K/8-K) · through {dates[-1]}"

    p1 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}.png")
    render_strategy_btc_balance_sheet(p1, dates, btc_bal, source_line=src)
    build_thumbnail(p1, os.path.join(repo, "static", "sheets", "thumbs", "bot3", f"{gid}.jpg"))
    _write_json_full(
        repo, "bot3", gid, 1, _read_existing_chart_id(repo, "bot3", gid, 1),
        "Strategy bitcoin on balance sheet", tab,
        dates, [{"title": "BTC Holdings", "format": "integer", "log": False}],
        [{"name": "BTC on Balance sheet", "type": "column", "color": "#FF9900", "data": btc_bal}],
        chart_type="column",
    )

    p2 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}_2.png")
    _render_column_chart(
        p2, "Strategy BTC Holdings Q/Q Change",
        qq_cats, qq_vals, "#111111",
        y_label="Q/Q Change (%)", y_formatter=lambda v: f"{v:.0f}%",
        source_line=src, rotate_x=40, max_xticks=12,
    )
    _write_json_full(
        repo, "bot3", gid, 2, _read_existing_chart_id(repo, "bot3", gid, 2),
        "Strategy BTC Holdings Q/Q Change", tab,
        qq_cats, [{"title": "Q/Q Change (%)", "format": "percent", "log": False}],
        [{"name": "BTC Holdings Q/Q Change", "type": "column", "color": "#000000", "data": qq_vals}],
        chart_type="column",
    )

    p3 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}_3.png")
    fig, ax = plt.subplots(figsize=(12.5, 6.8), dpi=130)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    idx_nonnull = [i for i in range(len(dates)) if sats_basic[i] is not None or sats_dil[i] is not None]
    d3 = [dates[i] for i in idx_nonnull]
    b3 = [sats_basic[i] or 0.0 for i in idx_nonnull]
    dl3 = [sats_dil[i] or 0.0 for i in idx_nonnull]
    x = np.arange(len(d3))
    w = 0.38
    ax.bar(x - w / 2, b3, width=w, color="#F7931A", label="BTC/Share, basic (sats)")
    ax.bar(x + w / 2, dl3, width=w, color="#111111", label="BTC/Share, diluted (sats)")
    ax.set_xticks(x)
    ax.set_xticklabels(d3, fontsize=15, rotation=35, ha="right", color="#333333")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.tick_params(axis="y", labelsize=15, colors="#444444")
    ax.set_ylabel("Sats per Share", fontsize=15, color="#333333")
    ax.set_title("Strategy BTC/Share (in Sats)", fontsize=20, fontweight="bold", color="#111111", loc="left", pad=16)
    ax.legend(frameon=False, fontsize=15, loc="upper left")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.yaxis.grid(True, linestyle="-", alpha=0.22, color="#AAAAAA")
    ax.set_axisbelow(True)
    fig.text(0.01, 0.01, src, fontsize=11, color="#666666", ha="left", va="bottom")
    plt.tight_layout(rect=[0.0, 0.04, 1.0, 1.0])
    fig.savefig(p3, dpi=130, facecolor="white")
    plt.close(fig)
    _write_json_full(
        repo, "bot3", gid, 3, _read_existing_chart_id(repo, "bot3", gid, 3),
        "Strategy BTC/Share (in Sats)", tab,
        dates, [{"title": "Sats per Share", "format": "number", "log": False}],
        [
            {"name": "BTC/Share, basic (sats)", "type": "column", "color": "#FF9900", "data": sats_basic},
            {"name": "BTC/Share, diluted (sats)", "type": "column", "color": "#000000", "data": sats_dil},
        ],
        chart_type="column",
    )

    p4 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}_4.png")
    m_dates = [r["date"] for r in m_rows]
    m_vals = [float(r["mnav"]) if r["mnav"] != "" else None for r in m_rows]
    m_mark = [float(r["marker"]) if r["marker"] != "" else None for r in m_rows]
    _render_area_chart(
        p4, "MSTR mNAV", m_dates, m_vals, "#111111",
        y_label="mNAV Multiple", y_formatter=lambda v: f"{v:.2f}x",
        end_fmt=lambda v: f"{v:.2f}x", source_line=f"Source: Strategy filings & market data · through {m_dates[-1]}", y_min=0.9,
    )
    _write_json_full(
        repo, "bot3", gid, 4, _read_existing_chart_id(repo, "bot3", gid, 4),
        "MSTR mNAV", tab,
        m_dates, [{"title": "mNAV", "format": "number", "log": False, "min": 0.9}],
        [
            {"name": "mNAV", "type": "area", "color": "#000000", "data": m_vals},
            {"name": "Marker", "type": "area", "color": "#000000", "data": m_mark},
        ],
        chart_type="area",
    )

    p5 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}_5.png")
    render_mstr_mcap_vs_btc(p5, dates, mcap, btc_res, ratio, source_line=src)
    _write_json_full(
        repo, "bot3", gid, 5, _read_existing_chart_id(repo, "bot3", gid, 5),
        "MSTR Market Cap vs. BTC Reserve Value", tab,
        dates,
        [{"title": "USD", "format": "integer", "log": False}, {"title": "Ratio", "format": "number", "log": False}],
        [
            {"name": "MSTR Market Cap", "type": "column", "color": "#FF0000", "data": mcap},
            {"name": "BTC Reserve", "type": "column", "color": "#FF9900", "data": btc_res},
            {"name": "MSTR Market Cap/Value of BTC", "type": "line", "color": "#000000", "data": ratio, "yAxis": 1},
        ],
        chart_type="combo",
    )
    return {"key": f"bot3/{gid}", "tab": tab, "mode": "canonical-csv", "latest": dates[-1], "charts": 5, "rows": len(q_rows)}


# =====================================================================
# 11. bot3/729377719 — MSTR Debt recording (charts 2 and 3 + 2 JSONs)
#     Mark, 2026-12-31: use Strategy's own published Amplification (and Net BTC
#     per share and mNAV) instead of the homemade daily log, which stopped on
#     2026-12-17. Same pattern as native_charts/strategy_mcp_charts.py: fresh
#     Strategy MCP pull (get_history dataset=treasury, daily, 4:00 PM ET) ->
#     canonical CSV -> PNG + thumb + interactive JSON, so the 7:15 AM ET daily
#     native refresh adds new points. Falls back to the committed CSV if the
#     MCP is unreachable. Official history starts 2024-01-01, well before this
#     chart's 2026-07-27 start, so no homemade points are kept.
# =====================================================================
DEBT_REC_START = "2026-07-27"
DEBT_REC_FIELDS = ["amplification", "net_btc_per_share_sats", "mnav"]
DEBT_REC_HEADER = ["date", "mstr_price", "mstr_market_cap", "btc_reserve", "net_reserve",
                   "amplification", "net_btc_per_share_sats", "mnav"]


def _refresh_729377719_from_strategy(csv_path: str) -> str:
    """Rewrite the canonical CSV from Strategy's official daily treasury history."""
    from native_charts.strategy_mcp_charts import fetch_treasury_fields
    try:
        from zoneinfo import ZoneInfo
        today = dt.datetime.now(ZoneInfo("America/New_York")).date()  # ET calendar date, so a UTC "tomorrow" row is never plotted
        raw = fetch_treasury_fields(dt.date.fromisoformat(DEBT_REC_START), DEBT_REC_FIELDS, today=today, min_rows=60)
        dates = sorted(d for d in raw if DEBT_REC_START <= d <= today.isoformat()
                       and all(raw[d].get(f) is not None for f in DEBT_REC_FIELDS))
        if len(dates) < 60:
            raise RuntimeError("Strategy MCP returned only %d complete rows" % len(dates))
        old = {}
        if os.path.isfile(csv_path):
            with open(csv_path, encoding="utf-8") as f:
                old = {r["date"]: r for r in csv.DictReader(f)}
        out = []
        for d in dates:
            o = old.get(d, {})
            out.append([d, o.get("mstr_price", ""), o.get("mstr_market_cap", ""),
                        o.get("btc_reserve", ""), o.get("net_reserve", ""),
                        "%.4f" % float(raw[d]["amplification"]),
                        "%.4f" % float(raw[d]["net_btc_per_share_sats"]),
                        "%.4f" % float(raw[d]["mnav"])])
        write_csv(csv_path, DEBT_REC_HEADER, out)
        return "live Strategy MCP get_history treasury"
    except Exception as e:  # noqa: BLE001 - fall back to committed CSV
        if not os.path.isfile(csv_path):
            raise
        return "fallback canonical CSV (MCP error: %s)" % e


def run_bot3_729377719(repo: str, _cache: dict) -> dict:
    gid = 729377719
    tab = "MSTR Debt recording"
    csv_path = os.path.join(repo, "data", "charts", "bot3", f"{gid}.csv")
    mode = _refresh_729377719_from_strategy(csv_path)
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8")))
    dates = [r["date"] for r in rows]
    sats = [float(r["net_btc_per_share_sats"]) if r["net_btc_per_share_sats"] != "" else None for r in rows]
    mnav = [float(r["mnav"]) if r["mnav"] != "" else None for r in rows]
    src = f"Source: Strategy (strategy.com) · through {dates[-1]}"

    # Mark, 2026-12-31: remove chart 1 (MSTR Amplification), a duplicate of
    # bot3/9000000021. Keep charts 2 and 3 and their numbers for favorites and COTD.
    for rel in (f"static/sheets/full/bot3/{gid}.png", f"static/sheets/data/bot3/{gid}.json"):
        stale = os.path.join(repo, rel)
        if os.path.exists(stale):
            os.remove(stale)

    p2 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}_2.png")
    render_minimalist_line_chart(
        out_png=p2,
        title="MSTR Net BTC per share (sats)",
        series=[LineSeries("Net BTC/Share", dates, sats, "#2563EB", lambda v: f"{v:,.0f}")],
        y_title="Sats per Share",
        source_line=src,
        y_min=100000,
        y_tick_formatter=lambda v, _: f"{v:,.0f}",
    )
    build_thumbnail(p2, os.path.join(repo, "static", "sheets", "thumbs", "bot3", f"{gid}.jpg"))
    _write_json_full(
        repo, "bot3", gid, 2, _read_existing_chart_id(repo, "bot3", gid, 2),
        "MSTR Net BTC per share (sats)", tab,
        dates, [{"title": "Sats per Share", "format": "number", "log": False, "min": 100000}],
        [{"name": "Net BTC per share (sats)", "type": "line", "color": "#4285F4", "data": sats}],
        chart_type="line",
    )

    p3 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}_3.png")
    _render_area_chart(
        p3, "mNAV = MSTR market price / Net BTC per share ($)",
        dates, mnav, "#111111",
        y_label="mNAV", y_formatter=lambda v: f"{v:.2f}x",
        end_fmt=lambda v: f"{v:.2f}x", source_line=src, y_min=0.95, y_max=1.30,
    )
    _write_json_full(
        repo, "bot3", gid, 3, _read_existing_chart_id(repo, "bot3", gid, 3),
        "mNAV = MSTR market price / Net BTC per share ($)", tab,
        dates, [{"title": "mNAV", "format": "number", "log": False, "min": 0.95, "max": 1.3}],
        [{"name": "mNAV = MSTR market price / Net BTC per share ($)", "type": "area", "color": "#000000", "data": mnav}],
        chart_type="area",
    )
    return {"key": f"bot3/{gid}", "tab": tab, "mode": mode, "latest": dates[-1], "charts": 2, "rows": len(rows)}


# =====================================================================
# 12. bot3/1358850029 — SATA ATM (canonical CSV -> table PNG)
# =====================================================================
def run_bot3_1358850029(repo: str, _cache: dict) -> dict:
    gid = 1358850029
    tab = "SATA ATM"
    csv_path = os.path.join(repo, "data", "charts", "bot3", f"{gid}.csv")
    with open(csv_path, encoding="utf-8") as f:
        rdr = list(csv.reader(f))
    headers = ["Metric"] + rdr[0][1:]
    rows = rdr[1:]
    p1 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}.png")
    _render_centered_table_png(
        p1, "SATA Weekly ATM Estimates",
        headers, rows,
        source_line="Source: bitcointreasuries.net/digital-credit/SATA · @thepowerfulHRV",
        col_widths=[0.24, 0.125, 0.125, 0.125, 0.125, 0.125, 0.135],
        col_align=["left"] + ["right"] * 6,
        highlight_rows={len(rows) - 1: "#FFF7ED"},
        fig_width=15.8, row_height=0.52, font_size=15, header_font_size=15,
    )
    build_thumbnail(p1, os.path.join(repo, "static", "sheets", "thumbs", "bot3", f"{gid}.jpg"))
    return {"key": f"bot3/{gid}", "tab": tab, "mode": "canonical-csv", "latest": "2026-12-18", "rows": len(rows)}


# =====================================================================
# 13. bot3/771002940 — SATA BTC Purchase Estimates (canonical CSV -> table PNG)
# =====================================================================
def run_bot3_771002940(repo: str, _cache: dict) -> dict:
    gid = 771002940
    tab = "SATA BTC Purchase Estimates"
    csv_path = os.path.join(repo, "data", "charts", "bot3", f"{gid}.csv")
    with open(csv_path, encoding="utf-8") as f:
        rdr = list(csv.reader(f))
    headers = rdr[0]
    rows = rdr[1:]
    p1 = os.path.join(repo, "static", "sheets", "full", "bot3", f"{gid}.png")
    _render_centered_table_png(
        p1, "SATA BTC Purchase Estimates",
        headers, rows,
        source_line="Source: STRC.Live, Mark Harvey (SATA ATM), BitcoinTreasuries.net, Bitcoin for Corporations",
        col_widths=[0.24, 0.12, 0.12, 0.12, 0.12, 0.12, 0.16],
        col_align=["left"] + ["right"] * 6,
        highlight_rows={len(rows) - 1: "#FFF7ED"},
        fig_width=13.5, row_height=0.54, font_size=15, header_font_size=15,
    )
    build_thumbnail(p1, os.path.join(repo, "static", "sheets", "thumbs", "bot3", f"{gid}.jpg"))
    return {"key": f"bot3/{gid}", "tab": tab, "mode": "canonical-csv", "latest": "2026-12-11", "rows": len(rows)}


# =====================================================================
# 14. TABLE-ONLY tabs (NO PNG / NO thumb per Mark's Dec 3 rule)
# =====================================================================
def run_bot3_996995418(repo: str, _cache: dict) -> dict:
    gid = 996995418
    tab = "STRC ATM"
    csv_path = os.path.join(repo, "data", "charts", "bot3", f"{gid}.csv")
    with open(csv_path, encoding="utf-8") as f:
        rows = list(csv.reader(f))[1:]
    for rel in (f"static/sheets/full/bot3/{gid}.png", f"static/sheets/thumbs/bot3/{gid}.jpg"):
        p = os.path.join(repo, rel)
        if os.path.exists(p):
            os.remove(p)
    return {"key": f"bot3/{gid}", "tab": tab, "mode": "canonical-csv-table-only", "latest": "2026-12-18", "rows": len(rows)}


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    cache: dict = {}
    runners = [
        run_bot3_1770358701,
        run_bot3_1608508815,
        run_bot3_349949205,
        run_bot3_1310881550,
        run_bot3_1757954198,
        run_bot3_1832638460,
        run_bot3_73825060,
        run_bot3_1469908655,
        run_bot3_564771202,
        run_bot3_1145735379,
        run_bot3_729377719,
        run_bot3_1358850029,
        run_bot3_771002940,
        run_bot3_996995418,
    ]
    return [fn(repo, cache) for fn in runners]


if __name__ == "__main__":
    print(json.dumps(run_all(REPO_DEFAULT), indent=2))
