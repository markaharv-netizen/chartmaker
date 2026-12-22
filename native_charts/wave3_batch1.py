#!/usr/bin/env python3
"""Wave 3 Batch 1 native Python chart generators: 16 bot1 monthly/quarterly macro charts (Bot experiments).

Live FRED only (IPv4 curl via pipeline.fetch_fred_csv); no Google Sheets. Each tab recomputes the
original Sheets series from FRED with the same definitions (verified point-by-point against the
existing interactive JSON), writes its canonical CSV to data/charts/bot1/<gid>.csv, renders a
minimalist full PNG (static/sheets/full/bot1/<gid>.png) + thumbnail, and refreshes the interactive
JSON (static/sheets/data/bot1/<gid>.json) keeping chartId / series names / colours / axes.

Tabs: 07 Mortgage payment, 08 Real home prices, 13 Real oil price, 14 Federal interest burden,
49 CRE loans vs office build, 60 Real retail sales, 62 Credit card APR vs delinq,
66 New-home supply vs starts, 68 Trade balance % GDP, 69 Federal deficit % GDP,
70 Foreign share of US debt, 77 Power output vs industry, 80 Productivity vs labor costs,
130 Brent-WTI spread, 137 Real ground beef price, 160 China vs Mexico vs Taiwan.

Month/quarter keys are the first day of the period (YYYY-MM-01), as on the original tabs.
"""
from __future__ import annotations

import calendar
import datetime as dt
import json
import os
import sys
from collections import defaultdict
from typing import Callable, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DEFAULT = os.path.dirname(SCRIPT_DIR)
if REPO_DEFAULT not in sys.path:
    sys.path.insert(0, REPO_DEFAULT)

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

from native_charts.pipeline import fetch_fred_csv, write_csv
from native_charts.wave2_batch1 import (
    _S, _end_labels, _finish, _paths, _r, _update_json, render_chart as _render_chart_base,
)

import native_charts.wave2_batch1 as _w2b1

_base_date_axis = _w2b1._date_axis

BOOK = "bot1"


def _fred(cache: dict, sid: str) -> Dict[str, float]:
    """Raw FRED series (no Friday forward-fill: monthly/quarterly keys must stay period starts)."""
    key = "fred_" + sid
    if key not in cache:
        cache[key] = fetch_fred_csv(sid)
    return cache[key]


REAL_BASE = "2026-08-01"  # "Aug 2026 dollars" base month used by 13 Real oil / 137 Real ground beef


# ---------------------------------------------------------------------------
# Period helpers (keys = first day of month / quarter)
# ---------------------------------------------------------------------------
def _madd(d: str, k: int) -> str:
    x = dt.date.fromisoformat(d)
    m = x.month - 1 + k
    return dt.date(x.year + m // 12, m % 12 + 1, 1).isoformat()


def _mkey(d: str) -> str:
    return d[:7] + "-01"


def _qkey(d: str) -> str:
    x = dt.date.fromisoformat(d)
    return dt.date(x.year, (x.month - 1) // 3 * 3 + 1, 1).isoformat()


def _today() -> dt.date:
    return dt.date.today()


def _month_complete(m: str, today: Optional[dt.date] = None) -> bool:
    """True when calendar month m is over (so a monthly average of daily/weekly data is final)."""
    today = today or _today()
    x = dt.date.fromisoformat(m)
    return dt.date(x.year, x.month, calendar.monthrange(x.year, x.month)[1]) < today


def _quarter_complete(q: str, today: Optional[dt.date] = None) -> bool:
    today = today or _today()
    x = dt.date.fromisoformat(q)
    end_m = x.month + 2
    return dt.date(x.year, end_m, calendar.monthrange(x.year, end_m)[1]) < today


def _monthly_avg(series: Dict[str, float], complete_only: bool = True) -> Dict[str, float]:
    acc: Dict[str, List[float]] = defaultdict(list)
    for k, v in series.items():
        acc[_mkey(k)].append(v)
    return {k: sum(v) / len(v) for k, v in acc.items() if not complete_only or _month_complete(k)}


def _span(start: str, end: str, step: int = 1) -> List[str]:
    out, d = [], start
    while d <= end:
        out.append(d)
        d = _madd(d, step)
    return out


def _yoy(s: Dict[str, float], q: str) -> Optional[float]:
    p = _madd(q, -12)
    if q in s and p in s and s[p]:
        return (s[q] / s[p] - 1.0) * 100.0
    return None


def _roll12(s: Dict[str, float], q: str) -> Optional[float]:
    ms = [_madd(q, -k) for k in range(12)]
    if any(m not in s for m in ms):
        return None
    return sum(s[m] for m in ms)


def _mlabel(d: str) -> str:
    return dt.date.fromisoformat(d).strftime("%b %Y")


def _qlabel(d: str) -> str:
    x = dt.date.fromisoformat(d)
    return "Q%d %d" % ((x.month - 1) // 3 + 1, x.year)


# ---------------------------------------------------------------------------
# Rendering: wave2_batch1.render_chart + wider left margin; combo columns variant
# ---------------------------------------------------------------------------
def _sparse_date_axis(ax, dates) -> None:
    """Year ticks every 10 years for spans over 40 years (5-year labels touch at font 15)."""
    xs = [dt.datetime.strptime(d, "%Y-%m-%d") for d in dates]
    span = max(1, (max(xs) - min(xs)).days)
    if span > 365 * 40:
        ax.xaxis.set_major_locator(mdates.YearLocator(10))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        return
    _base_date_axis(ax, dates)


def render_chart(*args, **kwargs):
    from matplotlib.figure import Figure
    orig = Figure.subplots_adjust
    orig_axis = _w2b1._date_axis
    _w2b1._date_axis = _sparse_date_axis

    def adj(self, *a, **k):
        if k.get("left") == 0.10:
            k["left"] = 0.115
        return orig(self, *a, **k)

    Figure.subplots_adjust = adj
    try:
        return _render_chart_base(*args, **kwargs)
    finally:
        Figure.subplots_adjust = orig
        _w2b1._date_axis = orig_axis


def render_columns_line(
    out_png: str,
    title: str,
    y_title: str,
    dates: Sequence[str],
    cols: Sequence[Optional[float]],
    col_color: str,
    col_end: Callable[[float], str],
    line: Sequence[Optional[float]],
    line_color: str,
    line_end: Callable[[float], str],
    y2_title: str,
    source_line: str,
    left_fmt: Optional[Callable[[float], str]] = None,
    right_fmt: Optional[Callable[[float], str]] = None,
) -> None:
    """Minimalist combo: columns on the left axis, one line on the right axis, end labels."""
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
    ax.set_ylim(0, max(cvals) * 1.10)
    ax2.set_ylim(0, max(ly) * 1.12)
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

    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    tsize = 21
    for t_try in (21, 20, 19, 18, 17, 16, 15):
        tsize = t_try
        t = ax.set_title(title, loc="left", fontsize=tsize, fontweight="bold", color="#111827", pad=22)
        if t.get_window_extent(rend).x1 <= fig.bbox.width * 0.985:
            break
    ax.set_ylabel(y_title, fontsize=16, color="#374151", labelpad=14)
    ax2.set_ylabel(y2_title, fontsize=16, color="#374151", labelpad=14)

    span = max(1, (xs[-1] - xs[0]).days)
    ax.set_xlim(xs[0] - dt.timedelta(days=int(span * 0.02) + 40), xs[-1] + dt.timedelta(days=int(span * 0.17)))
    ax.xaxis.set_major_locator(mdates.YearLocator(10 if span > 365 * 40 else (5 if span > 365 * 15 else 2)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.tick_params(axis="both", labelsize=15, colors="#374151", length=0, pad=8)
    ax.tick_params(axis="x", length=4, color="#9CA3AF")
    ax2.tick_params(axis="y", labelsize=15, colors="#374151", length=0, pad=8)

    last_c = next(v for v in reversed(cols) if v is not None)
    _end_labels(ax, [[xs[-1], float(last_c), col_end(float(last_c)), col_color]])
    _end_labels(ax2, [[lx[-1], ly[-1], line_end(ly[-1]), line_color]])

    fig.text(0.06, 0.03, source_line, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.10, right=0.82, top=0.88, bottom=0.15)
    fig.savefig(out_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


def _save_outputs(repo: str, gid: int, png: str, source: str, dates, series_data) -> None:
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, series_data, source)


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
def run_bot1_108643996(repo: str, cache: dict) -> dict:
    """07 Mortgage payment: quarterly, 30-yr P&I on 80% of FRED MSPUS at the quarterly avg MORTGAGE30US."""
    gid = 108643996
    msp = _fred(cache, "MSPUS")
    rate_w = _fred(cache, "MORTGAGE30US")
    rate_q: Dict[str, List[float]] = defaultdict(list)
    for k, v in rate_w.items():
        rate_q[_qkey(k)].append(v)
    msp = {q: v for q, v in msp.items() if q[5:7] in ("01", "04", "07", "10") and q[8:] == "01"}
    dates, pi, rate = [], [], []
    for q in sorted(msp):
        if q < "1990-01-01" or not _quarter_complete(q):
            continue
        if not rate_q.get(q):
            continue
        r = sum(rate_q[q]) / len(rate_q[q])  # average of all weekly surveys in the quarter
        loan = msp[q] * 0.8
        i = r / 1200.0
        dates.append(q); rate.append(r)
        pi.append(loan * i / (1 - (1 + i) ** -360))
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["quarter", "median_home_price_usd", "mortgage_rate_30y_qavg_pct", "monthly_pi_20pct_down_usd"],
              [[q, "%.0f" % msp[q], "%.4f" % r, "%.2f" % p] for q, r, p in zip(dates, rate, pi)])
    render_columns_line(
        png, "Monthly mortgage payment on the median US home (20% down)", "Monthly P&I, 20% down (USD)",
        dates, pi, "#4F81BD", lambda v: "P&I $%s" % format(v, ",.0f"), rate, "#C0504D",
        lambda v: "Rate %.2f%%" % v, "30Y mortgage rate (%)",
        "Source: FRED (MSPUS median home price, MORTGAGE30US qtr avg), 30-yr P&I on 80%% loan, thru %s" % _qlabel(dates[-1]),
        left_fmt=lambda v: format(v, ",.0f"), right_fmt=lambda v: "%.0f" % v)
    _save_outputs(repo, gid, png, "FRED MSPUS, MORTGAGE30US · native Python pipeline", dates, [_r(pi, 2), _r(rate, 2)])
    return {"key": "bot1/%d" % gid, "tab": "07 Mortgage payment", "latest": dates[-1],
            "val": "P&I $%s / rate %.2f%%" % (format(pi[-1], ",.0f"), rate[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_1798867607(repo: str, cache: dict) -> dict:
    """08 Real home prices: CSUSHPINSA nominal and CPI-adjusted, both Jan 2000 = 100."""
    gid = 1798867607
    cs = _fred(cache, "CSUSHPINSA"); cpi = _fred(cache, "CPIAUCSL")
    b = "2000-01-01"
    dates = [d for d in sorted(cs) if d >= "1995-01-01" and d in cpi]
    nom = [cs[d] / cs[b] * 100 for d in dates]
    real = [cs[d] / cs[b] * 100 * cpi[b] / cpi[d] for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "case_shiller_nsa", "cpi", "nominal_jan2000_100", "real_jan2000_100"],
              [[d, "%.3f" % cs[d], "%.3f" % cpi[d], "%.2f" % n, "%.2f" % r] for d, n, r in zip(dates, nom, real)])
    render_chart(png, "US home prices: nominal vs inflation-adjusted (Jan 2000=100)", "Jan 2000=100",
                 [_S("Case-Shiller nominal (Jan 2000=100)", dates, nom, "#4F81BD", lambda v: "Nominal %.0f" % v),
                  _S("Case-Shiller real, CPI-adj (Jan 2000=100)", dates, real, "#C0504D", lambda v: "Real %.0f" % v)],
                 "Source: FRED (S&P CoreLogic Case-Shiller CSUSHPINSA, CPIAUCSL), through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED CSUSHPINSA, CPIAUCSL · native Python pipeline", dates, [_r(nom, 2), _r(real, 2)])
    return {"key": "bot1/%d" % gid, "tab": "08 Real home prices", "latest": dates[-1],
            "val": "nominal %.1f / real %.1f" % (nom[-1], real[-1]), "rows": len(dates), "mode": "live FRED"}


def _real_dollars(cache: dict, sid: str, start: str):
    """Monthly nominal series + CPI-adjusted into Aug 2026 dollars (months where both exist)."""
    s = _monthly_avg(_fred(cache, sid)) if sid.startswith("DCOIL") else _fred(cache, sid)
    cpi = _fred(cache, "CPIAUCSL")
    base = cpi[REAL_BASE]
    dates = [d for d in _span(start, max(s)) if d in s and d in cpi and _month_complete(d)]
    nom = [s[d] for d in dates]
    real = [s[d] * base / cpi[d] for d in dates]
    return dates, nom, real, s, cpi


def run_bot1_639374194(repo: str, cache: dict) -> dict:
    """13 Real oil price: monthly average WTI, nominal and in Aug 2026 dollars."""
    gid = 639374194
    dates, nom, real, s, cpi = _real_dollars(cache, "DCOILWTICO", "1995-01-01")
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "wti_monthly_avg_usd", "cpi", "wti_real_aug2026_usd"],
              [[d, "%.4f" % n, "%.3f" % cpi[d], "%.2f" % r] for d, n, r in zip(dates, nom, real)])
    render_chart(png, "Oil in today's dollars (WTI, CPI-adjusted)", "USD per barrel",
                 [_S("WTI nominal (USD/bbl)", dates, nom, "#7F7F7F", lambda v: "Nominal $%.0f" % v),
                  _S("WTI real (Aug 2026 dollars)", dates, real, "#000000", lambda v: "Real $%.0f" % v)],
                 "Source: FRED (EIA DCOILWTICO monthly avg, CPIAUCSL), real in Aug 2026 dollars, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED DCOILWTICO, CPIAUCSL · native Python pipeline", dates, [_r(nom, 2), _r(real, 2)])
    return {"key": "bot1/%d" % gid, "tab": "13 Real oil price", "latest": dates[-1],
            "val": "nominal $%.2f / real $%.2f" % (nom[-1], real[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_1918411046(repo: str, cache: dict) -> dict:
    """137 Real ground beef price: BLS average price, real (Aug 2026 USD/lb) then nominal."""
    gid = 1918411046
    dates, nom, real, s, cpi = _real_dollars(cache, "APU0000703112", "1995-01-01")
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "ground_beef_nominal_usd_lb", "cpi", "ground_beef_real_aug2026_usd_lb"],
              [[d, "%.3f" % n, "%.3f" % cpi[d], "%.3f" % r] for d, n, r in zip(dates, nom, real)])
    render_chart(png, "Ground beef prices: nominal vs inflation-adjusted (US city average, USD/lb)", "USD per lb",
                 [_S("Ground beef, real (Aug 2026 USD/lb)", dates, real, "#D62728", lambda v: "Real $%.2f" % v),
                  _S("Ground beef, nominal (USD/lb)", dates, nom, "#7F7F7F", lambda v: "Nominal $%.2f" % v)],
                 "Source: FRED (BLS APU0000703112, CPIAUCSL), real in Aug 2026 dollars, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "$%.0f" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED APU0000703112, CPIAUCSL · native Python pipeline", dates, [_r(real, 2), _r(nom, 2)])
    return {"key": "bot1/%d" % gid, "tab": "137 Real ground beef price", "latest": dates[-1],
            "val": "real $%.2f / nominal $%.2f" % (real[-1], nom[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_347162127(repo: str, cache: dict) -> dict:
    """14 Federal interest burden: A091RC1Q027SBEA / W006RC1Q027SBEA and / GDP (quarterly)."""
    gid = 347162127
    it = _fred(cache, "A091RC1Q027SBEA"); rc = _fred(cache, "W006RC1Q027SBEA"); gdp = _fred(cache, "GDP")
    dates = [q for q in sorted(it) if q >= "1960-01-01" and q in rc and q in gdp]
    a = [it[q] / rc[q] * 100 for q in dates]
    b = [it[q] / gdp[q] * 100 for q in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["quarter", "federal_interest_bn_saar", "federal_receipts_bn_saar", "gdp_bn_saar",
                     "interest_pct_receipts", "interest_pct_gdp"],
              [[q, "%.3f" % it[q], "%.3f" % rc[q], "%.3f" % gdp[q], "%.2f" % x, "%.2f" % y] for q, x, y in zip(dates, a, b)])
    render_chart(png, "A third of federal revenue now goes to interest", "% of receipts",
                 [_S("Federal interest payments % of receipts", dates, a, "#D62728", lambda v: "%.1f%% of receipts" % v)],
                 "Source: FRED (BEA NIPA A091RC1Q027SBEA, W006RC1Q027SBEA, GDP), through %s" % _qlabel(dates[-1]),
                 right=[_S("Federal interest payments % of GDP", dates, b, "#7F7F7F", lambda v: "%.1f%% of GDP" % v)],
                 y2_title="% of GDP", left_fmt=lambda v: "%.0f%%" % v, right_fmt=lambda v: "%.0f%%" % v,
                 left_lim=(0.0, None), right_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED A091RC1Q027SBEA, W006RC1Q027SBEA, GDP · native Python pipeline", dates, [_r(a, 2), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "14 Federal interest burden", "latest": dates[-1],
            "val": "%.1f%% of receipts / %.2f%% of GDP" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_868237201(repo: str, cache: dict) -> dict:
    """49 CRE loans vs office build: monthly avg of weekly H.8 CRE loans YoY; office construction YoY."""
    gid = 868237201
    cre = _monthly_avg(_fred(cache, "CREACBW027SBOG"))
    off = _fred(cache, "TLOFCONS")
    end = min(max(m for m in cre if _yoy(cre, m) is not None), max(m for m in off if _yoy(off, m) is not None))
    dates = [d for d in _span("2005-06-01", end) if _yoy(cre, d) is not None and _yoy(off, d) is not None]
    a = [_yoy(cre, d) for d in dates]
    b = [_yoy(off, d) for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "bank_cre_loans_monthly_avg_bn", "office_construction_musd_saar",
                     "bank_cre_loans_yoy_pct", "office_construction_yoy_pct"],
              [[d, "%.4f" % cre[d], "%.0f" % off[d], "%.2f" % x, "%.2f" % y] for d, x, y in zip(dates, a, b)])
    render_chart(png, "Commercial real estate: bank CRE lending vs office construction (YoY)", "% YoY",
                 [_S("Bank CRE loans YoY (%)", dates, a, "#1F77B4", lambda v: "CRE loans %+.1f%%" % v),
                  _S("Office construction spending YoY (%)", dates, b, "#D62728", lambda v: "Office %+.1f%%" % v)],
                 "Source: FRED (CREACBW027SBOG monthly avg of weekly, TLOFCONS), YoY, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, hline=0.0)
    _save_outputs(repo, gid, png, "FRED CREACBW027SBOG, TLOFCONS · native Python pipeline", dates, [_r(a, 2), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "49 CRE loans vs office build", "latest": dates[-1],
            "val": "CRE loans %+.1f%% / office %+.1f%%" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_1697134713(repo: str, cache: dict) -> dict:
    """60 Real retail sales: RSAFS YoY nominal and CPI-deflated real."""
    gid = 1697134713
    rs = _fred(cache, "RSAFS"); cpi = _fred(cache, "CPIAUCSL")
    real_s = {d: rs[d] / cpi[d] for d in rs if d in cpi}
    dates = [d for d in _span("1995-01-01", max(rs)) if _yoy(rs, d) is not None and _yoy(real_s, d) is not None]
    a = [_yoy(real_s, d) for d in dates]
    b = [_yoy(rs, d) for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "retail_sales_musd", "cpi", "real_retail_sales_yoy_pct", "nominal_retail_sales_yoy_pct"],
              [[d, "%.0f" % rs[d], "%.3f" % cpi[d], "%.2f" % x, "%.2f" % y] for d, x, y in zip(dates, a, b)])
    render_chart(png, "Retail sales: nominal vs inflation-adjusted growth", "% YoY",
                 [_S("Real retail sales YoY (%)", dates, a, "#1F77B4", lambda v: "Real %+.1f%%" % v),
                  _S("Nominal retail sales YoY (%)", dates, b, "#7F7F7F", lambda v: "Nominal %+.1f%%" % v)],
                 "Source: FRED (Census RSAFS, CPIAUCSL), YoY, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, hline=0.0)
    _save_outputs(repo, gid, png, "FRED RSAFS, CPIAUCSL · native Python pipeline", dates, [_r(a, 2), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "60 Real retail sales", "latest": dates[-1],
            "val": "real %+.2f%% / nominal %+.2f%%" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_543385142(repo: str, cache: dict) -> dict:
    """62 Credit card APR vs delinq: TERMCBCCALLNS (mid-quarter month, plotted on quarter start) and DRCCLACBS."""
    gid = 543385142
    apr = _fred(cache, "TERMCBCCALLNS"); dl = _fred(cache, "DRCCLACBS")
    dates = [q for q in sorted(dl) if q >= "1995-01-01" and _madd(q, 1) in apr]
    a = [apr[_madd(q, 1)] for q in dates]
    b = [dl[q] for q in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["quarter", "apr_month", "credit_card_apr_pct", "credit_card_delinquency_pct"],
              [[q, _madd(q, 1), "%.2f" % x, "%.2f" % y] for q, x, y in zip(dates, a, b)])
    render_chart(png, "Credit cards: interest rates vs delinquencies", "APR (%)",
                 [_S("Credit card APR, all accounts (%)", dates, a, "#D62728", lambda v: "APR %.1f%%" % v)],
                 "Source: FRED (G.19 TERMCBCCALLNS, DRCCLACBS), through %s" % _qlabel(dates[-1]),
                 right=[_S("Credit card delinquency rate (%)", dates, b, "#000000", lambda v: "Delinq %.2f%%" % v)],
                 y2_title="Delinquency (%)", left_fmt=lambda v: "%.0f%%" % v, right_fmt=lambda v: "%.0f%%" % v,
                 left_lim=(0.0, None), right_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED TERMCBCCALLNS, DRCCLACBS · native Python pipeline", dates, [_r(a, 2), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "62 Credit card APR vs delinq", "latest": dates[-1],
            "val": "APR %.2f%% / delinquency %.2f%%" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_603612019(repo: str, cache: dict) -> dict:
    """66 New-home supply vs starts: MSACSR months of supply (left), HOUST1F single-family starts (right)."""
    gid = 603612019
    ms = _fred(cache, "MSACSR"); st = _fred(cache, "HOUST1F")
    dates = [d for d in sorted(ms) if d >= "1995-01-01" and d in st]
    a = [ms[d] for d in dates]
    b = [st[d] for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "new_home_months_supply", "single_family_starts_k_saar"],
              [[d, "%.1f" % x, "%.0f" % y] for d, x, y in zip(dates, a, b)])
    render_chart(png, "New-home inventory vs single-family housing starts", "Months of supply",
                 [_S("New-home months of supply", dates, a, "#D62728", lambda v: "Supply %.1f mo" % v)],
                 "Source: FRED (Census MSACSR, HOUST1F), through %s" % _mlabel(dates[-1]),
                 right=[_S("Single-family starts (k, SAAR)", dates, b, "#1F77B4", lambda v: "Starts %sk" % format(v, ",.0f"))],
                 y2_title="Starts (k)", left_fmt=lambda v: "%.0f" % v, right_fmt=lambda v: format(v, ",.0f"),
                 left_lim=(0.0, None), right_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED MSACSR, HOUST1F · native Python pipeline", dates, [_r(a, 1), _r(b, 0)])
    return {"key": "bot1/%d" % gid, "tab": "66 New-home supply vs starts", "latest": dates[-1],
            "val": "supply %.1f mo / starts %sk" % (a[-1], format(b[-1], ",.0f")), "rows": len(dates), "mode": "live FRED"}


def run_bot1_1892662496(repo: str, cache: dict) -> dict:
    """68 Trade balance % GDP: quarterly sum of monthly BOPGSTB (USD mn) x4 / GDP (USD bn)."""
    gid = 1892662496
    tb = _fred(cache, "BOPGSTB"); gdp = _fred(cache, "GDP")
    qs: Dict[str, float] = defaultdict(float); cnt: Dict[str, int] = defaultdict(int)
    for k, v in tb.items():
        qs[_qkey(k)] += v; cnt[_qkey(k)] += 1
    dates = [q for q in sorted(qs) if q >= "1992-01-01" and cnt[q] == 3 and q in gdp]
    a = [qs[q] * 4 / 1000.0 / gdp[q] * 100 for q in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["quarter", "trade_balance_quarter_musd", "gdp_bn_saar", "trade_balance_pct_gdp"],
              [[q, "%.0f" % qs[q], "%.3f" % gdp[q], "%.2f" % x] for q, x in zip(dates, a)])
    render_chart(png, "US trade balance as % of GDP (goods & services)", "% of GDP",
                 [_S("Trade balance (% of GDP)", dates, a, "#D62728", lambda v: "%.1f%%" % v)],
                 "Source: FRED (Census/BEA BOPGSTB quarterly sum annualized, GDP), through %s" % _qlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, hline=0.0)
    _save_outputs(repo, gid, png, "FRED BOPGSTB, GDP · native Python pipeline", dates, [_r(a, 2)])
    return {"key": "bot1/%d" % gid, "tab": "68 Trade balance % GDP", "latest": dates[-1],
            "val": "%.2f%% of GDP" % a[-1], "rows": len(dates), "mode": "live FRED"}


def run_bot1_539321674(repo: str, cache: dict) -> dict:
    """69 Federal deficit % GDP: 12-month sum of MTSDS133FMS / latest GDP quarter (carried forward)."""
    gid = 539321674
    dfc = _fred(cache, "MTSDS133FMS"); gdp = _fred(cache, "GDP")
    gk = sorted(gdp)

    def gdp_asof(q: str) -> float:
        return gdp[[k for k in gk if k <= q][-1]]

    dates = [d for d in _span("1995-01-01", max(dfc)) if _roll12(dfc, d) is not None and gk[0] <= d]
    a = [_roll12(dfc, d) / 1e3 / gdp_asof(d) * 100 for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "federal_balance_12mo_musd", "gdp_bn_saar_latest_quarter", "federal_balance_12mo_pct_gdp"],
              [[d, "%.1f" % _roll12(dfc, d), "%.3f" % gdp_asof(d), "%.2f" % x] for d, x in zip(dates, a)])
    render_chart(png, "US federal budget balance, rolling 12 months, % of GDP", "% of GDP",
                 [_S("Federal deficit, 12-mo rolling (% of GDP)", dates, a, "#D62728", lambda v: "%.1f%%" % v)],
                 "Source: FRED (Treasury MTSDS133FMS 12-month sum, GDP latest quarter), through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, hline=0.0)
    _save_outputs(repo, gid, png, "FRED MTSDS133FMS, GDP · native Python pipeline", dates, [_r(a, 2)])
    return {"key": "bot1/%d" % gid, "tab": "69 Federal deficit % GDP", "latest": dates[-1],
            "val": "%.2f%% of GDP" % a[-1], "rows": len(dates), "mode": "live FRED"}


def run_bot1_1973681990(repo: str, cache: dict) -> dict:
    """70 Foreign share of US debt: FDHBFIN (USD bn) / GFDEBTN (USD mn)."""
    gid = 1973681990
    fh = _fred(cache, "FDHBFIN"); td = _fred(cache, "GFDEBTN")
    dates = [q for q in sorted(fh) if q >= "1970-01-01" and q in td]
    a = [fh[q] * 1e3 / td[q] * 100 for q in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["quarter", "foreign_held_federal_debt_bn", "total_public_debt_mn", "foreign_share_pct"],
              [[q, "%.1f" % fh[q], "%.0f" % td[q], "%.2f" % x] for q, x in zip(dates, a)])
    render_chart(png, "Foreigners own a shrinking share of US federal debt", "% of total public debt",
                 [_S("Foreign-held share of federal debt (%)", dates, a, "#1F77B4", lambda v: "%.1f%%" % v)],
                 "Source: FRED (Treasury FDHBFIN / GFDEBTN), through %s" % _qlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED FDHBFIN, GFDEBTN · native Python pipeline", dates, [_r(a, 2)])
    return {"key": "bot1/%d" % gid, "tab": "70 Foreign share of US debt", "latest": dates[-1],
            "val": "%.2f%%" % a[-1], "rows": len(dates), "mode": "live FRED"}


def run_bot1_709718897(repo: str, cache: dict) -> dict:
    """77 Power output vs industry: IPG2211S and INDPRO YoY."""
    gid = 709718897
    pw = _fred(cache, "IPG2211S"); ip = _fred(cache, "INDPRO")
    dates = [d for d in _span("1995-01-01", max(pw)) if _yoy(pw, d) is not None and _yoy(ip, d) is not None]
    a = [_yoy(pw, d) for d in dates]
    b = [_yoy(ip, d) for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "utilities_output_index", "industrial_production_index",
                     "utilities_output_yoy_pct", "industrial_production_yoy_pct"],
              [[d, "%.4f" % pw[d], "%.4f" % ip[d], "%.2f" % x, "%.2f" % y] for d, x, y in zip(dates, a, b)])
    render_chart(png, "Electric power generation output vs total industry (YoY)", "% YoY",
                 [_S("Electric & gas utilities output YoY (%)", dates, a, "#FF7F0E", lambda v: "Power %+.1f%%" % v),
                  _S("Total industrial production YoY (%)", dates, b, "#7F7F7F", lambda v: "Industry %+.1f%%" % v)],
                 "Source: FRED (Fed IPG2211S, INDPRO), YoY, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, hline=0.0)
    _save_outputs(repo, gid, png, "FRED IPG2211S, INDPRO · native Python pipeline", dates, [_r(a, 2), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "77 Power output vs industry", "latest": dates[-1],
            "val": "power %+.2f%% / industry %+.2f%%" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_733691549(repo: str, cache: dict) -> dict:
    """80 Productivity vs labor costs: OPHNFB and ULCNFB YoY (quarterly)."""
    gid = 733691549
    pr = _fred(cache, "OPHNFB"); ul = _fred(cache, "ULCNFB")
    dates = [q for q in _span("1990-01-01", max(pr), 3) if _yoy(pr, q) is not None and _yoy(ul, q) is not None]
    a = [_yoy(pr, q) for q in dates]
    b = [_yoy(ul, q) for q in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["quarter", "labor_productivity_index", "unit_labor_costs_index",
                     "labor_productivity_yoy_pct", "unit_labor_costs_yoy_pct"],
              [[q, "%.3f" % pr[q], "%.3f" % ul[q], "%.2f" % x, "%.2f" % y] for q, x, y in zip(dates, a, b)])
    render_chart(png, "AI productivity boom? Nonfarm productivity vs unit labor costs (YoY)", "% YoY",
                 [_S("Labor productivity YoY (%)", dates, a, "#2CA02C", lambda v: "Productivity %+.1f%%" % v),
                  _S("Unit labor costs YoY (%)", dates, b, "#D62728", lambda v: "Labor costs %+.1f%%" % v)],
                 "Source: FRED (BLS OPHNFB, ULCNFB), YoY, through %s" % _qlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, hline=0.0)
    _save_outputs(repo, gid, png, "FRED OPHNFB, ULCNFB · native Python pipeline", dates, [_r(a, 2), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "80 Productivity vs labor costs", "latest": dates[-1],
            "val": "productivity %+.2f%% / ULC %+.2f%%" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_2090456245(repo: str, cache: dict) -> dict:
    """130 Brent-WTI spread: monthly average over days both DCOILBRENTEU and DCOILWTICO published."""
    gid = 2090456245
    br = _fred(cache, "DCOILBRENTEU"); wt = _fred(cache, "DCOILWTICO")
    sp: Dict[str, List[float]] = defaultdict(list); bb: Dict[str, List[float]] = defaultdict(list)
    ww: Dict[str, List[float]] = defaultdict(list)
    for k in sorted(set(br) & set(wt)):
        m = _mkey(k)
        sp[m].append(br[k] - wt[k]); bb[m].append(br[k]); ww[m].append(wt[k])
    dates = [d for d in sorted(sp) if d >= "2000-01-01" and _month_complete(d)]
    a = [sum(sp[d]) / len(sp[d]) for d in dates]
    b = [sum(bb[d]) / len(bb[d]) for d in dates]
    w = [sum(ww[d]) / len(ww[d]) for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "common_days", "brent_monthly_avg_usd", "wti_monthly_avg_usd", "brent_minus_wti_usd"],
              [[d, len(sp[d]), "%.4f" % y, "%.4f" % z, "%.4f" % x] for d, x, y, z in zip(dates, a, b, w)])
    render_chart(png, "Brent minus WTI: the transatlantic oil spread (monthly average)", "USD/bbl spread",
                 [_S("Brent minus WTI (USD/bbl, monthly avg)", dates, a, "#000000", lambda v: "Spread $%.2f" % v)],
                 "Source: FRED (EIA DCOILBRENTEU, DCOILWTICO), monthly avg of common days, through %s" % _mlabel(dates[-1]),
                 right=[_S("Brent (USD/bbl)", dates, b, "#7F7F7F", lambda v: "Brent $%.0f" % v)],
                 y2_title="Brent (USD/bbl)", left_fmt=lambda v: "$%.0f" % v, right_fmt=lambda v: "$%.0f" % v,
                 right_lim=(0.0, None), hline=0.0)
    _save_outputs(repo, gid, png, "FRED DCOILBRENTEU, DCOILWTICO · native Python pipeline", dates, [_r(a, 2), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "130 Brent-WTI spread", "latest": dates[-1],
            "val": "spread $%.2f / Brent $%.2f" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_171599627(repo: str, cache: dict) -> dict:
    """160 China vs Mexico vs Taiwan: rolling 12-month imports from each / world imports (IMP0004)."""
    gid = 171599627
    S = {k: _fred(cache, k) for k in ("IMPCH", "IMPMX", "IMP5830", "IMP0004")}
    world = S["IMP0004"]
    dates = [d for d in _span("2000-01-01", max(world))
             if all(_roll12(S[k], d) is not None for k in S) and _roll12(world, d)]
    a = [_roll12(S["IMPCH"], d) / _roll12(world, d) * 100 for d in dates]
    b = [_roll12(S["IMPMX"], d) / _roll12(world, d) * 100 for d in dates]
    c = [_roll12(S["IMP5830"], d) / _roll12(world, d) * 100 for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "imports_china_12mo", "imports_mexico_12mo", "imports_taiwan_12mo",
                     "imports_world_12mo", "china_share_pct", "mexico_share_pct", "taiwan_share_pct"],
              [[d, "%.1f" % _roll12(S["IMPCH"], d), "%.1f" % _roll12(S["IMPMX"], d), "%.1f" % _roll12(S["IMP5830"], d),
                "%.1f" % _roll12(world, d), "%.2f" % x, "%.2f" % y, "%.2f" % z] for d, x, y, z in zip(dates, a, b, c)])
    render_chart(png, "Where US imports come from: China, Mexico and Taiwan (AI servers) shares, rolling 12 months",
                 "% of US goods imports",
                 [_S("China share of US goods imports, 12-mo (%)", dates, a, "#D62728", lambda v: "China %.1f%%" % v),
                  _S("Mexico share (%)", dates, b, "#2CA02C", lambda v: "Mexico %.1f%%" % v),
                  _S("Taiwan share (%)", dates, c, "#1F77B4", lambda v: "Taiwan %.1f%%" % v)],
                 "Source: FRED (Census IMPCH, IMPMX, IMP5830, IMP0004), rolling 12-month sums, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED IMPCH, IMPMX, IMP5830, IMP0004 · native Python pipeline", dates,
                  [_r(a, 2), _r(b, 2), _r(c, 2)])
    return {"key": "bot1/%d" % gid, "tab": "160 China vs Mexico vs Taiwan", "latest": dates[-1],
            "val": "China %.2f%% / Mexico %.2f%% / Taiwan %.2f%%" % (a[-1], b[-1], c[-1]), "rows": len(dates), "mode": "live FRED"}


RUNNERS = [
    run_bot1_108643996,
    run_bot1_1798867607,
    run_bot1_639374194,
    run_bot1_347162127,
    run_bot1_868237201,
    run_bot1_1697134713,
    run_bot1_543385142,
    run_bot1_603612019,
    run_bot1_1892662496,
    run_bot1_539321674,
    run_bot1_1973681990,
    run_bot1_709718897,
    run_bot1_733691549,
    run_bot1_2090456245,
    run_bot1_1918411046,
    run_bot1_171599627,
]


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    cache: dict = {}
    return [fn(repo, cache) for fn in RUNNERS]


if __name__ == "__main__":
    print(json.dumps(run_all(REPO_DEFAULT), indent=2))
