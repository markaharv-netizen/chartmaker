#!/usr/bin/env python3
"""Wave 3 Batch 3 native Python chart generators: 17 bot1 monthly/quarterly charts (Bot experiments).

Sources (no Google Sheets):
- live FRED (IPv4 curl via pipeline.fetch_fred_csv, raw series): 255, 257, 264, 291, 292
- live World Bank Pink Sheet monthly prices (+ FRED DFII10): 36, 37
- live blockchain.com charts API: 29, 34
- live Yahoo Finance (+ FRED CPIAUCSL / DCOILWTICO / MSPUS): 192, 269, 270, 294
- live US Census C30 privtime.xlsx: 340
- canonical EIA snapshots in git (eia.gov returns 403 from the build host): 265, 266, 267
  (data/charts/bot1/<gid>_seed.csv, taken read-only from the pre-migration tab)

Each tab recomputes the original Sheets series with the same definitions (verified point-by-point
against the pre-migration interactive JSON), writes its canonical CSV to data/charts/bot1/<gid>.csv,
renders a minimalist full PNG + thumbnail and refreshes the interactive JSON.
"""
from __future__ import annotations

import bisect
import calendar
import csv
import datetime as dt
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DEFAULT = os.path.dirname(SCRIPT_DIR)
if REPO_DEFAULT not in sys.path:
    sys.path.insert(0, REPO_DEFAULT)

from native_charts.pipeline import write_csv
from native_charts.wave2_batch1 import _S, _paths, _r, _yahoo
from native_charts.wave2_batch2 import _blockchain
from native_charts.wave3_batch1 import (
    _fred, _madd, _mkey, _mlabel, _month_complete, _qlabel, _save_outputs, render_chart, render_columns_line,
)
from native_charts.wave3_batch2 import _dlabel, _last_obs_by_month, _monthly_avg, _quarter_avg

BOOK = "bot1"

PINK_URL = ("https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/"
            "related/CMO-Historical-Data-Monthly.xlsx")
CENSUS_C30_URL = "https://www.census.gov/construction/c30/xlsx/privtime.xlsx"


def _curl_bytes(url: str) -> bytes:
    last: Optional[Exception] = None
    for attempt in range(3):
        r = subprocess.run(["curl", "-4", "-fsSL", "--max-time", "90", "-A", "Mozilla/5.0", url], capture_output=True)
        if r.returncode == 0 and r.stdout:
            return r.stdout
        last = RuntimeError("curl exit %d for %s" % (r.returncode, url))
        time.sleep(2 + 3 * attempt)
    raise last  # type: ignore[misc]


def _pink(cache: dict) -> Dict[str, Dict[str, float]]:
    """World Bank Pink Sheet monthly nominal prices: {'gold': {YYYY-MM-01: v}, 'silver': {...}}."""
    if "pink" in cache:
        return cache["pink"]
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(_curl_bytes(PINK_URL)), read_only=True, data_only=True)
    rows = list(wb["Monthly Prices"].iter_rows(values_only=True))
    hi = next(i for i, r in enumerate(rows) if r and any(isinstance(x, str) and x.strip() == "Gold" for x in r))
    cols = {str(x).strip(): j for j, x in enumerate(rows[hi]) if x}
    out: Dict[str, Dict[str, float]] = {"gold": {}, "silver": {}}
    for r in rows[hi + 1:]:
        m = re.match(r"^(\d{4})M(\d{2})$", str(r[0] or ""))
        if not m:
            continue
        k = "%s-%s-01" % (m.group(1), m.group(2))
        for name, col in (("gold", "Gold"), ("silver", "Silver")):
            try:
                out[name][k] = float(r[cols[col]])
            except (TypeError, ValueError):
                pass
    cache["pink"] = out
    return out


def _census_c30(cache: dict) -> Dict[str, Dict[str, float]]:
    """Census C30 private construction put in place, NSA, USD mn: {'dc': {...}, 'electric': {...}}."""
    if "c30" in cache:
        return cache["c30"]
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(_curl_bytes(CENSUS_C30_URL)), read_only=True, data_only=True)
    ws = wb["Private NSA"] if "Private NSA" in wb.sheetnames else wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    hi = next(i for i, r in enumerate(rows) if r and r[0] == "Date")
    hdr = [str(x or "").replace("\n", " ").strip() for x in rows[hi]]
    j_dc = next(j for j, h in enumerate(hdr) if h.lower().startswith("data center"))
    j_el = next(j for j, h in enumerate(hdr) if h.lower() == "electric")
    mon = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
    out: Dict[str, Dict[str, float]] = {"dc": {}, "electric": {}}
    for r in rows[hi + 1:]:
        m = re.match(r"^([A-Z][a-z]{2})-(\d{2})[pr]?$", str(r[0] or ""))
        if not m:
            continue
        yy = int(m.group(2))
        k = "%d-%02d-01" % (2000 + yy if yy < 70 else 1900 + yy, mon[m.group(1)])
        for name, j in (("dc", j_dc), ("electric", j_el)):
            try:
                out[name][k] = float(r[j])
            except (TypeError, ValueError):
                pass
    cache["c30"] = out
    return out


def _yahoo_full(cache: dict, sym: str) -> Dict[str, float]:
    """Yahoo daily closes from the first available day (period1=0); ^SP500TR starts in 1988."""
    key = "yhfull_" + sym
    if key in cache:
        return cache[key]
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(sym, safe="")
           + "?period1=0&period2=%d&interval=1d" % int(time.time()))
    last_err: Optional[Exception] = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=40) as resp:
                payload = json.load(resp)
            break
        except Exception as exc:
            last_err = exc
            time.sleep(2 + 3 * attempt)
    else:
        raise RuntimeError("Yahoo fetch failed for %s: %s" % (sym, last_err))
    res = payload["chart"]["result"][0]
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(res.get("meta", {}).get("exchangeTimezoneName") or "UTC")
    except Exception:
        tz = dt.timezone.utc
    q = res["indicators"]["quote"][0]["close"]
    out = {dt.datetime.fromtimestamp(t, tz).date().isoformat(): float(c)
           for t, c in zip(res["timestamp"], q) if c is not None}
    cache[key] = out
    return out


def _month_end_values(series: Dict[str, float]) -> Tuple[Dict[str, float], Dict[str, str]]:
    """month 'YYYY-MM' -> value on the last observation day of that month, and that day."""
    last: Dict[str, str] = {}
    for d in sorted(series):
        last[d[:7]] = d
    return {m: series[d] for m, d in last.items()}, last


def _seed(repo: str, gid: int) -> List[List[str]]:
    with open(os.path.join(repo, "data", "charts", BOOK, "%d_seed.csv" % gid), encoding="utf-8") as f:
        rows = list(csv.reader(f))
    return [r for r in rows[1:] if r and r[0]]


def _meta_title(repo: str, gid: int) -> str:
    with open(os.path.join(repo, "static", "sheets", "data", BOOK, "%d.json" % gid), encoding="utf-8") as f:
        return json.load(f)["title"]


# ---------------------------------------------------------------------------
# Layout guard: wrap long titles and widen the right margin so end labels are never cut off
# ---------------------------------------------------------------------------
def _guard_layout() -> None:
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure
    if getattr(Figure, "_w3b3_guard", False):
        return
    orig_title = Axes.set_title
    orig_ann = Axes.annotate
    orig_adj = Figure.subplots_adjust
    state: Dict[str, list] = {"labels": []}

    def set_title(self, label, *a, **k):
        fig = self.figure
        fig.canvas.draw()
        rend = fig.canvas.get_renderer()
        limit = fig.bbox.width * 0.975
        t = None
        for size in (21, 20, 19, 18, 17, 16, 15):
            t = orig_title(self, label, *a, **dict(k, fontsize=size))
            bb = t.get_window_extent(rend)
            if bb.x1 <= limit and bb.x0 >= 0:
                return t
        words = str(label).split()
        best = None
        for i in range(1, len(words)):
            l1, l2 = " ".join(words[:i]), " ".join(words[i:])
            score = abs(len(l1) - len(l2))
            if best is None or score < best[0]:
                best = (score, l1 + "\n" + l2)
        wrapped = best[1] if best else label
        for size in (19, 18, 17, 16, 15):
            t = orig_title(self, wrapped, *a, **dict(k, fontsize=size))
            if t.get_window_extent(rend).x1 <= limit:
                break
        t.set_linespacing(1.05)
        return t

    def annotate(self, text, *a, **k):
        ann = orig_ann(self, text, *a, **k)
        if k.get("annotation_clip") is False:
            state["labels"].append(ann)
        return ann

    def adjust(self, *a, **k):
        r = orig_adj(self, *a, **k)
        if state["labels"]:
            self.canvas.draw()
            rend = self.canvas.get_renderer()
            right_px = max(an.get_window_extent(rend).x1 for an in state["labels"])
            limit = self.bbox.width * 0.985
            if right_px > limit:
                cur = self.subplotpars.right
                axes_right_px = cur * self.bbox.width
                over = right_px - limit
                orig_adj(self, right=max(0.6, (axes_right_px - over) / self.bbox.width))
            state["labels"] = []
        return r

    Axes.set_title = set_title
    Axes.annotate = annotate
    Figure.subplots_adjust = adjust
    Figure._w3b3_guard = True


def render_columns_line_inside(out_png, title, y_title, dates, cols, col_color, col_end, line, line_color,
                               line_end, y2_title, source_line, left_fmt=None, right_fmt=None) -> None:
    """Combo like wave3_batch1.render_columns_line, but end labels sit inside the axes (above the last
    points) so they never collide with the right-axis tick labels, and with extra headroom."""
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    import matplotlib.ticker as mticker
    from native_charts.wave3_batch1 import _sparse_date_axis
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.linewidth": 1.0})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    ax2 = ax.twinx()
    xs = [dt.datetime.strptime(d, "%Y-%m-%d") for d in dates]
    step = (xs[-1] - xs[0]).days / max(1, len(xs) - 1)
    ax.bar(xs, [0 if v is None else v for v in cols], width=step * 0.62, color=col_color, zorder=3)
    lx = [x for x, v in zip(xs, line) if v is not None]
    ly = [float(v) for v in line if v is not None]
    ax2.plot(lx, ly, color=line_color, linewidth=2.6, solid_capstyle="round", zorder=4)
    ax2.scatter([lx[-1]], [ly[-1]], color=line_color, s=50, zorder=5)
    cvals = [float(v) for v in cols if v is not None]
    ax.set_ylim(0, max(cvals) * 1.22)
    ax2.set_ylim(0, max(ly) * 1.22)
    if left_fmt:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: left_fmt(v)))
    if right_fmt:
        ax2.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: right_fmt(v)))
    for a in (ax, ax2):
        for sp in ("top", "left", "right"):
            a.spines[sp].set_visible(False)
        a.spines["bottom"].set_color("#9CA3AF")
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.grid(axis="x", visible=False)
    ax.set_axisbelow(True)
    ax.set_title(title, loc="left", fontsize=21, fontweight="bold", color="#111827", pad=22)
    ax.set_ylabel(y_title, fontsize=16, color="#374151", labelpad=14)
    ax2.set_ylabel(y2_title, fontsize=16, color="#374151", labelpad=14)
    span = max(1, (xs[-1] - xs[0]).days)
    ax.set_xlim(xs[0] - dt.timedelta(days=int(span * 0.02) + 40), xs[-1] + dt.timedelta(days=int(span * 0.04) + 40))
    _sparse_date_axis(ax, dates)
    ax.tick_params(axis="both", labelsize=15, colors="#374151", length=0, pad=8)
    ax.tick_params(axis="x", length=4, color="#9CA3AF")
    ax2.tick_params(axis="y", labelsize=15, colors="#374151", length=0, pad=8)
    last_c = next(v for v in reversed(cols) if v is not None)
    # labels above the endpoints, right-aligned so they stay inside the axes
    ax.annotate(col_end(float(last_c)), xy=(xs[-1], float(last_c)), xytext=(-6, 64), textcoords="offset points",
                ha="right", va="bottom", fontsize=15, fontweight="bold", color=col_color, zorder=6)
    ax2.annotate(line_end(ly[-1]), xy=(lx[-1], ly[-1]), xytext=(-6, 36), textcoords="offset points",
                 ha="right", va="bottom", fontsize=15, fontweight="bold", color=line_color, zorder=6)
    fig.text(0.06, 0.03, source_line, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.10, right=0.90, top=0.88, bottom=0.15)
    fig.savefig(out_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


def _last_day_of_month(d: str) -> bool:
    x = dt.date.fromisoformat(d)
    return x.day == calendar.monthrange(x.year, x.month)[1]


# ---------------------------------------------------------------------------
# blockchain.com
# ---------------------------------------------------------------------------
def run_bot1_745450763(repo: str, cache: dict) -> dict:
    """29 BTC fee share of revenue: monthly sum of transaction-fees-usd / monthly sum of miners-revenue."""
    gid = 745450763
    fees = _blockchain(cache, "transaction-fees-usd")
    rev = _blockchain(cache, "miners-revenue")
    fm: Dict[str, float] = defaultdict(float)
    rm: Dict[str, float] = defaultdict(float)
    for d, v in fees.items():
        fm[_mkey(d)] += v
    for d, v in rev.items():
        rm[_mkey(d)] += v
    last_day = min(max(fees), max(rev))

    def month_published(m: str) -> bool:
        return m[:7] < last_day[:7] or (m[:7] == last_day[:7] and _last_day_of_month(last_day))

    dates = [m for m in sorted(fm) if m >= "2016-01-01" and rm.get(m) and _month_complete(m) and month_published(m)]
    a = [fm[m] / rm[m] * 100.0 for m in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "transaction_fees_usd", "miners_revenue_usd", "fees_pct_miner_revenue"],
              [[m, "%.2f" % fm[m], "%.2f" % rm[m], "%.4f" % x] for m, x in zip(dates, a)])
    render_chart(png, _meta_title(repo, gid), "% of revenue",
                 [_S("Fees as % of miner revenue", dates, a, "#F7931A", lambda v: "Fees %.2f%%" % v)],
                 "Source: blockchain.com (transaction-fees-usd, miners-revenue), monthly sums, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.1f%%" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "blockchain.com transaction-fees-usd, miners-revenue · native Python pipeline", dates, [_r(a, 2)])
    return {"key": "bot1/%d" % gid, "tab": "29 BTC fee share of revenue", "latest": dates[-1],
            "val": "%.2f%%" % a[-1], "rows": len(dates), "mode": "live blockchain.com (last day %s)" % last_day}


def run_bot1_1672892616(repo: str, cache: dict) -> dict:
    """34 BTC supply inflation: month-end total-bitcoins, YoY % change."""
    gid = 1672892616
    tb = _blockchain(cache, "total-bitcoins")
    days = sorted(tb)
    last_day = days[-1]

    def asof(day: str) -> float:
        return tb[days[bisect.bisect_right(days, day) - 1]]

    supply: Dict[str, float] = {}
    for m in sorted({d[:7] for d in days}):
        y, mo = int(m[:4]), int(m[5:7])
        end = dt.date(y, mo, calendar.monthrange(y, mo)[1]).isoformat()
        if end <= last_day:
            supply[m + "-01"] = asof(end)
    dates, a = [], []
    for m in sorted(supply):
        p = _madd(m, -12)
        if m >= "2013-01-01" and p in supply:
            dates.append(m)
            a.append((supply[m] / supply[p] - 1.0) * 100.0)
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "btc_supply_month_end", "btc_supply_12m_earlier", "supply_growth_yoy_pct"],
              [[m, "%.2f" % supply[m], "%.2f" % supply[_madd(m, -12)], "%.4f" % x] for m, x in zip(dates, a)])
    render_chart(png, _meta_title(repo, gid), "% per year",
                 [_S("BTC supply growth YoY", dates, a, "#F7931A", lambda v: "%.2f%%/yr" % v)],
                 "Source: blockchain.com (total-bitcoins), month-end supply, YoY, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "blockchain.com total-bitcoins · native Python pipeline", dates, [_r(a, 3)])
    return {"key": "bot1/%d" % gid, "tab": "34 BTC supply inflation", "latest": dates[-1],
            "val": "%.3f%%" % a[-1], "rows": len(dates), "mode": "live blockchain.com (last day %s)" % last_day}


# ---------------------------------------------------------------------------
# World Bank Pink Sheet
# ---------------------------------------------------------------------------
def run_bot1_1415455632(repo: str, cache: dict) -> dict:
    """36 Gold vs real yield: Pink Sheet gold monthly avg; FRED DFII10 monthly avg (right axis inverted)."""
    gid = 1415455632
    gold = _pink(cache)["gold"]
    tips = _monthly_avg(_fred(cache, "DFII10"))
    dates = [m for m in sorted(gold) if m >= "2003-01-01" and m in tips]
    a = [gold[m] for m in dates]
    b = [tips[m] for m in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "gold_usd_oz_monthly_avg", "tips_10y_real_yield_monthly_avg_pct"],
              [[m, "%.2f" % x, "%.4f" % y] for m, x, y in zip(dates, a, b)])
    # The original Sheets chart image shows the real-yield right axis inverted (matching its title):
    # pass the right limits high-to-low so set_ylim flips the axis.
    _vmin, _vmax = min(b), max(b)
    _rng = (_vmax - _vmin) or 1.0
    render_chart(png, _meta_title(repo, gid), "USD/oz",
                 [_S("Gold", dates, a, "#C9A227", lambda v: "Gold $%s" % format(v, ",.0f"))],
                 "Source: World Bank Pink Sheet (gold, monthly avg); FRED DFII10 (monthly avg), through %s" % _mlabel(dates[-1]),
                 right=[_S("10Y TIPS real yield", dates, b, "#D62728", lambda v: "Real yield %.2f%%" % v)],
                 y2_title="Real yield (%), inverted", left_fmt=lambda v: format(v, ",.0f"),
                 right_fmt=lambda v: "%g" % v, left_lim=(0.0, None),
                 right_lim=(_vmax + _rng * 0.10, _vmin - _rng * 0.08))
    _save_outputs(repo, gid, png, "World Bank Pink Sheet gold, FRED DFII10 · native Python pipeline", dates, [_r(a, 0), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "36 Gold vs real yield", "latest": dates[-1],
            "val": "gold $%s / real yield %.2f%%" % (format(a[-1], ",.0f"), b[-1]), "rows": len(dates),
            "mode": "live World Bank Pink Sheet + FRED"}


def run_bot1_1465433288(repo: str, cache: dict) -> dict:
    """37 Gold-silver ratio: Pink Sheet gold / silver monthly averages."""
    gid = 1465433288
    p = _pink(cache)
    gold, silver = p["gold"], p["silver"]
    dates = [m for m in sorted(gold) if m >= "1995-01-01" and silver.get(m)]
    a = [gold[m] / silver[m] for m in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "gold_usd_oz", "silver_usd_oz", "gold_silver_ratio"],
              [[m, "%.3f" % gold[m], "%.4f" % silver[m], "%.4f" % x] for m, x in zip(dates, a)])
    render_chart(png, _meta_title(repo, gid), "Ratio",
                 [_S("Gold/silver ratio", dates, a, "#7F7F7F", lambda v: "Ratio %.1f" % v)],
                 "Source: World Bank Pink Sheet (gold, silver monthly averages), through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "World Bank Pink Sheet gold, silver · native Python pipeline", dates, [_r(a, 2)])
    return {"key": "bot1/%d" % gid, "tab": "37 Gold-silver ratio", "latest": dates[-1],
            "val": "%.2f" % a[-1], "rows": len(dates), "mode": "live World Bank Pink Sheet"}


# ---------------------------------------------------------------------------
# Yahoo Finance + FRED
# ---------------------------------------------------------------------------
def run_bot1_1220281045(repo: str, cache: dict) -> dict:
    """192 S&P 10-yr real returns: ^SP500TR month-end, 10-yr annualized; real deflated by CPIAUCSL."""
    gid = 1220281045
    sp = _yahoo_full(cache, "^SP500TR")
    me, med = _month_end_values(sp)
    cpi = _fred(cache, "CPIAUCSL")
    dates: List[str] = []
    nom: List[float] = []
    real: List[Optional[float]] = []
    for m in sorted(me):
        if not _month_complete(m + "-01"):
            continue
        p = _madd(m + "-01", -120)[:7]
        if p not in me or med[m] < "1998-01-01":
            continue
        g = (me[m] / me[p]) ** 0.1 - 1.0
        cm, cp = m + "-01", p + "-01"
        rv = None
        if cm in cpi and cp in cpi:
            rv = ((1.0 + g) / (cpi[cm] / cpi[cp]) ** 0.1 - 1.0) * 100.0
        dates.append(med[m])
        nom.append(g * 100.0)
        real.append(rv)
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month_end", "sp500tr_10y_real_annualized_pct", "sp500tr_10y_nominal_annualized_pct"],
              [[d, "" if x is None else "%.4f" % x, "%.4f" % y] for d, x, y in zip(dates, real, nom)])
    render_chart(png, _meta_title(repo, gid), "% per year",
                 [_S("Real", dates, real, "#1F77B4", lambda v: "Real %.1f%%" % v),
                  _S("Nominal", dates, nom, "#7F7F7F", lambda v: "Nominal %.1f%%" % v)],
                 "Source: Yahoo Finance ^SP500TR month-end, FRED CPIAUCSL, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, hline=0.0)
    _save_outputs(repo, gid, png, "Yahoo Finance ^SP500TR, FRED CPIAUCSL · native Python pipeline", dates, [_r(real, 2), _r(nom, 2)])
    li = max(i for i, x in enumerate(real) if x is not None)
    return {"key": "bot1/%d" % gid, "tab": "192 S&P 10-yr real returns", "latest": dates[-1],
            "val": "nominal %.2f%% / real %.2f%% (real through %s)" % (nom[-1], real[li], dates[li]), "rows": len(dates),
            "mode": "live Yahoo Finance + FRED"}


def run_bot1_1070970002(repo: str, cache: dict) -> dict:
    """269 Silver in today's dollars: SI=F monthly avg of daily closes; real = CPI-adjusted to latest CPI month."""
    gid = 1070970002
    si = _yahoo(cache, "SI=F")[0]
    acc: Dict[str, List[float]] = defaultdict(list)
    for d, v in si.items():
        acc[_mkey(d)].append(v)
    avg = {k: sum(v) / len(v) for k, v in acc.items() if _month_complete(k)}
    cpi = _fred(cache, "CPIAUCSL")
    dates = [m for m in sorted(avg) if m >= "2001-01-01" and m in cpi]
    base = dates[-1]
    nom = [avg[m] for m in dates]
    real = [avg[m] * cpi[base] / cpi[m] for m in dates]
    title = "Silver in today's dollars: monthly average price, CPI-adjusted to %s" % _mlabel(base)
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "silver_real_usd_oz", "silver_nominal_usd_oz", "cpi", "cpi_base_month"],
              [[m, "%.4f" % x, "%.4f" % y, "%.3f" % cpi[m], base] for m, x, y in zip(dates, real, nom)])
    render_chart(png, title, "USD per troy ounce",
                 [_S("Silver real", dates, real, "#7F7F7F", lambda v: "Real $%.2f" % v),
                  _S("Silver nominal", dates, nom, "#000000", lambda v: "Nominal $%.2f" % v)],
                 "Source: Yahoo Finance SI=F (monthly avg of daily closes), FRED CPIAUCSL, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "$%.0f" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "Yahoo Finance SI=F, FRED CPIAUCSL · native Python pipeline", dates, [_r(real, 2), _r(nom, 2)])
    jp = os.path.join(repo, "static", "sheets", "data", BOOK, "%d.json" % gid)
    with open(jp, encoding="utf-8") as f:
        doc = json.load(f)
    doc["title"] = title  # keep the interactive title in step with the CPI base month
    with open(jp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return {"key": "bot1/%d" % gid, "tab": "269 Silver in today's dollars", "latest": dates[-1],
            "val": "real $%.2f / nominal $%.2f (%s dollars)" % (real[-1], nom[-1], _mlabel(base)), "rows": len(dates),
            "mode": "live Yahoo Finance + FRED"}


def run_bot1_1166817037(repo: str, cache: dict) -> dict:
    """270 Gold-to-oil ratio: GC=F / DCOILWTICO on the last common day of each complete month."""
    gid = 1166817037
    gc = _yahoo(cache, "GC=F")[0]
    oil = _fred(cache, "DCOILWTICO")
    last = _last_obs_by_month(gc, oil)
    dates = [last[m] for m in sorted(last) if last[m] >= "2001-01-01"]
    a = [gc[d] / oil[d] for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "gold_usd_oz", "wti_usd_bbl", "barrels_per_ounce"],
              [[d, "%.3f" % gc[d], "%.2f" % oil[d], "%.4f" % x] for d, x in zip(dates, a)])
    render_chart(png, _meta_title(repo, gid), "Barrels per ounce",
                 [_S("Gold / WTI", dates, a, "#C9A227", lambda v: "%.1f bbl/oz" % v)],
                 "Source: Yahoo Finance GC=F, FRED DCOILWTICO (EIA), last common day of each month, through %s" % _dlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "Yahoo Finance GC=F, FRED DCOILWTICO · native Python pipeline", dates, [_r(a, 2)])
    return {"key": "bot1/%d" % gid, "tab": "270 Gold-to-oil ratio", "latest": dates[-1],
            "val": "%.2f bbl/oz" % a[-1], "rows": len(dates), "mode": "live Yahoo Finance + FRED"}


def run_bot1_259576402(repo: str, cache: dict) -> dict:
    """294 Median home in BTC & gold: MSPUS / quarterly average of daily BTC-USD and GC=F closes (log)."""
    gid = 259576402
    msp = _fred(cache, "MSPUS")
    btc = _quarter_avg(_yahoo(cache, "BTC-USD")[0])
    gold = _quarter_avg(_yahoo(cache, "GC=F")[0])
    dates = [q for q in sorted(msp) if q >= "2015-01-01" and q in btc and q in gold]
    a = [msp[q] / btc[q] for q in dates]
    b = [msp[q] / gold[q] for q in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["quarter", "median_new_home_usd", "btc_usd_qavg", "gold_usd_qavg", "home_in_btc", "home_in_gold_oz"],
              [[q, "%.0f" % msp[q], "%.2f" % btc[q], "%.2f" % gold[q], "%.4f" % x, "%.4f" % y] for q, x, y in zip(dates, a, b)])
    render_chart(png, _meta_title(repo, gid), "Units of BTC / ounces of gold (log)",
                 [_S("BTC", dates, a, "#F7931A", lambda v: "%.1f BTC" % v),
                  _S("Gold", dates, b, "#C9A227", lambda v: "%.0f oz gold" % v)],
                 "Source: FRED MSPUS (Census), Yahoo Finance BTC-USD, GC=F quarterly avg, through %s" % _qlabel(dates[-1]),
                 log=True)
    _save_outputs(repo, gid, png, "FRED MSPUS, Yahoo Finance BTC-USD, GC=F · native Python pipeline", dates, [_r(a, 2), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "294 Median home in BTC & gold", "latest": dates[-1],
            "val": "%.2f BTC / %.2f oz gold" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED + Yahoo Finance"}


# ---------------------------------------------------------------------------
# FRED
# ---------------------------------------------------------------------------
def run_bot1_1934181206(repo: str, cache: dict) -> dict:
    """255 2Y yield minus fed funds: DGS2 - DFF on the last common day of each complete month + latest day."""
    gid = 1934181206
    t2 = _fred(cache, "DGS2")
    ff = _fred(cache, "DFF")
    last = _last_obs_by_month(t2, ff)
    dates = [last[m] for m in sorted(last) if last[m] >= "2000-01-01"]
    latest = max(set(t2) & set(ff))
    if not dates or latest > dates[-1]:
        dates.append(latest)
    a = [t2[d] - ff[d] for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "dgs2_pct", "dff_pct", "spread_2y_minus_fed_funds_pp"],
              [[d, "%.2f" % t2[d], "%.2f" % ff[d], "%.2f" % x] for d, x in zip(dates, a)])
    render_chart(png, _meta_title(repo, gid), "Percentage points",
                 [_S("2Y minus fed funds", dates, a, "#1F3A93", lambda v: "%+.2f pp" % v)],
                 "Source: FRED (DGS2, DFF), month-end, latest %s" % _dlabel(dates[-1]),
                 left_fmt=lambda v: "%+.0f" % v if v else "0", hline=0.0)
    _save_outputs(repo, gid, png, "FRED DGS2, DFF · native Python pipeline", dates, [_r(a, 2)])
    return {"key": "bot1/%d" % gid, "tab": "255 2Y yield minus fed funds", "latest": dates[-1],
            "val": "%+.2f pp" % a[-1], "rows": len(dates), "mode": "live FRED"}


def run_bot1_900897940(repo: str, cache: dict) -> dict:
    """257 Federal debt % of GDP: FYGFGDQ188S."""
    gid = 900897940
    f = _fred(cache, "FYGFGDQ188S")
    dates = [q for q in sorted(f) if q >= "1970-01-01"]
    a = [f[q] for q in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["quarter", "federal_debt_held_by_public_pct_gdp"], [[q, "%.4f" % x] for q, x in zip(dates, a)])
    render_chart(png, _meta_title(repo, gid), "% of GDP",
                 [_S("Federal debt held by the public", dates, a, "#D62728", lambda v: "%.1f%% of GDP" % v)],
                 "Source: FRED FYGFGDQ188S (Treasury/OMB), through %s" % _qlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED FYGFGDQ188S · native Python pipeline", dates, [list(a)])
    return {"key": "bot1/%d" % gid, "tab": "257 Federal debt % of GDP", "latest": dates[-1],
            "val": "%.2f%%" % a[-1], "rows": len(dates), "mode": "live FRED"}


def run_bot1_1958436869(repo: str, cache: dict) -> dict:
    """264 Diesel premium: GASDESW - GASREGW, last weekly survey of each complete month."""
    gid = 1958436869
    ds = _fred(cache, "GASDESW")
    rg = _fred(cache, "GASREGW")
    last = _last_obs_by_month(ds, rg)
    dates = [last[m] for m in sorted(last) if last[m] >= "2000-01-01"]
    a = [ds[d] - rg[d] for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "diesel_usd_gal", "regular_gasoline_usd_gal", "diesel_premium_usd_gal"],
              [[d, "%.3f" % ds[d], "%.3f" % rg[d], "%.3f" % x] for d, x in zip(dates, a)])
    render_chart(png, _meta_title(repo, gid), "USD per gallon",
                 [_S("Diesel premium", dates, a, "#8C564B", lambda v: "$%.2f/gal" % v)],
                 "Source: FRED (EIA GASDESW, GASREGW), last weekly survey of each month, through %s" % _dlabel(dates[-1]),
                 left_fmt=lambda v: "$%.1f" % v, hline=0.0)
    _save_outputs(repo, gid, png, "FRED GASDESW, GASREGW · native Python pipeline", dates, [_r(a, 3)])
    return {"key": "bot1/%d" % gid, "tab": "264 Diesel premium", "latest": dates[-1],
            "val": "$%.3f/gal" % a[-1], "rows": len(dates), "mode": "live FRED"}


def run_bot1_827857247(repo: str, cache: dict) -> dict:
    """291 Homes built per person: quarterly avg COMPUTSA / quarterly avg POPTHM (per 1,000 people)."""
    gid = 827857247
    comp = _quarter_avg(_fred(cache, "COMPUTSA"))
    pop = _quarter_avg(_fred(cache, "POPTHM"))
    dates = [q for q in sorted(comp) if q >= "1968-01-01" and pop.get(q)]
    a = [comp[q] / pop[q] * 1000.0 for q in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["quarter", "completions_thousands_saar_qavg", "population_thousands_qavg", "completions_per_1000_people"],
              [[q, "%.2f" % comp[q], "%.2f" % pop[q], "%.4f" % x] for q, x in zip(dates, a)])
    render_chart(png, _meta_title(repo, gid), "Completions per 1,000 people",
                 [_S("Completions per 1,000 people", dates, a, "#8C564B", lambda v: "%.2f" % v)],
                 "Source: FRED (Census COMPUTSA, POPTHM), quarterly averages, through %s" % _qlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED COMPUTSA, POPTHM · native Python pipeline", dates, [_r(a, 2)])
    return {"key": "bot1/%d" % gid, "tab": "291 Homes built per person", "latest": dates[-1],
            "val": "%.2f" % a[-1], "rows": len(dates), "mode": "live FRED"}


def run_bot1_64933222(repo: str, cache: dict) -> dict:
    """292 Sun Belt vs Northeast homes: Case-Shiller SA metro indices rebased Jun 2022 = 100."""
    gid = 64933222
    names = [("Phoenix", "PHXRSA"), ("Tampa", "TPXRSA"), ("Dallas", "DAXRSA"), ("Miami", "MIXRSA"),
             ("New York", "NYXRSA"), ("Boston", "BOXRSA"), ("Chicago", "CHXRSA")]
    colors = ["#FF7F0E", "#D62728", "#C9A227", "#E377C2", "#1F3A93", "#1F77B4", "#7F7F7F"]
    raw = {sid: _fred(cache, sid) for _, sid in names}
    dates = [m for m in sorted(raw["PHXRSA"]) if m >= "2019-01-01" and all(m in raw[s] for _, s in names)]
    cols = [[raw[s][m] / raw[s]["2022-06-01"] * 100.0 for m in dates] for _, s in names]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month"] + ["%s_%s_jun2022_100" % (n.lower().replace(" ", "_"), s.lower()) for n, s in names],
              [[m] + ["%.4f" % c[i] for c in cols] for i, m in enumerate(dates)])
    render_chart(png, _meta_title(repo, gid), "Index, Jun 2022 = 100",
                 [_S(n, dates, c, col, (lambda n: lambda v: "%s %.1f" % (n, v))(n)) for (n, _), c, col in zip(names, cols, colors)],
                 "Source: FRED (S&P CoreLogic Case-Shiller SA metro indices), Jun 2022 = 100, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f" % v, hline=100.0)
    _save_outputs(repo, gid, png, "FRED Case-Shiller metro indices · native Python pipeline", dates, [_r(c, 2) for c in cols])
    return {"key": "bot1/%d" % gid, "tab": "292 Sun Belt vs Northeast homes", "latest": dates[-1],
            "val": " / ".join("%s %.1f" % (n, c[-1]) for (n, _), c in zip(names, cols)), "rows": len(dates), "mode": "live FRED"}


# ---------------------------------------------------------------------------
# Census C30
# ---------------------------------------------------------------------------
def run_bot1_571274868(repo: str, cache: dict) -> dict:
    """340 Data center vs power build: Census C30 privtime NSA, rolling 12-month sums, USD bn."""
    gid = 571274868
    c30 = _census_c30(cache)
    dc, el = c30["dc"], c30["electric"]

    def roll(s: Dict[str, float], k: str) -> Optional[float]:
        ms = [_madd(k, -i) for i in range(12)]
        if any(m not in s for m in ms):
            return None
        return sum(s[m] for m in ms) / 1000.0

    dates = [m for m in sorted(dc) if m >= "2014-12-01" and roll(dc, m) is not None and roll(el, m) is not None]
    a = [roll(dc, m) for m in dates]
    b = [roll(el, m) for m in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "data_centers_12m_usd_bn", "electric_power_12m_usd_bn", "data_centers_month_usd_mn", "electric_power_month_usd_mn"],
              [[m, "%.4f" % x, "%.4f" % y, "%.0f" % dc[m], "%.0f" % el[m]] for m, x, y in zip(dates, a, b)])
    render_chart(png, _meta_title(repo, gid), "USD bn, 12-month total (nominal)",
                 [_S("Data centers", dates, a, "#1F3A93", lambda v: "Data centers $%.1fB" % v),
                  _S("Electric power", dates, b, "#FF7F0E", lambda v: "Power $%.1fB" % v)],
                 "Source: US Census Bureau C30 (private construction, NSA), rolling 12-month sums, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "US Census C30 privtime.xlsx · native Python pipeline", dates, [_r(a, 2), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "340 Data center vs power build", "latest": dates[-1],
            "val": "data centers $%.2fB / power $%.2fB" % (a[-1], b[-1]), "rows": len(dates), "mode": "live US Census C30"}


# ---------------------------------------------------------------------------
# EIA snapshots (canonical CSV in git; eia.gov blocks the build host with 403)
# ---------------------------------------------------------------------------
def run_bot1_1049400644(repo: str, cache: dict) -> dict:
    """265 SPR vs commercial crude: EIA WPSR WCSSTUS1, WCESTUS1, last weekly report of each month."""
    gid = 1049400644
    rows = _seed(repo, gid)
    dates = [r[0] for r in rows]
    a = [float(r[1]) for r in rows]
    b = [float(r[2]) for r in rows]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "spr_crude_stocks_mn_bbl", "commercial_crude_stocks_excl_spr_mn_bbl"],
              [[d, "%.1f" % x, "%.1f" % y] for d, x, y in zip(dates, a, b)])
    render_chart(png, _meta_title(repo, gid), "Million barrels",
                 [_S("SPR", dates, a, "#1F3A93", lambda v: "SPR %.1fM bbl" % v),
                  _S("Commercial", dates, b, "#FF7F0E", lambda v: "Commercial %.1fM bbl" % v)],
                 "Source: EIA Weekly Petroleum Status Report (WCSSTUS1, WCESTUS1), month-end weeks, through %s" % _dlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "EIA WPSR WCSSTUS1, WCESTUS1 (canonical CSV snapshot) · native Python pipeline", dates, [_r(a, 1), _r(b, 1)])
    return {"key": "bot1/%d" % gid, "tab": "265 SPR vs commercial crude", "latest": dates[-1],
            "val": "SPR %.1f / commercial %.1f mn bbl" % (a[-1], b[-1]), "rows": len(dates), "mode": "canonical EIA CSV snapshot"}


def run_bot1_324128550(repo: str, cache: dict) -> dict:
    """266 US net oil exporter: EIA WPSR WTTNTUS2 net imports 4-week avg, last weekly report of each month."""
    gid = 324128550
    rows = _seed(repo, gid)
    dates = [r[0] for r in rows]
    a = [float(r[1]) for r in rows]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "net_imports_crude_and_products_4wk_avg_mn_bd"], [[d, "%.2f" % x] for d, x in zip(dates, a)])
    render_chart(png, _meta_title(repo, gid), "Million barrels per day",
                 [_S("Net imports", dates, a, "#2CA02C", lambda v: "%+.2f mn b/d" % v)],
                 "Source: EIA Weekly Petroleum Status Report (WTTNTUS2, 4-week avg), month-end weeks, through %s" % _dlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f" % v, hline=0.0)
    _save_outputs(repo, gid, png, "EIA WPSR WTTNTUS2 (canonical CSV snapshot) · native Python pipeline", dates, [_r(a, 2)])
    return {"key": "bot1/%d" % gid, "tab": "266 US net oil exporter", "latest": dates[-1],
            "val": "%.2f mn b/d" % a[-1], "rows": len(dates), "mode": "canonical EIA CSV snapshot"}


def run_bot1_792345439(repo: str, cache: dict) -> dict:
    """267 LNG export boom: EIA N9133US2 per day (columns) and share of N9070US2 dry production (line)."""
    gid = 792345439
    rows = _seed(repo, gid)
    dates = [r[0] for r in rows]
    a = [float(r[1]) for r in rows]
    b = [float(r[2]) for r in rows]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "lng_exports_bcf_per_day", "lng_exports_pct_dry_gas_production"],
              [[d, "%.2f" % x, "%.2f" % y] for d, x, y in zip(dates, a, b)])
    render_columns_line_inside(png, _meta_title(repo, gid), "Bcf per day", dates, a, "#17BECF",
                        lambda v: "LNG %.1f Bcf/d" % v, b, "#000000", lambda v: "%.1f%% of output" % v,
                        "% of dry gas production",
                        "Source: EIA (N9133US2 LNG exports, N9070US2 dry gas production), monthly, through %s" % _mlabel(dates[-1]),
                        left_fmt=lambda v: "%.0f" % v, right_fmt=lambda v: "%.0f%%" % v)
    _save_outputs(repo, gid, png, "EIA N9133US2, N9070US2 (canonical CSV snapshot) · native Python pipeline", dates, [_r(a, 2), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "267 LNG export boom", "latest": dates[-1],
            "val": "%.2f Bcf/d / %.2f%%" % (a[-1], b[-1]), "rows": len(dates), "mode": "canonical EIA CSV snapshot"}


RUNNERS = [
    run_bot1_745450763,
    run_bot1_1672892616,
    run_bot1_1415455632,
    run_bot1_1465433288,
    run_bot1_1220281045,
    run_bot1_1934181206,
    run_bot1_900897940,
    run_bot1_1958436869,
    run_bot1_1049400644,
    run_bot1_324128550,
    run_bot1_792345439,
    run_bot1_1070970002,
    run_bot1_1166817037,
    run_bot1_827857247,
    run_bot1_64933222,
    run_bot1_259576402,
    run_bot1_571274868,
]


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    _guard_layout()
    cache: dict = {}
    return [fn(repo, cache) for fn in RUNNERS]


if __name__ == "__main__":
    print(json.dumps(run_all(REPO_DEFAULT), indent=2))
