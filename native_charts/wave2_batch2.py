#!/usr/bin/env python3
"""Wave 2 Batch 2 native Python chart generators: 15 bot1 weekly charts (Bot experiments).

Live public/primary APIs (no Google Sheets):
- FRED (IPv4 curl via pipeline.fetch_fred_csv): CBBTCUSD, VIXCLS, NASDAQCOM
- Yahoo Finance daily chart API: GC=F, BTC-USD, ETH-USD, SOL-USD, XRP-USD, LLY, NVO
- blockchain.com charts API: miners-revenue, hash-rate, n-transactions
- DefiLlama: stablecoincharts/all, stablecoincharts/{chain}, historicalChainTvl[/{chain}]
- Coin Metrics community API: CapMVRVCur, PriceUSD, CapMrktCurUSD (BTC); SplyCur, PriceUSD (ETH)
- mempool lightning statistics (mempool.emzy.de) for new Sundays; earlier Lightning history is
  kept as a canonical CSV in git (data/charts/bot1/1584116198.csv), seeded once from the
  existing interactive JSON because public mempool instances no longer serve pre-2024 history.

Each tab writes its canonical CSV to data/charts/bot1/<gid>.csv, a minimalist full PNG
(static/sheets/full/bot1/<gid>.png) + thumbnail, and refreshes the interactive JSON
(static/sheets/data/bot1/<gid>.json) keeping chartId / series names / colours.
"""
from __future__ import annotations

import calendar
import csv
import datetime as dt
import json
import math
import os
import subprocess
import sys
import time
import urllib.request
from typing import Dict, List, Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DEFAULT = os.path.dirname(SCRIPT_DIR)
if REPO_DEFAULT not in sys.path:
    sys.path.insert(0, REPO_DEFAULT)

from native_charts.pipeline import write_csv
from native_charts.wave2_batch1 import (
    _S, _asof, _finish, _fred, _last_friday, _paths, _pearson, _r, _realized_vol,
    _shift, _update_json, _weekly_dates, _yahoo, render_chart,
)

BOOK = "bot1"


# ---------------------------------------------------------------------------
# Fetch helpers
# ---------------------------------------------------------------------------
def _get_json(cache: dict, key: str, url: str):
    if key in cache:
        return cache[key]
    last_err: Optional[Exception] = None
    for attempt in range(3):
        try:
            r = subprocess.run(["curl", "-4", "-fsSL", "--max-time", "60", "-A", "Mozilla/5.0", url],
                               capture_output=True, check=True)
            cache[key] = json.loads(r.stdout)
            return cache[key]
        except Exception as exc:
            last_err = exc
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=60) as resp:
                    cache[key] = json.load(resp)
                return cache[key]
            except Exception as exc2:
                last_err = exc2
            time.sleep(2 + attempt * 3)
    raise RuntimeError(f"fetch failed for {url}: {last_err}")


def _utc_date(ts) -> str:
    return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).date().isoformat()


def _blockchain(cache: dict, chart: str) -> Dict[str, float]:
    d = _get_json(cache, "bc_" + chart,
                  f"https://api.blockchain.info/charts/{chart}?timespan=all&format=json&sampled=false")
    return {_utc_date(v["x"]): float(v["y"]) for v in d["values"]}


def _llama_stables(cache: dict, chain: str = "all") -> Dict[str, float]:
    d = _get_json(cache, "sc_" + chain, f"https://stablecoins.llama.fi/stablecoincharts/{chain}")
    out: Dict[str, float] = {}
    for v in d:
        x = (v.get("totalCirculatingUSD") or {}).get("peggedUSD")
        if x is None:
            x = (v.get("totalCirculating") or {}).get("peggedUSD")
        if x is not None:
            out[_utc_date(v["date"])] = float(x)
    return out


def _llama_tvl(cache: dict, chain: Optional[str] = None) -> Dict[str, float]:
    url = "https://api.llama.fi/v2/historicalChainTvl" + (f"/{chain}" if chain else "")
    d = _get_json(cache, "tvl_" + (chain or "all"), url)
    return {_utc_date(v["date"]): float(v["tvl"]) for v in d}


def _coinmetrics(cache: dict, asset: str, metrics: str) -> Dict[str, Dict[str, float]]:
    d = _get_json(cache, f"cm_{asset}_{metrics}",
                  "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?"
                  f"assets={asset}&metrics={metrics}&frequency=1d&page_size=10000&start_time=2014-01-01")
    out: Dict[str, Dict[str, float]] = {}
    for row in d["data"]:
        day = row["time"][:10]
        out[day] = {m: float(row[m]) for m in metrics.split(",") if row.get(m) not in (None, "")}
    return out


def _trailing_avg(series: Dict[str, float], d: str, n: int) -> Optional[float]:
    """Mean of the n daily values ending on day d (inclusive), as in the original tabs."""
    vals = [series.get(_shift(d, days=-k)) for k in range(n)]
    vals = [v for v in vals if v is not None]
    if len(vals) < n - 1:
        return None
    return sum(vals) / len(vals)


def _calendar_month_ends(start: str, end_friday: str) -> List[str]:
    """Calendar month-end dates (weekends kept, as on the DefiLlama tabs) through the last
    completed month, plus end_friday ('latest week running')."""
    out: List[str] = []
    s = dt.date.fromisoformat(start)
    d = s
    ef = dt.date.fromisoformat(end_friday)
    while True:
        last = dt.date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])
        if last >= ef:
            break
        if last >= s:
            out.append(last.isoformat())
        d = last + dt.timedelta(days=1)
    if not out or out[-1] != end_friday:
        out.append(end_friday)
    return out


def _append_latest(dates: List[str], latest: str) -> List[str]:
    """Append the latest available day when the source has data after the last Friday sample."""
    if latest > dates[-1]:
        return dates + [latest]
    return dates


def _weekly_plus_latest(start: str, latest: str) -> List[str]:
    lf = _last_friday()
    if lf <= latest:
        return _weekly_dates(start, lf)
    end = dt.date.fromisoformat(latest)
    while end.weekday() != 4:
        end -= dt.timedelta(days=1)
    return _append_latest(_weekly_dates(start, end.isoformat()), latest)


def _kfmt(v: float) -> str:
    return f"{v/1000:,.0f}k" if abs(v) >= 1000 else f"{v:,.0f}"


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
def run_bot1_1546024641(repo: str, cache: dict) -> dict:
    """01 BTC vol vs VIX (FRED CBBTCUSD 30d realized vol, VIXCLS; weekly)."""
    gid = 1546024641
    btc = _fred(cache, "CBBTCUSD"); vix = _fred(cache, "VIXCLS")
    dates = _weekly_dates("2019-07-05", _last_friday(), holiday_series=vix)
    vb = [_realized_vol(btc, d, 30) for d in dates]
    vx = [_asof(vix, d) for d in dates]
    keep = [i for i in range(len(dates)) if vb[i] is not None and vx[i] is not None]
    dates = [dates[i] for i in keep]; vb = [vb[i] for i in keep]; vx = [vx[i] for i in keep]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "btc_30d_realized_vol_pct", "vix"],
              [[d, f"{a:.2f}", f"{b:.2f}"] for d, a, b in zip(dates, vb, vx)])
    render_chart(png, "Bitcoin is ~2.4x as volatile as stocks (BTC 30-day realized vol vs VIX)",
                 "BTC 30d realized vol (% ann.) / VIX",
                 [_S("BTC 30d realized vol (% ann.)", dates, vb, "#2563EB", lambda v: f"BTC {v:.0f}%"),
                  _S("VIX", dates, vx, "#DC2626", lambda v: f"VIX {v:.0f}")],
                 f"Source: FRED (CBBTCUSD 30-day realized volatility, VIXCLS), through {dates[-1]}",
                 left_fmt=lambda v: f"{v:.0f}", left_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(vb, 2), _r(vx, 2)], "FRED CBBTCUSD, VIXCLS · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "01 BTC vol vs VIX", "latest": dates[-1],
            "val": f"BTC vol {vb[-1]:.1f}% / VIX {vx[-1]:.1f}", "rows": len(dates), "mode": "live FRED"}


def run_bot1_1902100886(repo: str, cache: dict) -> dict:
    """21 BTC in gold (monthly average FRED CBBTCUSD / monthly average Yahoo GC=F)."""
    gid = 1902100886
    btc = _fred(cache, "CBBTCUSD"); gold, _ = _yahoo(cache, "GC=F")
    today = dt.date.today()
    last_full = dt.date(today.year, today.month, 1) - dt.timedelta(days=1)
    dates: List[str] = []
    y, m = 2015, 1
    while (y, m) <= (last_full.year, last_full.month):
        dates.append(dt.date(y, m, 1).isoformat())
        m += 1
        if m == 13:
            y, m = y + 1, 1
    bm, gm, vals = [], [], []
    for d in dates:
        bs = [v for k, v in btc.items() if k[:7] == d[:7]]
        gs = [v for k, v in gold.items() if k[:7] == d[:7]]
        b = sum(bs) / len(bs); g = sum(gs) / len(gs)
        bm.append(b); gm.append(g); vals.append(b / g)
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "btc_usd_monthly_avg", "gold_usd_monthly_avg", "oz_gold_per_btc"],
              [[d, f"{b:.2f}", f"{g:.2f}", f"{v:.3f}"] for d, b, g, v in zip(dates, bm, gm, vals)])
    label = dt.date.fromisoformat(dates[-1]).strftime("%b %Y")
    render_chart(png, "Bitcoin priced in gold: ounces per BTC", "Troy oz of gold per BTC (log scale)",
                 [_S("BTC priced in gold (oz per BTC)", dates, vals, "#F7931A", lambda v: f"{v:.1f} oz")],
                 f"Source: FRED (CBBTCUSD), Yahoo Finance (GC=F), monthly averages through {label}", log=True)
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(vals, 2)], "FRED CBBTCUSD, Yahoo Finance GC=F monthly averages · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "21 BTC in gold", "latest": dates[-1],
            "val": f"{vals[-1]:.2f} oz", "rows": len(dates), "mode": "live FRED + Yahoo"}


def run_bot1_1274887805(repo: str, cache: dict) -> dict:
    """28 BTC hashprice (blockchain.com miners-revenue / hash-rate, 7d avgs)."""
    gid = 1274887805
    rev = _blockchain(cache, "miners-revenue"); hr = _blockchain(cache, "hash-rate")
    latest = min(max(rev), max(hr))
    dates = _weekly_plus_latest("2019-07-05", latest)
    hp, hs = [], []
    for d in dates:
        r = _trailing_avg(rev, d, 7); h = _trailing_avg(hr, d, 7)
        hp.append(r / (h / 1e3) if r and h else None)   # USD per PH/s per day (hash-rate is TH/s)
        hs.append(h / 1e6 if h else None)               # EH/s
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "hashprice_usd_per_ph_day_7d", "hash_rate_eh_7d"],
              [[d, "" if a is None else f"{a:.2f}", "" if b is None else f"{b:.2f}"] for d, a, b in zip(dates, hp, hs)])
    render_chart(png, "Bitcoin miners squeezed: hashprice vs hash rate", "USD per PH/s per day",
                 [_S("Hashprice (USD per PH/s per day, 7d avg)", dates, hp, "#F7931A", lambda v: f"${v:.0f}/PH/s")],
                 f"Source: Blockchain.com (miners revenue, hash rate), 7-day averages through {dates[-1]}",
                 right=[_S("Hash rate (EH/s, 7d avg)", dates, hs, "#6B7280", lambda v: f"{v:,.0f} EH/s")],
                 y2_title="Hash rate (EH/s)", left_fmt=lambda v: f"{v:,.0f}", right_fmt=lambda v: f"{v:,.0f}",
                 left_lim=(0.0, None), right_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(hp, 2), _r(hs, 2)], "Blockchain.com miners-revenue, hash-rate · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "28 BTC hashprice", "latest": dates[-1],
            "val": f"${hp[-1]:.2f}/PH/s / {hs[-1]:,.0f} EH/s", "rows": len(dates), "mode": "live blockchain.com"}


def run_bot1_838233664(repo: str, cache: dict) -> dict:
    """30 Stablecoins vs BTC (DefiLlama total USD stablecoins; FRED CBBTCUSD)."""
    gid = 838233664
    st = _llama_stables(cache, "all"); btc = _fred(cache, "CBBTCUSD")
    dates = [d for d in _weekly_dates("2019-07-05", _last_friday()) if d in btc]
    sv = [(st[d] if d in st else _asof(st, d)) / 1e9 for d in dates]
    bv = [btc[d] for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "stablecoin_supply_usd_bn", "btc_usd"],
              [[d, f"{a:.2f}", f"{b:.2f}"] for d, a, b in zip(dates, sv, bv)])
    render_chart(png, "Stablecoin supply keeps climbing while Bitcoin lags", "Stablecoin supply (USD bn)",
                 [_S("Stablecoin supply (USD bn)", dates, sv, "#16A34A", lambda v: f"${v:,.0f}B")],
                 f"Source: DefiLlama (USD stablecoin supply), FRED (CBBTCUSD), Fridays through {dates[-1]}",
                 right=[_S("BTC (USD)", dates, bv, "#F7931A", lambda v: f"BTC ${v/1000:,.1f}k")],
                 y2_title="BTC (USD)", left_fmt=lambda v: f"{v:,.0f}", right_fmt=lambda v: f"{v/1000:,.0f}k",
                 left_lim=(0.0, None), right_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(sv, 2), _r(bv, 2)], "DefiLlama, FRED CBBTCUSD · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "30 Stablecoins vs BTC", "latest": dates[-1],
            "val": f"${sv[-1]:.1f}B / BTC ${bv[-1]:,.0f}", "rows": len(dates), "mode": "live DefiLlama + FRED"}


def run_bot1_1786290992(repo: str, cache: dict) -> dict:
    """32 BTC transactions vs price (blockchain.com n-transactions, 30d avg)."""
    gid = 1786290992
    tx = _blockchain(cache, "n-transactions")
    dates = _weekly_plus_latest("2015-01-16", max(tx))
    vals = [_trailing_avg(tx, d, 30) for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "btc_tx_per_day_30d_avg"],
              [[d, "" if v is None else f"{v:.0f}"] for d, v in zip(dates, vals)])
    render_chart(png, "Bitcoin on-chain activity: transactions per day (30-day average)",
                 "On-chain transactions per day (30d avg)",
                 [_S("On-chain transactions per day (30d avg)", dates, vals, "#2563EB", lambda v: f"{v/1000:,.0f}k/day")],
                 f"Source: Blockchain.com (n-transactions), 30-day average through {dates[-1]}",
                 left_fmt=_kfmt, left_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(vals, 0)], "Blockchain.com n-transactions · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "32 BTC transactions vs price", "latest": dates[-1],
            "val": f"{vals[-1]:,.0f}/day", "rows": len(dates), "mode": "live blockchain.com"}


def run_bot1_1810990664(repo: str, cache: dict) -> dict:
    """139 BTC MVRV (Coin Metrics community CapMVRVCur, PriceUSD)."""
    gid = 1810990664
    cm = _coinmetrics(cache, "btc", "CapMVRVCur,PriceUSD")
    mv = {d: v["CapMVRVCur"] for d, v in cm.items() if "CapMVRVCur" in v}
    px = {d: v["PriceUSD"] for d, v in cm.items() if "PriceUSD" in v}
    dates = [d for d in _weekly_dates("2019-01-04", _last_friday()) if d in mv and d in px]
    a = [mv[d] for d in dates]; b = [px[d] for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "btc_mvrv", "btc_usd"], [[d, f"{x:.4f}", f"{y:.2f}"] for d, x, y in zip(dates, a, b)])
    render_chart(png, "Bitcoin MVRV: market value ÷ realized value (on-chain cost basis)", "MVRV (x)",
                 [_S("BTC MVRV (market cap ÷ realized cap)", dates, a, "#F7931A", lambda v: f"MVRV {v:.2f}")],
                 f"Source: Coin Metrics community data (CapMVRVCur, PriceUSD), Fridays through {dates[-1]}",
                 right=[_S("BTC (USD)", dates, b, "#6B7280", lambda v: f"BTC ${v/1000:,.1f}k")],
                 y2_title="BTC (USD)", left_fmt=lambda v: f"{v:.1f}", right_fmt=lambda v: f"{v/1000:,.0f}k",
                 left_lim=(0.0, None), right_lim=(0.0, None), hline=1.0)
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(a, 3), _r(b, 3)], "Coin Metrics community CapMVRVCur, PriceUSD · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "139 BTC MVRV", "latest": dates[-1],
            "val": f"MVRV {a[-1]:.3f} / BTC ${b[-1]:,.0f}", "rows": len(dates), "mode": "live Coin Metrics"}


def run_bot1_1884314136(repo: str, cache: dict) -> dict:
    """140 ETH supply since Merge (Coin Metrics community SplyCur, PriceUSD)."""
    gid = 1884314136
    cm = _coinmetrics(cache, "eth", "SplyCur,PriceUSD")
    sp = {d: v["SplyCur"] for d, v in cm.items() if "SplyCur" in v}
    px = {d: v["PriceUSD"] for d, v in cm.items() if "PriceUSD" in v}
    base = sp["2022-09-15"]
    dates = [d for d in _weekly_dates("2022-09-16", _last_friday()) if d in sp and d in px]
    a = [(sp[d] - base) / 1000.0 for d in dates]; b = [px[d] for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "eth_supply", "eth_supply_change_since_merge_k", "eth_usd"],
              [[d, f"{sp[d]:.2f}", f"{x:.2f}", f"{y:.2f}"] for d, x, y in zip(dates, a, b)])
    render_chart(png, 'Ether supply since the Merge (Sep 15 2022): "ultrasound money" check',
                 "Thousand ETH vs Merge day",
                 [_S("ETH supply change since the Merge (thousand ETH)", dates, a, "#9467BD", lambda v: f"{v:+,.0f}k ETH")],
                 f"Source: Coin Metrics community data (SplyCur, PriceUSD), Fridays through {dates[-1]}",
                 right=[_S("ETH (USD)", dates, b, "#6B7280", lambda v: f"ETH ${v:,.0f}")],
                 y2_title="ETH (USD)", left_fmt=lambda v: f"{v:,.0f}", right_fmt=lambda v: f"{v:,.0f}",
                 right_lim=(0.0, None), hline=0.0)
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(a, 2), _r(b, 2)], "Coin Metrics community SplyCur, PriceUSD · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "140 ETH supply since Merge", "latest": dates[-1],
            "val": f"{a[-1]:+,.0f}k ETH / ETH ${b[-1]:,.0f}", "rows": len(dates), "mode": "live Coin Metrics"}


def run_bot1_556824671(repo: str, cache: dict) -> dict:
    """148 BTC-Nasdaq correlation (FRED CBBTCUSD, NASDAQCOM; 90 Nasdaq trading days of daily log returns)."""
    gid = 556824671
    btc = _fred(cache, "CBBTCUSD"); nq = _fred(cache, "NASDAQCOM")
    nd = sorted(nq)
    dates = _weekly_dates("2019-01-04", _last_friday(), holiday_series=nq)
    vals: List[Optional[float]] = []
    for d in dates:
        days = [x for x in nd if x <= d][-91:]
        rb: List[float] = []; rn: List[float] = []
        ok = len(days) == 91
        for i in range(1, len(days)):
            p, q = days[i - 1], days[i]
            if p not in btc or q not in btc:
                ok = False; break
            rn.append(math.log(nq[q] / nq[p])); rb.append(math.log(btc[q] / btc[p]))
        vals.append(_pearson(rb, rn) if ok else None)
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "btc_nasdaq_90d_corr"], [[d, "" if v is None else f"{v:.3f}"] for d, v in zip(dates, vals)])
    render_chart(png, "Bitcoin vs the Nasdaq: 90-trading-day correlation of daily returns", "Correlation",
                 [_S("BTC–Nasdaq 90-day correlation (daily returns)", dates, vals, "#9467BD", lambda v: f"{v:+.2f}")],
                 f"Source: FRED (CBBTCUSD, NASDAQCOM), 90-trading-day correlation, through {dates[-1]}",
                 left_fmt=lambda v: f"{v:.2f}", hline=0.0)
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(vals, 3)], "FRED CBBTCUSD, NASDAQCOM · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "148 BTC-Nasdaq correlation", "latest": dates[-1],
            "val": round(vals[-1], 3), "rows": len(dates), "mode": "live FRED"}


def run_bot1_611082842(repo: str, cache: dict) -> dict:
    """150 Stablecoin dry powder ratio (DefiLlama stablecoins / Coin Metrics BTC+ETH market cap)."""
    gid = 611082842
    st = _llama_stables(cache, "all")
    bm = {d: v["CapMrktCurUSD"] for d, v in _coinmetrics(cache, "btc", "CapMrktCurUSD").items() if "CapMrktCurUSD" in v}
    em = {d: v["CapMrktCurUSD"] for d, v in _coinmetrics(cache, "eth", "CapMrktCurUSD").items() if "CapMrktCurUSD" in v}
    dates = _weekly_dates("2021-01-01", _last_friday())
    sv, mv, vals = [], [], []
    for d in dates:
        s = st.get(d) or _asof(st, d)
        m = (bm.get(d) or 0) + (em.get(d) or 0)
        sv.append(s / 1e9); mv.append(m / 1e9); vals.append(s / m * 100 if s and m else None)
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "stablecoin_supply_usd_bn", "btc_eth_market_cap_usd_bn", "stablecoins_pct_of_btc_eth"],
              [[d, f"{a:.2f}", f"{b:.2f}", "" if c is None else f"{c:.2f}"] for d, a, b, c in zip(dates, sv, mv, vals)])
    render_chart(png, 'Stablecoin "dry powder": stablecoin supply as % of bitcoin + ether market value',
                 "% of BTC+ETH market cap",
                 [_S("Stablecoins as % of BTC+ETH market cap", dates, vals, "#26A17B", lambda v: f"{v:.1f}%")],
                 f"Source: DefiLlama (USD stablecoin supply), Coin Metrics (BTC, ETH market cap), Fridays through {dates[-1]}",
                 left_fmt=lambda v: f"{v:.0f}%", left_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(vals, 2)], "DefiLlama, Coin Metrics CapMrktCurUSD · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "150 Stablecoin dry powder ratio", "latest": dates[-1],
            "val": f"{vals[-1]:.2f}%", "rows": len(dates), "mode": "live DefiLlama + Coin Metrics"}


def run_bot1_477052168(repo: str, cache: dict) -> dict:
    """195 BTC 90d realized vol (Yahoo BTC-USD, calendar days, x sqrt 365; Fridays)."""
    gid = 477052168
    bc, _ = _yahoo(cache, "BTC-USD")
    dates = _weekly_dates("2019-01-04", _last_friday())
    vals = [_realized_vol(bc, d, 90) for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "btc_90d_realized_vol_pct"], [[d, "" if v is None else f"{v:.2f}"] for d, v in zip(dates, vals)])
    render_chart(png, "Bitcoin 90-day realized volatility", "Annualized vol (%)",
                 [_S("Bitcoin 90d realized vol (%)", dates, vals, "#F7931A", lambda v: f"{v:.0f}%")],
                 f"Source: Yahoo Finance (BTC-USD), 90-day realized volatility, Fridays through {dates[-1]}",
                 left_fmt=lambda v: f"{v:.0f}%", left_lim=(0.0, None))
    _finish(repo, gid, png)
    marker = [None] * (len(vals) - 1) + [vals[-1]]
    _update_json(repo, gid, dates, [_r(vals, 2), _r(marker, 2)], "Yahoo Finance BTC-USD · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "195 BTC vs NVDA vs TSLA vol", "latest": dates[-1],
            "val": f"{vals[-1]:.1f}%", "rows": len(dates), "mode": "live Yahoo"}


def run_bot1_723841577(repo: str, cache: dict) -> dict:
    """279 Lilly vs Novo (Yahoo adjusted LLY, NVO rebased Jan 7 2022 = 100; weekly)."""
    gid = 723841577
    _, la = _yahoo(cache, "LLY"); _, na = _yahoo(cache, "NVO")
    dates = _weekly_dates("2022-01-07", _last_friday(), holiday_series=la)
    bl, bn = _asof(la, dates[0]), _asof(na, dates[0])
    lv = [_asof(la, d) / bl * 100 for d in dates]; nv = [_asof(na, d) / bn * 100 for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "lly_total_return_index", "nvo_total_return_index"],
              [[d, f"{a:.2f}", f"{b:.2f}"] for d, a, b in zip(dates, lv, nv)])
    render_chart(png, "The GLP-1 race: Eli Lilly vs Novo Nordisk total return (weekly, Jan 2022 = 100)",
                 "Growth of 100",
                 [_S("Eli Lilly (LLY)", dates, lv, "#D62728", lambda v: f"LLY {v:.0f}"),
                  _S("Novo Nordisk ADR (NVO)", dates, nv, "#1F77B4", lambda v: f"NVO {v:.0f}")],
                 f"Source: Yahoo Finance (adjusted LLY, NVO), weekly through {dates[-1]}",
                 left_fmt=lambda v: f"{v:,.0f}", left_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(lv, 2), _r(nv, 2)], "Yahoo Finance adjusted LLY, NVO · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "279 Lilly vs Novo", "latest": dates[-1],
            "val": f"LLY {lv[-1]:.1f} / NVO {nv[-1]:.1f}", "rows": len(dates), "mode": "live Yahoo"}


def run_bot1_100216645(repo: str, cache: dict) -> dict:
    """283 Crypto since 2024 election (Yahoo BTC/ETH/SOL/XRP-USD rebased Nov 5 2024 = 100; weekly)."""
    gid = 100216645
    syms = [("Bitcoin", "BTC-USD", "#F7931A"), ("Ether", "ETH-USD", "#9467BD"),
            ("Solana", "SOL-USD", "#17BECF"), ("XRP", "XRP-USD", "#111827")]
    dates = ["2024-11-05"] + _weekly_dates("2024-11-08", _last_friday())
    cols: Dict[str, List[float]] = {}
    raw: Dict[str, List[float]] = {}
    for name, sym, _c in syms:
        c, _a = _yahoo(cache, sym)
        base = c["2024-11-05"]
        raw[name] = [_asof(c, d) for d in dates]
        cols[name] = [v / base * 100 for v in raw[name]]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date"] + [f"{s.lower()}_usd" for s, _, _ in syms] + [f"{s.lower()}_index" for s, _, _ in syms],
              [[d] + [f"{raw[s][i]:.4f}" for s, _, _ in syms] + [f"{cols[s][i]:.2f}" for s, _, _ in syms]
               for i, d in enumerate(dates)])
    render_chart(png, "Crypto since the Nov 5 2024 US election: Bitcoin vs Ether, Solana and XRP",
                 "Nov 5 2024 = 100",
                 [_S(name, dates, cols[name], col, (lambda nm: lambda v: f"{nm} {v:.0f}")(name)) for name, _s, col in syms],
                 f"Source: Yahoo Finance (BTC-USD, ETH-USD, SOL-USD, XRP-USD), weekly through {dates[-1]}",
                 left_fmt=lambda v: f"{v:,.0f}", left_lim=(0.0, None), hline=100.0)
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(cols[s], 1) for s, _, _ in syms], "Yahoo Finance BTC-USD, ETH-USD, SOL-USD, XRP-USD · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "283 Crypto since 2024 election", "latest": dates[-1],
            "val": " / ".join(f"{s} {cols[s][-1]:.1f}" for s, _, _ in syms), "rows": len(dates), "mode": "live Yahoo"}


def run_bot1_2093913364(repo: str, cache: dict) -> dict:
    """286 Stablecoins by chain (DefiLlama stablecoincharts/{chain}; month-end + latest Friday)."""
    gid = 2093913364
    chains = [("Ethereum", "Ethereum", "#9467BD"), ("Tron", "Tron", "#D62728"), ("Solana", "Solana", "#17BECF"),
              ("BNB Chain", "BSC", "#C9A227"), ("Base", "Base", "#1F77B4"), ("Arbitrum", "Arbitrum", "#1F3A93")]
    dates = _calendar_month_ends("2021-01-31", _last_friday())
    cols: Dict[str, List[Optional[float]]] = {}
    for name, slug, _c in chains:
        s = _llama_stables(cache, slug)
        cols[name] = [None if d not in s else s[d] / 1e9 for d in dates]
    csvp, png = _paths(repo, gid)
    keys = [n for n, _, _ in chains]
    write_csv(csvp, ["date"] + [n.lower().replace(" ", "_") + "_usd_bn" for n in keys],
              [[d] + ["" if cols[n][i] is None else f"{cols[n][i]:.2f}" for n in keys] for i, d in enumerate(dates)])
    render_chart(png, "Where the dollar stablecoins live: USD stablecoin supply by blockchain (month-end)",
                 "USD bn",
                 [_S(n, dates, cols[n], c, (lambda nm: lambda v: f"{nm} ${v:,.1f}B")(n)) for n, _s, c in chains],
                 f"Source: DefiLlama (stablecoin supply by chain), month-end + latest week through {dates[-1]}",
                 left_fmt=lambda v: f"{v:,.0f}", left_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(cols[n], 2) for n in keys], "DefiLlama stablecoincharts by chain · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "286 Stablecoins by chain", "latest": dates[-1],
            "val": " / ".join(f"{n} {cols[n][-1]:.1f}" for n in keys if cols[n][-1] is not None), "rows": len(dates),
            "mode": "live DefiLlama"}


def run_bot1_757588511(repo: str, cache: dict) -> dict:
    """287 DeFi market share by chain (DefiLlama historicalChainTvl; month-end + latest Friday)."""
    gid = 757588511
    chains = [("Ethereum", "#9467BD"), ("Solana", "#17BECF"), ("Tron", "#D62728")]
    allt = _llama_tvl(cache)
    dates = _calendar_month_ends("2021-03-31", _last_friday())
    cols: Dict[str, List[Optional[float]]] = {}
    for name, _c in chains:
        s = _llama_tvl(cache, name)
        cols[name] = [s[d] / allt[d] * 100 if d in s and d in allt and allt[d] else None for d in dates]
    csvp, png = _paths(repo, gid)
    keys = [n for n, _ in chains]
    write_csv(csvp, ["date", "total_defi_tvl_usd"] + [n.lower() + "_share_pct" for n in keys],
              [[d, f"{allt.get(d, 0):.0f}"] + ["" if cols[n][i] is None else f"{cols[n][i]:.2f}" for n in keys]
               for i, d in enumerate(dates)])
    render_chart(png, "Ethereum's DeFi dominance: share of total value locked, Ethereum vs Solana vs Tron (month-end)",
                 "Share of DeFi TVL (%)",
                 [_S(n, dates, cols[n], c, (lambda nm: lambda v: f"{nm} {v:.1f}%")(n)) for n, c in chains],
                 f"Source: DefiLlama (chain TVL ÷ all-chain TVL), month-end + latest week through {dates[-1]}",
                 left_fmt=lambda v: f"{v:.0f}%", left_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(cols[n], 2) for n in keys], "DefiLlama historicalChainTvl · native Python pipeline")
    return {"key": f"bot1/{gid}", "tab": "287 DeFi market share by chain", "latest": dates[-1],
            "val": " / ".join(f"{n} {cols[n][-1]:.1f}%" for n in keys), "rows": len(dates), "mode": "live DefiLlama"}


def _read_csv(path: str) -> List[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run_bot1_1584116198(repo: str, cache: dict) -> dict:
    """341 Lightning capacity (canonical history CSV + mempool.emzy.de Sundays; Yahoo BTC-USD prior-day close)."""
    gid = 1584116198
    csvp, png = _paths(repo, gid)
    if not os.path.exists(csvp):
        with open(os.path.join(repo, "static", "sheets", "data", BOOK, f"{gid}.json"), encoding="utf-8") as f:
            doc = json.load(f)
        rows = []
        for d, a, b in zip(doc["categories"], doc["series"][0]["data"], doc["series"][1]["data"]):
            p = (b * 1e6 / a) if (a and b) else None
            rows.append([d, "" if a is None else f"{a:.2f}", "" if p is None else f"{p:.2f}", "" if b is None else f"{b:.3f}"])
        write_csv(csvp, ["date", "capacity_btc", "btc_usd_prev_day", "capacity_usd_m"], rows)
    hist = _read_csv(csvp)
    dates = [r["date"] for r in hist]
    cap = [float(r["capacity_btc"]) if r["capacity_btc"] else None for r in hist]
    usd = [float(r["capacity_usd_m"]) if r["capacity_usd_m"] else None for r in hist]
    px = [float(r["btc_usd_prev_day"]) if r["btc_usd_prev_day"] else None for r in hist]
    ln = _get_json(cache, "ln_emzy", "https://mempool.emzy.de/api/v1/lightning/statistics/3y")
    live = {_utc_date(x["added"]): float(x["total_capacity"]) / 1e8 for x in ln}
    bc, _ = _yahoo(cache, "BTC-USD")
    today = dt.date.today()
    back = (today.weekday() + 1) % 7 or 7
    last_sunday = today - dt.timedelta(days=back)
    d = dt.date.fromisoformat(dates[-1]) + dt.timedelta(days=1)
    while d <= last_sunday:
        k = d.isoformat()
        if d.weekday() == 6 and k in live:
            p = _asof(bc, _shift(k, days=-1))
            dates.append(k); cap.append(live[k]); px.append(p)
            usd.append(live[k] * p / 1e6 if p else None)
        d += dt.timedelta(days=1)
    write_csv(csvp, ["date", "capacity_btc", "btc_usd_prev_day", "capacity_usd_m"],
              [[a, "" if b is None else f"{b:.2f}", "" if c is None else f"{c:.2f}", "" if e is None else f"{e:.3f}"]
               for a, b, c, e in zip(dates, cap, px, usd)])
    render_chart(png, "The Capacity of the Lightning Network", "Public capacity (BTC)",
                 [_S("Public capacity (BTC)", dates, cap, "#F7931A", lambda v: f"{v:,.0f} BTC")],
                 f"Source: mempool.space / mempool.emzy.de Lightning statistics, Yahoo Finance (BTC-USD), through {dates[-1]}",
                 right=[_S("Capacity value (USD m)", dates, usd, "#2B6CB0", lambda v: f"${v:,.0f}M")],
                 y2_title="Public capacity (USD millions)", left_fmt=lambda v: f"{v:,.0f}",
                 right_fmt=lambda v: f"{v:,.0f}", left_lim=(0.0, None), right_lim=(0.0, None))
    _finish(repo, gid, png)
    _update_json(repo, gid, dates, [_r(cap, 2), _r(usd, 3)], "mempool Lightning statistics, Yahoo Finance BTC-USD · native Python pipeline")
    last = max(i for i in range(len(dates)) if cap[i] is not None)
    return {"key": f"bot1/{gid}", "tab": "341 Lightning capacity", "latest": dates[last],
            "val": f"{cap[last]:,.0f} BTC / ${usd[last]:,.1f}M", "rows": len(dates),
            "mode": "canonical CSV history + live mempool/Yahoo"}


RUNNERS = [
    run_bot1_1546024641,
    run_bot1_1902100886,
    run_bot1_1274887805,
    run_bot1_838233664,
    run_bot1_1786290992,
    run_bot1_1810990664,
    run_bot1_1884314136,
    run_bot1_556824671,
    run_bot1_611082842,
    run_bot1_477052168,
    run_bot1_723841577,
    run_bot1_100216645,
    run_bot1_2093913364,
    run_bot1_757588511,
    run_bot1_1584116198,
]


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    cache: dict = {}
    return [fn(repo, cache) for fn in RUNNERS]


if __name__ == "__main__":
    print(json.dumps(run_all(REPO_DEFAULT), indent=2))
