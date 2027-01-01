#!/usr/bin/env python3
"""Preview builder for Mark's Dec 30 batch B chart picks (proposals #19, #21, #24, #25,
#29, #30, #35, #36, #37, #38, #41, #47) -> bot3/9000000055..66.

PREVIEW ONLY: renders PNGs to /workspace/new_charts_dec30b and writes data CSVs under
data/charts/bot3. Not registered in the catalog/registry; nothing is deployed.
Each loader fetches live primary-source data and falls back to the saved CSV.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import os
import re
import subprocess
import sys
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import FuncFormatter, MultipleLocator

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from native_charts.dec30_new_charts import (  # noqa: E402
    AVG, BG, BLUE, GRID, INK, NAVY, ORANGE, RED, SPINE, TEAL,
    _check_layout, _setup_fonts,
)

OUT_DIR = os.environ.get("PREVIEW_OUT", "/workspace/new_charts_dec30b")
DATA_DIR = os.path.join(REPO_ROOT, "data", "charts", "bot3")
RAW = os.path.join(OUT_DIR, "raw_b")
SEC_UA = "GrokBot marksgrokbot@gmail.com"
PURPLE = "#6B4C9A"
GREEN = "#3E8E41"

NOTES: Dict[int, dict] = {}


def curl(url: str, ua: Optional[str] = None, timeout: int = 60) -> bytes:
    cmd = ["curl", "-4", "-g", "-fsSL", "--max-time", str(timeout)]
    if ua:
        cmd += ["-A", ua]
    cmd.append(url)
    last = None
    for _ in range(3):
        try:
            return subprocess.check_output(cmd, stderr=subprocess.DEVNULL)
        except Exception as exc:  # noqa: BLE001
            last = exc
    raise last  # type: ignore[misc]


def csv_path(gid: int) -> str:
    return os.path.join(DATA_DIR, f"{gid}.csv")


def with_fallback(gid: int, loader: Callable[[], pd.DataFrame], parse_dates: Optional[List[str]] = None) -> Tuple[pd.DataFrame, str]:
    path = csv_path(gid)
    try:
        df = loader()
        os.makedirs(DATA_DIR, exist_ok=True)
        df.to_csv(path, index=False)
        return df, "live"
    except Exception as exc:  # noqa: BLE001
        if not os.path.exists(path):
            raise
        return pd.read_csv(path, parse_dates=parse_dates), f"saved CSV ({exc})"


def new_fig(title: str, rect=(0.085, 0.11, 0.80, 0.75), title_size: float = 31):
    _setup_fonts()
    fig = plt.figure(figsize=(16, 9), dpi=120, facecolor=BG)
    ax = fig.add_axes(list(rect), facecolor=BG)
    fig.text(0.045, 0.925, title, fontsize=title_size, fontweight="bold", va="center", color=INK)
    return fig, ax


def style_axes(ax, y_fmt=None, y_step=None):
    ax.tick_params(axis="both", labelsize=17, length=0, pad=10)
    if y_fmt is not None:
        ax.yaxis.set_major_formatter(FuncFormatter(y_fmt))
    if y_step is not None:
        ax.yaxis.set_major_locator(MultipleLocator(y_step))
    ax.grid(axis="y", color=GRID, linewidth=1, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(SPINE)
    ax.spines["bottom"].set_linewidth(1)


def year_ticks(ax, start: pd.Timestamp, end: pd.Timestamp, step: int, right_pad_days: int):
    ax.set_xlim(start, end + pd.Timedelta(days=right_pad_days))
    ticks = [pd.Timestamp(y, 1, 1) for y in range(start.year - 1, end.year + 1)]
    ticks = [t for t in ticks if t >= start - pd.Timedelta(days=1) and t.year % step == 0]
    ax.set_xticks(ticks)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    if ax.get_xticklabels():
        ax.get_xticklabels()[0].set_horizontalalignment("left")


def end_labels(ax, items: List[Tuple[float, str, str]], min_gap_frac: float = 0.06):
    lo, hi = ax.get_ylim()
    span = hi - lo
    gap = min_gap_frac * span
    order = sorted(range(len(items)), key=lambda i: items[i][0])
    ys = [items[i][0] for i in order]
    for k in range(1, len(ys)):
        if ys[k] - ys[k - 1] < gap:
            ys[k] = ys[k - 1] + gap
    if ys and ys[-1] > hi - 0.01 * span:
        shift = ys[-1] - (hi - 0.01 * span)
        ys = [y - shift for y in ys]
    if ys and ys[0] < lo + 0.01 * span:
        shift = (lo + 0.01 * span) - ys[0]
        ys = [y + shift for y in ys]
    trans = ax.get_yaxis_transform()
    for k, i in enumerate(order):
        y0, text, color = items[i]
        if abs(ys[k] - y0) > 0.004 * span:
            ax.plot([1.0, 1.012], [y0, ys[k]], transform=trans, color=color, lw=1.3, clip_on=False)
        ax.text(1.016, ys[k], text, transform=trans, ha="left", va="center", fontsize=18,
                fontweight="bold", color=color, clip_on=False)


def source_line(fig, text: str, x: float = 0.045, y: float = 0.02):
    if text:
        fig.text(x, y, text, fontsize=15, color="#55515B", ha="left", va="bottom")


def save(fig, ax, gid: int):
    issues = _check_layout(fig, ax, gid)
    path = os.path.join(OUT_DIR, f"{gid}.png")
    fig.savefig(path, dpi=120, facecolor=BG)
    plt.close(fig)
    return path, issues


def multiline(gid, title, series, y_title, y_fmt, step_years, source, y_min=None, y_max=None,
              y_step=None, rect=None, step_draw=False, right_pad_days=40, source_notes=None,
              end_label_gap=0.06):
    fig, ax = new_fig(title, rect or (0.085, 0.12, 0.79, 0.74))
    labels = []
    all_dates = []
    for s in series:
        d = pd.DatetimeIndex(pd.to_datetime(s["dates"]))
        v = pd.Series(list(s["values"]), dtype=float).reset_index(drop=True)
        if step_draw:
            ax.step(d, v, where="post", color=s["color"], lw=2.6, zorder=3)
        else:
            ax.plot(d, v, color=s["color"], lw=2.6, zorder=3, marker=s.get("marker"), ms=8)
        all_dates += list(d)
        li = v.last_valid_index()
        labels.append((float(v.iloc[li]), s["label"], s["color"]))
        ax.scatter([d[li]], [float(v.iloc[li])], s=55, color=s["color"], zorder=5, edgecolor=BG,
                   linewidth=1.2, clip_on=False)
    vals = pd.concat([pd.Series(list(s["values"]), dtype=float) for s in series])
    vmin, vmax = float(vals.min()), float(vals.max())
    span = max(vmax - vmin, 1e-9)
    ax.set_ylim(y_min if y_min is not None else vmin - 0.08 * span,
                y_max if y_max is not None else vmax + 0.08 * span)
    year_ticks(ax, pd.Timestamp(min(all_dates)), pd.Timestamp(max(all_dates)), step_years, right_pad_days)
    style_axes(ax, y_fmt, y_step)
    ax.set_ylabel(y_title, fontsize=19, labelpad=12)
    end_labels(ax, labels, min_gap_frac=end_label_gap)
    if source_notes:
        source_line(fig, source, y=0.018 + 0.030 * len(source_notes))
        for i, note in enumerate(source_notes):
            source_line(fig, note, y=0.018 + 0.030 * (len(source_notes) - 1 - i))
    else:
        source_line(fig, source)
    return save(fig, ax, gid)


def hbars(gid, title, labels, values, x_title, source, colors=None, rect=None):
    fig, ax = new_fig(title, rect or (0.20, 0.14, 0.74, 0.72))
    y = list(range(len(values)))[::-1]
    cols = colors or [BLUE] * len(values)
    ax.barh(y, values, color=cols, height=0.7, zorder=3)
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=18, color=INK)
    ax.set_xlim(0, max(values) * 1.12)
    ax.tick_params(axis="x", labelsize=17, length=0, pad=10)
    ax.tick_params(axis="y", length=0, pad=8)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.grid(axis="x", color=GRID, linewidth=1, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(SPINE)
    ax.set_xlabel(x_title, fontsize=19, labelpad=10)
    for yi, v, c in zip(y, values, cols):
        ax.text(v + max(values) * 0.01, yi, f"{v:,.0f}", va="center", ha="left", fontsize=17,
                fontweight="bold", color=c)
    source_line(fig, source)
    return save(fig, ax, gid)


def stacked(gid, title, cats, parts, y_title, source, rect=None, y_step=None):
    fig, ax = new_fig(title, rect or (0.075, 0.12, 0.89, 0.74))
    x = list(range(len(cats)))
    bottom = [0.0] * len(cats)
    for name, vals, col in parts:
        ax.bar(x, vals, bottom=bottom, color=col, width=0.72, zorder=3, label=name)
        bottom = [b + v for b, v in zip(bottom, vals)]
    top = max(bottom)
    ax.set_ylim(0, top * 1.18)
    ax.set_xlim(-0.65, len(cats) - 0.35)
    ax.set_xticks(x)
    ax.set_xticklabels(cats, fontsize=16)
    style_axes(ax, lambda v, _: f"{v:,.0f}", y_step)
    ax.set_ylabel(y_title, fontsize=19, labelpad=12)
    for i, t in enumerate(bottom):
        ax.text(i, t + top * 0.015, f"{t:,.0f}", ha="center", va="bottom", fontsize=15,
                fontweight="bold", color=INK)
    ax.legend(loc="upper left", frameon=False, fontsize=17, ncol=len(parts))
    source_line(fig, source)
    return save(fig, ax, gid)


def vbars(gid, title, labels, values, y_title, y_fmt, source, colors=None, label_every=1,
          y_step=None, rect=None, bar_labels: Optional[Dict[int, str]] = None):
    fig, ax = new_fig(title, rect or (0.08, 0.12, 0.885, 0.74))
    x = list(range(len(values)))
    cols = colors or [BLUE] * len(values)
    ax.bar(x, values, color=cols, width=0.74, zorder=3)
    vmin, vmax = min(min(values), 0), max(max(values), 0)
    span = vmax - vmin
    ax.set_ylim(vmin - (0.10 * span if vmin < 0 else 0), vmax + (0.10 * span if vmax > 0 else 0))
    ax.set_xlim(-0.65, len(values) - 0.35)
    idx = [i for i in range(len(values)) if i % label_every == 0]
    if idx[-1] != len(values) - 1:
        if len(values) - 1 - idx[-1] < label_every:
            idx.pop()
        idx.append(len(values) - 1)
    ax.set_xticks(idx)
    ax.set_xticklabels([labels[i] for i in idx], fontsize=16)
    style_axes(ax, y_fmt, y_step)
    ax.set_ylabel(y_title, fontsize=19, labelpad=12)
    lo, hi = ax.get_ylim()
    for i, txt in (bar_labels or {}).items():
        v = values[i]
        off = 0.015 * (hi - lo)
        ax.text(i, v + (off if v >= 0 else -off), txt, ha="center", va="bottom" if v >= 0 else "top",
                fontsize=15, fontweight="bold", color=cols[i])
    source_line(fig, source)
    return save(fig, ax, gid)


def fiscal_pages(url: str) -> List[dict]:
    rows, page = [], 1
    while True:
        d = json.loads(curl(url + f"&page[number]={page}"))
        rows += d["data"]
        if page >= int(d["meta"].get("total-pages") or 1):
            return rows
        page += 1


def fred(series: str, cosd: str = "1900-01-01") -> Dict[str, float]:
    txt = curl(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}&cosd={cosd}", timeout=40).decode("utf-8-sig")
    out = {}
    for row in csv.reader(io.StringIO(txt)):
        if len(row) >= 2 and row[0] != "observation_date" and row[1] not in ("", "."):
            out[row[0]] = float(row[1])
    if not out:
        raise ValueError(f"empty FRED {series}")
    return out


def companyfacts(cik: str) -> dict:
    p = os.path.join(RAW, f"cf_{cik}.json")
    if os.path.exists(p):
        return json.load(open(p))
    return json.loads(curl(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", ua=SEC_UA))


def quarterly_from_durations(facts: dict, tags: Sequence[str]) -> Dict[str, float]:
    g = facts["facts"]["us-gaap"]
    dur: Dict[Tuple[str, str], Tuple[float, str, int]] = {}
    for pr, t in enumerate(tags):
        for r in g.get(t, {}).get("units", {}).get("USD", []):
            if "start" not in r or r.get("form") not in ("10-Q", "10-K"):
                continue
            k = (r["start"], r["end"])
            cur = dur.get(k)
            if cur is None or pr < cur[2] or (pr == cur[2] and r["filed"] > cur[1]):
                dur[k] = (float(r["val"]), r["filed"], pr)
    D = dt.date.fromisoformat
    q: Dict[str, float] = {}
    for (s, e), (v, _, _) in dur.items():
        if 80 <= (D(e) - D(s)).days <= 100:
            q[e] = v
    for _ in range(6):
        for (s, e), (v, _, _) in dur.items():
            if (D(e) - D(s)).days <= 100 or e in q:
                continue
            for (s2, e2), (v2, _, _) in dur.items():
                if s2 == s and 80 <= (D(e) - D(e2)).days <= 100:
                    q[e] = v - v2
                    break
    return q


# ---------------------------------------------------------------------------
# 55: #19 Autonomous vehicle crash reports by company (NHTSA SGO ADS)
# ---------------------------------------------------------------------------
def load_nhtsa() -> pd.DataFrame:
    base = "https://static.nhtsa.gov/odi/ffdd/sgo-2021-01/"
    cur = pd.read_csv(io.BytesIO(curl(base + "SGO-2021-01_Incident_Reports_ADS.csv")), low_memory=False, encoding_errors="replace")
    arc = pd.read_csv(io.BytesIO(curl(base + "Archive-2021-2025/SGO-2021-01_Incident_Reports_ADS.csv")), low_memory=False, encoding_errors="replace")
    for df in (cur, arc):
        df["Report Version"] = pd.to_numeric(df["Report Version"], errors="coerce").fillna(0)
    df = pd.concat([arc, cur], ignore_index=True).sort_values("Report Version").drop_duplicates("Report ID", keep="last")
    df["iid"] = df["Same Incident ID"].astype(str).str.strip()
    df.loc[df["iid"].isin(["", "nan"]), "iid"] = "RID" + df["Report ID"].astype(str)
    # One crash can be reported by both the ADS developer and a partner (Cruise & GM,
    # Waymo & Transdev). Attribute each distinct incident to the ADS developer.
    partner = {
        "General Motors, LLC": "Cruise LLC",
        "Transdev Alternative Services": "Waymo LLC",
        "Ford Motor Company": "Argo AI",
        "Hyundai Motor America": "Motional",
        "Toyota Motor Engineering & Manufacturing": "May Mobility",
    }

    def pick(ents):
        ents = set(ents)
        for p, dev in partner.items():
            if p in ents and dev in ents:
                ents.discard(p)
        if "PACCAR Incorporated" in ents and len(ents) > 1:
            ents.discard("PACCAR Incorporated")
        return sorted(ents)[0]

    g = df.groupby("iid")["Reporting Entity"].apply(pick)
    counts = g.value_counts()
    if counts.sum() < 1000 or "Waymo LLC" not in counts:
        raise ValueError("NHTSA ADS data looks incomplete")
    out = counts.rename_axis("company").reset_index(name="incidents")
    out["company"] = out["company"].str.replace(r",? (Inc\.|LLC|CORP|Corp)$", "", regex=True).str.strip()
    return out


def chart_55():
    gid = 9000000055
    df, mode = with_fallback(gid, load_nhtsa)
    top = df.head(10)
    rest = int(df["incidents"].iloc[10:].sum())
    labels = top["company"].tolist() + ([f"All others ({len(df) - 10} companies)"] if rest else [])
    vals = [int(v) for v in top["incidents"]] + ([rest] if rest else [])
    colors = [RED if l.startswith("Tesla") else BLUE for l in labels]
    if rest:
        colors[-1] = AVG
    src = ("Source: NHTSA Standing General Order ADS crash reports, July 2021 to Nov 16, 2026. "
           "Reporting practices and miles driven differ by company.")
    _, issues = hbars(gid, "Autonomous Vehicle Crash Reports by Company", labels, vals,
                      "Distinct crash incidents reported", src, colors=colors)
    NOTES[gid] = dict(mode=mode, issues=issues, latest=f"{labels[0]} {vals[0]:,}",
                      total=int(df["incidents"].sum()), table=list(zip(labels, vals)))


# ---------------------------------------------------------------------------
# 56: #21 Uber returns by year (table)
# ---------------------------------------------------------------------------
def chart_56():
    from zoneinfo import ZoneInfo
    from native_charts.dec30_new_charts import _build_returns_rows, _round_int
    from native_charts.wave1_batch3 import _fetch_yahoo_period, _render_btc_returns_by_year

    gid = 9000000056
    title = "Uber ($UBER) Returns By Year"

    def loader():
        return pd.DataFrame(_build_returns_rows(_fetch_yahoo_period("UBER", start_year=2019), first_year=2020))

    df, mode = with_fallback(gid, loader)
    rows = df.to_dict("records")
    current_year = dt.datetime.now(ZoneInfo("America/New_York")).year
    cells = []
    for r in rows:
        pct = (r["year_end"] / r["year_start"] - 1.0) * 100.0
        n = _round_int(pct)
        change = "0%" if n == 0 else (f"-{abs(n):,}%" if n < 0 else f"+{n:,}%")
        label = f"{int(r['year'])} YTD" if int(r["year"]) == current_year else str(int(r["year"]))
        cells.append([label, f"${r['year_start']:,.2f}", f"${r['year_end']:,.2f}", change])
    _render_btc_returns_by_year(out_png=os.path.join(OUT_DIR, f"{gid}.png"), title=title,
                                col_labels=["Year", "Year Start", "Year End", "% Change"], cell_rows=cells)
    NOTES[gid] = dict(mode=mode, issues=[], latest=f"{cells[-1][2]} ({cells[-1][3]}), through {rows[-1]['end_date']}", table=cells)


# ---------------------------------------------------------------------------
# 57: #24 SpaceX launch sites by year (GCAT)
# ---------------------------------------------------------------------------
SITE_GROUP = {"CC": "Florida", "KSC": "Florida", "VS": "California", "VSFBS": "California", "STB": "Texas"}


def load_gcat_sites() -> pd.DataFrame:
    raw = curl("https://planet4589.org/space/gcat/tsv/derived/launchlog.tsv", timeout=60).decode("utf-8", "replace")
    lines = [l for l in raw.splitlines() if l and not l.startswith("#")]
    if len(lines) < 5000:
        raise ValueError("GCAT launch log incomplete")
    seen = {}
    for l in lines:
        c = [x.strip() for x in l.split("\t")]
        if len(c) < 13 or not (c[9].startswith("Falcon") or c[9].startswith("Starship")):
            continue
        m = re.match(r"^(\d{4})", c[1])
        if m:
            seen.setdefault(c[0], (int(m.group(1)), SITE_GROUP.get(c[12], "Other")))
    recs: Dict[int, Dict[str, int]] = {}
    for y, site in seen.values():
        if y >= 2010:
            recs.setdefault(y, {"Florida": 0, "California": 0, "Texas": 0, "Other": 0})[site] += 1
    for y in range(2010, max(recs) + 1):  # keep years with zero launches (2011)
        recs.setdefault(y, {"Florida": 0, "California": 0, "Texas": 0, "Other": 0})
    return pd.DataFrame([{"year": y, **v} for y, v in sorted(recs.items())])


def chart_57():
    gid = 9000000057
    df, mode = with_fallback(gid, load_gcat_sites)
    cur = dt.date.today().year
    cats = [f"{int(y)}*" if int(y) == cur else str(int(y)) for y in df["year"]]
    parts = [("Florida (Cape Canaveral, Kennedy)", [int(v) for v in df["Florida"]], BLUE),
             ("California (Vandenberg)", [int(v) for v in df["California"]], ORANGE),
             ("Texas (Starbase, Starship)", [int(v) for v in df["Texas"]], RED)]
    if df["Other"].sum():
        parts.append(("Other", [int(v) for v in df["Other"]], AVG))
    src = "Source: Jonathan McDowell's GCAT launch log (Falcon 9, Falcon Heavy and Starship). *2026 through Dec 28."
    _, issues = stacked(gid, "SpaceX Launches by Launch Site", cats, parts, "Launches", src, y_step=20)
    last = df.iloc[-1]
    NOTES[gid] = dict(mode=mode, issues=issues,
                      latest={k: int(last[k]) for k in ("Florida", "California", "Texas", "Other")},
                      year=int(last["year"]), total=int(last[["Florida", "California", "Texas", "Other"]].sum()))


# ---------------------------------------------------------------------------
# 58: #25 SpaceX cash vs long-term debt (SEC)
# ---------------------------------------------------------------------------
def load_spacex() -> pd.DataFrame:
    # Dec 2024, Dec 2025 and Mar 2026 come from SpaceX's IPO prospectus (424B4 filed
    # 2026-06-12): balance sheets for cash, debt note "Total debt" net carrying amount.
    # Jun and Sep 2026 are refreshed from XBRL companyfacts (LongTermDebt = same measure).
    rows = {
        "2024-12-31": {"date": "2024-12-31", "cash_bn": 11.385, "debt_bn": 12.262},
        "2025-12-31": {"date": "2025-12-31", "cash_bn": 24.747, "debt_bn": 21.659},
        "2026-03-31": {"date": "2026-03-31", "cash_bn": 15.852, "debt_bn": 29.111},
    }
    facts = json.loads(curl("https://data.sec.gov/api/xbrl/companyfacts/CIK0001181412.json", ua=SEC_UA))["facts"]["us-gaap"]

    def inst(tag):
        out = {}
        for r in facts[tag]["units"]["USD"]:
            if "start" in r or r.get("form") not in ("10-Q", "10-K"):
                continue
            if r["end"] not in out or r["filed"] > out[r["end"]][1]:
                out[r["end"]] = (r["val"], r["filed"])
        return {k: v[0] / 1e9 for k, v in out.items()}

    cash, debt = inst("CashAndCashEquivalentsAtCarryingValue"), inst("LongTermDebt")
    for d in sorted(set(cash) & set(debt)):
        if d > "2026-03-31" or d not in rows:
            rows[d] = {"date": d, "cash_bn": round(cash[d], 3), "debt_bn": round(debt[d], 3)}
    # cross-check overlapping dates
    if abs(cash.get("2025-12-31", 0) - 24.747) > 0.01 or abs(debt.get("2025-12-31", 0) - 21.659) > 0.01:
        raise ValueError("SpaceX XBRL does not match prospectus figures")
    df = pd.DataFrame([rows[d] for d in sorted(rows)])
    if len(df) < 5:
        raise ValueError("SpaceX balance sheet history incomplete")
    return df


def chart_58():
    gid = 9000000058
    df, mode = with_fallback(gid, load_spacex)
    d = pd.to_datetime(df["date"])
    series = [
        {"name": "Cash", "dates": d, "values": df["cash_bn"], "color": TEAL, "marker": "o",
         "label": f"Cash ${df['cash_bn'].iloc[-1]:.1f}B"},
        {"name": "Debt", "dates": d, "values": df["debt_bn"], "color": RED, "marker": "o",
         "label": f"Debt ${df['debt_bn'].iloc[-1]:.1f}B"},
    ]
    src = "Source: SpaceX SEC filings (IPO prospectus and Forms 10-Q). Cash = cash & equivalents; debt excludes finance leases."
    _, issues = multiline(gid, "SpaceX Cash vs. Long-Term Debt", series, "$ billions",
                          lambda v, _: f"${v:,.0f}B", 1, src, y_min=0, y_max=105, y_step=20, right_pad_days=25)
    NOTES[gid] = dict(mode=mode, issues=issues,
                      latest=f"cash ${df['cash_bn'].iloc[-1]:.1f}B, debt ${df['debt_bn'].iloc[-1]:.1f}B on {df['date'].iloc[-1]}",
                      rows=df.astype(str).values.tolist())


# ---------------------------------------------------------------------------
# 59: #29 Hyperscaler interest expense
# ---------------------------------------------------------------------------
# Meta did not tag quarterly interest expense in XBRL for several quarters; these values
# are read from the "Interest expense" line of the MD&A interest tables in its 10-Qs/10-Ks.
META_MDA = {
    "2023-03-31": 55, "2023-06-30": 116, "2023-09-30": 139, "2023-12-31": 446 - 310,
    "2024-03-31": 127, "2024-06-30": 128, "2024-09-30": 209, "2024-12-31": 715 - 464,
    "2025-03-31": 240, "2025-06-30": 241, "2025-09-30": 228, "2025-12-31": 1165 - 709,
    "2026-03-31": 562, "2026-06-30": 783, "2026-09-30": 977,
}


def chart_59():
    gid = 9000000059
    spec = [
        ("Microsoft", "0000789019", ["InterestExpenseNonoperating", "InterestExpense"], BLUE),
        ("Alphabet", "0001652044", ["InterestExpenseNonoperating", "InterestExpense"], GREEN),
        ("Amazon", "0001018724", ["InterestExpenseNonoperating", "InterestExpense"], ORANGE),
        ("Meta", "0001326801", ["InterestExpenseDebt"], PURPLE),
        ("Oracle", "0001341439", ["InterestExpense"], RED),
    ]

    def loader():
        cols = {}
        for name, cik, tags, _ in spec:
            q = quarterly_from_durations(companyfacts(cik), tags)
            if name == "Meta":
                for k, v in META_MDA.items():
                    q[k] = v * 1e6
            cols[name] = {k: v / 1e9 for k, v in q.items() if k >= "2019-01-01"}
        df = pd.DataFrame(cols).sort_index()
        df.index.name = "quarter_end"
        return df.reset_index()

    df, mode = with_fallback(gid, loader)
    df["quarter_end"] = pd.to_datetime(df["quarter_end"])
    series, latest = [], {}
    for name, _, _, col in spec:
        sub = df[["quarter_end", name]].dropna()
        series.append({"name": name, "dates": sub["quarter_end"], "values": sub[name], "color": col,
                       "label": f"{name} ${sub[name].iloc[-1]:.2f}B"})
        latest[name] = (str(sub["quarter_end"].iloc[-1].date()), round(float(sub[name].iloc[-1]), 3))
    src = "Source: SEC filings (Forms 10-Q and 10-K), quarterly interest expense. Meta from its MD&A interest table."
    _, issues = multiline(gid, "Big Tech Quarterly Interest Expense", series, "Interest expense ($ billions)",
                          lambda v, _: f"${v:.1f}B", 1, src, y_min=0, rect=(0.085, 0.12, 0.78, 0.74))
    NOTES[gid] = dict(mode=mode, issues=issues, latest=latest)


# ---------------------------------------------------------------------------
# 60: #30 Big Tech investments in private companies
# ---------------------------------------------------------------------------
PRIVATE_EQUITY_TAG = "EquitySecuritiesWithoutReadilyDeterminableFairValueAmount"

# Historical IPO prospectus disclosures absent from SEC companyfacts (USD billions).
# SpaceX final prospectus (424B4), filed 2026-06-12.
SPACEX_PROSPECTUS = {"2024-12-31": 0.154, "2025-12-31": 0.157, "2026-03-31": 0.168}
# Anthropic final prospectus (424B4), filed 2026-11-19, Note 4:
# fair value of warrants to acquire common shares of a privately held company.
ANTHROPIC_PROSPECTUS = {"2024-12-31": 0.0, "2025-12-31": 0.345, "2026-09-30": 1.128}


def _instant_equity_facts(g: dict, tag: str, extra_forms: Sequence[str] = ()) -> Dict[str, float]:
    inst = {}
    forms = ("10-Q", "10-K") + tuple(extra_forms)
    for r in g.get(tag, {}).get("units", {}).get("USD", []):
        if "start" in r or r.get("form") not in forms:
            continue
        if r["end"] not in inst or r["filed"] > inst[r["end"]][1]:
            inst[r["end"]] = (float(r["val"]), r["filed"])
    return {k: v[0] / 1e9 for k, v in inst.items() if k >= "2019-01-01"}


def _salesforce_private(standard: Dict[str, float], saved: Dict[str, float]) -> Dict[str, float]:
    """Salesforce reports the same measurement-alternative equity balance with XBRL dimensions since 2021."""
    import time
    import xml.etree.ElementTree as ET

    values = dict(standard)
    values.update(saved)
    cutoff = max(saved) if saved else "2021-04-30"
    sub = json.loads(curl("https://data.sec.gov/submissions/CIK0001108524.json", ua=SEC_UA))
    parts = [sub["filings"]["recent"]]
    recent = parts[0]
    recent_dates = [d for d, f in zip(recent.get("reportDate", []), recent.get("form", []))
                    if d and f in ("10-Q", "10-K", "10-Q/A", "10-K/A")]
    if not recent_dates or min(recent_dates) > cutoff:
        for info in sub["filings"].get("files", []):
            if info.get("filingTo", "") >= cutoff:
                parts.append(json.loads(curl("https://data.sec.gov/submissions/" + info["name"], ua=SEC_UA)))
    filings = {}
    for r in parts:
        for i, form in enumerate(r["form"]):
            if form in ("10-Q", "10-K", "10-Q/A", "10-K/A") and r["reportDate"][i] >= cutoff:
                filings[r["accessionNumber"][i]] = (
                    r["filingDate"][i], r["accessionNumber"][i], r["reportDate"][i],
                    r["primaryDocument"][i], form)
    if not filings:
        raise ValueError("No Salesforce filings found for private investments")

    def local(tag):
        return tag.rsplit("}", 1)[-1]

    wanted = {"us-gaap:ChangeDuringPeriodFairValueDisclosureMember", "us-gaap:EquitySecuritiesMember"}
    for _, acc, report, doc, form in sorted(filings.values()):
        time.sleep(0.15)
        url = (f"https://www.sec.gov/Archives/edgar/data/1108524/{acc.replace('-', '')}/"
               f"{doc.rsplit('.', 1)[0]}_htm.xml")
        root = ET.fromstring(curl(url, ua=SEC_UA, timeout=90))
        contexts = {}
        for c in root:
            if local(c.tag) != "context":
                continue
            instant, dims, typed = None, set(), False
            for e in c.iter():
                n = local(e.tag)
                if n == "instant":
                    instant = (e.text or "").strip()
                elif n == "explicitMember":
                    dims.add((e.text or "").strip())
                elif n == "typedMember":
                    typed = True
            if instant and not typed and dims == wanted:
                contexts[c.attrib["id"]] = instant
        found = {}
        for e in root:
            if (local(e.tag) == "OtherLongTermInvestments" and e.get("contextRef") in contexts
                    and e.text and e.text.strip()):
                d = contexts[e.get("contextRef")]
                if d >= "2019-01-01":
                    found[d] = float(e.text.strip()) / 1e9
        if report not in found and not form.endswith("/A"):
            raise ValueError(f"Salesforce private investment balance missing for {report}")
        values.update(found)
    return values


def _anthropic_warrants(saved: Dict[str, float]) -> Dict[str, float]:
    """Use prospectus values, then read future periodic filings' explicitly named warrant-right facts."""
    import time
    import xml.etree.ElementTree as ET

    values = {**ANTHROPIC_PROSPECTUS, **saved}
    cutoff = max(values)
    sub = json.loads(curl("https://data.sec.gov/submissions/CIK0002130357.json", ua=SEC_UA))
    r = sub["filings"]["recent"]
    filings = []
    for i, form in enumerate(r["form"]):
        if form in ("10-Q", "10-K", "10-Q/A", "10-K/A") and r["reportDate"][i] > cutoff:
            filings.append((r["filingDate"][i], r["accessionNumber"][i], r["reportDate"][i], r["primaryDocument"][i]))

    def local(tag):
        return tag.rsplit("}", 1)[-1]

    for _, acc, report, doc in sorted(filings):
        time.sleep(0.15)
        url = (f"https://www.sec.gov/Archives/edgar/data/2130357/{acc.replace('-', '')}/"
               f"{doc.rsplit('.', 1)[0]}_htm.xml")
        root = ET.fromstring(curl(url, ua=SEC_UA, timeout=90))
        contexts = {}
        for c in root:
            if local(c.tag) != "context":
                continue
            instant = next((e.text for e in c.iter() if local(e.tag) == "instant"), None)
            dims = [e.text or "" for e in c.iter() if local(e.tag) == "explicitMember"]
            if instant:
                contexts[c.attrib["id"]] = (instant, dims)
        found = set()
        for e in root:
            c = contexts.get(e.get("contextRef"))
            if not c or c[0] != report or not e.text or not e.text.strip():
                continue
            name = local(e.tag)
            dims = c[1]
            named = re.search(r"WarrantRights?", name, re.I) or (
                len(dims) == 1 and re.search(r"WarrantRights?", dims[0], re.I)
                and name in ("AssetsFairValueDisclosure", "DerivativeAssets", "OtherAssetsNoncurrent",
                             "FairValueMeasurementWithUnobservableInputsReconciliationsRecurringBasisAssetValue"))
            if named and not re.search(r"Liability", name, re.I):
                try:
                    found.add(float(e.text.strip()) / 1e9)
                except ValueError:
                    pass
        if len(found) != 1:
            print(f"Anthropic warrant rights unavailable or ambiguous for {report}; leaving that period unplotted.",
                  file=sys.stderr)
            continue
        values[report] = found.pop()
    return values


def _private_value_label(v: float) -> str:
    import math
    if not math.isfinite(v):
        raise ValueError("Private investment value must be finite")
    sign = "-" if v < 0 else ""
    a = abs(v)
    if a == 0:
        return "$0B"
    if a < 9.95:
        return f"{sign}${a:.1f}B"
    return f"{sign}${a:,.0f}B"


def chart_60():
    gid = 9000000060
    spec = [("Microsoft", "0000789019", BLUE), ("Alphabet", "0001652044", GREEN),
            ("Amazon", "0001018724", ORANGE), ("Meta", "0001326801", PURPLE),
            ("NVIDIA", "0001045810", "#007F86"), ("Salesforce", "0001108524", "#C2297E"),
            ("Anthropic", "0002130357", "#8A6500"), ("SpaceX", "0001181412", "#333333")]

    def loader():
        saved = {}
        path = csv_path(gid)
        if os.path.exists(path):
            old = pd.read_csv(path, dtype={"date": str})
            for name in old.columns:
                if name != "date":
                    saved[name] = {str(d)[:10]: float(v) for d, v in zip(old["date"], old[name]) if pd.notna(v)}
        cols = {}
        for name, cik, _ in spec:
            g = companyfacts(cik).get("facts", {}).get("us-gaap", {})
            forms = ("10-Q/A", "10-K/A", "S-1", "S-1/A", "424B4") if name in ("Anthropic", "SpaceX") else ()
            values = _instant_equity_facts(g, PRIVATE_EQUITY_TAG, forms)
            if name == "Salesforce":
                values = _salesforce_private(values, saved.get(name, {}))
            elif name == "SpaceX":
                standard = dict(values)
                values = {**SPACEX_PROSPECTUS, **saved.get(name, {}), **standard}
                # From Q3 2026, SpaceX reports unconsolidated investments as equity-method investments.
                equity = _instant_equity_facts(g, "EquityMethodInvestments", forms)
                for d, v in equity.items():
                    if d >= "2026-09-30" and d not in standard:
                        values[d] = v
            elif name == "Anthropic":
                values = _anthropic_warrants(saved.get(name, {}))
            if not values:
                raise ValueError(f"No private investment data for {name}")
            cols[name] = values
        df = pd.DataFrame(cols).sort_index()
        df.index.name = "date"
        return df.reset_index()

    df, mode = with_fallback(gid, loader)
    df["date"] = pd.to_datetime(df["date"])
    series, latest = [], {}
    marks = {"Anthropic": "*", "SpaceX": "**"}
    for name, _, col in spec:
        sub = df[["date", name]].dropna()
        value = float(sub[name].iloc[-1])
        label = f"{name}{marks.get(name, '')} {_private_value_label(value)}"
        series.append({"name": name, "dates": sub["date"], "values": sub[name], "color": col, "marker": "o",
                       "label": label})
        latest[name] = (str(sub["date"].iloc[-1].date()), round(value, 1))
    src = "Source: SEC filings (XBRL and IPO prospectuses): equity securities without readily determinable fair value, mostly private-company stakes."
    notes = [
        "* Anthropic: fair value of warrants to acquire shares of a private company.",
        "** SpaceX: standard measure through June 2026; equity-method investments from September 2026 when the standard measure is not reported.",
    ]
    minimum = float(df[[name for name, _, _ in spec]].min().min())
    maximum = float(df[[name for name, _, _ in spec]].max().max())
    y_min = 0 if minimum >= 0 else minimum - 0.08 * max(maximum - minimum, 1)
    _, issues = multiline(gid, "Big Tech Investments in Private Companies", series, "$ billions",
                          lambda v, _: ("-" if v < 0 else "") + f"${abs(v):,.0f}B", 1, src, y_min=y_min,
                          rect=(0.085, 0.175, 0.735, 0.685), source_notes=notes,
                          end_label_gap=0.058)
    NOTES[gid] = dict(mode=mode, issues=issues, latest=latest)


# ---------------------------------------------------------------------------
# 61: #35 Debt ceiling headroom
# ---------------------------------------------------------------------------
def chart_61():
    gid = 9000000061

    def loader():
        rows = fiscal_pages("https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/debt/mspd/mspd_table_2?sort=record_date&page[size]=1000")
        lim = {r["record_date"]: r["total_mil_amt"] for r in rows if r["debt_limit_class1_desc"] == "Statutory Debt Limit"}
        out = []
        for r in rows:
            if r["debt_limit_class1_desc"] != "Balance of Statutory Debt Limit":
                continue
            L = lim.get(r["record_date"])
            suspended = L in (None, "null") or float(L) == 0
            out.append({"date": r["record_date"],
                        "headroom_bn": None if suspended else round(float(r["total_mil_amt"]) / 1000.0, 3),
                        "limit_suspended": suspended})
        df = pd.DataFrame(out).sort_values("date")
        if len(df) < 200:
            raise ValueError("MSPD table 2 incomplete")
        return df

    df, mode = with_fallback(gid, loader)
    df["date"] = pd.to_datetime(df["date"])
    df["headroom_bn"] = pd.to_numeric(df["headroom_bn"], errors="coerce")
    fig, ax = new_fig("Debt Ceiling Headroom")
    ax.plot(df["date"], df["headroom_bn"], color=BLUE, lw=2.4, zorder=3)
    spans, start = [], None
    for d, s_ in zip(df["date"], df["headroom_bn"].isna()):
        if s_ and start is None:
            start = d
        if not s_ and start is not None:
            spans.append((start, d))
            start = None
    if start is not None:
        spans.append((start, df["date"].iloc[-1]))
    top = float(df["headroom_bn"].max())
    ax.set_ylim(0, top * 1.15)
    for a, b in spans:
        ax.axvspan(a, b, color="#E5DEC9", alpha=0.7, zorder=1)
        if (b - a).days > 450:
            ax.text(a + (b - a) / 2, top * 0.55, "Limit\nsuspended", ha="center", va="center", fontsize=15,
                    color="#6E6555", fontweight="bold")
    year_ticks(ax, df["date"].iloc[0], df["date"].iloc[-1], 2, 60)
    style_axes(ax, lambda v, _: f"${v/1000:,.1f}T" if v >= 1000 else f"${v:,.0f}B", 1000)
    ax.set_ylabel("Room left under the debt limit", fontsize=19, labelpad=12)
    last = df.dropna(subset=["headroom_bn"]).iloc[-1]
    ax.scatter([last["date"]], [last["headroom_bn"]], s=60, color=RED, zorder=5, edgecolor=BG, linewidth=1.2, clip_on=False)
    ax.annotate(f"${last['headroom_bn']:,.0f}B left\n{last['date'].strftime('%b %d, %Y')}",
                xy=(last["date"], last["headroom_bn"]),
                xytext=(last["date"] - pd.Timedelta(days=1700), top * 0.40), fontsize=17, color=RED,
                fontweight="bold", ha="center", va="center",
                arrowprops=dict(arrowstyle="-", color=RED, lw=1.2, shrinkA=4, shrinkB=6))
    source_line(fig, "Source: U.S. Treasury, Monthly Statement of the Public Debt, Table II. Shaded = statutory debt limit suspended.")
    _, issues = save(fig, ax, gid)
    NOTES[gid] = dict(mode=mode, issues=issues, latest=f"${last['headroom_bn']:,.1f}B on {last['date'].date()}")


# ---------------------------------------------------------------------------
# 62: #36 US Treasury debt maturing by year
# ---------------------------------------------------------------------------
def chart_62():
    gid = 9000000062

    def loader():
        latest = json.loads(curl("https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/debt/mspd/mspd_table_3_market?sort=-record_date&page[size]=1"))["data"][0]["record_date"]
        rows = fiscal_pages(f"https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/debt/mspd/mspd_table_3_market?filter=record_date:eq:{latest}&page[size]=1000&sort=src_line_nbr")
        by: Dict[int, float] = {}
        for r in rows:
            c1, c2 = r["security_class1_desc"], r["security_class2_desc"]
            if c1 in ("Federal Financing Bank", "Total Marketable") or c2.startswith("Total"):
                continue
            if c1 == "Bills Maturity Value" and r["outstanding_amt"] == "null":
                continue  # reopening rows; the CUSIP total sits on the row with outstanding_amt
            try:
                amt = float(r["outstanding_amt"])
            except ValueError:
                continue
            y = int(r["maturity_date"][:4])
            by[y] = by.get(y, 0.0) + amt
        years = sorted(by)
        return pd.DataFrame([{"maturity_year": y, "amount_tn": round(by.get(y, 0.0) / 1e6, 4), "as_of": latest}
                             for y in range(years[0], years[-1] + 1)])

    df, mode = with_fallback(gid, loader)
    as_of = str(df["as_of"].iloc[0])
    labels = [str(int(y)) for y in df["maturity_year"]]
    vals = [float(v) for v in df["amount_tn"]]
    colors = [ORANGE if l == as_of[:4] else (RED if l == "2027" else BLUE) for l in labels]
    bl = {i: f"${vals[i]:.1f}T" for i, l in enumerate(labels) if l in ("2027", as_of[:4])}
    d = pd.Timestamp(as_of)
    src = (f"Source: U.S. Treasury, Monthly Statement of the Public Debt, Table III, as of {d.strftime('%b %d, %Y')}. "
           f"{as_of[:4]} = maturities still to come this year.")
    _, issues = vbars(gid, "U.S. Treasury Debt Maturing by Year", labels, vals,
                      "Marketable debt maturing ($ trillions)", lambda v, _: f"${v:,.0f}T", src,
                      colors=colors, label_every=2, y_step=1, rect=(0.085, 0.12, 0.88, 0.74), bar_labels=bl)
    NOTES[gid] = dict(mode=mode, issues=issues, latest=f"2027: ${dict(zip(labels, vals)).get('2027', 0):.2f}T; as of {as_of}",
                      by_year={k: round(v, 2) for k, v in zip(labels, vals)})


# ---------------------------------------------------------------------------
# 63: #37 Federal debt per US resident
# ---------------------------------------------------------------------------
def chart_63():
    gid = 9000000063

    def loader():
        rows = fiscal_pages("https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/debt_to_penny?fields=record_date,tot_pub_debt_out_amt&filter=record_date:gte:2000-01-01&sort=record_date&page[size]=10000")
        me = {}
        for r in rows:
            me[r["record_date"][:7]] = (r["record_date"], float(r["tot_pub_debt_out_amt"]))
        popm = {k[:7]: v for k, v in fred("POPTHM").items()}
        out = []
        for m in sorted(me):
            if m in popm:
                d, amt = me[m]
                out.append({"date": d, "debt_usd": amt, "population_thousands": popm[m],
                            "debt_per_person": round(amt / (popm[m] * 1000.0), 2)})
        return pd.DataFrame(out)

    df, mode = with_fallback(gid, loader)
    df["date"] = pd.to_datetime(df["date"])
    last = df.iloc[-1]
    series = [{"name": "Debt per person", "dates": df["date"], "values": df["debt_per_person"], "color": BLUE,
               "label": f"${last['debt_per_person']:,.0f}"}]
    _, issues = multiline(gid, "Federal Debt per US Resident", series, "Debt per person",
                          lambda v, _: f"${v/1000:,.0f}K", 2,
                          "Source: U.S. Treasury (Debt to the Penny); U.S. Census Bureau population via FRED.",
                          y_min=0, rect=(0.09, 0.12, 0.80, 0.74))
    NOTES[gid] = dict(mode=mode, issues=issues,
                      latest=f"${last['debt_per_person']:,.0f} on {last['date'].date()} (debt ${last['debt_usd']/1e12:.2f}T)")


# ---------------------------------------------------------------------------
# 64: #38 US customs duty collections
# ---------------------------------------------------------------------------
def chart_64():
    gid = 9000000064

    def loader():
        s = fred("B235RC1Q027SBEA", "2000-01-01")
        return pd.DataFrame([{"quarter": k, "customs_bn_saar": v} for k, v in sorted(s.items())])

    df, mode = with_fallback(gid, loader)
    df["quarter"] = pd.to_datetime(df["quarter"])
    last = df.iloc[-1]
    yoy = df["customs_bn_saar"].iloc[-1] / df["customs_bn_saar"].iloc[-5] - 1
    q = (last["quarter"].month - 1) // 3 + 1
    series = [{"name": "Customs duties", "dates": df["quarter"], "values": df["customs_bn_saar"], "color": TEAL,
               "label": f"${last['customs_bn_saar']:,.0f}B"}]
    src = ("Source: U.S. Bureau of Economic Analysis via FRED. Quarterly, seasonally adjusted annual rate. "
           f"Q{q} {last['quarter'].year}: {yoy*100:+.1f}% vs a year earlier.")
    _, issues = multiline(gid, "US Customs Duty Collections", series, "Annual rate ($ billions)",
                          lambda v, _: f"${v:,.0f}B", 2, src, y_min=0, rect=(0.085, 0.12, 0.81, 0.74))
    NOTES[gid] = dict(mode=mode, issues=issues,
                      latest=f"${last['customs_bn_saar']:,.1f}B SAAR in Q{q} {last['quarter'].year}, YoY {yoy*100:+.1f}%")


# ---------------------------------------------------------------------------
# 65: #41 Federal funds target rate
# ---------------------------------------------------------------------------
def chart_65():
    gid = 9000000065

    def loader():
        s = fred("DFEDTARU")
        return pd.DataFrame([{"date": k, "target_upper": v} for k, v in sorted(s.items())])

    df, mode = with_fallback(gid, loader)
    df["date"] = pd.to_datetime(df["date"])
    last = df.iloc[-1]
    series = [{"name": "Fed funds target (upper)", "dates": df["date"], "values": df["target_upper"], "color": NAVY,
               "label": f"{last['target_upper']:.2f}%"}]
    _, issues = multiline(gid, "Federal Funds Target Rate (Upper Bound)", series, "Target rate, upper bound",
                          lambda v, _: f"{v:.1f}%", 2, "Source: Federal Reserve Board via FRED.",
                          y_min=0, y_max=6.0, y_step=1, rect=(0.085, 0.12, 0.82, 0.74), step_draw=True)
    ch = df[df["target_upper"].diff().fillna(0) != 0].tail(5)
    NOTES[gid] = dict(mode=mode, issues=issues, latest=f"{last['target_upper']:.2f}% on {last['date'].date()}",
                      changes=[(str(r.date.date()), r.target_upper) for r in ch.itertuples()])


# ---------------------------------------------------------------------------
# 66: #47 S&P 500 maximum drawdown each year
# ---------------------------------------------------------------------------
def chart_66():
    from native_charts.wave1_batch3 import _fetch_yahoo_period

    gid = 9000000066

    def loader():
        s = _fetch_yahoo_period("^GSPC", start_year=1989)
        ser = pd.Series({k: v["c"] for k, v in s.items()}).sort_index()
        fr = fred("SP500")
        common = [d for d in ser.index if d in fr]
        bad = [d for d in common if abs(ser[d] - fr[d]) > 0.01 * fr[d]]
        if len(common) < 1000 or len(bad) > 5:
            raise ValueError("S&P 500 history failed FRED cross-check")
        out, prev = [], None
        for y, grp in ser.groupby(ser.index.str[:4]):
            y = int(y)
            if y < 1990:
                prev = grp.iloc[-1]
                continue
            peak = prev if prev is not None else grp.iloc[0]
            m = 0.0
            for v in grp:
                peak = max(peak, v)
                m = min(m, v / peak - 1)
            out.append({"year": y, "max_drawdown_pct": round(m * 100, 2), "last_date": grp.index[-1],
                        "year_return_pct": round((grp.iloc[-1] / prev - 1) * 100, 2) if prev else None})
            prev = grp.iloc[-1]
        return pd.DataFrame(out)

    df, mode = with_fallback(gid, loader)
    cur = dt.date.today().year
    labels = [f"{int(y)}*" if int(y) == cur else str(int(y)) for y in df["year"]]
    vals = [float(v) for v in df["max_drawdown_pct"]]
    colors = [RED if v <= -20 else BLUE for v in vals]
    colors[-1] = ORANGE
    bl = {i: f"{vals[i]:.1f}%" for i in range(len(vals)) if vals[i] <= -25 or i == len(vals) - 1}
    src = ("Source: S&P Dow Jones Indices daily closes. Largest drop from a high close, counting the prior year-end close. "
           "*2026 year to date.")
    _, issues = vbars(gid, "S&P 500 Maximum Drawdown Each Year", labels, vals, "Maximum drawdown",
                      lambda v, _: f"{v:,.0f}%", src, colors=colors, label_every=2, y_step=10,
                      rect=(0.08, 0.12, 0.885, 0.74), bar_labels=bl)
    NOTES[gid] = dict(mode=mode, issues=issues,
                      latest=f"{vals[-1]:.1f}% in {int(df['year'].iloc[-1])} (through {df['last_date'].iloc[-1]}), year return {df['year_return_pct'].iloc[-1]:+.1f}%")


CHARTS = {9000000055: chart_55, 9000000056: chart_56, 9000000057: chart_57, 9000000058: chart_58,
          9000000059: chart_59, 9000000060: chart_60, 9000000061: chart_61, 9000000062: chart_62,
          9000000063: chart_63, 9000000064: chart_64, 9000000065: chart_65, 9000000066: chart_66}

if __name__ == "__main__":
    os.makedirs(OUT_DIR, exist_ok=True)
    only = [int(a) for a in sys.argv[1:]] or list(CHARTS)
    for gid in only:
        try:
            CHARTS[gid]()
        except Exception as exc:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            NOTES[gid] = {"error": str(exc)}
    print(json.dumps(NOTES, indent=1, default=str))
