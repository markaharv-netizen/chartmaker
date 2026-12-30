#!/usr/bin/env python3
"""Shared live primary-source fetchers with safe fallback for native charts.

Every fetcher returns None (or leaves committed rows untouched) on network
errors or sanity-check failures so daily refreshes never break or corrupt data.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
from typing import Any, Dict, List, Optional, Sequence, Tuple

SEC_UA = "GrokBot marksgrokbot@gmail.com"
_SEC_CACHE: Dict[str, dict] = {}


def _curl_text(url: str, headers: Optional[Sequence[str]] = None, timeout: int = 25, globoff: bool = False) -> Optional[str]:
    cmd = ["curl", "-4", "-fsSL", "--max-time", str(timeout)]
    if globoff:
        cmd.append("-g")
    for h in headers or []:
        cmd.extend(["-H", h])
    cmd.append(url)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return r.stdout
    except Exception:
        return None


def fetch_sec_companyfacts(cik10: str) -> Optional[dict]:
    cik10 = str(cik10).zfill(10)
    if cik10 in _SEC_CACHE:
        return _SEC_CACHE[cik10]
    raw = _curl_text(
        f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json",
        headers=[f"User-Agent: {SEC_UA}"],
        timeout=25,
    )
    if not raw:
        return None
    try:
        data = json.loads(raw)
        if isinstance(data, dict) and "facts" in data:
            _SEC_CACHE[cik10] = data
            return data
    except Exception:
        pass
    return None


def sec_latest_instant_usd(
    facts: dict,
    tags: Sequence[str],
    min_end: str = "2025-01-01",
    forms: Tuple[str, ...] = ("10-Q", "10-K", "20-F"),
) -> Optional[Tuple[str, float]]:
    """Return (end_date, value_in_usd) for the most recent balance-sheet instant across tags."""
    gaap = (facts.get("facts") or {}).get("us-gaap") or {}
    best_end = ""
    best_val: Optional[float] = None
    best_filed = ""
    for tag in tags:
        units = (gaap.get(tag) or {}).get("units") or {}
        for row in units.get("USD") or []:
            if "start" in row:
                continue
            if row.get("form") not in forms:
                continue
            end = str(row.get("end") or "")
            if end < min_end:
                continue
            val = row.get("val")
            if val is None:
                continue
            filed = str(row.get("filed") or "")
            if (end, filed) > (best_end, best_filed):
                best_end = end
                best_filed = filed
                best_val = float(val)
    if best_val is None:
        return None
    return best_end, best_val


def sec_instant_on_date_usd(
    facts: dict,
    tags: Sequence[str],
    target_end: str,
    forms: Tuple[str, ...] = ("10-Q", "10-K", "20-F"),
) -> Optional[float]:
    """Return USD instant value for a specific period end date (matching first available tag)."""
    gaap = (facts.get("facts") or {}).get("us-gaap") or {}
    for tag in tags:
        units = (gaap.get(tag) or {}).get("units") or {}
        matches = [
            row for row in (units.get("USD") or [])
            if "start" not in row and row.get("form") in forms and str(row.get("end") or "") == target_end and row.get("val") is not None
        ]
        if matches:
            matches.sort(key=lambda r: str(r.get("filed") or ""))
            return float(matches[-1]["val"])
    return None


def sec_quarterly_shares_by_cyq(cik10: str) -> Dict[str, float]:
    """Return map of 'Q1 2026' -> diluted shares from SEC XBRL (for QoQ chaining)."""
    facts = fetch_sec_companyfacts(cik10)
    if not facts:
        return {}
    gaap = (facts.get("facts") or {}).get("us-gaap") or {}
    out: Dict[str, Tuple[str, float]] = {}
    for tag in ("WeightedAverageNumberOfDilutedSharesOutstanding", "CommonStockSharesOutstanding"):
        units = (gaap.get(tag) or {}).get("units") or {}
        for row in units.get("shares") or []:
            if row.get("form") not in ("10-Q", "10-K"):
                continue
            frame = str(row.get("frame") or "")
            m = re.match(r"^CY(\d{4})Q([1-4])I?$", frame)
            if not m:
                continue
            q_label = f"Q{m.group(2)} {m.group(1)}"
            val = row.get("val")
            if val is None or float(val) <= 0:
                continue
            filed = str(row.get("filed") or "")
            if q_label not in out or filed > out[q_label][0]:
                out[q_label] = (filed, float(val))
        if out:
            break
    return {k: v[1] for k, v in out.items()}


def fetch_hyperscaler_net_cash_updates() -> Dict[str, Tuple[str, float]]:
    """Fetch latest net cash ($B) from SEC EDGAR XBRL for the 5 public hyperscalers."""
    specs = [
        ("Alphabet", "0001652044", ["CashCashEquivalentsAndShortTermInvestments"], [], ["LongTermDebtNoncurrent"], ["LongTermDebtCurrent"]),
        ("Microsoft", "0000789019", ["CashCashEquivalentsAndShortTermInvestments"], [], ["LongTermDebtNoncurrent"], ["LongTermDebtCurrent"]),
        ("Meta", "0001326801", ["CashAndCashEquivalentsAtCarryingValue"], ["MarketableSecuritiesCurrent"], ["LongTermDebtNoncurrent"], ["LongTermDebtCurrent"]),
        ("Amazon", "0001018724", ["CashAndCashEquivalentsAtCarryingValue"], ["MarketableSecuritiesCurrent"], ["LongTermDebtNoncurrent"], ["LongTermDebtCurrent"]),
        ("Oracle", "0001341439", ["CashAndCashEquivalentsAtCarryingValue"], ["MarketableSecuritiesCurrent"], ["LongTermNotesAndLoans", "LongTermDebtNoncurrent"], ["NotesPayableCurrent", "LongTermDebtCurrent", "DebtCurrent"]),
    ]
    out: Dict[str, Tuple[str, float]] = {}
    for name, cik, cash_tags, mkt_tags, lt_tags, st_tags in specs:
        facts = fetch_sec_companyfacts(cik)
        if not facts:
            continue
        cash_hit = sec_latest_instant_usd(facts, cash_tags, min_end="2026-01-01")
        if not cash_hit:
            continue
        end_date, cash_val = cash_hit
        mkt_val = sec_instant_on_date_usd(facts, mkt_tags, end_date) if mkt_tags else 0.0
        lt_val = sec_instant_on_date_usd(facts, lt_tags, end_date)
        st_val = sec_instant_on_date_usd(facts, st_tags, end_date) or 0.0
        if lt_val is None:
            continue
        net_cash_bn = round((cash_val + (mkt_val or 0.0) - lt_val - st_val) / 1e9, 1)
        if -500.0 <= net_cash_bn <= 500.0:
            out[name] = (end_date, net_cash_bn)
    return out


IMF_COUNTRY_TO_ISO = {
    "Japan": "JPN",
    "Singapore": "SGP",
    "Greece": "GRC",
    "Italy": "ITA",
    "United States": "USA",
    "France": "FRA",
    "Canada": "CAN",
    "Ukraine": "UKR",
    "Belgium": "BEL",
    "United Kingdom": "GBR",
    "Spain": "ESP",
    "Portugal": "PRT",
    "India": "IND",
    "Pakistan": "PAK",
    "Germany": "DEU",
    "Nigeria": "NGA",
    "Australia": "AUS",
    "Indonesia": "IDN",
    "Saudi Arabia": "SAU",
    "Russia": "RUS",
}


def fetch_imf_debt_to_gdp(countries: Sequence[str]) -> Optional[Tuple[str, Dict[str, float]]]:
    """Fetch General Government Gross Debt (% of GDP) from IMF DataMapper WEO."""
    raw = _curl_text("https://www.imf.org/external/datamapper/api/v1/GGXWDG_NGDP", timeout=25)
    if not raw:
        return None
    try:
        vals = (json.loads(raw).get("values") or {}).get("GGXWDG_NGDP") or {}
    except Exception:
        return None
    cur_year = str(dt.date.today().year)
    prev_year = str(dt.date.today().year - 1)
    out: Dict[str, float] = {}
    used_year = cur_year
    for country in countries:
        iso = IMF_COUNTRY_TO_ISO.get(country)
        if not iso or iso not in vals:
            continue
        series = vals[iso]
        v = series.get(cur_year)
        if v is None:
            v = series.get(prev_year)
            used_year = prev_year
        if v is not None and 0 < float(v) < 400:
            out[country] = round(float(v), 1)
    if len(out) < max(10, len(countries) - 3):
        return None
    return used_year, out


def fetch_treasury_interest_expense_by_fy(min_fy: int = 2018) -> Optional[Dict[str, float]]:
    """Fetch gross annual interest expense on Treasury debt securities ($B) by fiscal year."""
    today = dt.date.today()
    max_fy = today.year + (1 if today.month >= 10 else 0)
    # Fetch September 30 (full fiscal year) records for FY2018..max_fy
    sep_dates = ",".join(f"{fy}-09-30" for fy in range(min_fy, max_fy + 1))
    url = (
        "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/interest_expense"
        f"?filter=record_date:in:({sep_dates})&page[size]=1000"
    )
    raw = _curl_text(url, timeout=25, globoff=True)
    if not raw:
        return None
    try:
        rows = json.loads(raw).get("data") or []
    except Exception:
        return None
    by_fy: Dict[str, float] = {}
    for row in rows:
        fy = str(row.get("record_fiscal_year") or "")
        amt = row.get("fytd_expense_amt")
        if fy and amt is not None:
            by_fy[f"FY{fy}"] = by_fy.get(f"FY{fy}", 0.0) + float(amt)
    out = {k: round(v / 1e9, 1) for k, v in sorted(by_fy.items()) if v > 100e9}
    return out if len(out) >= 5 else None


def fetch_fda_novel_drug_approvals(year: int) -> Optional[int]:
    """Count rows in the official FDA CDER Novel Drug Approvals table for a given year."""
    url = f"https://www.fda.gov/drugs/novel-drug-approvals-fda/novel-drug-approvals-{year}"
    html = _curl_text(url, timeout=20)
    if not html:
        return None
    tbodies = re.findall(r"<tbody[^>]*>(.*?)</tbody>", html, re.S | re.I)
    if not tbodies:
        return None
    trs = re.findall(r"<tr[^>]*>", tbodies[0], re.I)
    count = len(trs)
    if 1 <= count <= 150:
        return count
    return None


def fetch_strategy_credit_risk() -> Optional[dict]:
    """Fetch Strategy's latest credit risk snapshot (USD reserve, annual div+int, preferred stack)."""
    try:
        from native_charts.strategy_mcp import call_tool
        resp = call_tool("get_credit_risk", {})
        data = (resp or {}).get("data") or {}
        if not data.get("filing_reported_date") or not data.get("total_cum_int_div_mUSD"):
            return None
        return data
    except Exception:
        return None


def fetch_strategy_btc_transactions(limit: int = 200) -> Optional[List[dict]]:
    """Fetch Strategy's reported weekly BTC transactions from Strategy MCP."""
    try:
        from native_charts.strategy_mcp import call_tool
        resp = call_tool("get_btc_transactions", {"limit": limit})
        rows = (resp or {}).get("data") or []
        return rows if isinstance(rows, list) and rows else None
    except Exception:
        return None


def fetch_mstr_quarterly_btc_pnl() -> Optional[Dict[str, float]]:
    """Fetch Strategy's quarterly fair-value bitcoin unrealized gain/loss ($B) from SEC XBRL."""
    facts = fetch_sec_companyfacts("0001050446")
    if not facts:
        return None
    gaap = (facts.get("facts") or {}).get("us-gaap") or {}
    out: Dict[str, Tuple[str, float]] = {}
    for tag, sign in (
        ("CryptoAssetUnrealizedGainLossOperating", 1.0),
        ("CryptoAssetUnrealizedLossOperating", -1.0),
    ):
        for row in ((gaap.get(tag) or {}).get("units") or {}).get("USD") or []:
            if row.get("form") not in ("10-Q", "10-K"):
                continue
            frame = str(row.get("frame") or "")
            m = re.match(r"^CY(\d{4})Q([1-4])$", frame)
            if not m:
                continue
            q_label = f"Q{m.group(2)} {m.group(1)}"
            val = row.get("val")
            if val is None:
                continue
            filed = str(row.get("filed") or "")
            val_bn = round(sign * float(val) / 1e9, 3)
            if q_label not in out or filed > out[q_label][0]:
                out[q_label] = (filed, val_bn)
    return {k: v[1] for k, v in out.items()} if out else None


_GCAT_LAUNCHLOG_CACHE: Optional[List[str]] = None
_GCAT_SATCAT_CACHE: Optional[Tuple[Dict[str, int], List[str]]] = None


def _fetch_gcat_launchlog() -> Optional[List[str]]:
    global _GCAT_LAUNCHLOG_CACHE
    if _GCAT_LAUNCHLOG_CACHE is not None:
        return _GCAT_LAUNCHLOG_CACHE
    raw = _curl_text("https://planet4589.org/space/gcat/tsv/derived/launchlog.tsv", timeout=35)
    if not raw:
        return None
    lines = [l for l in raw.splitlines() if l and not l.startswith("#")]
    if len(lines) < 5000:
        return None
    _GCAT_LAUNCHLOG_CACHE = lines
    return lines


def _fetch_gcat_satcat() -> Optional[Tuple[Dict[str, int], List[str]]]:
    global _GCAT_SATCAT_CACHE
    if _GCAT_SATCAT_CACHE is not None:
        return _GCAT_SATCAT_CACHE
    raw = _curl_text("https://planet4589.org/space/gcat/tsv/cat/satcat.tsv", timeout=40)
    if not raw:
        return None
    all_lines = raw.splitlines()
    if len(all_lines) < 10000:
        return None
    hdr = all_lines[0].split("\t")
    idx = {h.lstrip("#"): i for i, h in enumerate(hdr)}
    if "Name" not in idx or "LDate" not in idx or "Mass" not in idx:
        return None
    rows = [l for l in all_lines[1:] if l and not l.startswith("#")]
    _GCAT_SATCAT_CACHE = (idx, rows)
    return _GCAT_SATCAT_CACHE


def fetch_gcat_spacex_launches_by_year(min_year: int = 2010) -> Optional[Dict[int, Tuple[int, int]]]:
    """Return {year: (spacex_falcon_launches, row_launches)} from Jonathan McDowell's GCAT."""
    lines = _fetch_gcat_launchlog()
    if not lines:
        return None
    seen = set()
    by_yr: Dict[int, List[int]] = {}
    for line in lines:
        cols = line.split("\t")
        if len(cols) < 12:
            continue
        tag = cols[0].strip()
        if tag in seen:
            continue
        seen.add(tag)
        m = re.match(r"^(\d{4})\b", cols[1].strip())
        if not m:
            continue
        yr = int(m.group(1))
        if yr < min_year:
            continue
        lv = cols[9].strip()
        if lv.startswith("Starship"):
            continue
        is_spx = lv.startswith("Falcon 9") or lv.startswith("Falcon Heavy")
        by_yr.setdefault(yr, [0, 0])[0 if is_spx else 1] += 1
    return {yr: (v[0], v[1]) for yr, v in by_yr.items()} if by_yr else None


def fetch_gcat_starlink_by_year(min_year: int = 2019) -> Optional[Dict[int, Tuple[int, int, int]]]:
    """Return {year: (launched, reentered, in_orbit_eop)} from GCAT satcat.tsv."""
    sc = _fetch_gcat_satcat()
    if not sc:
        return None
    idx, rows = sc
    launched: Dict[int, int] = {}
    reentered: Dict[int, int] = {}
    i_name, i_type, i_ld, i_dd = idx["Name"], idx["Type"], idx["LDate"], idx["DDate"]
    need = max(i_name, i_type, i_ld, i_dd)
    for line in rows:
        cols = line.split("\t")
        if len(cols) <= need:
            continue
        if not cols[i_name].strip().startswith("Starlink"):
            continue
        if not cols[i_type].strip().startswith("P"):
            continue
        ld = cols[i_ld].strip()[:4]
        if ld.isdigit() and int(ld) >= min_year:
            launched[int(ld)] = launched.get(int(ld), 0) + 1
        dd = cols[i_dd].strip()[:4]
        if dd.isdigit() and int(dd) >= min_year:
            reentered[int(dd)] = reentered.get(int(dd), 0) + 1
    if not launched:
        return None
    out: Dict[int, Tuple[int, int, int]] = {}
    in_orbit = 0
    for yr in range(min_year, max(launched.keys()) + 1):
        l_n = launched.get(yr, 0)
        r_n = reentered.get(yr, 0)
        in_orbit += l_n - r_n
        out[yr] = (l_n, r_n, in_orbit)
    return out


def fetch_gcat_spacex_mass_by_year(min_year: int = 2012) -> Optional[Dict[int, Tuple[float, float]]]:
    """Return {year: (spacex_tonnes, row_tonnes)} from GCAT launchlog + satcat."""
    ll = _fetch_gcat_launchlog()
    sc = _fetch_gcat_satcat()
    if not ll or not sc:
        return None
    spx_tags = set()
    for line in ll:
        c = line.split("\t")
        if len(c) > 9 and (c[9].startswith("Falcon 9") or c[9].startswith("Falcon Heavy")):
            spx_tags.add(c[0].strip())
    idx, rows = sc
    i_tag, i_type, i_ld, i_mass = idx["Launch_Tag"], idx["Type"], idx["LDate"], idx["Mass"]
    need = max(i_tag, i_type, i_ld, i_mass)
    by_yr: Dict[int, List[float]] = {}
    for line in rows:
        c = line.split("\t")
        if len(c) <= need:
            continue
        if not c[i_type].strip().startswith("P"):
            continue
        ld = c[i_ld].strip()[:4]
        if not ld.isdigit() or int(ld) < min_year:
            continue
        ms = c[i_mass].strip()
        if not ms or ms == "-":
            continue
        try:
            m_t = float(ms) / 1000.0
        except ValueError:
            continue
        yr = int(ld)
        by_yr.setdefault(yr, [0.0, 0.0])[0 if c[i_tag].strip() in spx_tags else 1] += m_t
    return {yr: (round(v[0], 1), round(v[1], 1)) for yr, v in by_yr.items()} if by_yr else None


def fetch_big_tech_latest_debt() -> Optional[Tuple[str, Dict[str, float]]]:
    """Fetch latest quarterly total debt ($B) from SEC EDGAR XBRL for Big Tech + CoreWeave."""
    specs = [
        ("oracle_bn", "0001341439", ["LongTermNotesAndLoans", "LongTermDebtNoncurrent"], ["NotesPayableCurrent", "LongTermDebtCurrent", "DebtCurrent"]),
        ("meta_bn", "0001326801", ["LongTermDebtNoncurrent"], ["LongTermDebtCurrent"]),
        ("amazon_bn", "0001018724", ["LongTermDebtNoncurrent"], ["LongTermDebtCurrent"]),
        ("microsoft_bn", "0000789019", ["LongTermDebtNoncurrent"], ["LongTermDebtCurrent"]),
        ("alphabet_bn", "0001652044", ["LongTermDebtNoncurrent"], ["LongTermDebtCurrent"]),
        ("coreweave_bn", "0001769628", ["DebtInstrumentCarryingAmount", "LongTermDebtNoncurrent"], []),
    ]
    out: Dict[str, float] = {}
    dates: List[str] = []
    for col, cik, lt_tags, st_tags in specs:
        facts = fetch_sec_companyfacts(cik)
        if not facts:
            continue
        lt_hit = sec_latest_instant_usd(facts, lt_tags, min_end="2026-01-01")
        if not lt_hit:
            continue
        end_d, lt_val = lt_hit
        st_val = sec_instant_on_date_usd(facts, st_tags, end_d) if st_tags else 0.0
        tot_bn = round((lt_val + (st_val or 0.0)) / 1e9, 1)
        if 1.0 <= tot_bn <= 500.0:
            out[col] = tot_bn
            dates.append(end_d)
    if len(out) < 5:
        return None
    # Label based on median/mode latest quarter (e.g. Sep 2026)
    dates.sort()
    rep = dates[len(dates) // 2]
    d_obj = dt.date.fromisoformat(rep)
    label = f"Latest ({d_obj.strftime('%b %Y')})"
    return label, out


def fetch_coreweave_quarterly_rpo_rev() -> Optional[List[Tuple[str, float, float]]]:
    """Fetch CoreWeave quarterly RPO backlog ($B) and revenue ($B) from SEC XBRL."""
    facts = fetch_sec_companyfacts("0001769628")
    if not facts:
        return None
    gaap = (facts.get("facts") or {}).get("us-gaap") or {}
    rpo_by_q: Dict[str, Tuple[str, float]] = {}
    for row in ((gaap.get("RevenueRemainingPerformanceObligation") or {}).get("units") or {}).get("USD") or []:
        if row.get("form") not in ("10-Q", "10-K") or "start" in row or row.get("val") is None:
            continue
        end = str(row.get("end") or "")
        m = re.match(r"^(\d{4})-(\d{2})-", end)
        if not m:
            continue
        yr, mo = int(m.group(1)), int(m.group(2))
        q = (mo - 1) // 3 + 1
        ql = f"Q{q} {yr}"
        filed = str(row.get("filed") or "")
        if ql not in rpo_by_q or filed > rpo_by_q[ql][0]:
            rpo_by_q[ql] = (filed, round(float(row["val"]) / 1e9, 1))
    rev_by_q: Dict[str, Tuple[str, float]] = {}
    for tag in ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues"):
        for row in ((gaap.get(tag) or {}).get("units") or {}).get("USD") or []:
            if row.get("form") not in ("10-Q", "10-K") or row.get("val") is None:
                continue
            frame = str(row.get("frame") or "")
            m = re.match(r"^CY(\d{4})Q([1-4])$", frame)
            if not m:
                continue
            ql = f"Q{m.group(2)} {m.group(1)}"
            filed = str(row.get("filed") or "")
            if ql not in rev_by_q or filed > rev_by_q[ql][0]:
                rev_by_q[ql] = (filed, round(float(row["val"]) / 1e9, 2))
    out = []
    for ql in rpo_by_q:
        if ql in rev_by_q and 1.0 <= rpo_by_q[ql][1] <= 1000.0 and 0.1 <= rev_by_q[ql][1] <= 100.0:
            out.append((ql, rpo_by_q[ql][1], rev_by_q[ql][1]))
    out.sort(key=lambda x: (int(x[0].split()[1]), int(x[0].split()[0][1:])))
    return out if out else None


def fetch_tesla_annual_revenue_bn() -> Optional[Dict[int, float]]:
    """Fetch Tesla annual 10-K revenue ($B) by fiscal year from SEC EDGAR XBRL."""
    facts = fetch_sec_companyfacts("0001318605")
    if not facts:
        return None
    gaap = (facts.get("facts") or {}).get("us-gaap") or {}
    out: Dict[int, Tuple[str, float]] = {}
    for tag in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"):
        for row in ((gaap.get(tag) or {}).get("units") or {}).get("USD") or []:
            if row.get("form") != "10-K" or row.get("val") is None:
                continue
            frame = str(row.get("frame") or "")
            m = re.match(r"^CY(\d{4})$", frame)
            if not m:
                continue
            yr = int(m.group(1))
            val_bn = round(float(row["val"]) / 1e9, 4)
            filed = str(row.get("filed") or "")
            if val_bn > 0.05 and (yr not in out or filed > out[yr][0]):
                out[yr] = (filed, val_bn)
    return {yr: v[1] for yr, v in out.items()} if out else None


def _fetch_fred_csv_series(series_id: str) -> Optional[List[Tuple[str, float]]]:
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    raw = _curl_text(url, timeout=25)
    if not raw:
        return None
    out: List[Tuple[str, float]] = []
    for line in raw.splitlines()[1:]:
        parts = line.split(",")
        if len(parts) < 2 or not parts[1] or parts[1] == ".":
            continue
        try:
            out.append((parts[0].strip(), float(parts[1].strip())))
        except ValueError:
            continue
    return out if len(out) >= 10 else None


def _fetch_yahoo_closes_by_year(symbol: str, start_year: int = 2019) -> Optional[Dict[int, Tuple[str, float]]]:
    """Return {year: (last_date_iso, last_close)} from Yahoo chart API."""
    start_ts = int(dt.datetime(start_year, 1, 1, tzinfo=dt.timezone.utc).timestamp())
    end_ts = int(dt.datetime.now(dt.timezone.utc).timestamp()) + 86400
    enc = symbol.replace("^", "%5E").replace("=", "%3D")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{enc}?period1={start_ts}&period2={end_ts}&interval=1d"
    raw = _curl_text(url, headers=["User-Agent: Mozilla/5.0"], timeout=25)
    if not raw:
        return None
    try:
        res = json.loads(raw)["chart"]["result"][0]
        ts = res["timestamp"]
        closes = res["indicators"]["quote"][0]["close"]
    except Exception:
        return None
    by_yr: Dict[int, Tuple[str, float]] = {}
    for t, c in zip(ts, closes):
        if c is None or c <= 0:
            continue
        d = dt.datetime.fromtimestamp(t, tz=dt.timezone.utc).strftime("%Y-%m-%d")
        yr = int(d[:4])
        if yr not in by_yr or d > by_yr[yr][0]:
            by_yr[yr] = (d, float(c))
    return by_yr if by_yr else None


def _fred_last_in_year(series: List[Tuple[str, float]], year: int) -> Optional[Tuple[str, float]]:
    best = None
    prefix = f"{year}-"
    for d, v in series:
        if d.startswith(prefix):
            if best is None or d > best[0]:
                best = (d, v)
    return best


def fetch_annual_asset_factors_since_2025() -> Optional[Dict[int, Dict[str, float]]]:
    """Compute annual/YTD gross return factors (e.g. 1.08 for +8%) for years >= 2026
    using Yahoo ^SP500TR, GC=F, BTC-USD and FRED DGS10, DGS3MO, CSUSHPINSA, CPIAUCSL."""
    sp = _fetch_yahoo_closes_by_year("^SP500TR", start_year=2019)
    gold = _fetch_yahoo_closes_by_year("GC=F", start_year=2019)
    btc = _fetch_yahoo_closes_by_year("BTC-USD", start_year=2019)
    dgs10 = _fetch_fred_csv_series("DGS10")
    dgs3m = _fetch_fred_csv_series("DGS3MO")
    hpi = _fetch_fred_csv_series("CSUSHPINSA")
    cpi = _fetch_fred_csv_series("CPIAUCSL")
    if not sp or not gold or not dgs10 or not dgs3m or not cpi:
        return None
    cur_yr = dt.date.today().year
    out: Dict[int, Dict[str, float]] = {}
    for yr in range(2026, cur_yr + 1):
        if yr not in sp or (yr - 1) not in sp or yr not in gold or (yr - 1) not in gold:
            continue
        sp_ret = sp[yr][1] / sp[yr - 1][1]
        gold_ret = gold[yr][1] / gold[yr - 1][1]
        btc_ret = (btc[yr][1] / btc[yr - 1][1]) if (btc and yr in btc and (yr - 1) in btc) else None
        # 10Y Treasury annual total return approx: coupon + modified duration (~7.5) * (-delta_y)
        y_prev = _fred_last_in_year(dgs10, yr - 1)
        y_curr = _fred_last_in_year(dgs10, yr)
        if not y_prev or not y_curr:
            continue
        yp, yc = y_prev[1] / 100.0, y_curr[1] / 100.0
        # Fraction of year elapsed for YTD coupon accrual
        d_curr = dt.date.fromisoformat(y_curr[0])
        frac = min(1.0, max(0.05, d_curr.timetuple().tm_yday / 365.25))
        t10_ret = max(0.5, 1.0 + yp * frac + 7.5 * (yp - yc))
        # 3M T-bill total return approx: average rate * frac
        tb_vals = [v / 100.0 for d, v in dgs3m if d.startswith(f"{yr}-")]
        tb_ret = 1.0 + (sum(tb_vals) / len(tb_vals)) * frac if tb_vals else 1.0
        # US real estate (Case-Shiller)
        h_prev = _fred_last_in_year(hpi, yr - 1) if hpi else None
        h_curr = _fred_last_in_year(hpi, yr) if hpi else None
        re_ret = (h_curr[1] / h_prev[1]) if (h_prev and h_curr and h_prev[1] > 0) else 1.0
        # CPI inflation factor
        c_prev = _fred_last_in_year(cpi, yr - 1)
        c_curr = _fred_last_in_year(cpi, yr)
        cpi_ret = (c_curr[1] / c_prev[1]) if (c_prev and c_curr and c_prev[1] > 0) else 1.0
        out[yr] = {
            "date": sp[yr][0],
            "sp500": sp_ret,
            "t10": t10_ret,
            "tbill": tb_ret,
            "gold": gold_ret,
            "re": re_ret,
            "btc": btc_ret if btc_ret is not None else 1.0,
            "cpi": cpi_ret,
            "frac": frac,
        }
    return out if out else None
