#!/usr/bin/env python3
"""Native refresh for the 26 charts Mark approved on 2026-12-30 ("Please add all").

bot3/9000000041-54 (batch A) and bot3/9000000055-66 (batch B). Each chart refetches
live data and falls back to its committed CSV in data/charts/bot3 when the live
fetch fails, then writes the library PNG, thumbnail and interactive JSON.
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Dict, List, Optional

import pandas as pd

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from native_charts.pipeline import build_thumbnail, write_interactive_json  # noqa: E402

BOOK = "bot3"
WORKBOOK = "My Bot's Sheets"
SEC_UA = "Chartmaker research marksgrokbot@gmail.com"

TITLES = {
    9000000041: "Bitcoin's Returns After a Down Year",
    9000000042: "Bitcoin's 10 Worst Days Since 2014",
    9000000043: "Bitcoin 14-Day RSI",
    9000000044: "Bitcoin's 2026 Return by Currency",
    9000000045: "Bitcoin Mining Pool Concentration",
    9000000046: "Bitcoin Difficulty Adjustments",
    9000000047: "Crypto Fear & Greed Index",
    9000000048: "CME Bitcoin Futures Open Interest",
    9000000049: "Strategy (MSTR) Returns By Year",
    9000000050: "Corporate Bitcoin Holdings by Country",
    9000000051: "Tesla vs. SpaceX Bitcoin Holdings",
    9000000052: "Strategy Insider Open-Market Trades",
    9000000053: "Strategy Software Revenue by Year",
    9000000054: "Coinbase Annual Revenue",
    9000000055: "Autonomous Vehicle Crash Reports by Company",
    9000000056: "Uber ($UBER) Returns By Year",
    9000000057: "SpaceX Launches by Launch Site",
    9000000058: "SpaceX Cash vs. Long-Term Debt",
    9000000059: "Big Tech Quarterly Interest Expense",
    9000000060: "Big Tech Investments in Private Companies",
    9000000061: "Debt Ceiling Headroom",
    9000000062: "U.S. Treasury Debt Maturing by Year",
    9000000063: "Federal Debt per US Resident",
    9000000064: "US Customs Duty Collections",
    9000000065: "Federal Funds Target Rate (Upper Bound)",
    9000000066: "S&P 500 Maximum Drawdown Each Year",
}

# Interactive-view description per chart: (chart type, category column, [(column, series name)], y title)
SPEC = {
    9000000041: ("column", "down_year", [("down_year_return_pct", "Down-year return (%)"), ("next_year_return_pct", "Next-year return (%)")], "Return (%)"),
    9000000042: ("bar", "date", [("daily_return_pct", "Daily price change (%)")], "Daily price change (%)"),
    9000000043: ("line", "date", [("rsi_14", "14-day RSI")], "14-day RSI"),
    9000000044: ("bar", "currency", [("btc_return_pct", "Bitcoin return (%)")], "Bitcoin return (%)"),
    9000000045: ("bar", "pool", [("share_pct", "Share of blocks (%)")], "Share of blocks (%)"),
    9000000046: ("column", "date", [("change_pct", "Difficulty change (%)")], "Difficulty change (%)"),
    9000000047: ("line", "timestamp_utc", [("value", "Fear & Greed Index")], "Index"),
    9000000048: ("line", "report_date", [("open_interest_contracts", "Open interest (contracts)")], "Contracts"),
    9000000049: ("column", "year", [("pct_change", "% Change")], "Annual return (%)"),
    9000000050: ("bar", "country", [("btc", "Bitcoin held")], "Bitcoin held"),
    9000000051: ("column", "company", [("btc", "Bitcoin held")], "Bitcoin held"),
    9000000052: ("column", "quarter", [("buys_usd", "Open-market buys ($)"), ("sells_usd", "Open-market sells ($)")], "$"),
    9000000053: ("column", "year", [("revenue_usd", "Revenue ($)")], "Revenue ($)"),
    9000000054: ("column", "year", [("revenue_usd", "Revenue ($)")], "Revenue ($)"),
    9000000055: ("bar", "company", [("incidents", "Crash incidents")], "Distinct crash incidents"),
    9000000056: ("column", "year", [("pct_change", "% Change")], "Annual return (%)"),
    9000000057: ("column", "year", [("Florida", "Florida"), ("California", "California"), ("Texas", "Texas")], "Launches"),
    9000000058: ("line", "date", [("cash_bn", "Cash ($B)"), ("debt_bn", "Long-term debt ($B)")], "$ billions"),
    9000000059: ("line", "quarter_end", [("Microsoft", "Microsoft"), ("Alphabet", "Alphabet"), ("Amazon", "Amazon"), ("Meta", "Meta"), ("Oracle", "Oracle")], "Interest expense ($ billions)"),
    9000000060: ("line", "date", [(name, name) for name in ("Microsoft", "Alphabet", "Amazon", "Meta", "NVIDIA", "Salesforce", "Anthropic", "SpaceX")], "$ billions"),
    9000000061: ("line", "date", [("headroom_bn", "Headroom ($B)")], "$ billions"),
    9000000062: ("column", "maturity_year", [("amount_tn", "Maturing ($T)")], "$ trillions"),
    9000000063: ("line", "date", [("debt_per_person", "Debt per person ($)")], "Debt per person ($)"),
    9000000064: ("line", "quarter", [("customs_bn_saar", "Customs duties ($B annual rate)")], "$ billions"),
    9000000065: ("line", "date", [("target_upper", "Fed funds target, upper bound (%)")], "Percent"),
    9000000066: ("column", "year", [("max_drawdown_pct", "Maximum drawdown (%)")], "Maximum drawdown (%)"),
}
TABLES = {9000000041, 9000000049, 9000000056}
COLORS = ["#1A365D", "#B23A48", "#D96B27", "#1F7A6E", "#6B4C9A"]


def _csv(repo: str, gid: int) -> str:
    return os.path.join(repo, "data", "charts", BOOK, f"{gid}.csv")


def _curl(url: str, out: str) -> None:
    last = None
    for _ in range(3):
        rc = subprocess.run(["curl", "-4", "-sS", "-f", "--max-time", "40", "-A", SEC_UA, url, "-o", out],
                            capture_output=True).returncode
        if rc == 0:
            return
        last = rc
        time.sleep(1)
    raise RuntimeError(f"download failed ({last}): {url}")


def _prepare_sec_inputs(raw: str) -> None:
    """Fetch Strategy/Coinbase XBRL facts and Strategy Form 4 filings for batch A charts 52-54."""
    os.makedirs(os.path.join(raw, "f4"), exist_ok=True)
    for cik, fn in (("0001050446", "mstr_facts.json"), ("0001679788", "coin_facts.json")):
        _curl(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", os.path.join(raw, fn))
        time.sleep(0.15)
    rows = []
    for sub in ("https://data.sec.gov/submissions/CIK0001050446.json",
                "https://data.sec.gov/submissions/CIK0001050446-submissions-001.json"):
        p = os.path.join(raw, os.path.basename(sub))
        _curl(sub, p)
        s = json.load(open(p))
        r = s["filings"]["recent"] if "recent" in s.get("filings", {}) else s
        for i in range(len(r["form"])):
            if r["form"][i] in ("4", "4/A") and r["filingDate"][i] >= "2019-01-01":
                rows.append((r["filingDate"][i], r["form"][i], r["accessionNumber"][i]))
        time.sleep(0.15)
    if len(rows) < 400:
        raise RuntimeError(f"only {len(rows)} Strategy Form 4 filings listed")
    for _, _, acc in rows:
        out = os.path.join(raw, "f4", f"{acc}.xml")
        base = f"https://www.sec.gov/Archives/edgar/data/1050446/{acc.replace('-', '')}/"
        ok = False
        for name in ("ownership.xml", "doc4.xml", "form4.xml"):
            try:
                _curl(base + name, out)
                ok = True
                break
            except RuntimeError:
                continue
        if not ok:
            raise RuntimeError(f"Form 4 {acc} not downloaded")
        time.sleep(0.12)
    with open(os.path.join(raw, "f4_index.json"), "w") as f:
        json.dump(rows, f)


def _num(v):
    if v is None or v == "" or (isinstance(v, float) and pd.isna(v)):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, 4)


def _write_json(repo: str, gid: int) -> None:
    ctype, cat_col, cols, y_title = SPEC[gid]
    df = pd.read_csv(_csv(repo, gid), dtype={cat_col: str})
    cats = [str(c)[:10] if cat_col == "timestamp_utc" else str(c) for c in df[cat_col]]
    series = []
    for i, (col, name) in enumerate(cols):
        if col not in df.columns:
            continue
        series.append({"name": name, "type": "column" if ctype in ("column", "bar") else "line", "axis": "left",
                       "color": COLORS[i % len(COLORS)], "data": [_num(v) for v in df[col]],
                       "labels": False, "smooth": False, "step": gid == 9000000065})
    if gid == 9000000060:
        from native_charts.dec30_new_charts import BLUE, ORANGE
        private_colors = {
            "Microsoft": BLUE, "Alphabet": "#3E8E41", "Amazon": ORANGE, "Meta": "#6B4C9A",
            "NVIDIA": "#007F86", "Salesforce": "#C2297E", "Anthropic": "#8A6500", "SpaceX": "#333333",
        }
        for item in series:
            item["color"] = private_colors[item["name"]]
    title = TITLES[gid]
    if gid == 9000000044:
        title = f"Bitcoin's {int(str(max(df['fx_end_date']))[:4])} Return by Currency"
    out = write_interactive_json(
        repo=repo, book=BOOK, gid=gid, n=1, chart_id=gid, title=title, tab=title, workbook=WORKBOOK,
        source="", categories=cats, y_title=y_title, y_format="number", series_list=series,
        chart_type="column" if ctype in ("column", "bar") else "line", y_min=None,
    )
    with open(out, encoding="utf-8") as f:
        doc = json.load(f)
    if ctype == "bar":
        doc["horizontal"] = True
    if gid == 9000000060:
        # Companies report on different fiscal calendars; connect each company's reported points.
        doc["connectNulls"] = True
        doc["source"] = ("SEC filings. Equity securities without readily determinable fair value (mostly private-company stakes). "
                         "Anthropic: fair value of warrants to acquire shares of a private company. "
                         "SpaceX: equity-method investments from September 2026 when the standard measure is not reported; "
                         "earlier periods use the standard measure.")
    if gid in TABLES:
        doc["table"] = {"columns": list(df.columns), "rows": df.astype(str).values.tolist()}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")


def _publish(repo: str, gid: int, src_png: str) -> None:
    full = os.path.join(repo, "static", "sheets", "full", BOOK, f"{gid}.png")
    thumb = os.path.join(repo, "static", "sheets", "thumbs", BOOK, f"{gid}.jpg")
    os.makedirs(os.path.dirname(full), exist_ok=True)
    os.makedirs(os.path.dirname(thumb), exist_ok=True)
    shutil.copyfile(src_png, full)
    build_thumbnail(full, thumb)
    _write_json(repo, gid)


def _render_a_from_csv(a, repo: str, gid: int) -> None:
    """Redraw a batch A chart from its committed CSV (used when the live fetch fails)."""
    df = pd.read_csv(_csv(repo, gid))
    png = a.out_png(gid)
    if gid == 9000000041:
        rows = [[str(int(r.down_year)), a.pct_label(r.down_year_return_pct, 1),
                 (f"{int(r.next_year)} YTD" if int(r.next_year) == pd.Timestamp.now(tz="America/New_York").year else str(int(r.next_year))),
                 a.pct_label(r.next_year_return_pct, 1)] for r in df.itertuples()]
        a.render_table(gid, TITLES[gid], ["Down Year", "Return", "Next Year", "Next Year Return"], rows,
                       [0.22, 0.24, 0.26, 0.28], pct_cols=(1, 3))
    elif gid == 9000000049:
        cur = pd.Timestamp.now(tz="America/New_York").year
        cells = [[f"{int(r.year)} YTD" if (int(r.year) == cur and not str(r.end_date).endswith("-12-31")) else str(int(r.year)), f"${r.year_start:,.2f}",
                  f"${r.year_end:,.2f}", a.pct_label((r.year_end / r.year_start - 1) * 100)] for r in df.itertuples()]
        a._render_btc_returns_by_year(out_png=png, title=TITLES[gid],
                                      col_labels=["Year", "Year Start", "Year End", "% Change"], cell_rows=cells)
    elif gid in (9000000042, 9000000044, 9000000045, 9000000050):
        raise RuntimeError("hbar fallback not implemented")
    else:
        raise RuntimeError("fallback not implemented")
    if not os.path.exists(png):
        raise RuntimeError("fallback produced no PNG")


def run_all(repo: str = REPO_ROOT) -> List[dict]:
    from native_charts import dec30_preview_batch_a as a
    from native_charts import dec30_preview_batch_b as b

    results: List[dict] = []
    tmp = tempfile.mkdtemp(prefix="dec30_ab_")
    a.OUT_DIR = tmp
    a.RAW = os.path.join(tmp, "raw")
    os.makedirs(a.RAW, exist_ok=True)
    b.OUT_DIR = tmp
    b.RAW = os.path.join(tmp, "raw_b")
    os.makedirs(b.RAW, exist_ok=True)

    backups: Dict[int, Optional[bytes]] = {}
    for gid in TITLES:
        p = _csv(repo, gid)
        backups[gid] = open(p, "rb").read() if os.path.exists(p) else None

    def finish(gid: int, mode: str, err: Optional[str] = None) -> None:
        src = os.path.join(tmp, f"{gid}.png")
        if not os.path.exists(src):
            results.append({"key": f"{BOOK}/{gid}", "error": err or "no PNG rendered"})
            return
        _publish(repo, gid, src)
        title = TITLES[gid]
        if gid == 9000000044:
            with open(os.path.join(repo, "static", "sheets", "data", BOOK, f"{gid}.json"), encoding="utf-8") as f:
                title = json.load(f).get("title", title)
        results.append({"key": f"{BOOK}/{gid}", "title": title, "mode": mode, **({"live_error": err} if err else {})})

    def restore(gid: int) -> None:
        if backups[gid] is not None:
            with open(_csv(repo, gid), "wb") as f:
                f.write(backups[gid])

    # ---- batch A
    cm = None
    try:
        cm = a.coinmetrics_btc()
    except Exception as exc:  # noqa: BLE001
        cm_err = repr(exc)
    sec_err = None
    try:
        _prepare_sec_inputs(a.RAW)
    except Exception as exc:  # noqa: BLE001
        sec_err = repr(exc)
    a_steps = {
        9000000041: lambda: a.chart_01(cm), 9000000042: lambda: a.chart_02(cm), 9000000043: lambda: a.chart_03(cm),
        9000000044: lambda: a.chart_04(cm), 9000000045: a.chart_05, 9000000046: a.chart_06, 9000000047: a.chart_07,
        9000000048: a.chart_08, 9000000049: a.chart_09, 9000000050: a.chart_10, 9000000051: a.chart_11,
        9000000052: a.chart_12, 9000000053: a.chart_13, 9000000054: a.chart_14,
    }
    for gid, fn in a_steps.items():
        err = None
        try:
            if cm is None and gid in (9000000041, 9000000042, 9000000043, 9000000044):
                raise RuntimeError(cm_err)
            if sec_err and gid in (9000000052, 9000000053, 9000000054):
                raise RuntimeError(sec_err)
            fn()
            mode = "live"
        except Exception as exc:  # noqa: BLE001
            err = repr(exc)
            restore(gid)
            try:
                _render_a_from_csv(a, repo, gid)
                mode = "saved CSV"
            except Exception as exc2:  # noqa: BLE001
                # keep the previously published PNG rather than dropping the chart
                full = os.path.join(repo, "static", "sheets", "full", BOOK, f"{gid}.png")
                if os.path.exists(full):
                    shutil.copyfile(full, os.path.join(tmp, f"{gid}.png"))
                    mode = "previous PNG"
                    err = f"{err}; fallback: {exc2!r}"
                else:
                    results.append({"key": f"{BOOK}/{gid}", "error": f"{err}; fallback: {exc2!r}"})
                    continue
        finish(gid, mode, err)

    # ---- batch B (with_fallback already swaps in the saved CSV on a live failure)
    for gid, fn in b.CHARTS.items():
        try:
            fn()
            note = b.NOTES.get(gid, {})
            finish(gid, note.get("mode", "live"))
        except Exception as exc:  # noqa: BLE001
            restore(gid)
            results.append({"key": f"{BOOK}/{gid}", "error": repr(exc)})
    shutil.rmtree(tmp, ignore_errors=True)
    return results


if __name__ == "__main__":
    repo = sys.argv[1] if len(sys.argv) > 1 else REPO_ROOT
    print(json.dumps(run_all(repo), indent=2))
