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
