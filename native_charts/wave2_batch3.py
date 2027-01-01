#!/usr/bin/env python3
"""Wave 2 Batch 3 native Python chart generators: 3 bot1 + 10 bot2 weekly tabs.

bot1 (Bot experiments)
  779854179  94 MSTR BTC holdings & cost   canonical history CSV + FRED CBBTCUSD + Strategy 8-Ks (SEC EDGAR)
  62435828   310 Tesla price-to-sales      canonical history CSV + live Yahoo TSLA x SEC XBRL point-in-time shares / TTM revenue
  1948267700 318 SPCX price-to-sales       canonical history CSV + live Yahoo SPCX x canonical shares/TTM revenue steps
bot2 (bot experiments 2)
  1285597519 12 ETF vs company BTC cost basis   canonical weekly history + live Yahoo BTC-USD, Farside per-fund flows, Strategy 8-K
  1078237833 13 BTC cost basis by holder (2 charts)  same pipeline
  40739930   34 SF robotaxi fares table    canonical CSV -> centered table PNG (Robotaxi Tracker is behind a bot check)
  2117483213 49 EV stocks 2026 YTD         live Yahoo closes vs Dec 31 2025
  1397281632 63 BTC 200-week ratio         live Coin Metrics PriceUSD / 1400-day SMA
  1254733482 66 SATA 30d avg volume        live Yahoo SATA daily share volume, 30-trading-day average
  645072508  69 Mark MSTR red dot tracker  canonical buys CSV (Mark's list) + live Yahoo MSTR
  63526413   71 BTC vs Gold ETF flows      live Farside weekly totals + SPDR GLD/GLDM historical archives
  35106055   83 Neocloud stocks 2026 YTD   live Yahoo closes vs Dec 31 2025
  536596317  VIX vs S&P 500 Daily          live Yahoo ^GSPC + ^VIX (FRED SP500 has only 10 years)

Each tab writes canonical CSV(s) to data/charts/<book>/, minimalist full PNG(s) + thumbnail, and refreshes
the interactive JSON keeping chartId / series names / colours. Canonical history files are seeded once from
the committed interactive JSON snapshots kept in data/charts/<book>/<gid>_seed.json.
"""
from __future__ import annotations

import csv
import datetime as dt
import html
import io
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.request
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

from native_charts.pipeline import build_thumbnail, write_csv
from native_charts.wave2_batch1 import (
    _S, _asof, _fred, _last_friday, _r, _shift, _weekly_dates, _yahoo, render_chart as _render_chart_base,
)

def render_chart(*args, **kwargs):  # noqa: F811
    """wave2_batch1.render_chart with a wider left margin so long y tick labels + axis title are not clipped."""
    from matplotlib.figure import Figure
    orig = Figure.subplots_adjust
    def adj(self, *a, **k):
        if k.get("left") == 0.10:
            k["left"] = 0.125
        return orig(self, *a, **k)
    Figure.subplots_adjust = adj
    try:
        return _render_chart_base(*args, **kwargs)
    finally:
        Figure.subplots_adjust = orig

from native_charts.wave2_batch2 import _get_json

SEC_UA = "Chartmaker mark.a.harv@gmail.com"


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------
def _csv_path(repo: str, book: str, name: str) -> str:
    return os.path.join(repo, "data", "charts", book, name)


def _full_png(repo: str, book: str, gid: int, n: int = 1) -> str:
    fn = f"{gid}.png" if n <= 1 else f"{gid}_{n}.png"
    return os.path.join(repo, "static", "sheets", "full", book, fn)


def _thumb(repo: str, book: str, gid: int) -> None:
    build_thumbnail(_full_png(repo, book, gid), os.path.join(repo, "static", "sheets", "thumbs", book, f"{gid}.jpg"))


def _json_path(repo: str, book: str, gid: int, n: int = 1) -> str:
    fn = f"{gid}.json" if n <= 1 else f"{gid}_{n}.json"
    return os.path.join(repo, "static", "sheets", "data", book, fn)


def _read_csv(path: str) -> List[dict]:
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _num(s) -> Optional[float]:
    if s is None or s == "":
        return None
    return float(s)


def _f(v: Optional[float], nd: int = 4) -> str:
    if v is None:
        return ""
    if nd == 0:
        return str(int(round(v)))
    return f"{v:.{nd}f}".rstrip("0").rstrip(".") if "." in f"{v:.{nd}f}" else f"{v:.{nd}f}"


def _update_json(repo: str, book: str, gid: int, categories: Sequence[str],
                series_data: Sequence[Sequence[Optional[float]]], source: str, n: int = 1,
                title: Optional[str] = None) -> None:
    """Refresh categories + series data of the existing interactive JSON (keeps chartId, names, axes)."""
    p = _json_path(repo, book, gid, n)
    with open(p, encoding="utf-8") as f:
        doc = json.load(f)
    assert len(doc["series"]) == len(series_data), (book, gid, n, len(doc["series"]), len(series_data))
    doc["categories"] = list(categories)
    for s, data in zip(doc["series"], series_data):
        s["data"] = list(data)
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


def _seed_json(repo: str, book: str, gid: int) -> dict:
    """Committed snapshot of the interactive JSON taken before migration (history seed)."""
    with open(_csv_path(repo, book, f"{gid}_seed.json"), encoding="utf-8") as f:
        return json.load(f)


def _curl(url: str, ua: str = "Mozilla/5.0", binary: bool = False, timeout: int = 60):
    last: Optional[Exception] = None
    for attempt in range(3):
        try:
            r = subprocess.run(["curl", "-4", "-fsSL", "--max-time", str(timeout), "-A", ua, url],
                               capture_output=True, check=True)
            return r.stdout if binary else r.stdout.decode("utf-8", "replace")
        except Exception as exc:
            last = exc
            time.sleep(2 + attempt * 3)
    raise RuntimeError(f"fetch failed for {url}: {last}")


def _yahoo_ohlcv(cache: dict, sym: str) -> List[Tuple[str, float, float, float, float]]:
    """[(date, close, high, low, volume)] daily, exchange-local dates."""
    key = "ohlcv_" + sym
    if key in cache:
        return cache[key]
    import urllib.parse
    from zoneinfo import ZoneInfo
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(sym, safe="")
           + f"?period1=883612800&period2={int(time.time())}&interval=1d&events=div%2Csplit")
    txt = _curl(url, timeout=40)
    res = json.loads(txt)["chart"]["result"][0]
    try:
        tz = ZoneInfo(res.get("meta", {}).get("exchangeTimezoneName") or "UTC")
    except Exception:
        tz = dt.timezone.utc
    q = res["indicators"]["quote"][0]
    out = []
    for i, t in enumerate(res["timestamp"]):
        c = q["close"][i]
        if c is None:
            continue
        d = dt.datetime.fromtimestamp(t, tz).date().isoformat()
        out.append((d, float(c), float(q["high"][i] if q["high"][i] is not None else c),
                    float(q["low"][i] if q["low"][i] is not None else c), float(q["volume"][i] or 0)))
    # drop an in-progress session (today before the close is fine to keep only if it is a completed day)
    cache[key] = out
    return out


def _last_completed_us_day(dates: Sequence[str]) -> str:
    """Latest date that is a completed session: today's bar counts only after 16:30 ET."""
    from zoneinfo import ZoneInfo
    now = dt.datetime.now(ZoneInfo("America/New_York"))
    today = now.date().isoformat()
    ds = [d for d in dates if d < today or (d == today and (now.hour, now.minute) >= (16, 30))]
    return max(ds)


def _last_wednesday(today: Optional[dt.date] = None) -> str:
    today = today or dt.date.today()
    back = (today.weekday() - 2) % 7
    if back == 0:
        back = 7
    return (today - dt.timedelta(days=back)).isoformat()


# ---------------------------------------------------------------------------
# Strategy 8-K parsing (same rules as the weekly tab-94 refresh)
# ---------------------------------------------------------------------------
def _text_of(htm: str) -> str:
    t = re.sub(r"<[^>]+>", " ", htm)
    return re.sub(r"\s+", " ", html.unescape(t))


def parse_8k(txt: str):
    m = re.search(r"As of ([A-Z][a-z]+ \d{1,2}, \d{4}) BTC Purchased.*?Aggregate BTC Holdings Aggregate Purchase Price \(in billions\) \(\d\) Average Purchase Price \(\d\)\s+"
                  r"[\d,]+ \$ ?[\d.,]+ \$ ?[\d,]+ ([\d,]+) \$ ?([\d.]+) \$ ?([\d,]+)", txt)
    if m:
        return (dt.datetime.strptime(m[1], "%B %d, %Y").date(), int(m[2].replace(",", "")), int(m[4].replace(",", "")), float(m[3]))
    m = re.search(r"As of ([A-Z][a-z]+ \d{1,2}, \d{4}), Strategy holds approximately ([\d,]+) bitcoin that were acquired at an aggregate purchase price of \$([\d.]+) billion "
                  r"and an average purchase price of approximately \$([\d,]+)", txt)
    if m:
        return (dt.datetime.strptime(m[1], "%B %d, %Y").date(), int(m[2].replace(",", "")), int(m[4].replace(",", "")), float(m[3]))
    return None


def strategy_8ks(cache: dict, since: dt.date) -> List[tuple]:
    """[(filing date, as_of, held, avg_cost, agg_bn, url)] Strategy BTC-update 8-Ks filed on/after since."""
    key = "mstr_8k_" + since.isoformat()
    if key in cache:
        return cache[key]
    sub = json.loads(_curl("https://data.sec.gov/submissions/CIK0001050446.json", SEC_UA))
    r = sub["filings"]["recent"]
    out = []
    for i, form in enumerate(r["form"]):
        if form != "8-K":
            continue
        fd = dt.date.fromisoformat(r["filingDate"][i])
        if fd < since:
            continue
        acc = r["accessionNumber"][i]
        url = "https://www.sec.gov/Archives/edgar/data/1050446/%s/%s" % (acc.replace("-", ""), r["primaryDocument"][i])
        p = parse_8k(_text_of(_curl(url, SEC_UA)))
        time.sleep(0.3)
        if p:
            out.append((fd,) + p + (url,))
    cache[key] = sorted(out)
    return cache[key]


# ---------------------------------------------------------------------------
# bot1/779854179 — 94 MSTR BTC holdings & cost
# ---------------------------------------------------------------------------
def run_bot1_779854179(repo: str, cache: dict) -> dict:
    book, gid = "bot1", 779854179
    csvp = _csv_path(repo, book, f"{gid}.csv")
    if not os.path.exists(csvp):
        d = _seed_json(repo, book, gid)
        write_csv(csvp, ["date", "btc_price_usd", "strategy_avg_cost_usd", "btc_held_thousands"],
                  [[c, _f(p, 2), _f(a, 2), _f(h, 3)] for c, p, a, h in
                   zip(d["categories"], d["series"][0]["data"], d["series"][1]["data"], d["series"][2]["data"])])
    rows = _read_csv(csvp)
    dates = [r["date"] for r in rows]
    px = [_num(r["btc_price_usd"]) for r in rows]
    cost = [_num(r["strategy_avg_cost_usd"]) for r in rows]
    held = [_num(r["btc_held_thousands"]) for r in rows]
    mode = "canonical CSV history"
    try:
        fred = _fred(cache, "CBBTCUSD")
        end = _last_friday()
        new = [d for d in _weekly_dates(_shift(dates[-1], days=1), end) if d > dates[-1]]
        if new:
            ks = strategy_8ks(cache, dt.date.fromisoformat(dates[-1]) - dt.timedelta(days=21))
            for d in new:
                k = [x for x in ks if x[0].isoformat() <= d]
                price = _asof(fred, d)
                if price is None:
                    break
                if k:
                    c_, h_ = float(k[-1][3]), round(k[-1][2] / 1000, 1)
                else:
                    c_, h_ = cost[-1], held[-1]
                dates.append(d); px.append(round(price, 1)); cost.append(c_); held.append(h_)
        mode = "canonical CSV history + live FRED CBBTCUSD + Strategy 8-Ks (SEC)"
    except Exception as exc:
        print(f"WARN {book}/{gid}: live refresh skipped: {exc}", file=sys.stderr)
    write_csv(csvp, ["date", "btc_price_usd", "strategy_avg_cost_usd", "btc_held_thousands"],
              [[d, _f(p, 2), _f(c, 2), _f(h, 3)] for d, p, c, h in zip(dates, px, cost, held)])
    png = _full_png(repo, book, gid)
    render_chart(png, "Strategy: bitcoin held vs its average purchase cost", "USD per BTC",
                 [_S("BTC price (USD)", dates, px, "#F7931A", lambda v: f"${v:,.0f}"),
                  _S("Strategy avg cost per BTC (USD)", dates, cost, "#000000", lambda v: f"${v:,.0f}")],
                 f"Source: Strategy 8-K filings (SEC EDGAR), FRED CBBTCUSD, through {dates[-1]}",
                 right=[_S("BTC held (thousands)", dates, held, "#D00000", lambda v: f"{v:,.1f}K")],
                 y2_title="BTC held (thousands)", left_fmt=lambda v: f"{v:,.0f}", right_fmt=lambda v: f"{v:,.0f}",
                 left_lim=(0.0, None), right_lim=(0.0, None))
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [_r(px, 1), _r(cost, 2), _r(held, 3)],
                 "Strategy 8-K filings (SEC EDGAR), FRED CBBTCUSD · native Python pipeline")
    return {"key": f"{book}/{gid}", "tab": "94 MSTR BTC holdings & cost", "latest": dates[-1],
            "val": f"BTC ${px[-1]:,.0f} / avg cost ${cost[-1]:,.0f} / held {held[-1]:,.1f}K", "rows": len(dates), "mode": mode}


# ---------------------------------------------------------------------------
# bot1/62435828 — 310 Tesla price-to-sales
# ---------------------------------------------------------------------------
def _sec_pit_ps_inputs(sym: str):
    import valhist, fin
    cik, _ = fin.cik_of(sym)
    f = fin.facts(cik)
    sp = valhist.splits(sym)
    sh, _src = valhist._shares(f, sp)
    rev = sorted(valhist._ttm_first(f, fin.TAGS["revenue"][2]))
    return sh, rev


def _pit(rows, d: str):
    t = int(dt.datetime.fromisoformat(d).replace(tzinfo=dt.timezone.utc).timestamp()) + 86400
    best = None
    for r in rows:
        if r[0] <= t and (best is None or r[1] >= best[1]):
            best = r
    return best


def run_bot1_62435828(repo: str, cache: dict) -> dict:
    book, gid = "bot1", 62435828
    csvp = _csv_path(repo, book, f"{gid}.csv")
    close, _adj = _yahoo(cache, "TSLA")
    if not os.path.exists(csvp):
        d = _seed_json(repo, book, gid)
        write_csv(csvp, ["date", "tsla_close", "price_to_sales"],
                  [[c, _f(close.get(c), 4), _f(v, 4)] for c, v in zip(d["categories"], d["series"][0]["data"])])
    rows = _read_csv(csvp)
    dates = [r["date"] for r in rows]
    ps = [_num(r["price_to_sales"]) for r in rows]
    closes = [close.get(d) if close.get(d) is not None else _num(r["tsla_close"]) for d, r in zip(dates, rows)]
    mode = "canonical CSV history"
    try:
        sh, rev = _sec_pit_ps_inputs("TSLA")
        end = _last_friday()
        for d in _weekly_dates(_shift(dates[-1], days=1), end, holiday_series=close):
            if d <= dates[-1] or d not in close:
                continue
            s, r = _pit(sh, d), _pit(rev, d)
            if not s or not r:
                continue
            dates.append(d); closes.append(close[d]); ps.append(round(close[d] * s[2] / r[2], 4))
        mode = "canonical CSV history + live Yahoo TSLA x SEC XBRL shares / TTM revenue"
    except Exception as exc:
        print(f"WARN {book}/{gid}: live refresh skipped: {exc}", file=sys.stderr)
    write_csv(csvp, ["date", "tsla_close", "price_to_sales"],
              [[d, _f(c, 4), _f(v, 4)] for d, c, v in zip(dates, closes, ps)])
    png = _full_png(repo, book, gid)
    render_chart(png, "Tesla price-to-sales (market cap ÷ trailing 4-quarter revenue), weekly since 2019",
                 "Price-to-sales (x)",
                 [_S("Price-to-sales", dates, ps, "#CC0000", lambda v: f"{v:.1f}x")],
                 f"Source: Yahoo Finance (TSLA), SEC XBRL filings (shares outstanding, trailing revenue), through {dates[-1]}",
                 left_fmt=lambda v: f"{v:.0f}", left_lim=(0.0, None))
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [_r(ps, 2)],
                 "Yahoo Finance TSLA, SEC XBRL (point-in-time shares and TTM revenue) · native Python pipeline")
    return {"key": f"{book}/{gid}", "tab": "310 Tesla price-to-sales", "latest": dates[-1],
            "val": f"{ps[-1]:.2f}x", "rows": len(dates), "mode": mode}


# ---------------------------------------------------------------------------
# bot1/1948267700 — 318 SPCX price-to-sales
# ---------------------------------------------------------------------------
def _spcx_fundamentals(repo: str, cache: dict) -> List[Tuple[str, float, float, str]]:
    """[(effective date, shares, TTM revenue, note)] steps. Seeded from the original tab's regimes;
    new 10-Q / 10-K filings add a step (cover-page Class A+B shares; TTM revenue = FY + YTD - prior YTD)."""
    p = _csv_path(repo, "bot1", "1948267700_fundamentals.csv")
    steps = [(r["effective_date"], float(r["shares"]), float(r["ttm_revenue_usd"]), r["note"]) for r in _read_csv(p)]
    try:
        facts = json.loads(_curl("https://data.sec.gov/api/xbrl/companyfacts/CIK0001181412.json", SEC_UA))
        rev = facts["facts"]["us-gaap"]["RevenueFromContractWithCustomerExcludingAssessedTax"]["units"]["USD"]
        sub = json.loads(_curl("https://data.sec.gov/submissions/CIK0001181412.json", SEC_UA))["filings"]["recent"]
        known_after = max(s[0] for s in steps)
        for i, form in enumerate(sub["form"]):
            if form not in ("10-Q", "10-K"):
                continue
            fd = sub["filingDate"][i]
            if fd <= known_after:
                continue
            acc = sub["accessionNumber"][i].replace("-", "")
            txt = _text_of(_curl(f"https://www.sec.gov/Archives/edgar/data/1181412/{acc}/{sub['primaryDocument'][i]}", SEC_UA))
            m = re.search(r"the registrant had ([\d,]+) shares of Class A common stock and ([\d,]+) shares of Class B common stock outstanding", txt)
            if not m:
                continue
            shares = int(m[1].replace(",", "")) + int(m[2].replace(",", ""))
            ttm = _ttm_from_facts(rev, sub["reportDate"][i], form)
            if ttm is None:
                continue
            steps.append((fd, float(shares), float(ttm), f"{form} filed {fd}"))
            known_after = fd
        steps.sort()
        write_csv(p, ["effective_date", "shares", "ttm_revenue_usd", "note"],
                  [[a, _f(b, 0), _f(c, 0), n] for a, b, c, n in steps])
    except Exception as exc:
        print(f"WARN bot1/1948267700: SEC fundamentals check skipped: {exc}", file=sys.stderr)
    return steps


def _ttm_from_facts(rev: List[dict], period_end: str, form: str) -> Optional[float]:
    def dur(start, end):
        vals = [x for x in rev if x.get("start") == start and x["end"] == end]
        return vals[-1]["val"] if vals else None
    pe = dt.date.fromisoformat(period_end)
    if form == "10-K":
        return dur(f"{pe.year}-01-01", period_end)
    ytd = dur(f"{pe.year}-01-01", period_end)
    fy_prev = dur(f"{pe.year - 1}-01-01", f"{pe.year - 1}-12-31")
    prev_ytd = dur(f"{pe.year - 1}-01-01", pe.replace(year=pe.year - 1).isoformat())
    if None in (ytd, fy_prev, prev_ytd):
        return None
    return fy_prev + ytd - prev_ytd


def run_bot1_1948267700(repo: str, cache: dict) -> dict:
    book, gid = "bot1", 1948267700
    csvp = _csv_path(repo, book, f"{gid}.csv")
    close, _adj = _yahoo(cache, "SPCX")
    if not os.path.exists(csvp):
        d = _seed_json(repo, book, gid)
        write_csv(csvp, ["date", "spcx_close", "price_to_sales"],
                  [[c, _f(close.get(c), 4), _f(v, 4)] for c, v in zip(d["categories"], d["series"][0]["data"])])
    rows = _read_csv(csvp)
    dates = [r["date"] for r in rows]
    ps = [_num(r["price_to_sales"]) for r in rows]
    closes = [close.get(d, _num(r["spcx_close"])) for d, r in zip(dates, rows)]
    steps = _spcx_fundamentals(repo, cache)
    last_done = _last_completed_us_day(sorted(close))
    for d in sorted(close):
        if d <= dates[-1] or d > last_done:
            continue
        st = [s for s in steps if s[0] <= d]
        if not st:
            continue
        dates.append(d); closes.append(close[d]); ps.append(round(close[d] * st[-1][1] / st[-1][2], 4))
    write_csv(csvp, ["date", "spcx_close", "price_to_sales"],
              [[d, _f(c, 4), _f(v, 4)] for d, c, v in zip(dates, closes, ps)])
    png = _full_png(repo, book, gid)
    render_chart(png, "SPCX price-to-sales since the June 2026 IPO (market cap ÷ trailing 4-quarter revenue)",
                 "Price-to-sales (x)",
                 [_S("SPCX price-to-sales", dates, ps, "#1F3A93", lambda v: f"{v:.1f}x")],
                 f"Source: Yahoo Finance (SPCX), SpaceX 10-Q / 424B4 filings (SEC EDGAR), through {dates[-1]}",
                 left_fmt=lambda v: f"{v:.0f}", left_lim=(0.0, None))
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [_r(ps, 2)],
                 "Yahoo Finance SPCX, SpaceX SEC filings (cover shares, TTM revenue) · native Python pipeline")
    return {"key": f"{book}/{gid}", "tab": "318 SPCX price-to-sales", "latest": dates[-1],
            "val": f"{ps[-1]:.2f}x", "rows": len(dates),
            "mode": "canonical CSV history + live Yahoo SPCX x canonical shares/TTM steps (SEC filings for new steps)"}


# ---------------------------------------------------------------------------
# bot2/1285597519 + bot2/1078237833 — BTC cost basis tabs 12 and 13
# ---------------------------------------------------------------------------
CB_COLS = ["date", "btc_close_usd", "etf_all_btc", "etf_all_cost_basis", "ibit_btc", "ibit_cost_basis",
           "public_all_btc", "public_all_cost_basis", "treasury_btc", "treasury_cost_basis", "miners_btc",
           "miners_cost_basis", "other_public_btc", "other_public_cost_basis", "strategy_btc", "strategy_cost_basis"]


def _farside_per_fund(cache: dict) -> Tuple[List[str], Dict[str, Dict[str, float]]]:
    if "farside_pf" in cache:
        return cache["farside_pf"]
    import pandas as pd
    txt = _curl("https://farside.co.uk/bitcoin-etf-flow-all-data/")
    t = pd.read_html(io.StringIO(txt))
    f = max(t, key=lambda x: x.shape[0])
    f = f[f["Date"].notna()]
    f = f[f["Date"].astype(str).str.match(r"^\d{2} \w{3} \d{4}$")].copy()
    f["date"] = pd.to_datetime(f["Date"], format="%d %b %Y")
    cols = [c for c in f.columns if c not in ("Date", "date")]
    funds = [c for c in cols if c != "Total"]
    unpub = f[funds].astype(str).apply(lambda s: s.str.strip().isin(["-", "", "nan"])).all(axis=1)
    f = f[~unpub]

    def num(v):
        v = str(v).strip()
        if v in ("-", "", "nan"):
            return 0.0
        neg = v.startswith("(")
        x = float(v.strip("()").replace(",", ""))
        return -x if neg else x
    out: Dict[str, Dict[str, float]] = {}
    for _, r in f.iterrows():
        out[r["date"].date().isoformat()] = {c: num(r[c]) for c in funds}
    cache["farside_pf"] = (list(funds), out)
    return cache["farside_pf"]


def _etf_cost_basis(cache: dict) -> Dict[str, Tuple[float, float, float, float]]:
    """{date: (etf_btc, etf_avg_cost, ibit_btc, ibit_avg_cost)} — per-fund flow method of the original tabs:
    inflow adds USD and BTC at that day's Yahoo BTC-USD close; outflow removes BTC at the fund's average cost.
    GBTC seed 619,525.929 BTC (Dec 31 2023 10-K); Jul 31 2024 GBTC -> BTC Mini transfer 26,935.83753443 BTC."""
    if "etf_cb" in cache:
        return cache["etf_cb"]
    funds, flows = _farside_per_fund(cache)
    px, _ = _yahoo(cache, "BTC-USD")
    GBTC_SEED = 619525.92917020
    seed_px = _asof(px, "2024-01-10", back=5)
    st = {k: [0.0, 0.0] for k in funds}
    st["GBTC"] = [GBTC_SEED, GBTC_SEED * seed_px]
    out = {}
    for d in sorted(flows):
        p = px.get(d)
        if p is None:
            continue
        if d == "2024-07-31":
            b, c = st["GBTC"]
            avg = c / b
            mini = 26935.83753443
            st["GBTC"] = [b - mini, c - mini * avg]
            st.setdefault("BTC", [0.0, 0.0])
            st["BTC"][0] += mini
            st["BTC"][1] += mini * avg
        for k in funds:
            usd = flows[d][k] * 1e6
            if usd == 0:
                continue
            b, c = st[k]
            if usd > 0:
                b += usd / p
                c += usd
            else:
                s = -usd / p
                avg = c / b if b > 0 else p
                b -= s
                c -= s * avg
            st[k] = [b, c]
        tb = sum(v[0] for v in st.values())
        tc = sum(v[1] for v in st.values())
        ib, ic = st["IBIT"]
        out[d] = (tb, tc / tb, ib, ic / ib if ib else None)
    cache["etf_cb"] = out
    return out


def _cost_basis_weekly(repo: str, cache: dict) -> Tuple[List[dict], str]:
    p = _csv_path(repo, "bot2", "cost_basis_weekly.csv")
    if not os.path.exists(p):
        rows = _read_csv(_csv_path(repo, "bot2", "cost_basis_weekly_seed.csv"))
        write_csv(p, CB_COLS, [[r.get(c, "") for c in CB_COLS] for r in rows])
    rows = _read_csv(p)
    mode = "canonical weekly CSV"
    try:
        px, _ = _yahoo(cache, "BTC-USD")
        etf = _etf_cost_basis(cache)
        last = rows[-1]["date"]
        end = _last_wednesday()
        d = dt.date.fromisoformat(last) + dt.timedelta(days=7)
        ks = None
        while d.isoformat() <= end:
            ds = d.isoformat()
            e = etf.get(ds) or etf.get(_shift(ds, days=-1))
            price = px.get(ds)
            if e is None or price is None or max(etf) < ds:
                break
            new = dict(rows[-1])
            new.update({"date": ds, "btc_close_usd": _f(price, 2),
                        "etf_all_btc": _f(e[0], 0), "etf_all_cost_basis": _f(e[1], 0),
                        "ibit_btc": _f(e[2], 0), "ibit_cost_basis": _f(e[3], 0)})
            if ks is None:
                try:
                    ks = strategy_8ks(cache, d - dt.timedelta(days=21))
                except Exception:
                    ks = []
            k = [x for x in ks if x[0].isoformat() <= ds]
            if k:
                new["strategy_btc"] = _f(k[-1][2], 0)
                new["strategy_cost_basis"] = _f(k[-1][3], 0)
            rows.append(new)
            d += dt.timedelta(days=7)
        mode = ("canonical weekly CSV history + live Yahoo BTC-USD, Farside per-fund flows (ETF/IBIT cost basis), "
                "Strategy 8-Ks; other company groups carried from the last canonical week")
    except Exception as exc:
        print(f"WARN cost basis: live refresh skipped: {exc}", file=sys.stderr)
    write_csv(p, CB_COLS, [[r.get(c, "") for c in CB_COLS] for r in rows])
    return rows, mode


def _col(rows: List[dict], key: str) -> List[Optional[float]]:
    return [_num(r.get(key)) for r in rows]


def run_bot2_1285597519(repo: str, cache: dict) -> dict:
    book, gid = "bot2", 1285597519
    rows, mode = _cost_basis_weekly(repo, cache)
    dates = [r["date"] for r in rows]
    etf, px, pub = _col(rows, "etf_all_cost_basis"), _col(rows, "btc_close_usd"), _col(rows, "public_all_cost_basis")
    write_csv(_csv_path(repo, book, f"{gid}.csv"), ["date", "us_spot_etfs_cost_basis", "btc_price", "public_companies_cost_basis"],
              [[d, _f(a, 0), _f(b, 0), _f(c, 0)] for d, a, b, c in zip(dates, etf, px, pub)])
    png = _full_png(repo, book, gid)
    render_chart(png, "Aggregate cost basis: US spot ETFs vs. public companies", "USD per BTC",
                 [_S("US spot ETFs (all)", dates, etf, "#4285F4", lambda v: f"ETFs ${v / 1000:,.1f}K"),
                  _S("BTC price", dates, px, "#EA4335", lambda v: f"BTC ${v / 1000:,.1f}K"),
                  _S("Public companies (all)", dates, pub, "#E0A100", lambda v: f"Cos ${v / 1000:,.1f}K")],
                 f"Source: Farside Investors (ETF flows), Yahoo Finance (BTC-USD), CoinGecko / company filings, through {dates[-1]}",
                 left_fmt=lambda v: f"{v:,.0f}", left_lim=(0.0, None))
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [_r(etf, 0), _r(px, 0), _r(pub, 0)],
                 "Farside Investors, Yahoo Finance BTC-USD, CoinGecko public treasuries · native Python pipeline")
    last = len(dates) - 1
    return {"key": f"{book}/{gid}", "tab": "12 ETF vs company BTC cost basis", "latest": dates[-1],
            "val": f"ETFs ${etf[last]:,.0f} / BTC ${px[last]:,.0f} / companies ${pub[last]:,.0f}", "rows": len(dates), "mode": mode}


def run_bot2_1078237833(repo: str, cache: dict) -> dict:
    book, gid = "bot2", 1078237833
    rows, mode = _cost_basis_weekly(repo, cache)
    dates = [r["date"] for r in rows]
    etf, px, pub = _col(rows, "etf_all_cost_basis"), _col(rows, "btc_close_usd"), _col(rows, "public_all_cost_basis")
    mstr, ibit = _col(rows, "strategy_cost_basis"), _col(rows, "ibit_cost_basis")
    tre, mine = _col(rows, "treasury_cost_basis"), _col(rows, "miners_cost_basis")
    write_csv(_csv_path(repo, book, f"{gid}.csv"),
              ["date", "us_spot_etfs_cost_basis", "btc_price", "public_companies_cost_basis", "strategy_cost_basis",
               "ibit_cost_basis", "treasury_companies_cost_basis", "public_miners_cost_basis"],
              [[d] + [_f(v, 0) for v in vals] for d, *vals in zip(dates, etf, px, pub, mstr, ibit, tre, mine)])
    k = lambda name: (lambda v: f"{name} ${v / 1000:,.1f}K")
    render_chart(_full_png(repo, book, gid), "Average acquisition cost: spot ETFs vs. companies", "USD per BTC",
                 [_S("US spot ETFs (all)", dates, etf, "#4285F4", k("ETFs")),
                  _S("BTC price", dates, px, "#EA4335", k("BTC")),
                  _S("Public companies (all)", dates, pub, "#E0A100", k("Cos")),
                  _S("Strategy (MSTR)", dates, mstr, "#34A853", k("MSTR")),
                  _S("iShares IBIT", dates, ibit, "#FF6D01", k("IBIT"))],
                 f"Source: Farside Investors (ETF flows), Yahoo Finance (BTC-USD), Strategy 8-Ks, CoinGecko, through {dates[-1]}",
                 left_fmt=lambda v: f"{v:,.0f}", left_lim=(0.0, None))
    render_chart(_full_png(repo, book, gid, 2), "Average acquisition cost: treasury companies vs. miners", "USD per BTC",
                 [_S("Treasury companies", dates, tre, "#4285F4", k("Treasury")),
                  _S("BTC price", dates, px, "#EA4335", k("BTC")),
                  _S("Public companies (all)", dates, pub, "#E0A100", k("Cos")),
                  _S("Public miners", dates, mine, "#34A853", k("Miners"))],
                 f"Source: CoinGecko public treasuries, bitcointreasuries.net groups, Yahoo Finance (BTC-USD), through {dates[-1]}",
                 left_fmt=lambda v: f"{v:,.0f}", left_lim=(0.0, None))
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [_r(etf, 0), _r(px, 0), _r(pub, 0), _r(mstr, 0), _r(ibit, 0)],
                 "Farside Investors, Yahoo Finance BTC-USD, Strategy 8-Ks, CoinGecko public treasuries · native Python pipeline", n=1)
    _update_json(repo, book, gid, dates, [_r(tre, 0), _r(px, 0), _r(pub, 0), _r(mine, 0)],
                 "CoinGecko public treasuries, bitcointreasuries.net, Yahoo Finance BTC-USD · native Python pipeline", n=2)
    i = len(dates) - 1
    return {"key": f"{book}/{gid}", "tab": "13 BTC cost basis by holder", "latest": dates[-1],
            "val": f"ETFs ${etf[i]:,.0f} / MSTR ${mstr[i]:,.0f} / IBIT ${ibit[i]:,.0f} / treasury ${tre[i]:,.0f} / miners ${mine[i]:,.0f}",
            "rows": len(dates), "mode": mode + "; 2 charts"}


# ---------------------------------------------------------------------------
# bot2/40739930 — 34 SF robotaxi fares table (table PNG)
# ---------------------------------------------------------------------------
def _render_table(out_png: str, title_lines: List[str], headers: List[str], rows: List[List[str]],
                  source_lines: List[str], col_align: List[str], col_widths: List[float]) -> None:
    n_rows, n_cols = len(rows), len(headers)
    s = sum(col_widths)
    col_widths = [w / s for w in col_widths]
    fig_w = 13.5
    row_h = 0.62
    hdr_h = 1.05
    table_h = n_rows * row_h + hdr_h
    title_h = 0.62 * len(title_lines)
    top_pad = title_h + 0.55
    bot_pad = 0.42 * len(source_lines) + 0.55
    fig_h = table_h + top_pad + bot_pad
    fig = plt.figure(figsize=(fig_w, fig_h), dpi=130)
    fig.patch.set_facecolor("white")
    mx = 0.05
    ax = fig.add_axes([mx, bot_pad / fig_h, 1 - 2 * mx, table_h / fig_h])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, table_h)
    ax.axis("off")
    y = (bot_pad + table_h + 0.28) / fig_h
    for line in reversed(title_lines):
        fig.text(mx, y, line, fontsize=21, fontweight="bold", color="#111111", ha="left", va="bottom")
        y += 0.62 / fig_h
    y = (bot_pad - 0.18) / fig_h
    for line in source_lines:
        fig.text(mx, y, line, fontsize=15, color="#666666", ha="left", va="top")
        y -= 0.40 / fig_h
    ax.add_patch(plt.Rectangle((0, n_rows * row_h), 1.0, hdr_h, facecolor="#4C1D95", edgecolor="none"))
    x = 0.0
    for j, h in enumerate(headers):
        w = col_widths[j]
        al = col_align[j]
        tx = x + (0.012 if al == "left" else (w - 0.012 if al == "right" else w / 2))
        ax.text(tx, n_rows * row_h + hdr_h / 2, h, fontsize=17, fontweight="bold", color="white",
                ha=al, va="center", linespacing=1.1)
        x += w
    for i, r in enumerate(rows):
        yb = (n_rows - 1 - i) * row_h
        ax.add_patch(plt.Rectangle((0, yb), 1.0, row_h, facecolor="#FFFFFF" if i % 2 == 0 else "#F3F0FA", edgecolor="none"))
        x = 0.0
        for j in range(n_cols):
            w = col_widths[j]
            al = col_align[j]
            tx = x + (0.012 if al == "left" else (w - 0.012 if al == "right" else w / 2))
            ax.text(tx, yb + row_h / 2, str(r[j]), fontsize=17, color="#111111", ha=al, va="center")
            if j:
                ax.plot([x, x], [yb, yb + row_h], color="#E5E7EB", linewidth=0.8)
            x += w
        ax.plot([0, 1], [yb, yb], color="#E5E7EB", linewidth=0.8)
    ax.add_patch(plt.Rectangle((0, 0), 1.0, table_h, fill=False, edgecolor="#CBD5E1", linewidth=1.0))
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    fig.savefig(out_png, dpi=130, facecolor="white")
    plt.close(fig)


def run_bot2_40739930(repo: str, cache: dict) -> dict:
    book, gid = "bot2", 40739930
    rows = _read_csv(_csv_path(repo, book, f"{gid}.csv"))
    asof = "Nov 30 2026"
    austin = next(r for r in rows if r["city"] == "Austin")
    sf = next(r for r in rows if r["city"].startswith("San Francisco"))
    title = [f"Tesla Robotaxi median fares by city: Austin ${float(austin['median_fare_usd']):.2f} a",
             f"ride vs San Francisco ${float(sf['median_fare_usd']):.2f} (Robotaxi Tracker, last 90",
             f"days to {asof})"]
    body = [[r["city"], f"${float(r['median_fare_usd']):.2f}", f"${float(r['price_per_mile_usd']):.2f}",
             f"{float(r['avg_trip_mi']):.1f} mi", f"{int(r['rides']):,}"] for r in rows]
    src = [f"Source: Robotaxi Tracker, https://robotaxitracker.com/pricing, as of {asof}, last 90 days, rider receipts.",
           "Fares are what riders were charged, tax included; figures are medians. San Francisco still has a safety driver",
           "(Tracker lists Bay Area). Orlando and Miami omitted (11 and 16 Tesla rides)."]
    _render_table(_full_png(repo, book, gid), title, ["City", "Median\nfare", "Price per\nmile", "Avg trip", "Rides"],
                  body, src, ["left", "right", "right", "right", "right"], [2.6, 1.1, 1.1, 1.0, 1.0])
    _thumb(repo, book, gid)
    return {"key": f"{book}/{gid}", "tab": "34 SF robotaxi fares table", "latest": "2026-11-30",
            "val": f"Austin ${float(austin['median_fare_usd']):.2f} / SF ${float(sf['median_fare_usd']):.2f}",
            "rows": len(rows), "mode": "canonical CSV -> centered table PNG (table tab, no interactive JSON)"}


# ---------------------------------------------------------------------------
# Column charts (YTD bars, grouped weekly flows)
# ---------------------------------------------------------------------------
def _ytd_bars(out_png: str, title: str, labels: List[str], vals: List[float], colors: List[str],
              y_title: str, source: str, pct_axis: bool, label_fmt) -> None:
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    xs = list(range(len(labels)))
    bars = ax.bar(xs, vals, color=colors, width=0.66, zorder=3)
    lo, hi = min(vals + [0.0]), max(vals + [0.0])
    rng = (hi - lo) or 1.0
    ax.set_ylim(lo - rng * 0.14 if lo < 0 else 0.0, hi + rng * 0.14 if hi > 0 else rng * 0.05)
    ax.axhline(0, color="#6B7280", linewidth=1.1, zorder=2)
    for b, v in zip(bars, vals):
        off = rng * 0.02
        ax.text(b.get_x() + b.get_width() / 2, v + (off if v >= 0 else -off), label_fmt(v),
                ha="center", va="bottom" if v >= 0 else "top", fontsize=15, fontweight="bold",
                color="#111827")
    ax.set_xticks(xs)
    ax.set_xticklabels(labels, fontsize=15, color="#374151",
                       rotation=0 if len(labels) <= 6 else 20, ha="center" if len(labels) <= 6 else "right")
    ax.set_ylabel(y_title, fontsize=16, color="#374151", labelpad=12)
    if pct_axis:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v * 100:.0f}%"))
    else:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.tick_params(axis="y", labelsize=15, colors="#374151", length=0, pad=6)
    ax.tick_params(axis="x", length=0, pad=6)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.spines["bottom"].set_color("#9CA3AF")
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.set_axisbelow(True)
    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    size = 21
    for t in (21, 20, 19, 18, 17, 16, 15):
        size = t
        tt = ax.set_title(title, loc="left", fontsize=t, fontweight="bold", color="#111827", pad=20)
        if tt.get_window_extent(rend).x1 <= fig.bbox.width * 0.985:
            break
    ax.set_title(title, loc="left", fontsize=size, fontweight="bold", color="#111827", pad=20, linespacing=1.15)
    fig.text(0.06, 0.025, source, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.10, right=0.97, top=0.84 if "\n" in title else 0.88, bottom=0.17)
    fig.savefig(out_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


def _ytd_returns(cache: dict, tickers: List[str], base_day: Optional[str] = None) -> Tuple[str, Dict[str, Tuple[float, float, float]]]:
    """Latest completed US session, and {ticker: (base close, latest close, ytd fraction)} using split-adjusted closes."""
    series = {t: _yahoo(cache, t)[0] for t in tickers}
    us = [t for t in tickers if not t.endswith(".HK")]
    latest = min(_last_completed_us_day(sorted(series[t])) for t in us)
    if base_day is None:
        # Use the latest completed US session so the chart keeps the finished
        # year's returns until trading in the new year has completed.
        base_day = f"{int(latest[:4]) - 1}-12-31"
    out = {}
    for t in tickers:
        s = series[t]
        b = s.get(base_day) or _asof(s, base_day, back=5)
        l = s.get(latest) or _asof(s, latest, back=7)
        out[t] = (b, l, l / b - 1.0)
    return latest, out


def _fmt_day(d: str) -> str:
    x = dt.date.fromisoformat(d)
    return f"{x.strftime('%b')} {x.day}"


def run_bot2_2117483213(repo: str, cache: dict) -> dict:
    book, gid = "bot2", 2117483213
    names = [("VinFast", "VFS"), ("Tesla", "TSLA"), ("Li Auto", "LI"), ("Rivian", "RIVN"), ("BYD (HK)", "1211.HK"),
             ("NIO", "NIO"), ("XPeng", "XPEV"), ("Lucid", "LCID"), ("Polestar", "PSNY")]
    latest, ytd = _ytd_returns(cache, [t for _, t in names])
    year = int(latest[:4])
    rows = sorted([(n, t, *ytd[t]) for n, t in names], key=lambda r: -r[4])
    write_csv(_csv_path(repo, book, f"{gid}.csv"), ["company", "ticker", f"close_{year - 1}_12_31", f"close_{latest}", "ytd_return"],
              [[n, t, _f(b, 4), _f(l, 4), _f(v, 4)] for n, t, b, l, v in rows])
    best = rows[0]
    def pc(v):
        return f"−{abs(v) * 100:.0f}%" if v < 0 else f"+{v * 100:.0f}%"
    by = {n: v for n, t, b, l, v in rows}
    lead = f"Every EV stock is down in {year}" if all(v < 0 for v in by.values()) else f"EV stocks in {year}"
    title = (f"{lead}: {best[0]} {pc(best[4])} is {'the best' if best[4] < 0 else 'the leader'}; "
             f"XPeng {pc(by['XPeng'])}, Lucid {pc(by['Lucid'])}, Polestar {pc(by['Polestar'])} (to {_fmt_day(latest)})")
    vals = [v * 100 for *_, v in rows]
    png_title = title
    if "; XPeng" in title:
        png_title = title.replace("; XPeng", "\nXPeng", 1)
    _ytd_bars(_full_png(repo, book, gid), png_title, [r[0] for r in rows], vals,
              ["#F7931A"] * len(rows), f"Share price change, {year} YTD (%)",
              f"Source: Yahoo Finance daily closes, Dec 31 {year - 1} vs {_fmt_day(latest)} {year} (split-adjusted); BYD = 1211.HK. Price return only.",
              pct_axis=False, label_fmt=lambda v: f"{v:.1f}%")
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, [r[0] for r in rows], [[round(v, 1) for v in vals]],
                 "Yahoo Finance daily closes · native Python pipeline", title=title)
    jp = _json_path(repo, book, gid)
    with open(jp, encoding="utf-8") as f:
        doc = json.load(f)
    label = f"Share price change, {year} YTD (%)"
    doc["series"][0]["name"] = label
    doc["y"][0]["title"] = label
    with open(jp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write('\n')
    return {"key": f"{book}/{gid}", "tab": "49 EV stocks 2026 YTD", "latest": latest,
            "val": "; ".join(f"{n} {v * 100:.1f}%" for n, t, b, l, v in (rows[0], rows[-1])), "rows": len(rows),
            "mode": "live Yahoo Finance"}


def run_bot2_35106055(repo: str, cache: dict) -> dict:
    book, gid = "bot2", 35106055
    names = [("Nebius", "NBIS"), ("TeraWulf", "WULF"), ("CoreWeave", "CRWV"), ("Cipher Mining", "CIFR"),
             ("Applied Digital", "APLD"), ("IREN", "IREN")]
    latest, ytd = _ytd_returns(cache, [t for _, t in names])
    year = int(latest[:4])
    rows = sorted([(n, t, *ytd[t]) for n, t in names], key=lambda r: -r[4])
    write_csv(_csv_path(repo, book, f"{gid}.csv"), ["company", "ticker", f"close_{year - 1}_12_31", f"close_{latest}", "ytd_return"],
              [[n, t, _f(b, 4), _f(l, 4), _f(v, 4)] for n, t, b, l, v in rows])
    vals = [v for *_, v in rows]
    _ytd_bars(_full_png(repo, book, gid), f"Neocloud Stocks: {year} Return YTD", [r[0] for r in rows], vals,
              ["#22C55E" if v >= 0 else "#EF4444" for v in vals], f"{year} YTD return",
              f"Source: Yahoo Finance daily closes, Dec 31 {year - 1} vs {_fmt_day(latest)} {year}. YTD = close ÷ Dec 31 {year - 1} close − 1.",
              pct_axis=True, label_fmt=lambda v: f"{v * 100:+.1f}%")
    _thumb(repo, book, gid)
    pos = [round(v, 4) if v >= 0 else None for v in vals]
    neg = [round(v, 4) if v < 0 else None for v in vals]
    _update_json(repo, book, gid, [r[0] for r in rows], [pos, neg],
                 "Yahoo Finance daily closes · native Python pipeline", title=f"Neocloud Stocks: {year} Return YTD")
    return {"key": f"{book}/{gid}", "tab": "83 Neocloud stocks 2026 return YTD", "latest": latest,
            "val": "; ".join(f"{n} {v * 100:+.1f}%" for n, t, b, l, v in rows), "rows": len(rows),
            "mode": "live Yahoo Finance"}


# ---------------------------------------------------------------------------
# bot2/1397281632 — 63 BTC 200-week ratio
# ---------------------------------------------------------------------------
def run_bot2_1397281632(repo: str, cache: dict) -> dict:
    book, gid = "bot2", 1397281632
    d = _get_json(cache, "cm_btc_price_2010",
                  "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?"
                  "assets=btc&metrics=PriceUSD&frequency=1d&page_size=10000&start_time=2010-01-01")
    px = {row["time"][:10]: float(row["PriceUSD"]) for row in d["data"] if row.get("PriceUSD")}
    days = sorted(px)
    idx = {x: i for i, x in enumerate(days)}
    dates, ratio, price, sma = [], [], [], []
    for x in days:
        if x < "2014-05-17":
            continue
        i = idx[x]
        if i < 1399:
            continue
        window = [px[y] for y in days[i - 1399:i + 1]]
        if len(window) < 1400:
            continue
        m = sum(window) / 1400
        dates.append(x); price.append(px[x]); sma.append(m); ratio.append(px[x] / m)
    write_csv(_csv_path(repo, book, f"{gid}.csv"), ["date", "btc_price_usd", "avg_200w_usd", "ratio"],
              [[a, _f(b, 2), _f(c, 2), _f(e, 4)] for a, b, c, e in zip(dates, price, sma, ratio)])
    from native_charts.btc_200w_ratio import render_btc_200w_ratio

    render_btc_200w_ratio(_full_png(repo, book, gid), dates, ratio)
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [_r(ratio, 4)], "Coin Metrics PriceUSD · native Python pipeline")
    return {"key": f"{book}/{gid}", "tab": "63 BTC 200-week ratio", "latest": dates[-1],
            "val": f"{ratio[-1]:.4f} (BTC ${price[-1]:,.0f} / 200W ${sma[-1]:,.0f})", "rows": len(dates),
            "mode": "live Coin Metrics community API"}


# ---------------------------------------------------------------------------
# bot2/1254733482 — 66 SATA 30d avg volume
# ---------------------------------------------------------------------------
def run_bot2_1254733482(repo: str, cache: dict) -> dict:
    book, gid = "bot2", 1254733482
    rows = _yahoo_ohlcv(cache, "SATA")
    last_done = _last_completed_us_day([r[0] for r in rows])
    rows = [r for r in rows if r[0] <= last_done]
    dates = [r[0] for r in rows]
    vol = [r[4] for r in rows]
    avg = [None if i < 29 else round(sum(vol[i - 29:i + 1]) / 30.0) for i in range(len(rows))]
    write_csv(_csv_path(repo, book, f"{gid}.csv"), ["date", "close", "volume", "avg_30d_volume"],
              [[r[0], _f(r[1], 4), _f(r[4], 0), "" if a is None else a] for r, a in zip(rows, avg)])
    render_chart(_full_png(repo, book, gid), "SATA: 30-day average daily volume", "Shares",
                 [_S("SATA 30-day avg volume", dates, avg, "#F7931A", lambda v: f"{v:,.0f}")],
                 f"Source: Yahoo Finance (Nasdaq: SATA) daily share volume, through {dates[-1]}",
                 left_fmt=lambda v: f"{v:,.0f}", left_lim=(0.0, None))
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [avg], "Yahoo Finance (Nasdaq: SATA) · native Python pipeline")
    return {"key": f"{book}/{gid}", "tab": "66 SATA 30d avg volume", "latest": dates[-1],
            "val": f"{avg[-1]:,.0f} shares", "rows": len(dates), "mode": "live Yahoo Finance"}


# ---------------------------------------------------------------------------
# bot2/645072508 — 69 Mark MSTR red dot tracker
# ---------------------------------------------------------------------------
def run_bot2_645072508(repo: str, cache: dict) -> dict:
    book, gid = "bot2", 645072508
    buys = [(r["buy_date"], float(r["quantity"]), float(r["price_usd"])) for r in _read_csv(_csv_path(repo, book, f"{gid}_buys.csv"))]
    close, _ = _yahoo(cache, "MSTR")
    last_done = _last_completed_us_day(sorted(close))
    dates = [d for d in sorted(close) if "2024-06-03" <= d <= last_done]
    px = [close[d] for d in dates]
    buy_px: List[Optional[float]] = []
    avg: List[Optional[float]] = []
    for d in dates:
        b = [x for x in buys if x[0] == d]
        buy_px.append(b[-1][2] if b else None)
        done = [x for x in buys if x[0] <= d]
        q = sum(x[1] for x in done)
        avg.append(round(sum(x[1] * x[2] for x in done) / q, 2) if q else None)
    write_csv(_csv_path(repo, book, f"{gid}.csv"), ["date", "mstr_close", "mark_buy_price", "running_avg_cost"],
              [[d, _f(p, 2), "" if b is None else _f(b, 2), "" if a is None else _f(a, 2)] for d, p, b, a in zip(dates, px, buy_px, avg)])
    png = _full_png(repo, book, gid)
    render_chart(png, "Mark's Red Dot Tracker: MSTR", "MSTR price ($)",
                 [_S("MSTR close ($)", dates, px, "#3A3A3A", lambda v: f"MSTR ${v:,.2f}"),
                  _S("Running avg cost ($)", dates, avg, "#F7931A", lambda v: f"Avg ${v:,.2f}")],
                 f"Source: Yahoo Finance (MSTR, split-adjusted); red dots = Mark's buys ({len(buys)} buys), through {dates[-1]}",
                 left_fmt=lambda v: f"{v:,.0f}", left_lim=(0.0, None))
    # add red dots on top of the rendered chart
    from PIL import Image  # noqa: F401  (render_chart saved the PNG; redraw with dots instead)
    _render_red_dots(png, dates, px, avg, buys, dates[-1])
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [_r(px, 2), _r(buy_px, 2), _r(avg, 2)],
                 "Yahoo Finance MSTR; Mark's buy list · native Python pipeline")
    q = sum(x[1] for x in buys)
    return {"key": f"{book}/{gid}", "tab": "69 Mark MSTR red dot tracker", "latest": dates[-1],
            "val": f"MSTR ${px[-1]:,.2f} / running avg ${avg[-1]:,.2f} / {q:.0f} shares", "rows": len(dates),
            "mode": "canonical buys CSV + live Yahoo MSTR"}


def _render_red_dots(png: str, dates, px, avg, buys, last) -> None:
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    xs = [dt.datetime.strptime(d, "%Y-%m-%d") for d in dates]
    ax.plot(xs, px, color="#3A3A3A", linewidth=1.8, label="MSTR close ($)", zorder=3)
    ax.plot(xs, [float("nan") if a is None else a for a in avg], color="#F7931A", linewidth=2.4,
            label="Running avg cost ($)", zorder=3)
    bx = [dt.datetime.strptime(b[0], "%Y-%m-%d") for b in buys]
    ax.scatter(bx, [b[2] for b in buys], color="#E11D48", s=70, zorder=4, label="Mark buy price ($)")
    ax.set_ylim(0, max(px) * 1.08)
    pts = [[xs[-1], px[-1], f"MSTR ${px[-1]:,.2f}", "#3A3A3A"], [xs[-1], avg[-1], f"Avg ${avg[-1]:,.2f}", "#D97706"]]
    span = (xs[-1] - xs[0]).days
    ax.set_xlim(xs[0] - dt.timedelta(days=int(span * 0.02)), xs[-1] + dt.timedelta(days=int(span * 0.16)))
    from native_charts.wave2_batch1 import _date_axis, _end_labels
    _date_axis(ax, dates)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.spines["bottom"].set_color("#9CA3AF")
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.set_axisbelow(True)
    ax.set_title("Mark's Red Dot Tracker: MSTR", loc="left", fontsize=21, fontweight="bold", color="#111827", pad=22)
    ax.set_ylabel("MSTR price ($)", fontsize=16, color="#374151", labelpad=14)
    ax.tick_params(axis="both", labelsize=15, colors="#374151", length=0, pad=8)
    _end_labels(ax, pts)
    ax.legend(loc="upper right", frameon=False, fontsize=15, ncol=3)
    fig.text(0.06, 0.03, f"Source: Yahoo Finance (MSTR, split-adjusted); red dots = Mark's buys ({len(buys)} buys), through {last}",
             fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.09, right=0.96, top=0.88, bottom=0.15)
    fig.savefig(png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


# ---------------------------------------------------------------------------
# bot2/63526413 — 71 BTC vs Gold ETF flows
# ---------------------------------------------------------------------------
def _spdr_archive(cache: dict, product: str) -> Dict[str, Tuple[float, float, float]]:
    key = "spdr_" + product
    if key in cache:
        return cache[key]
    import openpyxl
    raw = _curl(f"https://api.spdrgoldshares.com/api/v1/historical-archive?product={product}&exchange=NYSE",
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36", binary=True)
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    out: Dict[str, Tuple[float, float, float]] = {}
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        hi = next((i for i, r in enumerate(rows) if r and r[0] == "Date"), None)
        if hi is None:
            continue
        ix = {h: j for j, h in enumerate(rows[hi])}
        for r in rows[hi + 1:]:
            try:
                d = dt.datetime.strptime(str(r[0]), "%d-%b-%Y").date().isoformat()
                out[d] = (float(r[ix["Total Ounces of Gold in the Trust"]]), float(r[ix["NAV/Share at 10:30am NYT"]]),
                          float(r[ix["Ounces of Gold per Share"]]))
            except Exception:
                continue
    cache[key] = out
    return out


def _gold_weekly(cache: dict) -> Dict[str, float]:
    """Weekly (Friday) GLD + GLDM net flow, $bn: daily change in ounces in trust x (NAV/share / oz per share)."""
    daily: Dict[str, float] = {}
    lasts = []
    for product in ("gld", "gldm"):
        D = _spdr_archive(cache, product)
        ks = sorted(D)
        lasts.append(ks[-1])
        for a, b in zip(ks, ks[1:]):
            daily[b] = daily.get(b, 0.0) + (D[b][0] - D[a][0]) * (D[b][1] / D[b][2])
    wk: Dict[str, float] = {}
    for d, v in daily.items():
        x = dt.date.fromisoformat(d)
        fri = (x + dt.timedelta(days=(4 - x.weekday()) % 7)).isoformat()
        wk[fri] = wk.get(fri, 0.0) + v
    cache["gold_last"] = min(lasts)
    return wk


def _btc_etf_weekly(cache: dict) -> Dict[str, float]:
    from native_charts.wave1_batch3 import _get_farside_daily
    rows = _get_farside_daily(cache)
    wk: Dict[str, float] = {}
    for d, v in rows:
        x = dt.date.fromisoformat(d)
        fri = (x + dt.timedelta(days=(4 - x.weekday()) % 7)).isoformat()
        wk[fri] = wk.get(fri, 0.0) + v
    cache["farside_last"] = rows[-1][0]
    return wk


def run_bot2_63526413(repo: str, cache: dict) -> dict:
    book, gid = "bot2", 63526413
    p = _csv_path(repo, book, f"{gid}.csv")
    gold_seed = {r["week_ending_friday"]: float(r["gold_etfs_usd_bn"]) for r in _read_csv(_csv_path(repo, book, f"{gid}_gold_seed.csv"))}
    btc = _btc_etf_weekly(cache)
    try:
        gold_live = _gold_weekly(cache)
    except Exception as exc:
        print(f"WARN {book}/{gid}: SPDR gold fetch failed: {exc}", file=sys.stderr)
        gold_live = {}
    fridays = []
    d = dt.date(2026, 7, 3)
    last_fri = dt.date.fromisoformat(_last_friday())
    while d <= last_fri:
        fridays.append(d.isoformat())
        d += dt.timedelta(days=7)
    rows = []
    for fri in fridays:
        if fri not in btc or cache.get("farside_last", "") < fri:
            continue
        if fri in gold_seed:
            g = gold_seed[fri]
        elif fri in gold_live and cache.get("gold_last", "") >= fri:
            g = round(gold_live[fri] / 1e9, 3)
        else:
            continue
        rows.append((fri, round(btc[fri] / 1000.0, 3), g))
    if os.path.exists(p):  # keep previously appended weeks that sources no longer cover
        old = {r["week_ending_friday"]: r for r in _read_csv(p)}
        have = {r[0] for r in rows}
        for k, r in old.items():
            if k not in have:
                rows.append((k, float(r["btc_etfs_usd_bn"]), float(r["gold_etfs_usd_bn"])))
        rows.sort()
    write_csv(p, ["week_ending_friday", "btc_etfs_usd_bn", "gold_etfs_usd_bn"], rows)
    labels = [_fmt_day(r[0]) for r in rows]
    bv = [r[1] for r in rows]
    gv = [r[2] for r in rows]
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    xs = list(range(len(rows)))
    w = 0.4
    ax.bar([x - w / 2 for x in xs], bv, width=w, color="#F7931A", label="BTC ETFs ($B)", zorder=3)
    ax.bar([x + w / 2 for x in xs], gv, width=w, color="#8B5CF6", label="Gold ETFs ($B)", zorder=3)
    ax.axhline(0, color="#6B7280", linewidth=1.1, zorder=2)
    lo, hi = min(bv + gv + [0]), max(bv + gv + [0])
    rng = (hi - lo) or 1
    ax.set_ylim(lo - rng * 0.08, hi + rng * 0.16)
    ax.set_xticks(xs)
    ax.set_xticklabels(labels, fontsize=15, rotation=45, ha="right", color="#374151")
    ax.set_ylabel("Weekly net flow ($B)", fontsize=16, color="#374151", labelpad=12)
    ax.tick_params(axis="y", labelsize=15, colors="#374151", length=0)
    ax.tick_params(axis="x", length=0)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.spines["bottom"].set_color("#9CA3AF")
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.set_axisbelow(True)
    ax.set_title("BTC vs Gold ETF Weekly Net Flows", loc="left", fontsize=21, fontweight="bold", color="#111827", pad=20)
    ax.legend(loc="upper left", frameon=False, fontsize=15, ncol=2)
    fig.text(0.06, 0.02, f"Source: Farside Investors (BTC ETFs); SPDR Gold Shares archives (GLD + GLDM); weeks end Friday, through {_fmt_day(rows[-1][0])}",
             fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.09, right=0.97, top=0.88, bottom=0.2)
    fig.savefig(_full_png(repo, book, gid), dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, labels, [bv, gv], "Farside Investors; SPDR Gold Shares (GLD, GLDM) · native Python pipeline")
    return {"key": f"{book}/{gid}", "tab": "71 BTC vs Gold ETF flows", "latest": rows[-1][0],
            "val": f"BTC ETFs {bv[-1]:+.3f} $B / Gold ETFs {gv[-1]:+.3f} $B", "rows": len(rows),
            "mode": "live Farside + SPDR GLD/GLDM archives (gold history through Dec 18 from canonical seed)"}


# ---------------------------------------------------------------------------
# bot2/536596317 — VIX vs S&P 500 Daily
# ---------------------------------------------------------------------------
def run_bot2_536596317(repo: str, cache: dict) -> dict:
    book, gid = "bot2", 536596317
    sp, _ = _yahoo(cache, "^GSPC")
    vx, _ = _yahoo(cache, "^VIX")
    last_done = _last_completed_us_day(sorted(sp))
    dates = [d for d in sorted(sp) if d >= "2016-10-28" and d <= last_done and d in vx]
    s = [round(sp[d], 2) for d in dates]
    v = [round(vx[d], 2) for d in dates]
    write_csv(_csv_path(repo, book, f"{gid}.csv"), ["date", "sp500_close", "vix_close"],
              [[d, _f(a, 2), _f(b, 2)] for d, a, b in zip(dates, s, v)])
    render_chart(_full_png(repo, book, gid), "VIX vs S&P 500 (10Y, daily)", "S&P 500",
                 [_S("S&P 500 Close", dates, s, "#4285F4", lambda v: f"{v:,.0f}")],
                 f"Source: Yahoo Finance (^GSPC, ^VIX daily closes), through {dates[-1]}",
                 right=[_S("VIX Close", dates, v, "#EA4335", lambda v: f"{v:.1f}")], y2_title="VIX",
                 left_fmt=lambda v: f"{v:,.0f}", right_fmt=lambda v: f"{v:.0f}",
                 left_lim=(0.0, None), right_lim=(0.0, None))
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [s, v], "Yahoo Finance ^GSPC, ^VIX · native Python pipeline")
    return {"key": f"{book}/{gid}", "tab": "VIX vs S&P 500 Daily", "latest": dates[-1],
            "val": f"S&P {s[-1]:,.2f} / VIX {v[-1]:.2f}", "rows": len(dates), "mode": "live Yahoo Finance"}


RUNNERS = [
    run_bot1_779854179,
    run_bot1_62435828,
    run_bot1_1948267700,
    run_bot2_1285597519,
    run_bot2_1078237833,
    run_bot2_40739930,
    run_bot2_2117483213,
    run_bot2_1397281632,
    run_bot2_1254733482,
    run_bot2_645072508,
    run_bot2_63526413,
    run_bot2_35106055,
    run_bot2_536596317,
]


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    cache: dict = {}
    return [fn(repo, cache) for fn in RUNNERS]


if __name__ == "__main__":
    print(json.dumps(run_all(REPO_DEFAULT), indent=2))
