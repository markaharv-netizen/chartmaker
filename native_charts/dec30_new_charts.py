#!/usr/bin/env python3
"""Four sheetless bot3 native charts selected by Mark on 2026-12-30.

Each chart refetches live data on refresh and falls back to its committed CSV
if the live fetch fails.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import math
import os
import subprocess
import sys
from decimal import Decimal, ROUND_HALF_UP
from typing import Callable, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.ticker import FuncFormatter, MultipleLocator
import pandas as pd

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from native_charts.pipeline import (  # noqa: E402
    build_thumbnail,
    fetch_fred_csv,
    write_csv,
    write_interactive_json,
)

BOOK = "bot3"
WORKBOOK = "My Bot's Sheets"

# Palette matching native_charts/sp500_forward_pe.py
BG = "#FAF7F2"
INK = "#24212B"
MUTED = "#55515B"
BLUE = "#2856A3"
NAVY = "#1A365D"
RED = "#B23A48"
ORANGE = "#D96B27"
TEAL = "#1F7A6E"
AVG = "#8A8478"
GRID = "#DDD8CF"
SPINE = "#BDB6AA"


def _paths(repo: str, gid: int) -> Tuple[str, str, str]:
    return (
        os.path.join(repo, "data", "charts", BOOK, f"{gid}.csv"),
        os.path.join(repo, "static", "sheets", "full", BOOK, f"{gid}.png"),
        os.path.join(repo, "static", "sheets", "thumbs", BOOK, f"{gid}.jpg"),
    )


def _setup_fonts() -> None:
    for weight in ("Regular", "Bold"):
        fp = f"/usr/share/fonts/truetype/sand-box/google/Lato/Lato-{weight}.ttf"
        if os.path.exists(fp):
            font_manager.fontManager.addfont(fp)
    plt.rcParams.update({
        "font.family": "Lato",
        "font.size": 17,
        "text.color": INK,
        "axes.labelcolor": INK,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "text.usetex": False,
        "text.parse_math": False,
    })


def _curl(url: str, timeout: int = 45) -> str:
    last_err = None
    for _ in range(3):
        try:
            return subprocess.check_output(
                ["curl", "-4", "-g", "-fsSL", "--max-time", str(timeout), url]
            ).decode("utf-8-sig")
        except Exception as exc:  # noqa: BLE001
            last_err = exc
    raise last_err


def _fetch_fred_since(series_id: str, cosd: str) -> Dict[str, float]:
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}&cosd={cosd}"
    txt = _curl(url, timeout=30)
    out: Dict[str, float] = {}
    for row in csv.reader(io.StringIO(txt)):
        if len(row) >= 2 and row[0] != "observation_date" and row[1] not in ("", "."):
            out[row[0]] = float(row[1])
    if not out:
        raise ValueError(f"Empty FRED response for {series_id}")
    return out


def _check_layout(fig: plt.Figure, ax: plt.Axes, gid: int) -> List[str]:
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    texts = (
        list(fig.texts)
        + list(ax.texts)
        + list(ax.get_xticklabels())
        + list(ax.get_yticklabels())
        + [ax.yaxis.label, ax.xaxis.label]
    )
    for labels, axis, lim in [
        (ax.get_xticklabels(), ax.xaxis, ax.get_xlim()),
        (ax.get_yticklabels(), ax.yaxis, ax.get_ylim()),
    ]:
        for loc, lab in zip(axis.get_majorticklocs(), labels):
            if not min(lim) <= loc <= max(lim) and lab in texts:
                texts.remove(lab)
    texts = [t for t in texts if t.get_visible() and t.get_text().strip()]
    issues: List[str] = []
    boxes = []
    for t in texts:
        if t.get_fontsize() < 15:
            issues.append(f"SMALL_FONT({t.get_text()!r}, {t.get_fontsize()})")
        b = t.get_window_extent(renderer)
        if b.x0 < 0 or b.y0 < 0 or b.x1 > fig.bbox.width or b.y1 > fig.bbox.height:
            issues.append(f"OOB({t.get_text()!r})")
        boxes.append((t, b))
    for i, (a, ba) in enumerate(boxes):
        for b, bb in boxes[i + 1:]:
            if ba.overlaps(bb):
                issues.append(f"OVERLAP({a.get_text()!r}, {b.get_text()!r})")
    if issues:
        print(f"LAYOUT_WARN bot3/{gid}: " + "; ".join(issues), file=sys.stderr)
    return issues


def _render_line_chart(
    *,
    gid: int,
    out_png: str,
    title: str,
    dates: pd.Series,
    vals: pd.Series,
    y_title: str,
    y_fmt: Callable[[float, int], str],
    latest_fmt: Callable[[float], str],
    line_color: str = BLUE,
    avg_val: Optional[float] = None,
    avg_label: Optional[str] = None,
    zero_line: bool = False,
    shade_band: Optional[Tuple[float, float, str]] = None,
    y_min: Optional[float] = None,
    y_max: Optional[float] = None,
    y_step: Optional[float] = None,
    x_freq: str = "2YS",
    x_fmt: str = "%Y",
    right_pad_frac: float = 0.085,
    left_margin: float = 0.085,
    right_margin: float = 0.825,
    callout: Optional[Tuple[pd.Timestamp, float, str, Tuple[pd.Timestamp, float], str]] = None,
    fill_zero: bool = False,
) -> None:
    _setup_fonts()
    fig = plt.figure(figsize=(16, 9), dpi=120, facecolor=BG)
    ax = fig.add_axes([left_margin, 0.10, right_margin, 0.76], facecolor=BG)

    fig.text(0.045, 0.925, title, fontsize=32, fontweight="bold", va="center", color=INK)

    if shade_band is not None:
        lo, hi, band_label = shade_band
        ax.axhspan(lo, hi, color="#E5DEC9", alpha=0.55, zorder=1)
        ax.text(
            dates.iloc[0] + pd.Timedelta(days=int((dates.iloc[-1] - dates.iloc[0]).days * 0.015)),
            (lo + hi) / 2,
            band_label,
            fontsize=15,
            fontweight="bold",
            color="#6E6555",
            va="center",
            ha="left",
            zorder=2,
        )

    if zero_line:
        ax.axhline(0.0, color="#6B655D", lw=1.6, ls="-", zorder=2)

    if fill_zero:
        ax.fill_between(dates, 0.0, vals, where=(vals >= 0), color=line_color, alpha=0.14, interpolate=True, zorder=2)
        ax.fill_between(dates, 0.0, vals, where=(vals < 0), color=RED, alpha=0.16, interpolate=True, zorder=2)

    ax.plot(dates, vals, color=line_color, lw=2.4, solid_capstyle="round", zorder=3)

    if avg_val is not None:
        ax.axhline(avg_val, color=AVG, lw=2.0, ls=(0, (6, 5)), zorder=2)

    vmin, vmax = float(vals.min()), float(vals.max())
    span = max(vmax - vmin, 1e-6)
    lo_y = y_min if y_min is not None else vmin - span * 0.10
    hi_y = y_max if y_max is not None else vmax + span * 0.10
    ax.set_ylim(lo_y, hi_y)

    start_x = dates.iloc[0]
    last_date = dates.iloc[-1]
    last_val = float(vals.iloc[-1])
    span_days = max((last_date - start_x).days, 30)
    ax.set_xlim(start_x, last_date + pd.Timedelta(days=int(span_days * right_pad_frac)))

    ticks = pd.date_range(start_x.replace(month=1, day=1), last_date, freq=x_freq)
    ticks = [t for t in ticks if t >= start_x]
    if ticks:
        ax.set_xticks(ticks)
    ax.xaxis.set_major_formatter(mdates.DateFormatter(x_fmt))
    if ax.get_xticklabels():
        ax.get_xticklabels()[0].set_horizontalalignment("left")

    if y_step is not None:
        ax.yaxis.set_major_locator(MultipleLocator(y_step))
    ax.yaxis.set_major_formatter(FuncFormatter(y_fmt))
    ax.tick_params(axis="both", labelsize=17, length=0, pad=10)
    ax.set_ylabel(y_title, fontsize=19, labelpad=12)
    ax.grid(axis="y", color=GRID, linewidth=1, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(SPINE)
    ax.spines["bottom"].set_linewidth(1)

    # End labels (auto-separated if close)
    trans = ax.get_yaxis_transform()
    ax.scatter([last_date], [last_val], s=60, color=line_color, zorder=5, edgecolor=BG, linewidth=1.2, clip_on=False)

    lab_latest = last_val
    lab_avg = avg_val
    if avg_val is not None:
        gap = 1.45 * (hi_y - lo_y) / 20.0
        if abs(lab_latest - lab_avg) < gap:
            mid = (lab_latest + lab_avg) / 2.0
            if last_val >= avg_val:
                lab_latest, lab_avg = mid + gap / 2.0, mid - gap / 2.0
            else:
                lab_latest, lab_avg = mid - gap / 2.0, mid + gap / 2.0
        if abs(lab_avg - avg_val) > (hi_y - lo_y) * 0.005:
            ax.plot([1.0, 1.012], [avg_val, lab_avg], transform=trans, color=AVG, lw=1.3, clip_on=False)
        ax.text(
            1.016,
            lab_avg,
            avg_label or f"Avg {latest_fmt(avg_val)}",
            transform=trans,
            ha="left",
            va="center",
            fontsize=17,
            fontweight="bold",
            color="#5E594F",
            clip_on=False,
        )

    if abs(lab_latest - last_val) > (hi_y - lo_y) * 0.005:
        ax.plot([1.0, 1.012], [last_val, lab_latest], transform=trans, color=line_color, lw=1.3, clip_on=False)
    ax.text(
        1.016,
        lab_latest,
        latest_fmt(last_val),
        transform=trans,
        ha="left",
        va="center",
        fontsize=19,
        fontweight="bold",
        color=line_color,
        clip_on=False,
    )

    if callout is not None:
        cx, cy, ctext, cxytext, ccolor = callout
        ax.scatter([cx], [cy], s=48, color=ccolor, zorder=6, edgecolor=BG, linewidth=1.2)
        ax.annotate(
            ctext,
            xy=(cx, cy),
            xytext=cxytext,
            textcoords="data",
            ha="left",
            va="center",
            fontsize=16,
            color=ccolor,
            fontweight="bold",
            arrowprops=dict(arrowstyle="-", color=ccolor, lw=1.2, shrinkA=4, shrinkB=5),
        )

    _check_layout(fig, ax, gid)
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    fig.savefig(out_png, dpi=120, facecolor=BG)
    plt.close(fig)


def _round_int(v: float) -> int:
    return int(Decimal(str(v)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _build_returns_rows(series: dict, first_year: int) -> List[dict]:
    now = dt.datetime.now(dt.timezone.utc)
    et = now.astimezone(ZoneInfo("America/New_York"))
    today = et.date()
    closed = (et.hour, et.minute) >= (16, 15)
    cutoff = (today if closed else today - dt.timedelta(days=1)).isoformat()
    ends = {}
    for d in sorted(series):
        c = float(series[d]["c"])
        if d <= cutoff and math.isfinite(c) and c > 0:
            ends[int(d[:4])] = (d, round(c, 2))
    if first_year - 1 not in ends:
        raise ValueError(f"Missing {first_year - 1} year-end close")
    last_year = max(ends)
    rows = []
    for y in range(first_year, last_year + 1):
        sd, s = ends[y - 1]
        ed, e = ends[y]
        rows.append({
            "year": y,
            "start_date": sd,
            "year_start": s,
            "end_date": ed,
            "year_end": e,
            "pct_change": round((e / s - 1.0) * 100.0, 4),
        })
    return rows


# bot3/9000000032: Gold Returns By Year
def run_gold_returns(repo: str) -> dict:
    from native_charts.wave1_batch3 import _fetch_yahoo_period, _render_btc_returns_by_year

    gid = 9000000032
    title = "Gold Returns By Year"
    csv_path, png, thumb = _paths(repo, gid)
    fields = ["year", "start_date", "year_start", "end_date", "year_end", "pct_change"]
    saved = None
    if os.path.exists(csv_path):
        with open(csv_path, encoding="utf-8", newline="") as f:
            saved = [{k: (int(r[k]) if k == "year" else float(r[k]) if k not in ("start_date", "end_date") else r[k]) for k in fields} for r in csv.DictReader(f)]
    mode = "live GC=F"
    try:
        rows = _build_returns_rows(_fetch_yahoo_period("GC=F", start_year=2010), first_year=2011)
        if saved and rows[-1]["end_date"] < saved[-1]["end_date"]:
            raise ValueError("live data ends before saved data")
        write_csv(csv_path, fields, [[r[k] for k in fields] for r in rows])
    except Exception as exc:
        if saved is None:
            raise
        rows = saved
        mode = f"canonical CSV ({exc})"

    current_year = dt.datetime.now(ZoneInfo("America/New_York")).year
    cells, returns = [], []
    for r in rows:
        pct = (r["year_end"] / r["year_start"] - 1.0) * 100.0
        n = _round_int(pct)
        change = "0%" if n == 0 else (f"-{abs(n):,}%" if n < 0 else f"+{n:,}%")
        label = f"{r['year']} YTD" if r["year"] == current_year else str(r["year"])
        cells.append([label, f"${_round_int(r['year_start']):,}", f"${_round_int(r['year_end']):,}", change])
        returns.append(round(pct, 2))

    columns = ["Year", "Year Start", "Year End", "% Change"]
    os.makedirs(os.path.dirname(png), exist_ok=True)
    _render_btc_returns_by_year(out_png=png, title=title, col_labels=columns, cell_rows=cells)
    build_thumbnail(png, thumb)
    out = write_interactive_json(
        repo=repo, book=BOOK, gid=gid, n=1, chart_id=gid,
        title=title, tab=title, workbook=WORKBOOK, source="",
        categories=[c[0] for c in cells], y_title="Annual return (%)", y_format="number",
        series_list=[{"name": "% Change", "type": "column", "axis": "left", "color": NAVY,
                      "data": returns, "labels": False, "smooth": False, "step": False}],
        chart_type="column", y_min=None,
    )
    with open(out, encoding="utf-8") as f:
        doc = json.load(f)
    doc["table"] = {"columns": columns, "rows": cells}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return {"key": f"{BOOK}/{gid}", "title": title, "mode": mode, "latest": rows[-1]["end_date"], "val": f"{cells[-1][2]} ({cells[-1][3]})", "rows": len(rows)}


# bot3/9000000033: Days to Add Each $1 Trillion of U.S. National Debt
def run_debt_trillion_days(repo: str) -> dict:
    gid = 9000000033
    title = "Days to Add Each $1 Trillion of U.S. National Debt"
    csv_path, png, thumb = _paths(repo, gid)
    saved = pd.read_csv(csv_path) if os.path.exists(csv_path) else None
    mode = "live U.S. Treasury Fiscal Data (debt_to_penny)"
    try:
        # Fetch full daily series from 2008-09-01 onward (page size 10000 gets all ~4600 rows in 1 call)
        url = (
            "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/debt_to_penny"
            "?fields=record_date,tot_pub_debt_out_amt&filter=record_date:gte:2008-09-01&sort=record_date&page[size]=10000"
        )
        j = json.loads(_curl(url, timeout=45))
        data = list(j["data"])
        total_pages = int((j.get("meta") or {}).get("total-pages") or 1)
        for page in range(2, total_pages + 1):
            data.extend(json.loads(_curl(url + "&page[number]=%d" % page, timeout=45))["data"])
        milestones: Dict[int, Tuple[str, float]] = {}
        for row in data:
            amt = float(row["tot_pub_debt_out_amt"]) / 1e12
            t_int = int(math.floor(amt))
            for m in range(10, t_int + 1):
                if m not in milestones:
                    milestones[m] = (row["record_date"], round(amt, 4))
        ms = sorted(milestones)
        rows = []
        for i in range(1, len(ms)):
            prev_m, cur_m = ms[i - 1], ms[i]
            d0 = dt.date.fromisoformat(milestones[prev_m][0])
            d1 = dt.date.fromisoformat(milestones[cur_m][0])
            rows.append({
                "milestone": f"${cur_m}T",
                "trillion": cur_m,
                "start_date": d0.isoformat(),
                "reached_date": d1.isoformat(),
                "days": (d1 - d0).days,
            })
        df = pd.DataFrame(rows)
        if len(df) < 25 or (df["trillion"].diff().dropna() != 1).any():
            raise ValueError("Treasury debt history is incomplete")
        if saved is not None and int(df["trillion"].iloc[-1]) < int(saved["trillion"].iloc[-1]):
            raise ValueError("live data ends before saved data")
        df.to_csv(csv_path, index=False)
    except Exception as exc:
        if saved is None:
            raise
        df = saved
        mode = f"canonical CSV ({exc})"

    # Show from $15T to latest ($40T) = 26 bars, super clean and readable!
    disp = df.loc[df["trillion"] >= 15].reset_index(drop=True)
    _setup_fonts()
    fig = plt.figure(figsize=(16, 9), dpi=120, facecolor=BG)
    ax = fig.add_axes([0.075, 0.11, 0.89, 0.75], facecolor=BG)

    fig.text(0.045, 0.925, title, fontsize=31, fontweight="bold", va="center", color=INK)

    x = list(range(len(disp)))
    days = disp["days"].tolist()
    colors = [RED if d <= 120 else (ORANGE if d <= 200 else BLUE) for d in days]
    bars = ax.bar(x, days, color=colors, width=0.72, zorder=3)

    ymax = max(days) * 1.15
    ax.set_ylim(0, ymax)
    ax.set_xlim(-0.65, len(disp) - 0.35)
    # Show every 2nd milestone label on x-axis so labels are 15pt+ with zero overlap
    tick_idx = [i for i in range(len(disp)) if i % 2 == 0 or i == len(disp) - 1]
    if len(tick_idx) >= 2 and tick_idx[-1] - tick_idx[-2] == 1:
        tick_idx.pop(-2)
    ax.set_xticks(tick_idx)
    ax.set_xticklabels([disp["milestone"].iloc[i] for i in tick_idx], fontsize=15)
    ax.yaxis.set_major_locator(MultipleLocator(100))
    ax.tick_params(axis="y", labelsize=17, length=0, pad=10)
    ax.tick_params(axis="x", length=0, pad=10)
    ax.set_ylabel("Calendar days to add $1T", fontsize=19, labelpad=12)
    ax.grid(axis="y", color=GRID, linewidth=1, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(SPINE)

    # Label notable bars: first, COVID sprint, and last 3 bars
    label_indices = {0, len(disp) - 1}
    # Add fastest sprint (COVID $23T->$24T or min) and max
    min_i = int(disp["days"].idxmin())
    max_i = int(disp["days"].idxmax())
    label_indices.update({min_i, max_i})
    for idx in sorted(label_indices):
        val = days[idx]
        lbl = f"{val}d"
        if idx == len(disp) - 1:
            lbl = f"{val}d\n({disp['milestone'].iloc[idx]})"
        ax.text(idx, val + ymax * 0.018, lbl, ha="center", va="bottom", fontsize=15, fontweight="bold", color=colors[idx])

    _check_layout(fig, ax, gid)
    os.makedirs(os.path.dirname(png), exist_ok=True)
    fig.savefig(png, dpi=120, facecolor=BG)
    plt.close(fig)

    build_thumbnail(png, thumb)
    cats = disp["milestone"].tolist()
    write_interactive_json(
        repo=repo, book=BOOK, gid=gid, n=1, chart_id=gid,
        title=title, tab=title, workbook=WORKBOOK,
        source="U.S. Treasury Fiscal Data (Debt to the Penny)",
        categories=cats, y_title="Calendar days", y_format="number",
        series_list=[{"name": "Days to add $1T", "type": "column", "axis": "left", "color": BLUE,
                      "data": days, "labels": False, "smooth": False, "step": False}],
        chart_type="column", y_min=0,
    )
    last = disp.iloc[-1]
    return {"key": f"{BOOK}/{gid}", "title": title, "mode": mode, "latest": last["reached_date"], "val": f"{last['milestone']} in {last['days']} days", "rows": len(disp)}


# bot3/9000000039: U.S. Treasury General Account (TGA) Cash Balance
def run_tga_balance(repo: str) -> dict:
    gid = 9000000039
    title = "U.S. Treasury General Account (TGA) Cash Balance"
    csv_path, png, thumb = _paths(repo, gid)
    saved = pd.read_csv(csv_path, parse_dates=["date"]) if os.path.exists(csv_path) else None
    mode = "live FRED WTREGEN (Fed H.4.1)"
    try:
        raw = _fetch_fred_since("WTREGEN", "2015-01-01")
        df = pd.DataFrame([(d, round(v / 1000.0, 2)) for d, v in sorted(raw.items())], columns=["date", "tga_billions"])
        df["date"] = pd.to_datetime(df["date"])
        if len(df) < 500 or df["tga_billions"].isna().any():
            raise ValueError("TGA history is incomplete")
        if saved is not None and df["date"].iloc[-1] < saved["date"].iloc[-1]:
            raise ValueError("live data ends before saved data")
        df.to_csv(csv_path, index=False, date_format="%Y-%m-%d", float_format="%.2f")
    except Exception as exc:
        if saved is None:
            raise
        df = saved
        mode = f"canonical CSV ({exc})"

    avg = float(df["tga_billions"].mean())
    pk_i = df["tga_billions"].idxmax()
    pk_d, pk_v = df.loc[pk_i, "date"], float(df.loc[pk_i, "tga_billions"])

    _render_line_chart(
        gid=gid,
        out_png=png,
        title=title,
        dates=df["date"],
        vals=df["tga_billions"],
        y_title="Cash balance ($ billions)",
        y_fmt=lambda v, _: f"${v:,.0f}B" if v > 0 else "$0",
        latest_fmt=lambda v: f"${v:,.0f}B",
        line_color=TEAL,
        avg_val=avg,
        avg_label=f"Avg ${avg:,.0f}B",
        y_min=0.0,
        y_max=max(2000.0, pk_v + 150.0),
        y_step=400.0,
        x_freq="2YS",
        left_margin=0.105,
        right_margin=0.785,
        callout=(pk_d, pk_v, f"${pk_v:,.0f}B, {pk_d.strftime('%b %Y')}", (pd.Timestamp("2021-10-01"), pk_v - 40.0), RED),
    )
    build_thumbnail(png, thumb)
    cats = [d.strftime("%Y-%m-%d") for d in df["date"]]
    write_interactive_json(
        repo=repo, book=BOOK, gid=gid, n=1, chart_id=gid,
        title=title, tab=title, workbook=WORKBOOK,
        source="Federal Reserve Board H.4.1 via FRED (WTREGEN)",
        categories=cats, y_title="TGA Balance ($B)", y_format="number",
        series_list=[
            {"name": "TGA Cash Balance ($B)", "type": "line", "axis": "left", "color": TEAL,
             "data": [round(float(v), 1) for v in df["tga_billions"]], "labels": False, "smooth": False, "step": False},
            {"name": f"Avg ${avg:,.0f}B", "type": "line", "axis": "left", "color": AVG,
             "data": [round(avg, 1) for _ in cats], "labels": False, "smooth": False, "step": False},
        ],
        chart_type="line", y_min=0,
    )
    return {"key": f"{BOOK}/{gid}", "title": title, "mode": mode, "latest": cats[-1], "val": f"${df['tga_billions'].iloc[-1]:,.0f}B", "avg": f"${avg:,.0f}B", "rows": len(df)}


# bot3/9000000040: Tesla ($TSLA) Returns By Year
def run_tsla_returns(repo: str) -> dict:
    from native_charts.wave1_batch3 import _fetch_yahoo_period, _render_btc_returns_by_year

    gid = 9000000040
    title = "Tesla ($TSLA) Returns By Year"
    csv_path, png, thumb = _paths(repo, gid)
    fields = ["year", "start_date", "year_start", "end_date", "year_end", "pct_change"]
    saved = None
    if os.path.exists(csv_path):
        with open(csv_path, encoding="utf-8", newline="") as f:
            saved = [{k: (int(r[k]) if k == "year" else float(r[k]) if k not in ("start_date", "end_date") else r[k]) for k in fields} for r in csv.DictReader(f)]
    mode = "live TSLA"
    try:
        rows = _build_returns_rows(_fetch_yahoo_period("TSLA", start_year=2010), first_year=2011)
        if saved and rows[-1]["end_date"] < saved[-1]["end_date"]:
            raise ValueError("live data ends before saved data")
        write_csv(csv_path, fields, [[r[k] for k in fields] for r in rows])
    except Exception as exc:
        if saved is None:
            raise
        rows = saved
        mode = f"canonical CSV ({exc})"

    current_year = dt.datetime.now(ZoneInfo("America/New_York")).year
    cells, returns = [], []
    for r in rows:
        pct = (r["year_end"] / r["year_start"] - 1.0) * 100.0
        n = _round_int(pct)
        change = "0%" if n == 0 else (f"-{abs(n):,}%" if n < 0 else f"+{n:,}%")
        label = f"{r['year']} YTD" if r["year"] == current_year else str(r["year"])
        cells.append([label, f"${r['year_start']:,.2f}", f"${r['year_end']:,.2f}", change])
        returns.append(round(pct, 2))

    columns = ["Year", "Year Start", "Year End", "% Change"]
    os.makedirs(os.path.dirname(png), exist_ok=True)
    _render_btc_returns_by_year(out_png=png, title=title, col_labels=columns, cell_rows=cells)
    build_thumbnail(png, thumb)
    out = write_interactive_json(
        repo=repo, book=BOOK, gid=gid, n=1, chart_id=gid,
        title=title, tab=title, workbook=WORKBOOK, source="",
        categories=[c[0] for c in cells], y_title="Annual return (%)", y_format="number",
        series_list=[{"name": "% Change", "type": "column", "axis": "left", "color": NAVY,
                      "data": returns, "labels": False, "smooth": False, "step": False}],
        chart_type="column", y_min=None,
    )
    with open(out, encoding="utf-8") as f:
        doc = json.load(f)
    doc["table"] = {"columns": columns, "rows": cells}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return {"key": f"{BOOK}/{gid}", "title": title, "mode": mode, "latest": rows[-1]["end_date"], "val": f"{cells[-1][2]} ({cells[-1][3]})", "rows": len(rows)}


RUNNERS = [run_gold_returns, run_debt_trillion_days, run_tga_balance, run_tsla_returns]


def run_all(repo: str) -> List[dict]:
    out = []
    for fn in RUNNERS:
        try:
            out.append(fn(repo))
        except Exception as e:  # noqa: BLE001
            out.append({"error": "%s: %s" % (fn.__name__, e)})
    return out


if __name__ == "__main__":
    print(json.dumps(run_all(sys.argv[1] if len(sys.argv) > 1 else REPO_ROOT), indent=2, default=str))
