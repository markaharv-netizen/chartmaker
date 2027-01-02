#!/usr/bin/env python3
"""Wave 2 Batch 4: migrate the final 9 bot3 twice-monthly tabs off Google Sheets.

  bot3/194766241  Mag 7                          live Yahoo adj-close YTD returns
  bot3/595234181  BTC Miner BTC/market cap       canonical BTC held + shares, live Yahoo closes + BTC-USD
  bot3/1223238712 Bitcoin 30 Day Mean Hash Rate  canonical history + live blockchain.com hash-rate (30d mean)
  bot3/375370705  Bitcoin in ETFs                canonical issuer-holdings CSV (quarterly + latest snapshot)
  bot3/1096550447 Pref sharpes                   live Yahoo adj close + FRED DGS3MO
  bot3/110478647  Prev vol by timeframe          live Yahoo adj close (STRC, SATA)
  bot3/1802341250 US Trade Balance               canonical BEA annual history + live BEA time-series workbook
  bot3/248451829  Cycle Comparisons              canonical weekly history + live BTC-USD
  bot3/874288811  Central Bank Ranking           canonical ranking CSV + live BTC-USD for Strategy (table PNG)

Mark's style: minimalist, fonts >= 15, axis titles visible, no time-label x-axis title, nothing cut off.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import math
import os
import re
import statistics
import sys
import zipfile
from typing import Dict, List, Optional, Sequence, Tuple
from xml.etree import ElementTree as ET

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DEFAULT = os.path.dirname(SCRIPT_DIR)
if REPO_DEFAULT not in sys.path:
    sys.path.insert(0, REPO_DEFAULT)

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

from native_charts.pipeline import build_thumbnail, write_csv
from native_charts.wave2_batch1 import _asof, _fred, _yahoo, render_chart
from native_charts.wave2_batch2 import _blockchain
from native_charts.wave2_batch3 import _curl, _last_completed_us_day, _read_csv

BOOK = "bot3"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _csv_path(repo: str, name: str) -> str:
    return os.path.join(repo, "data", "charts", BOOK, name)


def _full_png(repo: str, gid: int) -> str:
    return os.path.join(repo, "static", "sheets", "full", BOOK, f"{gid}.png")


def _thumb(repo: str, gid: int) -> None:
    build_thumbnail(_full_png(repo, gid), os.path.join(repo, "static", "sheets", "thumbs", BOOK, f"{gid}.jpg"))


def _update_json(repo: str, gid: int, categories: Sequence[str], series_data: Sequence[Sequence[Optional[float]]],
                source: str, title: Optional[str] = None, names: Optional[Sequence[str]] = None) -> None:
    p = os.path.join(repo, "static", "sheets", "data", BOOK, f"{gid}.json")
    with open(p, encoding="utf-8") as f:
        doc = json.load(f)
    assert len(doc["series"]) == len(series_data), (gid, len(doc["series"]), len(series_data))
    doc["categories"] = list(categories)
    for i, (s, data) in enumerate(zip(doc["series"], series_data)):
        s["data"] = list(data)
        if names:
            s["name"] = names[i]
    if gid != 248451829:
        doc["x"] = {"title": ""}
    doc["subtitle"] = ""
    from scripts.interactive_sources import clean_interactive_source
    doc["source"] = clean_interactive_source(source)
    if title:
        doc["title"] = title
    doc["generated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")


def _r(vals, nd):
    return [None if v is None else round(v, nd) for v in vals]


def _f(v: Optional[float], nd: int = 4) -> str:
    if v is None:
        return ""
    s = f"{v:.{nd}f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def _short_day(d: str) -> str:
    x = dt.date.fromisoformat(d)
    return f"{x.strftime('%b')} {x.day}, {x.year}"


def _latest_us(series: Dict[str, float]) -> str:
    return _last_completed_us_day(sorted(series))


def _last_done_utc_day() -> str:
    return (dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)).isoformat()


def _setup_axes(ax) -> None:
    ax.set_facecolor("#FFFFFF")
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.spines["bottom"].set_color("#9CA3AF")
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.set_axisbelow(True)
    ax.tick_params(axis="y", labelsize=15, colors="#374151", length=0, pad=6)
    ax.tick_params(axis="x", labelsize=15, colors="#374151", length=0, pad=6)


def _title(ax, fig, title: str) -> None:
    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    size = 21
    for t in (21, 20, 19, 18, 17, 16, 15):
        size = t
        tt = ax.set_title(title, loc="left", fontsize=t, fontweight="bold", color="#111827", pad=20)
        if tt.get_window_extent(rend).x1 <= fig.bbox.width * 0.985:
            break
    ax.set_title(title, loc="left", fontsize=size, fontweight="bold", color="#111827", pad=20)


def render_columns(out_png: str, title: str, labels: Sequence[str],
                   series: Sequence[Tuple[str, Sequence[float], str]], y_title: str, source: str,
                   label_fmt, pct_axis: bool = True, y_decimals: Optional[int] = None) -> None:
    """Vertical column chart (single or grouped) with value labels, white background."""
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    _setup_axes(ax)
    n = len(series)
    xs = list(range(len(labels)))
    width = 0.62 if n == 1 else 0.74 / n
    allv: List[float] = [0.0]
    for k, (name, vals, color) in enumerate(series):
        offs = (k - (n - 1) / 2) * width
        ax.bar([x + offs for x in xs], vals, width=width * (0.9 if n > 1 else 1.0), color=color,
               label=name, zorder=3)
        allv.extend(vals)
    lo, hi = min(allv), max(allv)
    rng = (hi - lo) or 1.0
    top_pad = 0.22 if n > 1 else 0.14
    ax.set_ylim(lo - rng * 0.13 if lo < 0 else 0.0, hi + rng * top_pad if hi > 0 else rng * 0.05)
    for k, (name, vals, color) in enumerate(series):
        offs = (k - (n - 1) / 2) * width
        for x, v in zip(xs, vals):
            off = rng * 0.018
            ax.text(x + offs, v + (off if v >= 0 else -off), label_fmt(v), ha="center",
                    va="bottom" if v >= 0 else "top", fontsize=15, fontweight="bold", color="#111827", zorder=5)
    if lo < 0:
        ax.axhline(0, color="#6B7280", linewidth=1.1, zorder=2)
    ax.set_xticks(xs)
    ax.set_xticklabels(labels, fontsize=16, color="#374151")
    if y_title:
        ax.set_ylabel(y_title, fontsize=16, color="#374151", labelpad=12)
    if pct_axis:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    elif y_decimals is not None:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.{y_decimals}f}"))
    if n > 1:
        ax.legend(loc="upper right", ncol=n, frameon=False, fontsize=15)
    _title(ax, fig, title)
    fig.text(0.06, 0.025, source, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.10, right=0.97, top=0.87, bottom=0.15)
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    fig.savefig(out_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


# ---------------------------------------------------------------------------
# bot3/194766241 — Mag 7 (2026 YTD returns)
# ---------------------------------------------------------------------------
MAG7 = ["AAPL", "AMZN", "META", "MSFT", "GOOGL", "TSLA", "NVDA"]


def run_bot3_194766241(repo: str, cache: dict) -> dict:
    gid = 194766241
    adj = {t: _yahoo(cache, t)[1] for t in MAG7}
    latest = min(_latest_us(adj[t]) for t in MAG7)
    year = int(latest[:4])
    base_day = f"{year - 1}-12-31"
    res = []
    for t in MAG7:
        b = adj[t].get(base_day) or _asof(adj[t], base_day, back=5)
        l = adj[t].get(latest) or _asof(adj[t], latest, back=5)
        res.append((t, b, l, (l / b - 1.0) * 100.0))
    res.sort(key=lambda x: -x[3])
    write_csv(_csv_path(repo, f"{gid}.csv"), ["ticker", "base_date", "base_adj_close", "asof", "adj_close", "ytd_pct"],
              [[t, base_day, _f(b, 4), latest, _f(l, 4), _f(v, 2)] for t, b, l, v in res])
    render_columns(_full_png(repo, gid), f"Magnificent 7 — {year} YTD Returns", [x[0] for x in res],
                   [("YTD return", [x[3] for x in res], "#14B8A6")], "YTD return (%)",
                   f"Source: Yahoo Finance adjusted closes (total return), Dec 31, {year - 1} to {_short_day(latest)} close",
                   lambda v: f"{v:.1f}%")
    _thumb(repo, gid)
    _update_json(repo, gid, [x[0] for x in res], [_r([x[3] for x in res], 2)],
                 "Yahoo Finance adjusted closes · native Python pipeline",
                 title=f"Magnificent 7 — {year} YTD Returns")
    return {"key": f"{BOOK}/{gid}", "tab": "Mag 7", "latest": latest,
            "val": "; ".join(f"{t} {v:+.1f}%" for t, _, _, v in res), "rows": len(res),
            "mode": f"live Yahoo Finance adjusted closes (YTD vs Dec 31, {year - 1})"}


# ---------------------------------------------------------------------------
# bot3/595234181 — BTC Miner BTC/market cap
# ---------------------------------------------------------------------------
def run_bot3_595234181(repo: str, cache: dict) -> dict:
    gid = 595234181
    rows = _read_csv(_csv_path(repo, f"{gid}.csv"))
    btc = _yahoo(cache, "BTC-USD")[0]
    btc_day = _last_done_utc_day()
    btc_px = btc.get(btc_day) or _asof(btc, btc_day, back=3)
    out = []
    stock_days = []
    for r in rows:
        t = r["ticker"]
        closes = _yahoo(cache, t)[0]
        d = _latest_us(closes)
        stock_days.append(d)
        px = closes[d]
        mcap = float(r["shares_outstanding"]) * px
        pct = float(r["btc_held"]) * btc_px / mcap * 100.0 if mcap else 0.0
        out.append({"ticker": t, "btc_held": int(float(r["btc_held"])), "shares": int(float(r["shares_outstanding"])),
                    "stock_date": d, "stock_close": px, "mcap": mcap, "pct": pct})
    write_csv(_csv_path(repo, f"{gid}_computed.csv"),
              ["ticker", "btc_held", "shares_outstanding", "stock_date", "stock_close", "market_cap_usd", "btc_date",
               "btc_price", "pct_market_cap"],
              [[o["ticker"], o["btc_held"], o["shares"], o["stock_date"], _f(o["stock_close"], 4), _f(o["mcap"], 0),
                btc_day, _f(btc_px, 2), _f(o["pct"], 2)] for o in out])
    sd = min(stock_days)
    render_columns(_full_png(repo, gid), "BTC Holdings as a Percentage of Market Cap", [o["ticker"] for o in out],
                   [("% Market Cap", [o["pct"] for o in out], "#A78BFA")], "% Market Cap",
                   f"Source: company filings (BTC held, shares outstanding), Yahoo Finance closes {_short_day(sd)}, BTC ${btc_px:,.0f}",
                   lambda v: f"{v:.0f}%")
    _thumb(repo, gid)
    _update_json(repo, gid, [o["ticker"] for o in out], [_r([o["pct"] for o in out], 4)],
                 "Company filings (BTC held, shares), Yahoo Finance · native Python pipeline")
    return {"key": f"{BOOK}/{gid}", "tab": "BTC Miner BTC/market cap", "latest": sd,
            "val": "; ".join(f"{o['ticker']} {o['pct']:.0f}%" for o in out),
            "rows": len(out), "mode": "canonical BTC holdings + share counts CSV, live Yahoo closes and BTC-USD"}


# ---------------------------------------------------------------------------
# bot3/1223238712 — Bitcoin 30 Day Mean Hash Rate
# ---------------------------------------------------------------------------
def run_bot3_1223238712(repo: str, cache: dict) -> dict:
    gid = 1223238712
    seed = _read_csv(_csv_path(repo, f"{gid}_seed.csv"))
    series = {r["date"]: float(r["hash_rate_30d_mean_eh"]) for r in seed}
    mode = "canonical history CSV (sheet history, blockchain.com basis)"
    try:
        hr = _blockchain(cache, "hash-rate")  # TH/s daily
        days = sorted(hr)
        idx = {d: i for i, d in enumerate(days)}
        last = max(series)
        added = 0
        for d in days:
            if d <= last:
                continue
            i = idx[d]
            if i < 29:
                continue
            w = [hr[x] for x in days[i - 29:i + 1]]
            series[d] = sum(w) / 30.0 / 1e6
            added += 1
        mode = f"canonical history CSV + live blockchain.com hash-rate 30-day mean ({added} new days)"
    except Exception as exc:
        print(f"WARN bot3/{gid}: blockchain.com refresh skipped: {exc}", file=sys.stderr)
    dates = sorted(series)
    vals = [series[d] for d in dates]
    write_csv(_csv_path(repo, f"{gid}.csv"), ["date", "hash_rate_30d_mean_eh"],
              [[d, _f(v, 6)] for d, v in zip(dates, vals)])
    render_chart(_full_png(repo, gid), "Hash Rate of the Bitcoin Network (30 day mean)", "EH/s",
                 [{"name": "30-day mean hash rate", "dates": dates, "values": vals, "color": "#3B82F6",
                   "end": lambda v: f"{v:,.0f} EH/s"}],
                 f"Source: Blockchain.com estimated hash rate, trailing 30-day mean, through {_short_day(dates[-1])}",
                 left_fmt=lambda v: f"{v:,.0f}", left_lim=(0.0, None))
    _thumb(repo, gid)
    _update_json(repo, gid, dates, [_r(vals, 4)], "Blockchain.com hash rate, 30-day mean · native Python pipeline")
    return {"key": f"{BOOK}/{gid}", "tab": "Bitcoin 30 Day Mean Hash Rate", "latest": dates[-1],
            "val": f"{vals[-1]:,.1f} EH/s", "rows": len(dates), "mode": mode}


# ---------------------------------------------------------------------------
# bot3/375370705 — Bitcoin in ETFs
# ---------------------------------------------------------------------------
ETF_SERIES = [("ibit", "BlackRock (IBIT)", "BlackRock (IBIT)", "#2563EB"),
              ("fbtc", "Fidelity (FBTC)", "Fidelity (FBTC)", "#DC2626"),
              ("gbtc", "Grayscale (GBTC)", "Grayscale (GBTC)", "#CA8A04"),
              ("gbtc_mini", "Grayscale Mini (BTC)", "Grayscale Mini", "#16A34A"),
              ("everyone_else", "Everyone Else", "Everyone Else", "#F97316")]


def run_bot3_375370705(repo: str, cache: dict) -> dict:
    gid = 375370705
    rows = _read_csv(_csv_path(repo, f"{gid}.csv"))
    dates = [r["date"] for r in rows]
    cols = {k: [float(r[k]) if r[k] not in ("", None) else None for r in rows] for k, _, _, _ in ETF_SERIES}
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    _setup_axes(ax)
    xs_all = [dt.datetime.strptime(d, "%Y-%m-%d") for d in dates]
    ends = []
    for k, name, short, color in ETF_SERIES:
        pts = [(x, v) for x, v in zip(xs_all, cols[k]) if v is not None]
        ax.plot([p[0] for p in pts], [p[1] for p in pts], color=color, linewidth=2.8, marker="o", markersize=6, zorder=3)
        ends.append([pts[-1][0], pts[-1][1], f"{short} {pts[-1][1] / 1000:,.0f}K", color])
    ax.set_ylim(0, max(v for k in cols for v in cols[k] if v is not None) * 1.12)
    span = (xs_all[-1] - xs_all[0]).days
    ax.set_xlim(xs_all[0] - dt.timedelta(days=25), xs_all[-1] + dt.timedelta(days=int(span * 0.40)))
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 7)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.set_ylabel("Bitcoin held (BTC)", fontsize=16, color="#374151", labelpad=12)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ylo, yhi = ax.get_ylim()
    gap = (yhi - ylo) * 0.07
    ends.sort(key=lambda e: e[1])
    placed: List[float] = []
    for e in ends:
        y = e[1]
        if placed and y - placed[-1] < gap:
            y = placed[-1] + gap
        placed.append(y)
        ax.annotate(e[2], xy=(e[0], y), xytext=(10, 0), textcoords="offset points", va="center", ha="left",
                    fontsize=15, fontweight="bold", color=e[3])
    _title(ax, fig, "BlackRock's IBIT Dominates Spot Bitcoin ETF Holdings")
    fig.text(0.06, 0.025,
             f"Source: Spot Bitcoin ETF issuer holdings pages and SEC filings; quarterly snapshots plus {_short_day(dates[-1])}",
             fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.145, right=0.97, top=0.88, bottom=0.15)
    fig.savefig(_full_png(repo, gid), dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    _thumb(repo, gid)
    _update_json(repo, gid, dates, [_r(cols[k], 0) for k, _, _, _ in ETF_SERIES],
                 "Spot Bitcoin ETF issuer holdings · canonical CSV in git (native Python pipeline)",
                 names=[n for _, n, _, _ in ETF_SERIES])
    last = rows[-1]
    return {"key": f"{BOOK}/{gid}", "tab": "Bitcoin in ETFs", "latest": dates[-1],
            "val": f"IBIT {float(last['ibit']):,.0f} / FBTC {float(last['fbtc']):,.0f} / GBTC {float(last['gbtc']):,.0f} / Mini {float(last['gbtc_mini']):,.0f} / Others {float(last['everyone_else']):,.0f} BTC",
            "rows": len(rows), "mode": "canonical CSV in git (issuer holdings; quarterly + latest snapshot)"}


# ---------------------------------------------------------------------------
# Preferreds: shared daily adjusted-close returns
# ---------------------------------------------------------------------------
PREFS = ["SATA", "STRC", "STRD", "STRF", "STRK", "SATS"]


def _pref_returns(cache: dict, t: str) -> Tuple[List[str], List[float], str]:
    adj = _yahoo(cache, t)[1]
    last = _latest_us(adj)
    ds = [d for d in sorted(adj) if d <= last]
    rets = [adj[ds[i]] / adj[ds[i - 1]] - 1.0 for i in range(1, len(ds))]
    return ds[1:], rets, last


def run_bot3_1096550447(repo: str, cache: dict) -> dict:
    gid = 1096550447
    rf_series = _fred(cache, "DGS3MO")
    out = []
    lasts = []
    detail = []
    for t in PREFS:
        ds, rets, last = _pref_returns(cache, t)
        lasts.append(last)
        w = rets[-252:] if len(rets) > 252 else rets
        rf_day = max(d for d in rf_series if d <= last)
        rf = rf_series[rf_day] / 100.0
        sh = (statistics.mean(w) - rf / 252.0) / statistics.stdev(w) * math.sqrt(252)
        out.append((t, sh))
        detail.append([t, last, len(rets), len(w), rf_day, _f(rf * 100, 2), _f(sh, 4)])
    asof = min(lasts)
    rf_day = max(d for d in rf_series if d <= asof)
    write_csv(_csv_path(repo, f"{gid}.csv"),
              ["ticker", "asof", "n_returns_total", "n_window", "rf_date", "rf_dgs3mo_pct", "sharpe"], detail)
    d = dt.date.fromisoformat(asof)
    title = f"Sharpe Ratio ({d.month}/{d.day}/{d.strftime('%y')})"
    render_columns(_full_png(repo, gid), title, [x[0] for x in out],
                   [("Sharpe", [x[1] for x in out], "#3B82F6")], "Sharpe ratio (annualized)",
                   f"Source: Yahoo Finance adjusted closes, trailing 252 trading days; excess vs 3M T-bill (FRED DGS3MO {rf_series[rf_day]:.2f}%)",
                   lambda v: f"{v:.2f}", pct_axis=False, y_decimals=2)
    _thumb(repo, gid)
    _update_json(repo, gid, [x[0] for x in out], [_r([x[1] for x in out], 4)],
                 "Yahoo Finance adjusted closes, FRED DGS3MO · native Python pipeline", title=title)
    return {"key": f"{BOOK}/{gid}", "tab": "Pref sharpes", "latest": asof,
            "val": "; ".join(f"{t} {v:.2f}" for t, v in out), "rows": len(out),
            "mode": "live Yahoo Finance adjusted closes + FRED DGS3MO"}


def run_bot3_110478647(repo: str, cache: dict) -> dict:
    gid = 110478647
    windows = [("90D", 90), ("30D", 30), ("7D", 7), ("3D", 3)]
    res = {}
    lasts = []
    for t in ("STRC", "SATA"):
        ds, rets, last = _pref_returns(cache, t)
        lasts.append(last)
        res[t] = [statistics.stdev(rets[-n:]) * math.sqrt(252) * 100.0 for _, n in windows]
    asof = min(lasts)
    write_csv(_csv_path(repo, f"{gid}.csv"), ["ticker", "asof", "vol_90d_pct", "vol_30d_pct", "vol_7d_pct", "vol_3d_pct"],
              [[t, asof] + [_f(v, 4) for v in res[t]] for t in ("STRC", "SATA")])
    render_columns(_full_png(repo, gid), "Volatility by Timeframe", [w for w, _ in windows],
                   [("STRC", res["STRC"], "#3B82F6"), ("SATA", res["SATA"], "#A855F7")], "Annualized volatility",
                   f"Source: Yahoo Finance adjusted closes, STDEV of daily returns × √252, through {_short_day(asof)}",
                   lambda v: f"{v:.0f}%")
    _thumb(repo, gid)
    _update_json(repo, gid, [w for w, _ in windows], [_r(res["STRC"], 4), _r(res["SATA"], 4)],
                 "Yahoo Finance adjusted closes · native Python pipeline")
    return {"key": f"{BOOK}/{gid}", "tab": "Prev vol by timeframe", "latest": asof,
            "val": "STRC " + "/".join(f"{v:.0f}%" for v in res["STRC"]) + "; SATA " + "/".join(f"{v:.0f}%" for v in res["SATA"]) + " (90/30/7/3D)",
            "rows": 2, "mode": "live Yahoo Finance adjusted closes"}


# ---------------------------------------------------------------------------
# bot3/1802341250 — US Trade Balance
# ---------------------------------------------------------------------------
def _xlsx_rows(raw: bytes, sheet_name: str) -> List[List[Optional[str]]]:
    """Minimal stdlib xlsx reader: rows of cell values for one worksheet."""
    m = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rid_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    z = zipfile.ZipFile(io.BytesIO(raw))
    shared: List[str] = []
    if "xl/sharedStrings.xml" in z.namelist():
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in root.findall(f"{{{m}}}si"):
            shared.append("".join(t.text or "" for t in si.iter(f"{{{m}}}t")))
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    target = None
    for s in wb.iter(f"{{{m}}}sheet"):
        if s.get("name") == sheet_name:
            rid = s.get(f"{{{rid_ns}}}id")
            for rel in rels:
                if rel.get("Id") == rid:
                    target = rel.get("Target")
    if target is None:
        raise RuntimeError(f"sheet {sheet_name} not found")
    target = target.lstrip("/")
    if not target.startswith("xl/"):
        target = "xl/" + target
    ws = ET.fromstring(z.read(target))
    rows = []
    for row in ws.iter(f"{{{m}}}row"):
        vals: Dict[int, Optional[str]] = {}
        for c in row.findall(f"{{{m}}}c"):
            ref = c.get("r") or "A1"
            col = 0
            for ch in re.match(r"[A-Z]+", ref).group(0):
                col = col * 26 + ord(ch) - 64
            v = c.find(f"{{{m}}}v")
            if c.get("t") == "s" and v is not None:
                val = shared[int(v.text)]
            elif c.get("t") == "inlineStr":
                val = "".join(t.text or "" for t in c.iter(f"{{{m}}}t"))
            else:
                val = v.text if v is not None else None
            vals[col - 1] = val
        rows.append([vals.get(i) for i in range(max(vals) + 1)] if vals else [])
    return rows


def _bea_annual_balance(cache: dict) -> Tuple[Dict[int, float], str]:
    if "bea_annual" in cache:
        return cache["bea_annual"]
    page = _curl("https://www.bea.gov/data/intl-trade-investment/international-trade-goods-and-services")
    links = sorted(set(re.findall(r'href="(/sites/default/files/\d{4}-\d{2}/trad\d{4}-time-series\.xlsx)"', page)))
    if not links:
        raise RuntimeError("BEA time-series workbook link not found")
    link = links[-1]
    raw = _curl("https://www.bea.gov" + link, binary=True)
    rows = _xlsx_rows(raw, "Table 1")
    annual: Dict[int, float] = {}
    in_annual = False
    for r in rows:
        first = (r[0] if r else None) or ""
        if str(first).strip() == "Annual":
            in_annual = True
            continue
        if str(first).strip() == "Monthly":
            break
        if in_annual:
            try:
                y = int(float(first))
                annual[y] = float(r[1])
            except (TypeError, ValueError, IndexError):
                continue
    cache["bea_annual"] = (annual, link)
    return annual, link


def run_bot3_1802341250(repo: str, cache: dict) -> dict:
    gid = 1802341250
    hist = {int(r["year"]): float(r["balance_musd"]) for r in _read_csv(_csv_path(repo, f"{gid}_history.csv"))}
    mode = "canonical BEA annual history CSV"
    link = ""
    try:
        annual, link = _bea_annual_balance(cache)
        for y, v in annual.items():
            if y >= 1970:
                hist[y] = v
        mode = f"canonical BEA annual history CSV + live BEA FT-900 time series ({os.path.basename(link)})"
    except Exception as exc:
        print(f"WARN bot3/{gid}: BEA refresh skipped: {exc}", file=sys.stderr)
        saved = _csv_path(repo, f"{gid}.csv")
        if os.path.exists(saved):
            for r in _read_csv(saved):
                hist[int(r["year"])] = float(r["balance_musd"])
            mode = "saved CSV fallback (BEA unavailable)"
    years = sorted(hist)
    vals = [hist[y] / 1000.0 for y in years]
    write_csv(_csv_path(repo, f"{gid}.csv"), ["year", "balance_musd", "balance_busd"],
              [[y, _f(hist[y], 0), _f(hist[y] / 1000.0, 3)] for y in years])
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    _setup_axes(ax)
    colors = ["#111827" if v < 0 else "#16A34A" for v in vals]
    ax.bar(years, vals, color=colors, width=0.75, zorder=3)
    ax.axhline(0, color="#6B7280", linewidth=1.0, zorder=2)
    ax.set_xlim(years[0] - 1, years[-1] + 1)
    ax.set_xticks([y for y in range(years[0], years[-1] + 1) if y % 5 == 0])
    ax.set_ylabel("Billions of US dollars ($)", fontsize=16, color="#374151", labelpad=12)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    lo = min(vals)
    ax.set_ylim(lo * 1.12, max(max(vals) * 1.5, 50))
    lab = f"{years[-1]}: −${abs(vals[-1]):,.0f}B" if vals[-1] < 0 else f"{years[-1]}: ${vals[-1]:,.0f}B"
    ax.annotate(lab, xy=(years[-1], vals[-1]), xytext=(-14, 4), textcoords="offset points", ha="right", va="bottom",
                fontsize=15, fontweight="bold", color="#111827",
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.85, "pad": 2})
    _title(ax, fig, "US Trade Balance (Exports - Imports)")
    fig.text(0.06, 0.025,
             f"Source: U.S. BEA / Census Bureau, FT-900 Table 1 annual balance (goods and services), {years[0]}–{years[-1]}",
             fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.145, right=0.97, top=0.88, bottom=0.15)
    fig.savefig(_full_png(repo, gid), dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    _thumb(repo, gid)
    _update_json(repo, gid, [str(y) for y in years], [_r(vals, 3)],
                 "U.S. BEA / Census FT-900 Table 1 · native Python pipeline")
    return {"key": f"{BOOK}/{gid}", "tab": "US Trade Balance", "latest": str(years[-1]),
            "val": f"{years[-1]}: {vals[-1]:,.1f} $B", "rows": len(years), "mode": mode}


# ---------------------------------------------------------------------------
# bot3/248451829 — Cycle Comparisons
# ---------------------------------------------------------------------------
HALVINGS = {"2016": dt.date(2016, 7, 9), "2020": dt.date(2020, 5, 11), "2024": dt.date(2024, 4, 20)}


def run_bot3_248451829(repo: str, cache: dict) -> dict:
    gid = 248451829
    seed = _read_csv(_csv_path(repo, f"{gid}_seed.csv"))
    days = [int(r["days_since_halving"]) for r in seed]
    cyc = {k: [float(r[f"cycle_{k}_x"]) if r[f"cycle_{k}_x"] else None for r in seed] for k in HALVINGS}
    px = dict(_yahoo(cache, "BTC-USD")[0])
    for r in _read_csv(_csv_path(repo, "btc_daily_history.csv")):
        px.setdefault(r["date"], float(r["close_usd"]))
    last_done = dt.date.fromisoformat(_last_done_utc_day())
    mode = "canonical weekly history CSV"
    added = 0
    nd = days[-1] + 7
    while True:
        new_vals = {}
        for k, h in HALVINGS.items():
            d = h + dt.timedelta(days=nd)
            base = px.get(h.isoformat())
            p = px.get(d.isoformat()) if d <= last_done else None
            new_vals[k] = p / base if (p and base) else None
        if new_vals["2024"] is None:
            break
        days.append(nd)
        for k in HALVINGS:
            cyc[k].append(new_vals[k])
        added += 1
        nd += 7
    if added:
        mode = f"canonical weekly history CSV + live Yahoo BTC-USD ({added} new weekly points)"
    # Append the latest live point (Mark, 2026-12-23: chart must reach today's BTC-USD price,
    # not stop at the last completed weekly day). Today's in-progress UTC daily bar carries
    # Yahoo's latest price; fall back to the last completed UTC day if it is missing.
    today_utc = dt.datetime.now(dt.timezone.utc).date()
    live_day = today_utc if px.get(today_utc.isoformat()) else last_done
    live_nd = (live_day - HALVINGS["2024"]).days
    if live_nd > days[-1]:
        live_vals = {}
        for k, h in HALVINGS.items():
            d = h + dt.timedelta(days=live_nd)
            base = px.get(h.isoformat())
            p = px.get(live_day.isoformat()) if k == "2024" else px.get(d.isoformat())
            live_vals[k] = p / base if (p and base) else None
        if live_vals["2024"] is not None:
            days.append(live_nd)
            for k in HALVINGS:
                cyc[k].append(live_vals[k])
            mode += f" + latest live BTC-USD point (day {live_nd}, {live_day.isoformat()})"
    write_csv(_csv_path(repo, f"{gid}.csv"), ["days_since_halving", "cycle_2016_x", "cycle_2020_x", "cycle_2024_x"],
              [[d] + [_f(cyc[k][i], 4) for k in HALVINGS] for i, d in enumerate(days)])
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    _setup_axes(ax)
    styles = {"2016": "#3B82F6", "2020": "#DC2626", "2024": "#F59E0B"}
    ends = []
    for k in HALVINGS:
        pts = [(d, v) for d, v in zip(days, cyc[k]) if v is not None]
        ax.plot([p[0] for p in pts], [p[1] for p in pts], color=styles[k], linewidth=2.8, zorder=3)
        ends.append([pts[-1][0], pts[-1][1], f"{k} cycle {pts[-1][1]:.2f}x", styles[k]])
    ax.set_yscale("log")
    ax.yaxis.set_major_locator(mticker.FixedLocator([0.8, 1, 2, 4, 6, 10, 20]))
    ax.yaxis.set_minor_locator(mticker.NullLocator())
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.set_ylabel("Price as multiple of halving-day price (log)", fontsize=16, color="#374151", labelpad=12)
    ax.set_xlabel("Days since halving", fontsize=15, color="#374151", labelpad=10)
    ax.set_xlim(-10, days[-1] + 230)
    ylo, yhi = ax.get_ylim()
    gap = (math.log(yhi) - math.log(ylo)) * 0.065
    ends.sort(key=lambda e: e[1])
    placed: List[float] = []
    for e in ends:
        y = math.log(e[1])
        if placed and y - placed[-1] < gap:
            y = placed[-1] + gap
        placed.append(y)
        ax.annotate(e[2], xy=(e[0], math.exp(y)), xytext=(10, 0), textcoords="offset points", va="center",
                    ha="left", fontsize=15, fontweight="bold", color=e[3])
    cur_last = max(d for d, v in zip(days, cyc["2024"]) if v is not None)
    cur_date = HALVINGS["2024"] + dt.timedelta(days=cur_last)
    _title(ax, fig, "Bitcoin's 4-year cycle")
    # Bottom source line removed at Mark's request (2026-12-23); bottom margin tightened to match.
    fig.subplots_adjust(left=0.10, right=0.97, top=0.88, bottom=0.12)
    fig.savefig(_full_png(repo, gid), dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    _thumb(repo, gid)
    _update_json(repo, gid, [str(d) for d in days], [_r(cyc[k], 4) for k in HALVINGS],
                 "")  # no source footer, matching the PNG (Mark, 2026-12-23)
    i_last = days.index(cur_last)
    return {"key": f"{BOOK}/{gid}", "tab": "Cycle Comparisons", "latest": cur_date.isoformat(),
            "val": f"day {cur_last}: 2024 cycle {cyc['2024'][i_last]:.3f}x; 2020 cycle {cyc['2020'][i_last]:.3f}x; 2016 cycle {cyc['2016'][i_last]:.3f}x",
            "rows": len(days), "mode": mode}


# ---------------------------------------------------------------------------
# bot3/874288811 — Central Bank Ranking (table PNG, no interactive JSON)
# ---------------------------------------------------------------------------
def _ordinal(n: int) -> str:
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def run_bot3_874288811(repo: str, cache: dict) -> dict:
    gid = 874288811
    rows = _read_csv(_csv_path(repo, f"{gid}.csv"))
    strat = _read_csv(_csv_path(repo, f"{gid}_strategy.csv"))[0]
    held = float(strat["btc_held"])
    reserve = float(strat["usd_reserve_busd"])
    banks = [dict(r) for r in rows if r["bank"] != "Strategy"]
    px = _yahoo(cache, "BTC-USD")[0]
    px_day = max(d for d in px if d <= _last_done_utc_day())
    btc_px = px[px_day]
    s_usd = held * btc_px / 1e9 + reserve
    entries = [{"bank": b["bank"], "usd": float(b["total_assets_usd_b"]), "flag": b.get("flag", "")} for b in banks]
    entries.append({"bank": "Strategy", "usd": s_usd, "flag": ""})
    entries.sort(key=lambda e: -e["usd"])
    for i, e in enumerate(entries):
        e["rank"] = i + 1
    write_csv(_csv_path(repo, f"{gid}_ranked.csv"), ["rank", "bank", "total_assets_usd_b", "flag"],
              [[e["rank"], e["bank"], _f(e["usd"], 3), e["flag"]] for e in entries])
    s = next(e for e in entries if e["bank"] == "Strategy")
    top = entries[:60]

    fig_w, fig_h = 19.2, 11.6
    fig = plt.figure(figsize=(fig_w, fig_h), dpi=120, facecolor="white")
    mx = 0.035
    top_band = 1.75
    bot_band = 1.05
    ax = fig.add_axes([mx, bot_band / fig_h, 1 - 2 * mx, (fig_h - top_band - bot_band) / fig_h])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    fig.text(mx, 1 - 0.42 / fig_h, "Strategy is the Central Bank of the Crypto Economy", fontsize=30,
             fontweight="bold", color="#111111", ha="left", va="top")
    fig.text(mx, 1 - 1.08 / fig_h,
             f"Our BTC Reserve and USD Assets (${s['usd']:,.0f}B) are equivalent to the world's {_ordinal(s['rank'])} largest central bank",
             fontsize=18, color="#111111", ha="left", va="top")
    nrows = 20
    hdr = 0.075
    rh = (1 - hdr) / nrows
    colw = 1 / 3
    for c in range(3):
        x0 = c * colw
        ax.add_patch(plt.Rectangle((x0 + 0.004, 1 - hdr), colw - 0.012, hdr, facecolor="#1F2937", edgecolor="none"))
        ax.text(x0 + 0.014, 1 - hdr / 2, "Rank", fontsize=16, fontweight="bold", color="white", va="center")
        ax.text(x0 + 0.062, 1 - hdr / 2, "Central Bank", fontsize=16, fontweight="bold", color="white", va="center")
        ax.text(x0 + colw - 0.020, 1 - hdr / 2, "Total Assets", fontsize=16, fontweight="bold", color="white",
                va="center", ha="right")
        for i in range(nrows):
            j = c * nrows + i
            if j >= len(top):
                break
            e = top[j]
            yb = 1 - hdr - (i + 1) * rh
            st = e["bank"] == "Strategy"
            bg = "#F7931A" if st else ("#FFFFFF" if i % 2 == 0 else "#F3F4F6")
            ax.add_patch(plt.Rectangle((x0 + 0.004, yb), colw - 0.012, rh, facecolor=bg, edgecolor="none"))
            w = "bold" if st else "normal"
            nm = e["bank"] + (" *" if e["flag"] else "")
            ax.text(x0 + 0.014, yb + rh / 2, str(e["rank"]), fontsize=16, color="#111111", va="center", fontweight=w)
            ax.text(x0 + 0.062, yb + rh / 2, nm, fontsize=16, color="#111111", va="center", fontweight=w)
            ax.text(x0 + colw - 0.020, yb + rh / 2, f"${e['usd']:,.0f}B", fontsize=16, color="#111111", va="center",
                    ha="right", fontweight=w)
        ax.add_patch(plt.Rectangle((x0 + 0.004, 1 - hdr - nrows * rh), colw - 0.012, hdr + nrows * rh, fill=False,
                                   edgecolor="#CBD5E1", linewidth=1.0))
    fig.text(mx, (bot_band - 0.12) / fig_h,
             "Source: central banks' latest balance sheets (ECB ILM, BIS CBTA, Fed H.4.1, national releases); FX on each bank's as-of date.",
             fontsize=15, color="#666666", ha="left", va="top")
    fig.text(mx, (bot_band - 0.50) / fig_h,
             f"Strategy: {held:,.0f} BTC (8-K, as of {_short_day(strat['btc_asof'])}) × ${btc_px:,.0f} (BTC-USD close, {_short_day(px_day)}) + ${reserve:.2f}B USD Reserve. * = data older than ~4 months. ECB excluded.",
             fontsize=15, color="#666666", ha="left", va="top")
    fig.savefig(_full_png(repo, gid), dpi=120, facecolor="white")
    plt.close(fig)
    _thumb(repo, gid)
    return {"key": f"{BOOK}/{gid}", "tab": "Central Bank Ranking", "latest": px_day,
            "val": f"Strategy ${s['usd']:.1f}B, rank {s['rank']} (BTC ${btc_px:,.0f})", "rows": len(entries),
            "mode": "canonical ranking CSV + live Yahoo BTC-USD for Strategy -> centered table PNG (no interactive JSON)"}


RUNNERS = [
    run_bot3_194766241,
    run_bot3_595234181,
    run_bot3_1223238712,
    run_bot3_375370705,
    run_bot3_1096550447,
    run_bot3_110478647,
    run_bot3_1802341250,
    run_bot3_248451829,
    run_bot3_874288811,
]


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    cache: dict = {}
    return [fn(repo, cache) for fn in RUNNERS]


if __name__ == "__main__":
    print(json.dumps(run_all(REPO_DEFAULT), indent=2))
