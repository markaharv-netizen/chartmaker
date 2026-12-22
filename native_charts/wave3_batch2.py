#!/usr/bin/env python3
"""Wave 3 Batch 2 native Python chart generators: 16 bot1 monthly/quarterly macro charts (Bot experiments).

Live FRED only (IPv4 curl via pipeline.fetch_fred_csv, raw series without weekly Friday filling);
no Google Sheets. Each tab recomputes the original Sheets series from FRED with the same definitions
(verified point-by-point against the pre-migration interactive JSON), writes its canonical CSV to
data/charts/bot1/<gid>.csv, renders a minimalist full PNG (static/sheets/full/bot1/<gid>.png) +
thumbnail, and refreshes the interactive JSON (static/sheets/data/bot1/<gid>.json) keeping chartId /
series names / colours / axes.

Tabs: 167 Interest vs defense, 169 Non-mortgage interest, 171 Money funds vs deposits,
172 Job openings per jobless, 178 Real home prices by country, 181 Yield curve 10Y-2Y 10Y-3M,
190 Work minutes gas & eggs, 234 Part-time & second jobs, 235 Long-term unemployment,
236 Temp jobs lead payrolls, 237 Federal job cuts, 243 Eating out vs eating in,
244 E-commerce share of retail, 249 Youth unemployment, 252 Bank reserves % of GDP,
253 Fed Treasuries vs MBS.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from typing import Dict, List, Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DEFAULT = os.path.dirname(SCRIPT_DIR)
if REPO_DEFAULT not in sys.path:
    sys.path.insert(0, REPO_DEFAULT)

from native_charts.pipeline import write_csv
from native_charts.wave2_batch1 import _S, _paths, _r
from native_charts.wave3_batch1 import (
    _fred, _madd, _mkey, _mlabel, _month_complete, _qkey, _qlabel, _quarter_complete,
    _save_outputs, _yoy, render_chart,
)
from collections import defaultdict

BOOK = "bot1"


def _monthly_avg(series: Dict[str, float]) -> Dict[str, float]:
    acc: Dict[str, List[float]] = defaultdict(list)
    for k, v in series.items():
        acc[_mkey(k)].append(v)
    return {k: sum(v) / len(v) for k, v in acc.items() if _month_complete(k)}


def _quarter_avg(series: Dict[str, float]) -> Dict[str, float]:
    acc: Dict[str, List[float]] = defaultdict(list)
    for k, v in series.items():
        acc[_qkey(k)].append(v)
    return {k: sum(v) / len(v) for k, v in acc.items() if _quarter_complete(k)}


def _last_obs_by_month(*series_list: Dict[str, float], complete_only: bool = True) -> Dict[str, str]:
    """month key (YYYY-MM) -> last date on which every series has a value (completed months only)."""
    common = sorted(set.intersection(*[set(s) for s in series_list]))
    last: Dict[str, str] = {}
    for d in common:
        last[d[:7]] = d
    if complete_only:
        last = {m: d for m, d in last.items() if _month_complete(m + "-01")}
    return last


def _dlabel(d: str) -> str:
    return dt.date.fromisoformat(d).strftime("%b %d, %Y")


def _meta(repo: str, gid: int) -> dict:
    with open(os.path.join(repo, "static", "sheets", "data", BOOK, "%d.json" % gid), encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
def run_bot1_29052839(repo: str, cache: dict) -> dict:
    """167 Interest vs defense: A091RC1Q027SBEA vs FDEFX (BEA NIPA, USD bn SAAR)."""
    gid = 29052839
    i = _fred(cache, "A091RC1Q027SBEA"); f = _fred(cache, "FDEFX")
    dates = [q for q in sorted(i) if q >= "1970-01-01" and q in f]
    a = [i[q] for q in dates]; b = [f[q] for q in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["quarter", "federal_interest_payments_bn_saar", "national_defense_spending_bn_saar"],
              [[q, "%.3f" % x, "%.3f" % y] for q, x, y in zip(dates, a, b)])
    render_chart(png, "The US now spends more on interest than on defense", "USD bn, SAAR",
                 [_S("Federal interest payments", dates, a, "#D62728", lambda v: "Interest $%sB" % format(v, ",.0f")),
                  _S("National defense spending", dates, b, "#4B5320", lambda v: "Defense $%sB" % format(v, ",.0f"))],
                 "Source: FRED (BEA NIPA A091RC1Q027SBEA, FDEFX), through %s" % _qlabel(dates[-1]),
                 left_fmt=lambda v: format(v, ",.0f"), left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED A091RC1Q027SBEA, FDEFX · native Python pipeline", dates, [_r(a, 2), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "167 Interest vs defense", "latest": dates[-1],
            "val": "interest $%.1fB / defense $%.1fB" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_1226066028(repo: str, cache: dict) -> dict:
    """169 Non-mortgage interest: B069RC1 / DSPI (BEA), monthly."""
    gid = 1226066028
    b = _fred(cache, "B069RC1"); d = _fred(cache, "DSPI")
    dates = [m for m in sorted(b) if m >= "1995-01-01" and m in d and d[m]]
    a = [b[m] / d[m] * 100.0 for m in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "personal_interest_payments_bn", "disposable_personal_income_bn", "interest_pct_disposable_income"],
              [[m, "%.1f" % b[m], "%.1f" % d[m], "%.3f" % x] for m, x in zip(dates, a)])
    render_chart(png, "Non-mortgage interest paid by households as % of disposable income", "% of disposable income",
                 [_S("Personal interest payments", dates, a, "#D62728", lambda v: "%.2f%%" % v)],
                 "Source: FRED (BEA B069RC1, DSPI), monthly, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.1f%%" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED B069RC1, DSPI · native Python pipeline", dates, [_r(a, 2)])
    return {"key": "bot1/%d" % gid, "tab": "169 Non-mortgage interest", "latest": dates[-1],
            "val": "%.2f%%" % a[-1], "rows": len(dates), "mode": "live FRED"}


def run_bot1_1470936556(repo: str, cache: dict) -> dict:
    """171 Money funds vs deposits: MMMFFAQ027S (USD mn) / quarterly avg DPSACBW027SBOG (USD bn)."""
    gid = 1470936556
    m = _fred(cache, "MMMFFAQ027S"); dp = _quarter_avg(_fred(cache, "DPSACBW027SBOG"))
    dates = [q for q in sorted(m) if q >= "1995-01-01" and q in dp and dp[q]]
    a = [m[q] / 1000.0 / dp[q] * 100.0 for q in dates]
    b = [m[q] / 1000.0 for q in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["quarter", "mmf_assets_usd_bn", "bank_deposits_qavg_usd_bn", "mmf_pct_deposits"],
              [[q, "%.3f" % (m[q] / 1000.0), "%.3f" % dp[q], "%.3f" % x] for q, x in zip(dates, a)])
    render_chart(png, "Cash leaving banks? Money market fund assets as % of bank deposits", "% of commercial bank deposits",
                 [_S("MMF assets / bank deposits", dates, a, "#2CA02C", lambda v: "MMF/deposits %.1f%%" % v)],
                 "Source: FRED (Fed Z.1 MMMFFAQ027S, H.8 DPSACBW027SBOG quarterly avg), through %s" % _qlabel(dates[-1]),
                 right=[_S("MMF assets", dates, b, "#7F7F7F", lambda v: "MMF $%sB" % format(v, ",.0f"))],
                 y2_title="MMF assets (USD bn)", left_fmt=lambda v: "%.0f%%" % v,
                 right_fmt=lambda v: format(v, ",.0f"), left_lim=(0.0, None), right_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED MMMFFAQ027S, DPSACBW027SBOG · native Python pipeline", dates, [_r(a, 2), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "171 Money funds vs deposits", "latest": dates[-1],
            "val": "%.2f%% / MMF $%.0fB" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_868062827(repo: str, cache: dict) -> dict:
    """172 Job openings per jobless: JTSJOL / UNEMPLOY."""
    gid = 868062827
    j = _fred(cache, "JTSJOL"); u = _fred(cache, "UNEMPLOY")
    dates = [m for m in sorted(j) if m >= "2000-12-01" and m in u and u[m]]
    a = [j[m] / u[m] for m in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "job_openings_k", "unemployed_k", "openings_per_unemployed"],
              [[m, "%.0f" % j[m], "%.0f" % u[m], "%.4f" % x] for m, x in zip(dates, a)])
    render_chart(png, "Job openings per unemployed person (below 1 = more job seekers than jobs)", "Openings per unemployed",
                 [_S("Job openings per unemployed person", dates, a, "#1F77B4", lambda v: "%.2f" % v)],
                 "Source: FRED (BLS JOLTS JTSJOL, CPS UNEMPLOY), monthly, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.1f" % v, left_lim=(0.0, None), hline=1.0)
    _save_outputs(repo, gid, png, "FRED JTSJOL, UNEMPLOY · native Python pipeline", dates, [_r(a, 3)])
    return {"key": "bot1/%d" % gid, "tab": "172 Job openings per jobless", "latest": dates[-1],
            "val": "%.3f" % a[-1], "rows": len(dates), "mode": "live FRED"}


def run_bot1_1133267954(repo: str, cache: dict) -> dict:
    """178 Real home prices by country: BIS real residential property prices, rebased Q1 2000 = 100."""
    gid = 1133267954
    ids = ["QUSR628BIS", "QCAR628BIS", "QDER628BIS"]
    S = {sid: _fred(cache, sid) for sid in ids}
    base = "2000-01-01"
    dates = [q for q in sorted(S[ids[0]]) if q >= base and all(q in S[s] for s in ids)]
    cols = [[S[s][q] / S[s][base] * 100.0 for q in dates] for s in ids]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["quarter"] + ["%s_index_q1_2000" % n for n in ("us", "canada", "germany")],
              [[q] + ["%.3f" % c[i] for c in cols] for i, q in enumerate(dates)])
    render_chart(png, "Real (inflation-adjusted) house prices: US vs Canada vs Germany vs UK vs Japan", "Index, Q1 2000=100",
                 [_S("US", dates, cols[0], "#1F77B4", lambda v: "US %.0f" % v),
                  _S("Canada", dates, cols[1], "#D62728", lambda v: "Canada %.0f" % v),
                  _S("Germany", dates, cols[2], "#000000", lambda v: "Germany %.0f" % v)],
                 "Source: FRED (BIS real residential property prices), rebased Q1 2000 = 100, through %s" % _qlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED QUSR628BIS, QCAR628BIS, QDER628BIS · native Python pipeline", dates,
                  [_r(c, 2) for c in cols])
    return {"key": "bot1/%d" % gid, "tab": "178 Real home prices by country", "latest": dates[-1],
            "val": "US %.2f / Canada %.2f / Germany %.2f" % tuple(c[-1] for c in cols), "rows": len(dates), "mode": "live FRED"}


def run_bot1_719011886(repo: str, cache: dict) -> dict:
    """181 Yield curve: DGS10-DGS2 and DGS10-DGS3MO on the last common trading day of each complete month,
    plus the latest common day as a running point."""
    gid = 719011886
    t10 = _fred(cache, "DGS10"); t2 = _fred(cache, "DGS2"); t3 = _fred(cache, "DGS3MO")
    last = _last_obs_by_month(t10, t2, t3)
    dates = [last[m] for m in sorted(last) if last[m] >= "1992-01-31"]
    latest = max(set(t10) & set(t2) & set(t3))
    if not dates or latest > dates[-1]:
        dates.append(latest)
    a = [t10[d] - t2[d] for d in dates]
    b = [t10[d] - t3[d] for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "dgs10_pct", "dgs2_pct", "dgs3mo_pct", "spread_10y_2y_pp", "spread_10y_3m_pp"],
              [[d, "%.2f" % t10[d], "%.2f" % t2[d], "%.2f" % t3[d], "%.2f" % x, "%.2f" % y] for d, x, y in zip(dates, a, b)])
    render_chart(png, "The yield curve: 10Y minus 2Y and 10Y minus 3M Treasury spreads (month-end)",
                 "Spread (pct pts; below 0 = inverted)",
                 [_S("10Y minus 2Y", dates, a, "#1F77B4", lambda v: "10Y-2Y %+.2f" % v),
                  _S("10Y minus 3M", dates, b, "#D62728", lambda v: "10Y-3M %+.2f" % v)],
                 "Source: FRED (H.15 DGS10, DGS2, DGS3MO), month-end, latest %s" % _dlabel(dates[-1]),
                 left_fmt=lambda v: "%+.0f" % v if v else "0", hline=0.0)
    _save_outputs(repo, gid, png, "FRED DGS10, DGS2, DGS3MO · native Python pipeline", dates, [_r(a, 2), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "181 Yield curve 10Y-2Y 10Y-3M", "latest": dates[-1],
            "val": "10Y-2Y %+.2f / 10Y-3M %+.2f" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_714704640(repo: str, cache: dict) -> dict:
    """190 Work minutes gas & eggs: price / AHETPI * 60 (gas = monthly avg of weekly GASREGW)."""
    gid = 714704640
    g = _monthly_avg(_fred(cache, "GASREGW")); e = _fred(cache, "APU0000708111"); w = _fred(cache, "AHETPI")
    dates = [m for m in sorted(w) if m >= "1995-01-01" and m in g and m in e and w[m]]
    a = [g[m] / w[m] * 60.0 for m in dates]
    b = [e[m] / w[m] * 60.0 for m in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "gasoline_usd_gal", "eggs_usd_dozen", "avg_hourly_earnings_usd", "minutes_gas", "minutes_eggs"],
              [[m, "%.3f" % g[m], "%.3f" % e[m], "%.2f" % w[m], "%.3f" % x, "%.3f" % y] for m, x, y in zip(dates, a, b)])
    render_chart(png, "Minutes of work needed to buy a gallon of gas and a dozen eggs (typical worker)",
                 "Minutes of work at average hourly pay",
                 [_S("Gas", dates, a, "#000000", lambda v: "Gas %.1f min" % v),
                  _S("Eggs", dates, b, "#FF7F0E", lambda v: "Eggs %.1f min" % v)],
                 "Source: FRED (EIA GASREGW monthly avg, BLS APU0000708111 eggs, AHETPI), through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED GASREGW, APU0000708111, AHETPI · native Python pipeline", dates, [_r(a, 2), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "190 Work minutes gas & eggs", "latest": dates[-1],
            "val": "gas %.2f min / eggs %.2f min" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_1324885807(repo: str, cache: dict) -> dict:
    """234 Part-time & second jobs: LNS12032194, LNS12026619 / CE16OV."""
    gid = 1324885807
    p = _fred(cache, "LNS12032194"); m = _fred(cache, "LNS12026619"); e = _fred(cache, "CE16OV")
    dates = [d for d in sorted(e) if d >= "2000-01-01" and d in p and d in m and e[d]]
    a = [p[d] / e[d] * 100.0 for d in dates]
    b = [m[d] / e[d] * 100.0 for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "part_time_economic_reasons_k", "multiple_jobholders_k", "employed_k", "part_time_pct", "multiple_jobs_pct"],
              [[d, "%.0f" % p[d], "%.0f" % m[d], "%.0f" % e[d], "%.3f" % x, "%.3f" % y] for d, x, y in zip(dates, a, b)])
    render_chart(png, "Hidden slack: involuntary part-time workers and multiple jobholders as % of employment", "% of employed",
                 [_S("Part-time for economic reasons", dates, a, "#D62728", lambda v: "Part-time %.1f%%" % v),
                  _S("Multiple jobholders", dates, b, "#17BECF", lambda v: "2+ jobs %.1f%%" % v)],
                 "Source: FRED (BLS CPS LNS12032194, LNS12026619, CE16OV), monthly, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED LNS12032194, LNS12026619, CE16OV · native Python pipeline", dates, [_r(a, 2), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "234 Part-time & second jobs", "latest": dates[-1],
            "val": "part-time %.2f%% / multiple jobs %.2f%%" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_1923977933(repo: str, cache: dict) -> dict:
    """235 Long-term unemployment: LNS13025703 (left), UEMPMED (right)."""
    gid = 1923977933
    l = _fred(cache, "LNS13025703"); u = _fred(cache, "UEMPMED")
    dates = [d for d in sorted(l) if d >= "2000-01-01" and d in u]
    a = [l[d] for d in dates]; b = [u[d] for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "unemployed_27w_plus_pct", "median_duration_weeks"],
              [[d, "%.1f" % x, "%.1f" % y] for d, x, y in zip(dates, a, b)])
    render_chart(png, "Getting stuck: long-term unemployed share and median weeks out of work", "% of unemployed (27+ weeks)",
                 [_S("Unemployed 27+ weeks", dates, a, "#D62728", lambda v: "27+ wks %.1f%%" % v)],
                 "Source: FRED (BLS CPS LNS13025703, UEMPMED), monthly, through %s" % _mlabel(dates[-1]),
                 right=[_S("Median duration", dates, b, "#000000", lambda v: "Median %.1f wks" % v)],
                 y2_title="Median duration (weeks)", left_fmt=lambda v: "%.0f%%" % v,
                 right_fmt=lambda v: "%.0f" % v, left_lim=(0.0, None), right_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED LNS13025703, UEMPMED · native Python pipeline", dates, [_r(a, 1), _r(b, 1)])
    return {"key": "bot1/%d" % gid, "tab": "235 Long-term unemployment", "latest": dates[-1],
            "val": "27+ weeks %.1f%% / median %.1f wks" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_1212802436(repo: str, cache: dict) -> dict:
    """236 Temp jobs lead payrolls: TEMPHELPS, PAYEMS YoY."""
    gid = 1212802436
    t = _fred(cache, "TEMPHELPS"); p = _fred(cache, "PAYEMS")
    dates = [d for d in sorted(t) if d >= "2000-01-01" and _yoy(t, d) is not None and _yoy(p, d) is not None]
    a = [_yoy(t, d) for d in dates]; b = [_yoy(p, d) for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "temp_help_jobs_k", "nonfarm_payrolls_k", "temp_help_yoy_pct", "payrolls_yoy_pct"],
              [[d, "%.1f" % t[d], "%.0f" % p[d], "%.3f" % x, "%.3f" % y] for d, x, y in zip(dates, a, b)])
    render_chart(png, "Temp help jobs as a leading indicator: temporary help employment vs total payrolls (YoY)", "YoY change (%)",
                 [_S("Temporary help", dates, a, "#FF7F0E", lambda v: "Temp %+.1f%%" % v),
                  _S("Total payrolls", dates, b, "#1F77B4", lambda v: "Payrolls %+.1f%%" % v)],
                 "Source: FRED (BLS CES TEMPHELPS, PAYEMS), YoY, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%+.0f%%" % v if v else "0%", hline=0.0)
    _save_outputs(repo, gid, png, "FRED TEMPHELPS, PAYEMS · native Python pipeline", dates, [_r(a, 2), _r(b, 2)])
    return {"key": "bot1/%d" % gid, "tab": "236 Temp jobs lead payrolls", "latest": dates[-1],
            "val": "temp %+.2f%% / payrolls %+.2f%%" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_1527784059(repo: str, cache: dict) -> dict:
    """237 Federal job cuts: CES9091000001, CES9092000001+CES9093000001, USPRIV rebased Jan 2025 = 100."""
    gid = 1527784059
    f = _fred(cache, "CES9091000001"); s2 = _fred(cache, "CES9092000001"); s3 = _fred(cache, "CES9093000001")
    pr = _fred(cache, "USPRIV")
    sl = {d: s2[d] + s3[d] for d in s2 if d in s3}
    base = "2025-01-01"
    dates = [d for d in sorted(f) if d >= "2024-01-01" and d in sl and d in pr]
    a = [f[d] / f[base] * 100.0 for d in dates]
    b = [sl[d] / sl[base] * 100.0 for d in dates]
    c = [pr[d] / pr[base] * 100.0 for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "federal_k", "state_local_k", "private_k", "federal_idx", "state_local_idx", "private_idx"],
              [[d, "%.1f" % f[d], "%.1f" % sl[d], "%.0f" % pr[d], "%.3f" % x, "%.3f" % y, "%.3f" % z]
               for d, x, y, z in zip(dates, a, b, c)])
    render_chart(png, "DOGE and the jobs market: federal vs state & local vs private payrolls (Jan 2025 = 100)",
                 "Index, Jan 2025 = 100",
                 [_S("Federal", dates, a, "#D62728", lambda v: "Federal %.1f" % v),
                  _S("State & local", dates, b, "#2CA02C", lambda v: "State/local %.1f" % v),
                  _S("Private", dates, c, "#1F77B4", lambda v: "Private %.1f" % v)],
                 "Source: FRED (BLS CES CES9091000001, CES9092000001+CES9093000001, USPRIV), through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f" % v, hline=100.0)
    _save_outputs(repo, gid, png, "FRED CES9091000001, CES9092000001, CES9093000001, USPRIV · native Python pipeline", dates,
                  [_r(a, 2), _r(b, 2), _r(c, 2)])
    return {"key": "bot1/%d" % gid, "tab": "237 Federal job cuts", "latest": dates[-1],
            "val": "federal %.2f / state&local %.2f / private %.2f" % (a[-1], b[-1], c[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_1640277307(repo: str, cache: dict) -> dict:
    """243 Eating out vs eating in: RSFSDP / RSGCS."""
    gid = 1640277307
    r = _fred(cache, "RSFSDP"); g = _fred(cache, "RSGCS")
    dates = [d for d in sorted(r) if d >= "1992-01-01" and d in g and g[d]]
    a = [r[d] / g[d] for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "food_services_drinking_places_musd", "grocery_stores_musd", "ratio"],
              [[d, "%.0f" % r[d], "%.0f" % g[d], "%.4f" % x] for d, x in zip(dates, a)])
    render_chart(png, "Eating out vs eating in: restaurant & bar sales ÷ grocery store sales (monthly)", "Ratio of sales",
                 [_S("Restaurant & bar / grocery", dates, a, "#E377C2", lambda v: "%.3f" % v)],
                 "Source: FRED (Census RSFSDP, RSGCS), monthly, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.2f" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED RSFSDP, RSGCS · native Python pipeline", dates, [_r(a, 3)])
    return {"key": "bot1/%d" % gid, "tab": "243 Eating out vs eating in", "latest": dates[-1],
            "val": "%.3f" % a[-1], "rows": len(dates), "mode": "live FRED"}


def run_bot1_881312954(repo: str, cache: dict) -> dict:
    """244 E-commerce share of retail: ECOMPCTSA."""
    gid = 881312954
    e = _fred(cache, "ECOMPCTSA")
    dates = [q for q in sorted(e) if q >= "1999-10-01"]
    a = [e[q] for q in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["quarter", "ecommerce_share_of_retail_pct"], [[q, "%.1f" % x] for q, x in zip(dates, a)])
    render_chart(png, "Online shopping keeps taking share: e-commerce as % of total US retail sales (quarterly)", "% of retail sales",
                 [_S("E-commerce share", dates, a, "#FF9900", lambda v: "%.1f%%" % v)],
                 "Source: FRED (Census ECOMPCTSA), quarterly, through %s" % _qlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED ECOMPCTSA · native Python pipeline", dates, [_r(a, 1)])
    return {"key": "bot1/%d" % gid, "tab": "244 E-commerce share of retail", "latest": dates[-1],
            "val": "%.1f%%" % a[-1], "rows": len(dates), "mode": "live FRED"}


def run_bot1_1597166284(repo: str, cache: dict) -> dict:
    """249 Youth unemployment: LNS14024887, UNRATE."""
    gid = 1597166284
    y = _fred(cache, "LNS14024887"); u = _fred(cache, "UNRATE")
    dates = [d for d in sorted(y) if d >= "2000-01-01" and d in u]
    a = [y[d] for d in dates]; b = [u[d] for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["month", "unemployment_rate_16_24_pct", "unemployment_rate_all_pct"],
              [[d, "%.1f" % x, "%.1f" % z] for d, x, z in zip(dates, a, b)])
    render_chart(png, "Is AI hitting entry-level jobs? Youth (16–24) vs overall unemployment rate", "Unemployment rate (%)",
                 [_S("Ages 16-24", dates, a, "#FF7F0E", lambda v: "Youth %.1f%%" % v),
                  _S("All ages", dates, b, "#000000", lambda v: "All %.1f%%" % v)],
                 "Source: FRED (BLS CPS LNS14024887, UNRATE), monthly, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED LNS14024887, UNRATE · native Python pipeline", dates, [_r(a, 1), _r(b, 1)])
    return {"key": "bot1/%d" % gid, "tab": "249 Youth unemployment", "latest": dates[-1],
            "val": "youth %.1f%% / all %.1f%%" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED"}


def run_bot1_701983699(repo: str, cache: dict) -> dict:
    """252 Bank reserves % of GDP: quarterly avg WRESBAL (USD mn) / GDP (USD bn)."""
    gid = 701983699
    w = _quarter_avg(_fred(cache, "WRESBAL")); g = _fred(cache, "GDP")
    dates = [q for q in sorted(w) if q >= "2007-01-01" and q in g and g[q]]
    a = [w[q] / 1000.0 / g[q] * 100.0 for q in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["quarter", "reserves_qavg_usd_bn", "gdp_usd_bn", "reserves_pct_gdp"],
              [[q, "%.3f" % (w[q] / 1000.0), "%.3f" % g[q], "%.3f" % x] for q, x in zip(dates, a)])
    render_chart(png, "How ample are reserves? Bank reserves held at the Fed as % of nominal GDP (quarterly average)", "% of GDP",
                 [_S("Bank reserves", dates, a, "#1F3A93", lambda v: "%.2f%%" % v)],
                 "Source: FRED (Fed H.4.1 WRESBAL quarterly avg, BEA GDP), through %s" % _qlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED WRESBAL, GDP · native Python pipeline", dates, [_r(a, 2)])
    return {"key": "bot1/%d" % gid, "tab": "252 Bank reserves % of GDP", "latest": dates[-1],
            "val": "%.2f%%" % a[-1], "rows": len(dates), "mode": "live FRED"}


def run_bot1_473417358(repo: str, cache: dict) -> dict:
    """253 Fed Treasuries vs MBS: TREAST, WSHOMCB (USD mn) on the last Wednesday of each complete month."""
    gid = 473417358
    t = _fred(cache, "TREAST"); m = _fred(cache, "WSHOMCB")
    last = _last_obs_by_month(t, m)
    dates = [last[k] for k in sorted(last) if last[k] >= "2008-01-30"]
    a = [t[d] / 1e6 for d in dates]; b = [m[d] / 1e6 for d in dates]
    csvp, png = _paths(repo, gid)
    write_csv(csvp, ["date", "treasury_securities_usd_tn", "mbs_usd_tn"],
              [[d, "%.4f" % x, "%.4f" % y] for d, x, y in zip(dates, a, b)])
    render_chart(png, "Quantitative tightening: the Fed's Treasury vs mortgage-backed securities holdings (weekly)", "USD trillions",
                 [_S("Treasuries", dates, a, "#1F77B4", lambda v: "UST $%.2fT" % v),
                  _S("MBS", dates, b, "#FF7F0E", lambda v: "MBS $%.2fT" % v)],
                 "Source: FRED (Fed H.4.1 TREAST, WSHOMCB), last Wednesday of each month, through %s" % _dlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f" % v, left_lim=(0.0, None))
    _save_outputs(repo, gid, png, "FRED TREAST, WSHOMCB · native Python pipeline", dates, [_r(a, 3), _r(b, 3)])
    return {"key": "bot1/%d" % gid, "tab": "253 Fed Treasuries vs MBS", "latest": dates[-1],
            "val": "UST $%.3fT / MBS $%.3fT" % (a[-1], b[-1]), "rows": len(dates), "mode": "live FRED"}


RUNNERS = [
    run_bot1_29052839,
    run_bot1_1226066028,
    run_bot1_1470936556,
    run_bot1_868062827,
    run_bot1_1133267954,
    run_bot1_719011886,
    run_bot1_714704640,
    run_bot1_1324885807,
    run_bot1_1923977933,
    run_bot1_1212802436,
    run_bot1_1527784059,
    run_bot1_1640277307,
    run_bot1_881312954,
    run_bot1_1597166284,
    run_bot1_701983699,
    run_bot1_473417358,
]


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    cache: dict = {}
    return [fn(repo, cache) for fn in RUNNERS]


if __name__ == "__main__":
    print(json.dumps(run_all(REPO_DEFAULT), indent=2))
