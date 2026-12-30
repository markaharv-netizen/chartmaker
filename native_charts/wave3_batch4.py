#!/usr/bin/env python3
"""Wave 3 Batch 4 native Python chart generators: 6 bot1 SEC-filing tabs, 1 bot2 tab, 8 bot3 tabs.

bot1 (Bot experiments), SEC EDGAR XBRL (companyfacts + inline XBRL of recent 10-Q/10-K filings,
because companyfacts can lag the latest filings):
  207 Hyperscaler free cash flow   OCF - capex, TTM (MSFT, GOOGL, AMZN, META)
  216 R&D intensity                R&D / revenue, TTM (META, MSFT, GOOGL, SPCX, TSLA, NVDA)
  221 CoreWeave rev capex debt     quarterly revenue & capex, DebtInstrumentCarryingAmount
  224 Supermicro rev vs margin     quarterly revenue, gross margin
  331 Big Tech D&A per quarter     MSFT msft:DepreciationAmortizationAndOther (inline XBRL),
                                   GOOGL us-gaap:Depreciation, AMZN/META DepreciationDepletionAndAmortization
  338 Utility capex boom           TTM capex & OCF of DUK, SO, EIX, AEE, XEL, FE, SRE
bot2 (bot experiments 2):
  94 BTC treasury monthly flows    canonical CSV of per-company monthly net flows + BTC month-end price
                                   (company filings); BTC price refreshed from Yahoo BTC-USD
bot3 (My Bot's Sheets):
  M2 money supply                  live FRED M2NS YoY
  US Rents                         live Apartment List national rent estimates (YoY)
  TSLA Sales                       live SEC XBRL Tesla quarterly revenue
  TSLA CapEx                       live SEC XBRL Tesla quarterly capex (YTD differenced)
  TSLA Energy Revenue / Gross Margin  canonical CSV (Tesla 10-Q/10-K MD&A segment figures)
  Meta Active Users                canonical CSV (Meta earnings releases, Family DAP)
  TSLA FSD Subscriptions           canonical CSV (Tesla quarterly shareholder decks)

Every tab writes its canonical CSV to data/charts/<book>/<gid>.csv, renders a minimalist full PNG
(static/sheets/full/<book>/<gid>.png) + thumbnail and refreshes the interactive JSON. Fiscal quarter
ends are mapped to the nearest calendar quarter end, as on the original tabs. Pre-migration history is
kept in data/charts/<book>/<gid>_seed.csv; if a live source fails, the tab falls back to it.
"""
from __future__ import annotations

import csv
import datetime as dt
import html as htmlmod
import json
import os
import re
import subprocess
import sys
import time
from collections import defaultdict
from typing import Callable, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DEFAULT = os.path.dirname(SCRIPT_DIR)
if REPO_DEFAULT not in sys.path:
    sys.path.insert(0, REPO_DEFAULT)

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

from native_charts.pipeline import build_thumbnail, fetch_fred_csv, write_csv
from native_charts.wave2_batch1 import _S, _yahoo
from native_charts.wave3_batch1 import _qlabel, _mlabel, render_chart
from native_charts.wave3_batch3 import _guard_layout

SEC_UA = "Chartmaker mark.a.harv@gmail.com"


# ---------------------------------------------------------------------------
# Paths / IO (book-aware)
# ---------------------------------------------------------------------------
def _csv_path(repo: str, book: str, name: str) -> str:
    return os.path.join(repo, "data", "charts", book, name)


def _full_png(repo: str, book: str, gid: int) -> str:
    return os.path.join(repo, "static", "sheets", "full", book, "%d.png" % gid)


def _json_path(repo: str, book: str, gid: int) -> str:
    return os.path.join(repo, "static", "sheets", "data", book, "%d.json" % gid)


def _read_json(repo: str, book: str, gid: int) -> dict:
    with open(_json_path(repo, book, gid), encoding="utf-8") as f:
        return json.load(f)


def _read_csv(path: str) -> List[dict]:
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _num(s) -> Optional[float]:
    if s is None or s == "":
        return None
    return float(s)


def _f(v: Optional[float], nd: int = 4) -> str:
    return "" if v is None else ("%.*f" % (nd, v))


def _r(vals, nd):
    return [None if v is None else round(v, nd) for v in vals]


def _update_json(repo: str, book: str, gid: int, categories: Sequence[str],
                 series_data: Sequence[Sequence[Optional[float]]], source: str,
                 series_names: Optional[Sequence[str]] = None) -> None:
    p = _json_path(repo, book, gid)
    with open(p, encoding="utf-8") as f:
        doc = json.load(f)
    assert len(doc["series"]) == len(series_data), (book, gid, len(doc["series"]), len(series_data))
    doc["categories"] = list(categories)
    for i, (s, data) in enumerate(zip(doc["series"], series_data)):
        s["data"] = list(data)
        if series_names:
            s["name"] = series_names[i]
    doc["x"] = {"title": ""}
    doc["subtitle"] = ""
    from scripts.interactive_sources import clean_interactive_source
    doc["source"] = clean_interactive_source(source)
    doc["generated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")


def _thumb(repo: str, book: str, gid: int) -> None:
    build_thumbnail(_full_png(repo, book, gid), os.path.join(repo, "static", "sheets", "thumbs", book, "%d.jpg" % gid))


def _curl(url: str, ua: str = "Mozilla/5.0", timeout: int = 90) -> bytes:
    last: Optional[Exception] = None
    for attempt in range(3):
        r = subprocess.run(["curl", "-4", "-fsSL", "--max-time", str(timeout), "-A", ua, url], capture_output=True)
        if r.returncode == 0 and r.stdout:
            return r.stdout
        last = RuntimeError("curl exit %d for %s" % (r.returncode, url))
        time.sleep(2 + 3 * attempt)
    raise last  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Period helpers (calendar quarter ends)
# ---------------------------------------------------------------------------
def _D(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def _qend_nearest(s: str) -> str:
    d = _D(s)
    cands = [dt.date(y, m, dd) for y in (d.year - 1, d.year, d.year + 1)
             for m, dd in ((3, 31), (6, 30), (9, 30), (12, 31))]
    return min(cands, key=lambda c: abs((c - d).days)).isoformat()


def _qprev(q: str) -> str:
    d = _D(q)
    m, y = d.month - 3, d.year
    if m <= 0:
        m += 12
        y -= 1
    return dt.date(y, m, {3: 31, 6: 30, 9: 30, 12: 31}[m]).isoformat()


def _qlabel_short(q: str) -> str:
    d = _D(q)
    return "Q%d %d" % ((d.month - 1) // 3 + 1, d.year)


def _qlabel_dash(q: str) -> str:
    d = _D(q)
    return "Q%d-%02d" % ((d.month - 1) // 3 + 1, d.year % 100)


def _qlabel_from_text(lbl: str) -> str:
    """'Q1 2018' / 'Q1-18' -> quarter-end ISO date."""
    m = re.match(r"^Q(\d)[ -](\d{2,4})$", lbl.strip())
    q, y = int(m.group(1)), int(m.group(2))
    if y < 100:
        y += 2000
    return "%d-%02d-%02d" % (y, q * 3, {1: 31, 2: 30, 3: 30, 4: 31}[q])


# ---------------------------------------------------------------------------
# SEC XBRL
# ---------------------------------------------------------------------------
def _facts(cache: dict, cik: int) -> dict:
    key = "cf_%d" % cik
    if key not in cache:
        cache[key] = json.loads(_curl("https://data.sec.gov/api/xbrl/companyfacts/CIK%010d.json" % cik, SEC_UA))
    return cache[key]


def _filings(cache: dict, cik: int, since: str) -> List[Tuple[str, str, str, str, str]]:
    """[(form, reportDate, filingDate, accession, primaryDocument)] 10-K/10-Q with reportDate >= since."""
    key = "sub_%d" % cik
    if key not in cache:
        j = json.loads(_curl("https://data.sec.gov/submissions/CIK%010d.json" % cik, SEC_UA))["filings"]
        rows = [j["recent"]]
        for extra in j.get("files", []):
            if extra.get("filingTo", "9999") >= since:
                rows.append(json.loads(_curl("https://data.sec.gov/submissions/" + extra["name"], SEC_UA)))
        out = []
        for s in rows:
            for i, form in enumerate(s["form"]):
                if form in ("10-K", "10-Q", "10-K/A", "10-Q/A"):
                    out.append((form, s["reportDate"][i], s["filingDate"][i], s["accessionNumber"][i],
                                s["primaryDocument"][i]))
        cache[key] = sorted(set(out), key=lambda t: (t[2], t[1]))
    return [t for t in cache[key] if t[1] and t[1] >= since]


_NUM_RE = re.compile(r"[^\d.]")


def _inline_facts(cache: dict, cik: int, acc: str, doc: str, names: Sequence[str],
                  filed: str) -> List[Tuple[str, str, str, float, str]]:
    """Duration facts [(concept local name, start, end, value, filed)] from an inline-XBRL filing.
    Dimensioned contexts are skipped."""
    key = ("ix", acc, tuple(sorted(names)))
    if key in cache:
        return cache[key]
    h = _curl("https://www.sec.gov/Archives/edgar/data/%d/%s/%s" % (cik, acc.replace("-", ""), doc), SEC_UA).decode(
        "utf-8", "ignore")
    time.sleep(0.12)
    ctx: Dict[str, Tuple[Optional[str], Optional[str], bool]] = {}
    for m in re.finditer(r"<xbrli:context id=\"([^\"]+)\"[^>]*>(.*?)</xbrli:context>", h, re.S | re.I):
        body = m.group(2)
        s = re.search(r"<xbrli:startDate>([^<]+)", body, re.I)
        e = re.search(r"<xbrli:endDate>([^<]+)", body, re.I)
        ctx[m.group(1)] = (s and s.group(1).strip(), e and e.group(1).strip(), "explicitMember" in body)
    want = set(names)
    out = []
    for m in re.finditer(r"<ix:nonFraction([^>]*)>(.*?)</ix:nonFraction>", h, re.S | re.I):
        a = m.group(1)
        nm = re.search(r"name=\"([^\"]+)\"", a, re.I)
        if not nm:
            continue
        local = nm.group(1).split(":")[-1]
        if local not in want:
            continue
        c = re.search(r"contextRef=\"([^\"]+)\"", a, re.I)
        cc = ctx.get(c.group(1)) if c else None
        if not cc or cc[2] or not cc[0] or not cc[1]:
            continue
        txt = htmlmod.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        try:
            v = float(_NUM_RE.sub("", txt))
        except ValueError:
            continue
        sc = re.search(r"scale=\"(-?\d+)\"", a)
        if sc:
            v *= 10 ** int(sc.group(1))
        if re.search(r"sign=\"-\"", a):
            v = -v
        out.append((local, cc[0], cc[1], v, filed))
    cache[key] = out
    return out


def duration_facts(cache: dict, cik: int, names: Sequence[str], inline_since: Optional[str] = None,
                   extension: bool = False) -> Dict[Tuple[str, str], Tuple[float, str]]:
    """{(start, end): (value, filed)} merged over us-gaap concept names from companyfacts (latest filed
    wins), plus inline-XBRL facts from 10-K/10-Q filings with reportDate >= inline_since.
    Inline facts only fill periods missing from companyfacts, except for company extension concepts
    (extension=True, e.g. msft:DepreciationAmortizationAndOther), where the latest filing wins."""
    best: Dict[Tuple[str, str], Tuple[float, str]] = {}
    if not extension:
        facts = _facts(cache, cik)
        for name in names:
            try:
                items = facts["facts"]["us-gaap"][name]["units"].get("USD", [])
            except KeyError:
                continue
            for x in items:
                if "start" not in x:
                    continue
                k = (x["start"], x["end"])
                fd = x.get("filed", "")
                if k not in best or fd >= best[k][1]:
                    best[k] = (float(x["val"]), fd)
    if inline_since:
        for form, rd, fd, acc, doc in _filings(cache, cik, inline_since):
            try:
                rows = _inline_facts(cache, cik, acc, doc, list(names), fd)
            except Exception as exc:
                print("WARN inline XBRL %d %s: %s" % (cik, acc, exc), file=sys.stderr)
                continue
            for local, s, e, v, f_ in rows:
                k = (s, e)
                if extension:
                    if k not in best or f_ >= best[k][1]:
                        best[k] = (v, f_)
                elif k not in best:
                    best[k] = (v, f_)
    return best


def instant_facts(cache: dict, cik: int, name: str) -> Dict[str, float]:
    facts = _facts(cache, cik)
    best: Dict[str, Tuple[float, str]] = {}
    try:
        items = facts["facts"]["us-gaap"][name]["units"].get("USD", [])
    except KeyError:
        items = []
    for x in items:
        if "start" in x:
            continue
        k = x["end"]
        if k not in best or x.get("filed", "") >= best[k][1]:
            best[k] = (float(x["val"]), x.get("filed", ""))
    return {k: v[0] for k, v in best.items()}


def quarterly(dm: Dict[Tuple[str, str], Tuple[float, str]]) -> Dict[str, float]:
    """{calendar quarter end: quarterly value} from duration facts: direct ~3-month facts, differences of
    consecutive cumulative facts with the same start, and a cumulative fact minus the discrete
    quarter(s) that end where it ends (e.g. H1 - Q2 = Q1)."""
    vals = {k: v[0] for k, v in dm.items()}
    out: Dict[str, float] = {}
    for (s, e), v in vals.items():
        n = (_D(e) - _D(s)).days + 1
        if 80 <= n <= 100:
            out[_qend_nearest(e)] = v
    bystart: Dict[str, Dict[str, float]] = defaultdict(dict)
    byend: Dict[str, Dict[str, float]] = defaultdict(dict)
    for (s, e), v in vals.items():
        bystart[s][e] = v
        byend[e][s] = v
    derived: Dict[str, float] = {}
    for s, ends in bystart.items():
        es = sorted(ends)
        for i in range(1, len(es)):
            gap = (_D(es[i]) - _D(es[i - 1])).days
            if 80 <= gap <= 100:
                derived.setdefault(_qend_nearest(es[i]), ends[es[i]] - ends[es[i - 1]])
    for (s, e), v in vals.items():
        n = (_D(e) - _D(s)).days + 1
        if n <= 100:
            continue
        cur_end, acc, steps = e, 0.0, 0
        first_start = None
        while steps < 3:
            cand = [(st, vv) for st, vv in byend.get(cur_end, {}).items()
                    if 80 <= (_D(cur_end) - _D(st)).days + 1 <= 100 and st > s]
            if not cand:
                break
            st, vv = sorted(cand)[0]
            acc += vv
            steps += 1
            first_start = st
            piece = (_D(st) - _D(s)).days  # days from s to the day before st
            if 80 <= piece <= 100:
                derived.setdefault(_qend_nearest((_D(st) - dt.timedelta(days=1)).isoformat()), v - acc)
                break
            if piece < 80:
                break
            cur_end = (_D(st) - dt.timedelta(days=1)).isoformat()
    for q, v in derived.items():
        out.setdefault(q, v)
    return out


def ttm(qs: Dict[str, float], q: str) -> Optional[float]:
    keys = [q]
    for _ in range(3):
        keys.append(_qprev(keys[-1]))
    if any(k not in qs for k in keys):
        return None
    return sum(qs[k] for k in keys)


def _merge_seed(seed_dates, seed_vals, live: Dict[str, Optional[float]], start_live: str):
    """Pre-migration history for dates < start_live; live values from start_live on (live also fills
    seed gaps). New live quarters after the seed's end are appended."""
    out_d = list(seed_dates)
    out_v: List[Optional[float]] = []
    for d, v in zip(seed_dates, seed_vals):
        lv = live.get(d)
        if lv is not None and (d >= start_live or v is None):
            out_v.append(lv)
        else:
            out_v.append(v)
    last = out_d[-1]
    for d in sorted(live):
        if d > last and live[d] is not None:
            out_d.append(d)
            out_v.append(live[d])
    return out_d, out_v


def _seed_from_json(repo: str, book: str, gid: int, header: Sequence[str], nd: int = 4,
                    qmap: bool = True, label_to_q=None) -> str:
    """Create <gid>_seed.csv from the pre-migration interactive JSON if it does not exist."""
    p = _csv_path(repo, book, "%d_seed.csv" % gid)
    if not os.path.exists(p):
        d = _read_json(repo, book, gid)
        cats = d["categories"]
        rows = []
        for i, c in enumerate(cats):
            if label_to_q:
                key = label_to_q(c)
            elif qmap and re.match(r"^\d{4}-\d{2}-\d{2}$", c):
                key = _qend_nearest(c)
            else:
                key = c
            rows.append([key, c] + [_f(s["data"][i], nd) for s in d["series"]])
        os.makedirs(os.path.dirname(p), exist_ok=True)
        write_csv(p, ["period", "orig_label"] + list(header), rows)
    return p


# ---------------------------------------------------------------------------
# Renderers (minimalist, fonts >= 15, no time-label x-axis title)
# ---------------------------------------------------------------------------
def _style_axes(ax, ax2=None) -> None:
    for a in ([ax] + ([ax2] if ax2 is not None else [])):
        for sp in ("top", "left", "right"):
            a.spines[sp].set_visible(False)
        a.spines["bottom"].set_color("#9CA3AF")
    ax.grid(axis="y", color="#E5E7EB", linewidth=1.0, zorder=1)
    ax.grid(axis="x", visible=False)
    ax.set_axisbelow(True)


def _period_ticks(ax, n: int, labels: Sequence[str], rotate: bool = False) -> None:
    step = max(1, -(-n // 12))
    idx = list(range(n - 1, -1, -step))[::-1]
    ax.set_xticks(idx)
    if rotate:
        ax.set_xticklabels([labels[i] for i in idx], fontsize=15, color="#374151", rotation=45, ha="right")
    else:
        ax.set_xticklabels([labels[i] for i in idx], fontsize=15, color="#374151")


def render_period_columns(
    out_png: str, title: str, y_title: str, labels: Sequence[str],
    vals: Sequence[Optional[float]], color: str, source_line: str,
    y_fmt: Optional[Callable[[float], str]] = None, end_fmt: Optional[Callable[[float], str]] = None,
    neg_color: Optional[str] = None,
    estimates: Optional[Dict[int, dict]] = None,
    stacked_period_labels: bool = False,
) -> None:
    """Single column series on evenly spaced periods, with an end label beside the last column."""
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.linewidth": 1.0})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    n = len(labels)
    xs = list(range(n))
    cols = [neg_color if (neg_color and v is not None and v < 0) else color for v in vals]
    bars = ax.bar(xs, [0 if v is None else v for v in vals], width=0.66, color=cols, zorder=3)
    if estimates:
        from matplotlib.colors import to_rgb
        fg, back = to_rgb(color), to_rgb("#FFFFFF")
        faded = tuple(b + 0.40 * (f - b) for f, b in zip(fg, back))
        for i in estimates:
            edge = cols[i]
            ef = to_rgb(edge)
            bars[i].set_facecolor(tuple(b + 0.40 * (f - b) for f, b in zip(ef, back)))
            bars[i].set_edgecolor(edge)
            bars[i].set_linewidth(1.5)
            bars[i].set_linestyle((0, (4, 2)))
    allv = [0.0] + [float(v) for v in vals if v is not None]
    lo, hi = min(allv), max(allv)
    rng = (hi - lo) or 1.0
    ax.set_ylim(lo - rng * 0.10 if lo < 0 else 0.0, hi + rng * 0.12 if hi > 0 else rng * 0.05)
    if estimates:
        ax.set_ylim(top=hi + rng * (0.25 if hi > 0 else 0.35))
    if lo < 0:
        ax.axhline(0, color="#6B7280", linewidth=1.1, zorder=2)
    if y_fmt:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: y_fmt(v)))
    _style_axes(ax)
    ax.set_xlim(-0.7, n - 0.3 + 2.2)
    if estimates:
        ax.set_xlim(-0.7, n - 0.3 + 1.8)
        _period_ticks(ax, n, [str(l).replace(" ", chr(10), 1) for l in labels], rotate=n > 24)
    elif stacked_period_labels:
        _period_ticks(ax, n, [str(l).replace(" ", chr(10), 1) for l in labels], rotate=n > 24)
    else:
        _period_ticks(ax, n, labels, rotate=n > 24)
    ax.tick_params(axis="y", labelsize=15, colors="#374151", length=0, pad=8)
    ax.tick_params(axis="x", length=4, color="#9CA3AF")
    if y_title:
        ax.set_ylabel(y_title, fontsize=16, color="#374151", labelpad=12)
    ax.set_title(title, loc="left", fontsize=21, fontweight="bold", color="#111827", pad=22)
    li = max(i for i, v in enumerate(vals) if v is not None)
    lv = float(vals[li])
    txt = end_fmt(lv) if end_fmt else ("%.1f" % lv)
    if estimates and estimates.get(li, {}).get("approximate"):
        txt = (txt + " (approx.)") if lv < 0 else "~" + txt
    ax.annotate(txt, xy=(li + 0.36, lv), xytext=(6, 0), textcoords="offset points", va="center", ha="left",
                fontsize=15, fontweight="bold", color="#111827", annotation_clip=False)
    if estimates:
        from matplotlib.patches import Patch
        fmt = end_fmt or (lambda v: "%.1f" % v)
        for i, est in estimates.items():
            if i > 0 and (i - 1) not in estimates and vals[i - 1] is not None:
                prev = float(vals[i - 1])
                ax.annotate(fmt(prev), xy=(i - 1, prev), xytext=(0, 7 if prev >= 0 else -7),
                            textcoords="offset points", ha="center", va="bottom" if prev >= 0 else "top",
                            fontsize=15, fontweight="bold", color="#111827", zorder=6)
            if i != li:
                v = float(vals[i])
                txt_i = fmt(v)
                if est.get("approximate"):
                    txt_i = txt_i + " (approx.)" if v < 0 else "~" + txt_i
                ax.annotate(txt_i, xy=(i, v), xytext=(0, 7 if v >= 0 else -7),
                            textcoords="offset points", ha="center", va="bottom" if v >= 0 else "top",
                            fontsize=15, fontweight="bold", color="#111827", zorder=6)
        names = list(dict.fromkeys(e.get("legend", "Consensus estimate") for e in estimates.values()))
        ax.legend(handles=[
            Patch(facecolor=color, label="Actual subscriptions"),
            Patch(facecolor=faded, edgecolor=color, linewidth=1.5, linestyle=(0, (4, 2)),
                  label=" / ".join(names)),
        ], loc="upper left", frameon=True, facecolor="#FFFFFF", edgecolor="none",
                  framealpha=1, fontsize=15, labelcolor="#374151")
    fig.text(0.06, 0.03, source_line, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.10, right=0.97, top=0.88, bottom=0.22 if (estimates or stacked_period_labels) else (0.17 if n > 24 else 0.14))
    fig.savefig(out_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


def render_grouped_combo(
    out_png: str, title: str, y_title: str, labels: Sequence[str],
    cols: Sequence[Tuple[str, Sequence[Optional[float]], str]], source_line: str,
    line: Optional[Tuple[str, Sequence[Optional[float]], str]] = None, y2_title: str = "",
    col_fmt: Optional[Callable[[float], str]] = None, line_fmt: Optional[Callable[[float], str]] = None,
    y_fmt: Optional[Callable[[float], str]] = None, y2_fmt: Optional[Callable[[float], str]] = None,
) -> None:
    """Grouped columns (one or two series) on the left axis, optional line on the right axis, compact
    legend, value labels on columns when there are few periods, otherwise end labels."""
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.linewidth": 1.0})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    ax2 = ax.twinx() if line is not None else None
    n = len(labels)
    xs = list(range(n))
    k = len(cols)
    width = 0.72 / k
    allv: List[float] = [0.0]
    last_only = getattr(render_grouped_combo, "last_only", False)
    for j, (name, vals, color) in enumerate(cols):
        offs = (j - (k - 1) / 2) * width
        ax.bar([x + offs for x in xs], [0 if v is None else v for v in vals], width=width * 0.9,
               color=color, label=name, zorder=3)
        allv.extend(float(v) for v in vals if v is not None)
    ax.set_ylim(0, max(allv) * 1.26)
    if y_fmt:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: y_fmt(v)))
    show_vals = n <= 12
    rng = max(allv)
    for j, (name, vals, color) in enumerate(cols):
        offs = (j - (k - 1) / 2) * width
        if show_vals:
            for x, v in zip(xs, vals):
                if v is None or (last_only and x != n - 1):
                    continue
                ax.text(x + offs, v + rng * 0.012, (col_fmt or (lambda z: "%.2f" % z))(v), ha="center",
                        va="bottom", fontsize=15, fontweight="bold", color=color, zorder=5)
        else:
            li = max(i for i, v in enumerate(vals) if v is not None)
            lv = float(vals[li])
            ax.annotate((col_fmt or (lambda z: "%.2f" % z))(lv), xy=(li + offs, lv), xytext=(-4, 8),
                        textcoords="offset points", ha="right", va="bottom", fontsize=15,
                        fontweight="bold", color=color, annotation_clip=False)
    if line is not None and ax2 is not None:
        lname, lvals, lcolor = line
        lx = [x for x, v in zip(xs, lvals) if v is not None]
        ly = [float(v) for v in lvals if v is not None]
        ax2.plot(lx, ly, color=lcolor, linewidth=2.8, marker="o", markersize=6, zorder=4, label=lname)
        ax2.set_ylim(0, max(ly) * 1.26)
        if y2_fmt:
            ax2.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: y2_fmt(v)))
        if last_only:
            ax2.annotate((line_fmt or (lambda z: "%.1f" % z))(ly[-1]), xy=(lx[-1], ly[-1]), xytext=(-10, 14),
                         textcoords="offset points", ha="right", va="bottom", fontsize=15, fontweight="bold",
                         color=lcolor, annotation_clip=False)
        else:
            # below-left of the last point, so it clears a column end label sitting above the last bar
            ax2.annotate((line_fmt or (lambda z: "%.1f" % z))(ly[-1]), xy=(lx[-1], ly[-1]), xytext=(-8, -22),
                         textcoords="offset points", ha="right", va="top", fontsize=15, fontweight="bold",
                         color=lcolor, annotation_clip=False)
        ax2.set_ylabel(y2_title, fontsize=16, color="#374151", labelpad=14)
        ax2.tick_params(axis="y", labelsize=15, colors="#374151", length=0, pad=8)
    _style_axes(ax, ax2)
    ax.set_xlim(-0.6, n - 0.4)
    if n <= 12:
        ax.set_xticks(xs)
        ax.set_xticklabels(labels, fontsize=15, color="#374151")
    else:
        _period_ticks(ax, n, labels, rotate=True)
    ax.tick_params(axis="y", labelsize=15, colors="#374151", length=0, pad=8)
    ax.tick_params(axis="x", length=4, color="#9CA3AF")
    ax.set_ylabel(y_title, fontsize=16, color="#374151", labelpad=12)
    ax.set_title(title, loc="left", fontsize=21, fontweight="bold", color="#111827", pad=22)
    handles, names_ = ax.get_legend_handles_labels()
    if ax2 is not None:
        h2, n2 = ax2.get_legend_handles_labels()
        handles += h2
        names_ += n2
    if len(handles) > 1:
        ax.legend(handles, names_, loc="upper left", ncol=len(handles), frameon=False, fontsize=15)
    fig.text(0.06, 0.03, source_line, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.09, right=0.91 if ax2 is not None else 0.97, top=0.88, bottom=0.17 if n > 12 else 0.14)
    fig.savefig(out_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


def render_stacked_price(
    out_png: str, title: str, labels: Sequence[str],
    series: Sequence[Tuple[str, Sequence[float], str]], price: Sequence[Optional[float]],
    price_color: str, source_line: str,
) -> None:
    """Stacked columns (positive up, negative down) with a price line on the right axis + legend."""
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.linewidth": 1.0})
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150, facecolor="#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    ax2 = ax.twinx()
    n = len(labels)
    xs = list(range(n))
    pos = [0.0] * n
    neg = [0.0] * n
    for name, vals, color in series:
        bottoms = []
        for i, v in enumerate(vals):
            if v >= 0:
                bottoms.append(pos[i])
                pos[i] += v
            else:
                bottoms.append(neg[i])
                neg[i] += v
        ax.bar(xs, vals, width=0.68, bottom=bottoms, color=color, label=name, zorder=3)
    ax.axhline(0, color="#6B7280", linewidth=1.0, zorder=4)
    hi, lo = max(pos), min(neg)
    ax.set_ylim(lo * 1.15 if lo < 0 else -0.05 * hi, hi * 1.12)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: "{:,.0f}".format(v)))
    px = [x for x, v in zip(xs, price) if v is not None]
    py = [float(v) for v in price if v is not None]
    ax2.plot(px, py, color=price_color, linewidth=2.8, marker="o", markersize=6, label="BTC price (right)", zorder=5)
    ax2.set_ylim(0, max(py) * 1.25)
    ax2.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: "$%.0fk" % (v / 1000.0)))
    ax2.annotate("BTC $%.1fk" % (py[-1] / 1000.0), xy=(px[-1], py[-1]), xytext=(-4, 12),
                 textcoords="offset points", ha="right", va="bottom", fontsize=15, fontweight="bold",
                 color=price_color, annotation_clip=False)
    _style_axes(ax, ax2)
    ax.set_xlim(-0.6, n - 0.4)
    ax.set_xticks(xs)
    ax.set_xticklabels(labels, fontsize=15, color="#374151", rotation=45, ha="right")
    ax.tick_params(axis="y", labelsize=15, colors="#374151", length=0, pad=8)
    ax2.tick_params(axis="y", labelsize=15, colors="#374151", length=0, pad=8)
    ax.tick_params(axis="x", length=4, color="#9CA3AF")
    ax.set_ylabel("Net flow (BTC)", fontsize=16, color="#374151", labelpad=12)
    ax2.set_ylabel("BTC price", fontsize=16, color="#374151", labelpad=14)
    ax.set_title(title, loc="left", fontsize=21, fontweight="bold", color="#111827", pad=22)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    fig.legend(h1 + h2, l1 + l2, loc="lower center", bbox_to_anchor=(0.5, 0.06), ncol=5, frameon=False,
               fontsize=15)
    fig.text(0.06, 0.012, source_line, fontsize=15, color="#6B7280", ha="left", va="bottom")
    fig.subplots_adjust(left=0.125, right=0.88, top=0.89, bottom=0.30)
    fig.savefig(out_png, dpi=150, facecolor="#FFFFFF")
    plt.close(fig)


# ---------------------------------------------------------------------------
# bot1 SEC charts
# ---------------------------------------------------------------------------
OCF = ["NetCashProvidedByUsedInOperatingActivitiesContinuingOperations", "NetCashProvidedByUsedInOperatingActivities"]
RECENT = "2025-09-30"


def _quarterly_live(cache, cik, names, inline_since=RECENT):
    return quarterly(duration_facts(cache, cik, names, inline_since))


def _combine(outs):
    """Union of dates across series outputs [(dates, vals)], None where a series lacks a date."""
    alld = sorted(set().union(*[set(d) for d, _ in outs]))
    vals = []
    for d, v in outs:
        m = dict(zip(d, v))
        vals.append([m.get(x) for x in alld])
    return alld, vals


def _trim_tail(dates, series_vals, required: Sequence[int]):
    while dates and any(series_vals[i][-1] is None for i in required):
        dates = dates[:-1]
        series_vals = [sv[:-1] for sv in series_vals]
    return dates, series_vals


def run_bot1_577053605(repo: str, cache: dict) -> dict:
    """207 Hyperscaler free cash flow (TTM)."""
    book, gid = "bot1", 577053605
    names = ["Microsoft", "Alphabet", "Amazon", "Meta"]
    keys = ["msft_fcf_ttm_usd_bn", "googl_fcf_ttm_usd_bn", "amzn_fcf_ttm_usd_bn", "meta_fcf_ttm_usd_bn"]
    rows = _read_csv(_seed_from_json(repo, book, gid, keys, nd=2))
    seed_dates = [r["period"] for r in rows]
    seed_vals = [[_num(r[k]) for r in rows] for k in keys]
    mode = "live SEC EDGAR XBRL (companyfacts + recent 10-Q/10-K inline XBRL)"
    lives: List[Dict[str, float]] = []
    try:
        spec = [
            (789019, OCF, ["PaymentsToAcquirePropertyPlantAndEquipment"]),
            (1652044, ["NetCashProvidedByUsedInOperatingActivities"], ["PaymentsToAcquirePropertyPlantAndEquipment"]),
            (1018724, ["NetCashProvidedByUsedInOperatingActivities"],
             ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsForProceedsFromProductiveAssets",
              "PaymentsToAcquireProductiveAssets"]),
            (1326801, ["NetCashProvidedByUsedInOperatingActivities"], ["PaymentsToAcquirePropertyPlantAndEquipment"]),
        ]
        for cik, ocn, capn in spec:
            o = _quarterly_live(cache, cik, ocn)
            c = _quarterly_live(cache, cik, capn)
            live = {}
            for q in sorted(set(o) | set(c)):
                a, b = ttm(o, q), ttm(c, q)
                if a is not None and b is not None:
                    live[q] = (a - b) / 1e9
            lives.append(live)
    except Exception as exc:
        print("WARN bot1/%d: SEC refresh skipped: %s" % (gid, exc), file=sys.stderr)
        lives = [{} for _ in keys]
        mode = "canonical seed CSV (SEC refresh failed)"
    dates, series_vals = _combine([_merge_seed(seed_dates, sv, live, "2024-01-01") for sv, live in zip(seed_vals, lives)])
    dates, series_vals = _trim_tail(dates, series_vals, range(4))
    write_csv(_csv_path(repo, book, "%d.csv" % gid), ["quarter_end"] + keys,
              [[d] + [_f(sv[i], 2) for sv in series_vals] for i, d in enumerate(dates)])
    meta = _read_json(repo, book, gid)
    colors = [s.get("color") or c for s, c in zip(meta["series"], ["#00A4EF", "#4285F4", "#FF9900", "#0866FF"])]
    png = _full_png(repo, book, gid)
    render_chart(png, meta["title"], "USD bn, trailing 4 quarters",
                 [_S(nm, dates, sv, col, lambda v, nm=nm: "%s %.1f" % (nm, v))
                  for nm, sv, col in zip(names, series_vals, colors)],
                 "Source: SEC EDGAR XBRL (10-Q/10-K cash-flow statements): operating cash flow minus capex, "
                 "trailing 4 quarters, through %s" % _qlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f" % v, hline=0.0)
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [_r(sv, 2) for sv in series_vals],
                 "SEC EDGAR XBRL (OCF - capex, TTM) · native Python pipeline")
    return {"key": "%s/%d" % (book, gid), "tab": "207 Hyperscaler free cash flow", "latest": dates[-1],
            "val": " / ".join("%s %.2f" % (n, sv[-1]) for n, sv in zip(names, series_vals)),
            "rows": len(dates), "mode": mode}


# SpaceX FY2025 and 9M 2025 (424B4 prospectus, June 2026 / Q3 2026 10-Q): Q4 2025 = FY - 9M.
SPCX_FY2025 = {"rd": 8643e6, "rev": 18674e6}
SPCX_9M2025 = {"rd": 5806e6, "rev": 13714e6}


def run_bot1_1138005522(repo: str, cache: dict) -> dict:
    """216 R&D intensity (TTM)."""
    book, gid = "bot1", 1138005522
    names = ["Meta", "Microsoft", "Alphabet", "SpaceX", "Tesla", "Nvidia"]
    keys = ["meta_rd_pct_rev_ttm", "msft_rd_pct_rev_ttm", "googl_rd_pct_rev_ttm", "spcx_rd_pct_rev_ttm",
            "tsla_rd_pct_rev_ttm", "nvda_rd_pct_rev_ttm"]
    rows = _read_csv(_seed_from_json(repo, book, gid, keys, nd=2))
    seed_dates = [r["period"] for r in rows]
    seed_vals = [[_num(r[k]) for r in rows] for k in keys]
    mode = "live SEC EDGAR XBRL (companyfacts + recent 10-Q/10-K inline XBRL)"
    lives: List[Dict[str, float]] = []
    try:
        rev_names = ["Revenues", "SalesRevenueNet", "RevenueFromContractWithCustomerExcludingAssessedTax",
                     "RevenueFromContractWithCustomerIncludingAssessedTax"]
        for cik in (1326801, 789019, 1652044, 1181412, 1318605, 1045810):
            rd = _quarterly_live(cache, cik, ["ResearchAndDevelopmentExpense"])
            rv = _quarterly_live(cache, cik, rev_names)
            if cik == 1181412:
                rd.setdefault("2025-12-31", SPCX_FY2025["rd"] - SPCX_9M2025["rd"])
                rv.setdefault("2025-12-31", SPCX_FY2025["rev"] - SPCX_9M2025["rev"])
            live = {}
            for q in sorted(rd):
                a, b = ttm(rd, q), ttm(rv, q)
                if a is not None and b:
                    live[q] = a / b * 100.0
            lives.append(live)
    except Exception as exc:
        print("WARN bot1/%d: SEC refresh skipped: %s" % (gid, exc), file=sys.stderr)
        lives = [{} for _ in keys]
        mode = "canonical seed CSV (SEC refresh failed)"
    dates, series_vals = _combine([_merge_seed(seed_dates, sv, live, "2024-01-01") for sv, live in zip(seed_vals, lives)])
    dates, series_vals = _trim_tail(dates, series_vals, [0, 1, 2, 4, 5])
    write_csv(_csv_path(repo, book, "%d.csv" % gid), ["quarter_end"] + keys,
              [[d] + [_f(sv[i], 2) for sv in series_vals] for i, d in enumerate(dates)])
    meta = _read_json(repo, book, gid)
    colors = [s.get("color") or "#000000" for s in meta["series"]]
    png = _full_png(repo, book, gid)
    render_chart(png, meta["title"], "R&D, % of revenue (TTM)",
                 [_S(nm, dates, sv, col, lambda v, nm=nm: "%s %.1f%%" % (nm, v))
                  for nm, sv, col in zip(names, series_vals, colors)],
                 "Source: SEC EDGAR XBRL (10-Q/10-K): R&D expense / revenue, trailing 4 quarters; SpaceX from 2025 "
                 "(incl. IPO prospectus), through %s" % _qlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, left_lim=(0.0, None))
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [_r(sv, 2) for sv in series_vals],
                 "SEC EDGAR XBRL (R&D / revenue, TTM) · native Python pipeline")
    return {"key": "%s/%d" % (book, gid), "tab": "216 R&D intensity", "latest": dates[-1],
            "val": " / ".join("%s %.2f%%" % (n, sv[-1]) for n, sv in zip(names, series_vals) if sv[-1] is not None),
            "rows": len(dates), "mode": mode}


def _coreweave_render(png, meta, dates, series_vals):
      render_grouped_combo(png, meta["title"], "USD bn per quarter", [_qlabel_short(d) for d in dates],
                           [("Revenue per quarter (USD bn)", series_vals[0], "#2741E7"),
                            ("Capex per quarter (USD bn)", series_vals[1], "#FF7F0E")],
                           "Source: SEC EDGAR XBRL, CoreWeave 10-Q/10-K (revenue, capex, debt carrying amount), through %s"
                           % _qlabel(dates[-1]),
                           line=("Total debt, end of quarter (USD bn)", series_vals[2], "#000000"),
                           y2_title="Total debt (USD bn)", col_fmt=lambda v: "%.2f" % v,
                           line_fmt=lambda v: "Debt $%.1fbn" % v)


def run_bot1_770432496(repo: str, cache: dict) -> dict:
    """221 CoreWeave rev capex debt."""
    book, gid = "bot1", 770432496
    keys = ["revenue_usd_bn", "capex_usd_bn", "total_debt_usd_bn"]
    rows = _read_csv(_seed_from_json(repo, book, gid, keys, nd=2))
    seed_dates = [r["period"] for r in rows]
    seed_vals = [[_num(r[k]) for r in rows] for k in keys]
    mode = "live SEC EDGAR XBRL (CRWV companyfacts + recent filings)"
    lives: List[Dict[str, Optional[float]]] = [{}, {}, {}]
    try:
        cik = 1769628
        rev = _quarterly_live(cache, cik, ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues"])
        cap = _quarterly_live(cache, cik, ["PaymentsToAcquirePropertyPlantAndEquipment"])
        debt = instant_facts(cache, cik, "DebtInstrumentCarryingAmount")
        lives[0] = {q: v / 1e9 for q, v in rev.items()}
        lives[1] = {q: v / 1e9 for q, v in cap.items()}
        lives[2] = {_qend_nearest(d): v / 1e9 for d, v in debt.items()}
    except Exception as exc:
        print("WARN bot1/%d: SEC refresh skipped: %s" % (gid, exc), file=sys.stderr)
        mode = "canonical seed CSV (SEC refresh failed)"
    outs = [_merge_seed(seed_dates, sv, live, "2025-01-01") for sv, live in zip(seed_vals, lives)]
    dates, series_vals = _combine(outs)
    dates = [d for d in dates if d >= seed_dates[0]]
    series_vals = [[dict(zip(dates0, sv))[d] for d in dates] for dates0, sv in [(dates, [dict(zip(o[0], o[1])).get(x) for x in dates]) for o in outs]]
    dates, series_vals = _trim_tail(dates, series_vals, [0, 1])
    write_csv(_csv_path(repo, book, "%d.csv" % gid), ["quarter_end"] + keys,
              [[d] + [_f(sv[i], 2) for sv in series_vals] for i, d in enumerate(dates)])
    meta = _read_json(repo, book, gid)
    png = _full_png(repo, book, gid)
    render_grouped_combo.last_only = True
    try:
        _coreweave_render(png, meta, dates, series_vals)
    finally:
        render_grouped_combo.last_only = False
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [_r(sv, 2) for sv in series_vals],
                 "SEC EDGAR XBRL CoreWeave (CRWV) · native Python pipeline")
    return {"key": "%s/%d" % (book, gid), "tab": "221 CoreWeave rev capex debt", "latest": dates[-1],
            "val": "revenue %.2f / capex %.2f / debt %s (USD bn)" % (series_vals[0][-1], series_vals[1][-1],
                                                                   "n/a" if series_vals[2][-1] is None else "%.2f" % series_vals[2][-1]),
            "rows": len(dates), "mode": mode}


def run_bot1_309995467(repo: str, cache: dict) -> dict:
    """224 Supermicro rev vs margin."""
    book, gid = "bot1", 309995467
    keys = ["revenue_usd_bn", "gross_margin_pct"]
    rows = _read_csv(_seed_from_json(repo, book, gid, keys, nd=2))
    seed_dates = [r["period"] for r in rows]
    seed_vals = [[_num(r[k]) for r in rows] for k in keys]
    mode = "live SEC EDGAR XBRL (SMCI companyfacts + recent filings)"
    live_r: Dict[str, float] = {}
    live_m: Dict[str, float] = {}
    try:
        cik = 1375365
        rev = _quarterly_live(cache, cik, ["SalesRevenueNet", "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"])
        gp = _quarterly_live(cache, cik, ["GrossProfit"])
        cor = _quarterly_live(cache, cik, ["CostOfRevenue"])
        for q, v in rev.items():
            live_r[q] = v / 1e9
            g = gp.get(q)
            if g is None and q in cor:
                g = v - cor[q]
            if g is not None and v:
                live_m[q] = g / v * 100.0
    except Exception as exc:
        print("WARN bot1/%d: SEC refresh skipped: %s" % (gid, exc), file=sys.stderr)
        mode = "canonical seed CSV (SEC refresh failed)"
    dates, series_vals = _combine([_merge_seed(seed_dates, seed_vals[0], live_r, "2025-01-01"),
                                   _merge_seed(seed_dates, seed_vals[1], live_m, "2025-01-01")])
    dates, series_vals = _trim_tail(dates, series_vals, [0, 1])
    write_csv(_csv_path(repo, book, "%d.csv" % gid), ["quarter_end"] + keys,
              [[d] + [_f(sv[i], 2) for sv in series_vals] for i, d in enumerate(dates)])
    meta = _read_json(repo, book, gid)
    png = _full_png(repo, book, gid)
    render_grouped_combo(png, meta["title"], "USD bn per quarter", [_qlabel_short(d) for d in dates],
                         [("Revenue per quarter (USD bn)", series_vals[0], "#1E8E3E")],
                         "Source: SEC EDGAR XBRL, Super Micro 10-Q/10-K (revenue, gross profit), fiscal quarters "
                         "at nearest calendar quarter end, through %s" % _qlabel(dates[-1]),
                         line=("Gross margin (%)", series_vals[1], "#D62728"), y2_title="Gross margin (%)",
                         col_fmt=lambda v: "$%.1fbn" % v, line_fmt=lambda v: "%.1f%%" % v,
                         y2_fmt=lambda v: "%.0f%%" % v)
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [_r(sv, 2) for sv in series_vals],
                 "SEC EDGAR XBRL Super Micro (SMCI) · native Python pipeline")
    return {"key": "%s/%d" % (book, gid), "tab": "224 Supermicro rev vs margin", "latest": dates[-1],
            "val": "revenue %.2f USD bn / gross margin %.2f%%" % (series_vals[0][-1], series_vals[1][-1]),
            "rows": len(dates), "mode": mode}


def run_bot1_397488583(repo: str, cache: dict) -> dict:
    """331 Big Tech D&A per quarter."""
    book, gid = "bot1", 397488583
    names = ["Microsoft", "Alphabet", "Amazon", "Meta"]
    keys = ["msft_da_usd_bn", "googl_da_usd_bn", "amzn_da_usd_bn", "meta_da_usd_bn"]
    rows = _read_csv(_seed_from_json(repo, book, gid, keys, nd=2))
    seed_dates = [r["period"] for r in rows]
    seed_vals = [[_num(r[k]) for r in rows] for k in keys]
    mode = ("live SEC EDGAR XBRL (MSFT msft:DepreciationAmortizationAndOther from inline XBRL 10-Q/10-K; "
            "GOOGL Depreciation, AMZN/META DepreciationDepletionAndAmortization)")
    lives: List[Dict[str, float]] = []
    try:
        msft = quarterly(duration_facts(cache, 789019, ["DepreciationAmortizationAndOther"], "2018-06-30",
                                        extension=True))
        goog = _quarterly_live(cache, 1652044, ["Depreciation"])
        amzn = _quarterly_live(cache, 1018724, ["DepreciationDepletionAndAmortization"])
        meta_ = _quarterly_live(cache, 1326801, ["DepreciationDepletionAndAmortization"])
        lives = [{q: v / 1e9 for q, v in s.items()} for s in (msft, goog, amzn, meta_)]
    except Exception as exc:
        print("WARN bot1/%d: SEC refresh skipped: %s" % (gid, exc), file=sys.stderr)
        lives = [{} for _ in keys]
        mode = "canonical seed CSV (SEC refresh failed)"
    dates, series_vals = _combine([_merge_seed(seed_dates, sv, live, "2024-01-01") for sv, live in zip(seed_vals, lives)])
    dates, series_vals = _trim_tail(dates, series_vals, range(4))
    write_csv(_csv_path(repo, book, "%d.csv" % gid), ["quarter_end"] + keys,
              [[d] + [_f(sv[i], 2) for sv in series_vals] for i, d in enumerate(dates)])
    meta = _read_json(repo, book, gid)
    colors = [s.get("color") or "#000000" for s in meta["series"]]
    png = _full_png(repo, book, gid)
    render_chart(png, meta["title"], "USD bn per quarter",
                 [_S(nm, dates, sv, col, lambda v, nm=nm: "%s %.1f" % (nm, v))
                  for nm, sv, col in zip(names, series_vals, colors)],
                 "Source: SEC EDGAR XBRL cash-flow statements (D&A add-back), fiscal quarters at nearest calendar "
                 "quarter end, through %s" % _qlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f" % v, left_lim=(0.0, None))
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [_r(sv, 2) for sv in series_vals],
                 "SEC EDGAR XBRL (cash-flow D&A) · native Python pipeline")
    return {"key": "%s/%d" % (book, gid), "tab": "331 Big Tech D&A per quarter", "latest": dates[-1],
            "val": " / ".join("%s %.2f" % (n, sv[-1]) for n, sv in zip(names, series_vals)),
            "rows": len(dates), "mode": mode}


UTIL = {
    "DUK": (1326160, ["PaymentsToAcquirePropertyPlantAndEquipment"]),
    "SO": (92122, ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"]),
    "EIX": (827052, ["PaymentsToAcquirePropertyPlantAndEquipment"]),
    "AEE": (1002910, ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"]),
    "XEL": (72903, ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"]),
    "FE": (1031296, ["PaymentsToAcquireProductiveAssets"]),
    "SRE": (1032208, ["PaymentsToAcquireProductiveAssets", "PaymentsToAcquirePropertyPlantAndEquipment"]),
}


def run_bot1_310431964(repo: str, cache: dict) -> dict:
    """338 Utility capex boom (TTM capex vs OCF of 7 utilities)."""
    book, gid = "bot1", 310431964
    keys = ["capex_ttm_usd_bn", "operating_cash_flow_ttm_usd_bn"]
    rows = _read_csv(_seed_from_json(repo, book, gid, keys, nd=2))
    seed_dates = [r["period"] for r in rows]
    seed_vals = [[_num(r[k]) for r in rows] for k in keys]
    mode = "live SEC EDGAR XBRL (companyfacts + recent 10-Q/10-K inline XBRL)"
    live_c: Dict[str, float] = {}
    live_o: Dict[str, float] = {}
    try:
        caps, ocfs = [], []
        for nm, (cik, capn) in UTIL.items():
            caps.append(_quarterly_live(cache, cik, capn, "2025-06-30"))
            ocfs.append(_quarterly_live(cache, cik, OCF, "2025-06-30"))
        for q in sorted(set().union(*[set(c) for c in caps])):
            cs = [ttm(c, q) for c in caps]
            os_ = [ttm(o, q) for o in ocfs]
            if None not in cs:
                live_c[q] = sum(cs) / 1e9
            if None not in os_:
                live_o[q] = sum(os_) / 1e9
    except Exception as exc:
        print("WARN bot1/%d: SEC refresh skipped: %s" % (gid, exc), file=sys.stderr)
        mode = "canonical seed CSV (SEC refresh failed)"
    # keep the pre-migration history (incl. small restatement differences) and append quarters after it
    after = (_D(seed_dates[-1]) + dt.timedelta(days=1)).isoformat()
    dates, series_vals = _combine([_merge_seed(seed_dates, seed_vals[0], live_c, after),
                                   _merge_seed(seed_dates, seed_vals[1], live_o, after)])
    dates, series_vals = _trim_tail(dates, series_vals, [0, 1])
    write_csv(_csv_path(repo, book, "%d.csv" % gid), ["quarter_end"] + keys,
              [[d] + [_f(sv[i], 2) for sv in series_vals] for i, d in enumerate(dates)])
    meta = _read_json(repo, book, gid)
    png = _full_png(repo, book, gid)
    render_chart(png, meta["title"], "USD bn, trailing 4 quarters",
                 [_S("Capex", dates, series_vals[0], "#FF7F0E", lambda v: "Capex %.1f" % v),
                  _S("Operating cash flow", dates, series_vals[1], "#7F7F7F", lambda v: "Op. cash flow %.1f" % v)],
                 "Source: SEC EDGAR XBRL 10-Q/10-K, DUK, SO, EIX, AEE, XEL, FE, SRE, trailing 4 quarters, through %s"
                 % _qlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f" % v, left_lim=(0.0, None))
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [_r(sv, 2) for sv in series_vals],
                 "SEC EDGAR XBRL, 7 large US utilities (TTM) · native Python pipeline")
    return {"key": "%s/%d" % (book, gid), "tab": "338 Utility capex boom", "latest": dates[-1],
            "val": "capex %.2f / OCF %.2f (USD bn TTM)" % (series_vals[0][-1], series_vals[1][-1]),
            "rows": len(dates), "mode": mode}


# ---------------------------------------------------------------------------
# bot2/855902063 — 94 BTC treasury monthly flows
# ---------------------------------------------------------------------------
# Summary values of the tab's Python render (render_png.py, read back from the sheet 2026-12-03; Nov 2026 closed)
FLOWS_SEED = {
    "Jul 2025": (115758.2, 10445, 688, 14, 3782, 385, 0, 0, 427),
    "Aug 2025": (108236.71, 24687, 1838, 22, 1859, 0, 0, 5744, 1301),
    "Sep 2025": (114056.09, 7574, 373, -22, 11832, 5913, 11542, -367, 7885),
    "Oct 2025": (109556.16, 777, 0, 37, 0, 72, 0, 0, 835),
    "Nov 2025": (90394.31, 9192, 0, 44, 0, 1567, 0, 0, 519),
    "Dec 2025": (87508.83, 22500, 972, -1363, 4279, 102, 0, -56, 3801),
    "Jan 2026": (78621.12, 40147, 0, 0, 0, 457, 0, 0, -4836),
    "Feb 2026": (66995.86, 5075, 0, 0, 0, 0, 0, 0, -5790),
    "Mar 2026": (68233.31, 44377, -18519, -2325, 5075, 496, 0, -278, -1229),
    "Apr 2026": (76304.32, 56235, 0, 0, 0, 929, 0, 0, 54),
    "May 2026": (73579.69, 25372, 0, 0, 0, 1943, 0, 0, 307),
    "Jun 2026": (58558.86, 2294, 274, -4300, 2823, 3364, 12, -597, 2653),
    "Jul 2026": (62813.75, -2225, 0, 0, 0, 156, 2585, 0, 114),
    "Aug 2026": (78548.63, 1275, 0, 0, 0, 3136, 0, 0, -418),
    "Sep 2026": (83553.85, 2616, -1565, -8962, 1000, 4844, 1510, -184, 548),
    "Oct 2026": (77434.75, 851, 0, 0, 0, 15124, 0, 0, 0),
    "Nov 2026": (59535.66, 3983, -13597, 0, 0, 328, 0, 0, 23),
}
FLOW_COLS = ["strategy", "mara", "riot", "metaplanet", "strive_incl_semler", "trump_media", "nakamoto",
             "other_companies"]
FLOW_NAMES = ["Strategy", "MARA", "Riot", "Metaplanet", "Strive (incl. Semler)", "Trump Media", "Nakamoto",
              "Other companies"]
FLOW_COLORS = ["#F7931A", "#7B3FE4", "#00A6A6", "#E86FB0", "#2E9E4F", "#C0392B", "#F4D35E", "#8C8C8C"]


def _month_label_key(lbl: str) -> str:
    return dt.datetime.strptime(lbl, "%b %Y").strftime("%Y-%m-01")


def run_bot2_855902063(repo: str, cache: dict) -> dict:
    book, gid = "bot2", 855902063
    csvp = _csv_path(repo, book, "%d.csv" % gid)
    if not os.path.exists(csvp):
        os.makedirs(os.path.dirname(csvp), exist_ok=True)
        write_csv(csvp, ["month", "month_label", "btc_month_end_close"] + FLOW_COLS,
                  [[_month_label_key(k), k, _f(v[0], 2)] + [_f(x, 2) for x in v[1:]] for k, v in FLOWS_SEED.items()])
    rows = _read_csv(csvp)
    labels = [r["month_label"] for r in rows]
    months = [r["month"] for r in rows]
    price = [_num(r["btc_month_end_close"]) for r in rows]
    flows = [[float(r[c] or 0) for r in rows] for c in FLOW_COLS]
    mode = "canonical CSV (company filings) + live Yahoo BTC-USD month-end closes"
    try:
        close, _ = _yahoo(cache, "BTC-USD")
        by_month: Dict[str, str] = {}
        for d in sorted(close):
            by_month[d[:7]] = d
        today = dt.date.today()
        for i, m in enumerate(months):
            d = by_month.get(m[:7])
            if d and _D(m) < dt.date(today.year, today.month, 1):
                price[i] = close[d]
    except Exception as exc:
        print("WARN bot2/%d: Yahoo BTC refresh skipped: %s" % (gid, exc), file=sys.stderr)
        mode = "canonical CSV (company filings; Yahoo refresh failed)"
    write_csv(csvp, ["month", "month_label", "btc_month_end_close"] + FLOW_COLS,
              [[m, l, _f(p, 2)] + [_f(f[i], 2) for f in flows] for i, (m, l, p) in enumerate(zip(months, labels, price))])
    meta = _read_json(repo, book, gid)
    png = _full_png(repo, book, gid)
    render_stacked_price(png, meta["title"], labels, list(zip(FLOW_NAMES, flows, FLOW_COLORS)), price, "#1F77D0",
                         "Source: company SEC filings (8-K/10-Q/10-K/6-K), press releases & TDnet notices; "
                         "BTC-USD month-end close (Yahoo), through %s" % labels[-1])
    _thumb(repo, book, gid)
    # interactive JSON keeps its 5 original series (Strategy, MARA, Riot, Metaplanet, Strive)
    _update_json(repo, book, gid, labels, [_r(f, 2) for f in flows[:5]],
                 "Company filings (canonical CSV) + Yahoo BTC-USD · native Python pipeline")
    tot = sum(f[-1] for f in flows)
    return {"key": "%s/%d" % (book, gid), "tab": "94 BTC treasury monthly flows", "latest": months[-1],
            "val": "%s net %s BTC (Strategy %s); BTC $%s" % (labels[-1], "{:,.0f}".format(tot),
                                                             "{:,.0f}".format(flows[0][-1]), "{:,.0f}".format(price[-1])),
            "rows": len(months), "mode": mode}


# ---------------------------------------------------------------------------
# bot3 charts
# ---------------------------------------------------------------------------
def _fred(cache: dict, sid: str) -> Dict[str, float]:
    key = "fred_" + sid
    if key not in cache:
        cache[key] = fetch_fred_csv(sid)
    return cache[key]


def run_bot3_1535698560(repo: str, cache: dict) -> dict:
    """M2 money supply: US M2 (NSA) YoY %."""
    book, gid = "bot3", 1535698560
    rows = _read_csv(_seed_from_json(repo, book, gid, ["m2_yoy_pct"], nd=4, qmap=False))
    mode = "live FRED M2NS (Federal Reserve H.6, not seasonally adjusted) YoY"
    levels: Dict[str, Optional[float]] = {}
    try:
        s = _fred(cache, "M2NS")
        yoy = {}
        for d, v in s.items():
            p = "%04d-%s" % (int(d[:4]) - 1, d[5:])
            if p in s and s[p]:
                yoy[d] = (v / s[p] - 1.0) * 100.0
        dates = sorted(d for d in yoy if d >= rows[0]["period"])
        vals = [yoy[d] for d in dates]
        levels = {d: s[d] for d in dates}
    except Exception as exc:
        print("WARN bot3/%d: FRED refresh skipped: %s" % (gid, exc), file=sys.stderr)
        dates = [r["period"] for r in rows]
        vals = [_num(r["m2_yoy_pct"]) for r in rows]
        mode = "canonical seed CSV (FRED refresh failed)"
    write_csv(_csv_path(repo, book, "%d.csv" % gid), ["month", "m2_nsa_usd_bn", "m2_yoy_pct"],
              [[d, _f(levels.get(d), 1), _f(v, 4)] for d, v in zip(dates, vals)])
    meta = _read_json(repo, book, gid)
    png = _full_png(repo, book, gid)
    labels = [dt.date.fromisoformat(d).strftime("%m/%Y") for d in dates]
    render_period_columns(png, meta["title"], "YoY % change", labels, vals, "#008000",
                          "Source: Federal Reserve H.6 via FRED (M2NS, not seasonally adjusted), through %s" % _mlabel(dates[-1]),
                          y_fmt=lambda v: "%.0f%%" % v, end_fmt=lambda v: "%.1f%%" % v, neg_color="#DC2626")
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [_r(vals, 4)], "FRED M2NS YoY · native Python pipeline")
    return {"key": "%s/%d" % (book, gid), "tab": "M2 money supply", "latest": dates[-1],
            "val": "%.2f%%" % vals[-1], "rows": len(dates), "mode": mode}


def _apartment_list(cache: dict) -> Dict[str, float]:
    if "al" in cache:
        return cache["al"]
    page = _curl("https://www.apartmentlist.com/research/category/data-rent-estimates").decode("utf-8", "ignore")
    links = sorted(set(re.findall(
        r"(?:https:)?//assets\.ctfassets\.net/[^\"' <>\\]*?/Apartment_List_Rent_Estimates_\d{4}_\d{2}\.csv", page)),
        key=lambda u: re.search(r"(\d{4})_(\d{2})\.csv$", u).group(0))
    if not links:
        raise RuntimeError("Apartment List rent estimates CSV link not found")
    url = links[-1]
    if url.startswith("//"):
        url = "https:" + url
    rows = list(csv.reader(_curl(url).decode("utf-8", "ignore").splitlines()))
    hdr = rows[0]
    nat = next(r for r in rows[1:] if r[1] == "National" and r[7] == "overall")
    out = {}
    for i in range(8, len(hdr)):
        m = re.match(r"^(\d{4})_(\d{2})$", hdr[i])
        if m and nat[i] not in ("", None):
            out["%s-%s-01" % (m.group(1), m.group(2))] = float(nat[i])
    cache["al"] = out
    return out


def run_bot3_1843894178(repo: str, cache: dict) -> dict:
    """US Rents: YoY change in Apartment List national rent index."""
    book, gid = "bot3", 1843894178
    rows = _read_csv(_seed_from_json(repo, book, gid, ["rent_index_yoy_pct"], nd=4, qmap=False))
    mode = "live Apartment List national rent estimates (latest monthly release)"
    levels: Dict[str, float] = {}
    try:
        idx = _apartment_list(cache)
        yoy = {}
        for d, v in idx.items():
            p = "%04d-%s" % (int(d[:4]) - 1, d[5:])
            if p in idx and idx[p]:
                yoy[d] = (v / idx[p] - 1.0) * 100.0
        dates = sorted(d for d in yoy if d >= rows[0]["period"])
        vals = [yoy[d] for d in dates]
        levels = {d: idx[d] for d in dates}
    except Exception as exc:
        print("WARN bot3/%d: Apartment List refresh skipped: %s" % (gid, exc), file=sys.stderr)
        dates = [r["period"] for r in rows]
        vals = [_num(r["rent_index_yoy_pct"]) for r in rows]
        mode = "canonical seed CSV (Apartment List refresh failed)"
    write_csv(_csv_path(repo, book, "%d.csv" % gid), ["month", "national_rent_index", "rent_index_yoy_pct"],
              [[d, _f(levels.get(d), 0), _f(v, 4)] for d, v in zip(dates, vals)])
    meta = _read_json(repo, book, gid)
    png = _full_png(repo, book, gid)
    render_chart(png, meta["title"], "YoY % change",
                 [_S("National rent index YoY", dates, vals, "#1F4FD1", lambda v: "%+.1f%%" % v)],
                 "Source: Apartment List national rent estimates (overall), year-over-year, through %s" % _mlabel(dates[-1]),
                 left_fmt=lambda v: "%.0f%%" % v, hline=0.0)
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [_r(vals, 4)],
                 "Apartment List national rent estimates YoY · native Python pipeline")
    return {"key": "%s/%d" % (book, gid), "tab": "US Rents", "latest": dates[-1],
            "val": "%+.2f%%" % vals[-1], "rows": len(dates), "mode": mode}


def run_bot3_481801781(repo: str, cache: dict) -> dict:
    """TSLA Sales: Tesla quarterly revenue, USD millions."""
    book, gid = "bot3", 481801781
    rows = _read_csv(_seed_from_json(repo, book, gid, ["revenue_usd_mn"], nd=0))
    seed_dates = [r["period"] for r in rows]
    seed_vals = [_num(r["revenue_usd_mn"]) for r in rows]
    mode = "live SEC EDGAR XBRL (Tesla companyfacts + recent filings)"
    live: Dict[str, float] = {}
    try:
        rev = _quarterly_live(cache, 1318605, ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                                               "SalesRevenueNet"])
        live = {q: round(v / 1e6) for q, v in rev.items()}
    except Exception as exc:
        print("WARN bot3/%d: SEC refresh skipped: %s" % (gid, exc), file=sys.stderr)
        mode = "canonical seed CSV (SEC refresh failed)"
    dates, vals = _merge_seed(seed_dates, seed_vals, live, "2024-01-01")
    write_csv(_csv_path(repo, book, "%d.csv" % gid), ["quarter_end", "revenue_usd_mn"],
              [[d, _f(v, 0)] for d, v in zip(dates, vals)])
    meta = _read_json(repo, book, gid)
    png = _full_png(repo, book, gid)
    render_period_columns(png, meta["title"], "USD millions", [_qlabel_short(d) for d in dates], vals, "#E82127",
                          "Source: SEC EDGAR XBRL, Tesla 10-Q/10-K total revenues, through %s" % _qlabel(dates[-1]),
                          y_fmt=lambda v: "{:,.0f}".format(v), end_fmt=lambda v: "${:,.0f}M".format(v))
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, dates, [_r(vals, 0)], "SEC EDGAR XBRL Tesla quarterly revenue · native Python pipeline")
    return {"key": "%s/%d" % (book, gid), "tab": "TSLA Sales", "latest": dates[-1],
            "val": "$%sM" % "{:,.0f}".format(vals[-1]), "rows": len(dates), "mode": mode}


def run_bot3_514941984(repo: str, cache: dict) -> dict:
    """TSLA CapEx: Tesla quarterly capex, USD millions."""
    book, gid = "bot3", 514941984
    rows = _read_csv(_seed_from_json(repo, book, gid, ["capex_usd_mn"], nd=1, label_to_q=_qlabel_from_text))
    seed_dates = [r["period"] for r in rows]
    seed_vals = [_num(r["capex_usd_mn"]) for r in rows]
    mode = "live SEC EDGAR XBRL (Tesla PaymentsToAcquirePropertyPlantAndEquipment, YTD differenced)"
    live: Dict[str, float] = {}
    try:
        cap = _quarterly_live(cache, 1318605, ["PaymentsToAcquirePropertyPlantAndEquipment"])
        live = {q: v / 1e6 for q, v in cap.items()}
    except Exception as exc:
        print("WARN bot3/%d: SEC refresh skipped: %s" % (gid, exc), file=sys.stderr)
        mode = "canonical seed CSV (SEC refresh failed)"
    dates, vals = _merge_seed(seed_dates, seed_vals, live, "2024-01-01")
    write_csv(_csv_path(repo, book, "%d.csv" % gid), ["quarter_end", "capex_usd_mn"],
              [[d, _f(v, 1)] for d, v in zip(dates, vals)])
    meta = _read_json(repo, book, gid)
    png = _full_png(repo, book, gid)
    render_period_columns(png, meta["title"], "USD millions", [_qlabel_dash(d) for d in dates], vals, "#000000",
                          "Source: SEC EDGAR XBRL, Tesla 10-Q/10-K cash-flow statement (purchases of property and "
                          "equipment), through %s" % _qlabel(dates[-1]),
                          y_fmt=lambda v: "${:,.0f}".format(v), end_fmt=lambda v: "${:,.0f}M".format(v))
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, [_qlabel_dash(d) for d in dates], [_r(vals, 1)],
                 "SEC EDGAR XBRL Tesla quarterly capex · native Python pipeline")
    return {"key": "%s/%d" % (book, gid), "tab": "TSLA CapEx", "latest": dates[-1],
            "val": "$%sM" % "{:,.0f}".format(vals[-1]), "rows": len(dates), "mode": mode}


# Tesla Energy generation & storage segment (10-Q/10-K MD&A), Steve's data.py (Q1 2018 - Q3 2026)
ENERGY = [
    ("Q1 2018", 410.022, 34.659), ("Q2 2018", 374.408, 44.135), ("Q3 2018", 399.317, 68.763), ("Q4 2018", 371.497, 42.791),
    ("Q1 2019", 324.661, 7.774), ("Q2 2019", 368.208, 42.685), ("Q3 2019", 402, 88), ("Q4 2019", 436, 51),
    ("Q1 2020", 293, 11), ("Q2 2020", 370, 21), ("Q3 2020", 579, 21), ("Q4 2020", 752, -35),
    ("Q1 2021", 494, -101), ("Q2 2021", 801, 20), ("Q3 2021", 806, 3), ("Q4 2021", 688, -51),
    ("Q1 2022", 616, -72), ("Q2 2022", 866, 97), ("Q3 2022", 1117, 104), ("Q4 2022", 1310, 159),
    ("Q1 2023", 1529, 168), ("Q2 2023", 1509, 278), ("Q3 2023", 1559, 381), ("Q4 2023", 1438, 314),
    ("Q1 2024", 1635, 403), ("Q2 2024", 3014, 740), ("Q3 2024", 2376, 725), ("Q4 2024", 3061, 772),
    ("Q1 2025", 2730, 785), ("Q2 2025", 2789, 846), ("Q3 2025", 3415, 1073), ("Q4 2025", 3837, 1098),
    ("Q1 2026", 2408, 952), ("Q2 2026", 3139, 640), ("Q3 2026", 2881, 954),
]


def _energy_rows(repo: str) -> List[dict]:
    p = _csv_path(repo, "bot3", "tsla_energy_segment.csv")
    if not os.path.exists(p):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        write_csv(p, ["quarter_end", "quarter_label", "energy_revenue_usd_mn", "energy_gross_profit_usd_mn"],
                  [[_qlabel_from_text(l), l, _f(float(r), 3), _f(float(g), 3)] for l, r, g in ENERGY])
    return _read_csv(p)


def run_bot3_1898460187(repo: str, cache: dict) -> dict:
    """TSLA Energy Revenue."""
    book, gid = "bot3", 1898460187
    rows = _energy_rows(repo)
    dates = [r["quarter_end"] for r in rows]
    labels = [r["quarter_label"] for r in rows]
    vals = [float(r["energy_revenue_usd_mn"]) for r in rows]
    write_csv(_csv_path(repo, book, "%d.csv" % gid), ["quarter_end", "quarter_label", "energy_revenue_usd_mn"],
              [[r["quarter_end"], r["quarter_label"], r["energy_revenue_usd_mn"]] for r in rows])
    meta = _read_json(repo, book, gid)
    png = _full_png(repo, book, gid)
    render_period_columns(png, meta["title"], "USD millions", labels, vals, "#FF0000",
                          "Source: Tesla 10-Q/10-K MD&A, Energy generation and storage segment revenue (SEC EDGAR), "
                          "through %s" % _qlabel(dates[-1]),
                          y_fmt=lambda v: "${:,.0f}".format(v), end_fmt=lambda v: "${:,.0f}M".format(v))
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, labels, [_r(vals, 3)],
                 "Tesla 10-Q/10-K MD&A (canonical CSV in git) · native Python pipeline")
    return {"key": "%s/%d" % (book, gid), "tab": "TSLA Energy Revenue", "latest": dates[-1],
            "val": "$%sM" % "{:,.0f}".format(vals[-1]), "rows": len(dates),
            "mode": "canonical CSV in git (Tesla MD&A segment revenue)"}


def run_bot3_1284634184(repo: str, cache: dict) -> dict:
    """TSLA Energy Gross Margin."""
    book, gid = "bot3", 1284634184
    rows = _energy_rows(repo)
    dates = [r["quarter_end"] for r in rows]
    labels = [r["quarter_label"] for r in rows]
    rev = [float(r["energy_revenue_usd_mn"]) for r in rows]
    gp = [float(r["energy_gross_profit_usd_mn"]) for r in rows]
    vals = [g / r * 100.0 for g, r in zip(gp, rev)]
    write_csv(_csv_path(repo, book, "%d.csv" % gid),
              ["quarter_end", "quarter_label", "energy_revenue_usd_mn", "energy_gross_profit_usd_mn", "energy_gross_margin_pct"],
              [[r["quarter_end"], r["quarter_label"], r["energy_revenue_usd_mn"], r["energy_gross_profit_usd_mn"], _f(v, 4)]
               for r, v in zip(rows, vals)])
    meta = _read_json(repo, book, gid)
    png = _full_png(repo, book, gid)
    render_period_columns(png, meta["title"], "Gross margin (%)", labels, vals, "#FF0000",
                          "Source: Tesla 10-Q/10-K MD&A, Energy generation and storage gross profit / revenue (SEC EDGAR), "
                          "through %s" % _qlabel(dates[-1]),
                          y_fmt=lambda v: "%.0f%%" % v, end_fmt=lambda v: "%.1f%%" % v)
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, labels, [_r(vals, 4)],
                 "Tesla 10-Q/10-K MD&A (canonical CSV in git) · native Python pipeline")
    return {"key": "%s/%d" % (book, gid), "tab": "TSLA Energy Gross Margin", "latest": dates[-1],
            "val": "%.1f%%" % vals[-1], "rows": len(dates),
            "mode": "canonical CSV in git (Tesla MD&A segment gross profit / revenue)"}


def run_bot3_1828716508(repo: str, cache: dict) -> dict:
    """Meta Active Users: Family DAP."""
    book, gid = "bot3", 1828716508
    csvp = _csv_path(repo, book, "%d.csv" % gid)
    if not os.path.exists(csvp):
        d = _read_json(repo, book, gid)
        os.makedirs(os.path.dirname(csvp), exist_ok=True)
        write_csv(csvp, ["quarter_end", "quarter_label", "family_dap_billions"],
                  [[_qlabel_from_text(l), l, _f(v, 2)] for l, v in zip(d["categories"], d["series"][0]["data"])])
    rows = _read_csv(csvp)
    dates = [r["quarter_end"] for r in rows]
    labels = [r["quarter_label"] for r in rows]
    vals = [float(r["family_dap_billions"]) for r in rows]
    meta = _read_json(repo, book, gid)
    png = _full_png(repo, book, gid)
    render_chart(png, meta["title"], "Family daily active people (billions)",
                 [_S("Family DAP (billions)", dates, vals, "#0866FF", lambda v: "%.2fB" % v)],
                 "Source: Meta quarterly earnings releases (8-K Ex. 99.1), Family daily active people, through %s"
                 % _qlabel(dates[-1]),
                 left_fmt=lambda v: "%.2fB" % v, left_lim=(2.7, None))
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, labels, [_r(vals, 2)], "Meta earnings releases (canonical CSV in git) · native Python pipeline")
    return {"key": "%s/%d" % (book, gid), "tab": "Meta Active Users", "latest": dates[-1],
            "val": "%.2fB" % vals[-1], "rows": len(dates), "mode": "canonical CSV in git (Meta earnings releases)"}


def run_bot3_2036086117(repo: str, cache: dict) -> dict:
    """TSLA FSD Subscriptions."""
    book, gid = "bot3", 2036086117
    _guard_layout()
    _fit_text()
    csvp = _csv_path(repo, book, "%d.csv" % gid)
    if not os.path.exists(csvp):
        d = _read_json(repo, book, gid)
        os.makedirs(os.path.dirname(csvp), exist_ok=True)
        write_csv(csvp, ["quarter_end", "quarter_label", "active_fsd_subscriptions"],
                  [[dt.datetime.strptime(l, "%m/%d/%Y").date().isoformat(), l, _f(v, 0)]
                   for l, v in zip(d["categories"], d["series"][0]["data"])
                   if not str(l).endswith("E")])
    rows = _read_csv(csvp)
    est_path = _csv_path(repo, book, "%d_estimates.json" % gid)
    estimates = {}
    if os.path.exists(est_path):
        with open(est_path, encoding="utf-8") as f:
            estimates = json.load(f)
    # A blank placeholder is not a reported actual; zero is a reported actual.
    rows = [r for r in rows if (r.get("active_fsd_subscriptions") or "").strip()
            or _qlabel_short(r["quarter_end"]) not in estimates]
    actual = {_qlabel_short(r["quarter_end"]) for r in rows}
    pending = {q: e for q, e in estimates.items() if q not in actual}
    dates = [r["quarter_end"] for r in rows]
    vals = [float(r["active_fsd_subscriptions"]) for r in rows]
    meta = _read_json(repo, book, gid)
    png = _full_png(repo, book, gid)

    labels = [_qlabel_short(d) for d in dates]
    json_labels = [r["quarter_label"] for r in rows]
    rendered_vals = list(vals)
    source = "Source: Tesla quarterly shareholder update decks (8-K Ex. 99.1), through %s" % _qlabel(dates[-1])
    json_source = "Tesla quarterly update decks (canonical CSV in git) · native Python pipeline"
    extra = {}
    if pending:
        import math
        points = [(d, l, jl, v, None) for d, l, jl, v in zip(dates, labels, json_labels, vals)]
        notes = []
        for quarter, est in pending.items():
            m = re.fullmatch(r"Q([1-4]) (\d{4})", quarter)
            if not m:
                raise ValueError("Invalid FSD estimate quarter: %r" % quarter)
            q, year = int(m.group(1)), int(m.group(2))
            month = q * 3
            day = 31 if q in (1, 4) else 30
            value = float(est["active_fsd_subscriptions"])
            if not math.isfinite(value):
                raise ValueError("Invalid FSD estimate value for %s" % quarter)
            published = dt.date.fromisoformat(est["published"])
            notes.append("%sE: %s (%s)" % (quarter, est["source"], published.strftime("%b %-d, %Y")))
            points.append(("%04d-%02d-%02d" % (year, month, day), quarter + "E", quarter + "E", value, est))
        points.sort(key=lambda pt: pt[0])
        labels = [pt[1] for pt in points]
        json_labels = [pt[2] for pt in points]
        rendered_vals = [pt[3] for pt in points]
        extra["estimates"] = {i: pt[4] for i, pt in enumerate(points) if pt[4] is not None}
        note = "; ".join(notes)
        source += "\n" + note
        json_source += " · " + note

    def fsd_axis(v):
        return "%.1fM" % (0.0 if abs(v) < 0.5 else v / 1e6)

    def fsd_value(v):
        rounded = int(round(v))
        return "{:,.0f}".format(0 if rounded == 0 else rounded)

    def fsd_compact_value(v):
        rounded = int(round(v))
        if rounded == 0:
            return "0"
        magnitude = abs(rounded)
        sign = "-" if rounded < 0 else ""
        if magnitude < 1000:
            return sign + str(magnitude)
        if magnitude >= 999_995_000:
            scaled, suffix, decimals = magnitude / 1e9, "B", 2
        elif magnitude >= 999_500:
            scaled, suffix, decimals = magnitude / 1e6, "M", 2
        else:
            scaled, suffix, decimals = magnitude / 1e3, "K", 0
        number = "%.*f" % (decimals, scaled)
        if "." in number:
            number = number.rstrip("0").rstrip(".")
        return sign + number + suffix

    if not pending and len(labels) > 8:
        extra["stacked_period_labels"] = True
    # Shorter labels sit directly above their own bars without crowding the estimate.
    render_period_columns(png, meta["title"], "Active FSD subscriptions", labels, rendered_vals,
                          "#F4331E", source, y_fmt=fsd_axis,
                          end_fmt=fsd_compact_value if pending else fsd_value, **extra)
    _thumb(repo, book, gid)
    _update_json(repo, book, gid, json_labels, [_r(rendered_vals, 0)], json_source)

    # Keep the interactive chart's fixed axis wide enough for new highs or lows.
    doc = _read_json(repo, book, gid)
    axis = doc.get("y", [{}])[0]
    import math
    changed = False
    finite = [v for v in rendered_vals if math.isfinite(v)]
    if finite:
        if axis.get("max") is not None and max(finite) > axis["max"]:
            axis["max"] = float(math.ceil(max(finite) * 1.1 / 100000.0) * 100000)
            changed = True
        if axis.get("min") is not None and min(finite) < axis["min"]:
            axis["min"] = float(math.floor(min(finite) / 100000.0) * 100000)
            changed = True
    if changed:
        with open(_json_path(repo, book, gid), "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2)
            f.write("\n")
    return {"key": "%s/%d" % (book, gid), "tab": "TSLA FSD Subscriptions", "latest": dates[-1],
            "val": fsd_value(vals[-1]), "rows": len(dates), "mode": "canonical CSV in git (Tesla quarterly decks)"}


RUNNERS = [
    run_bot1_577053605,
    run_bot1_1138005522,
    run_bot1_770432496,
    run_bot1_309995467,
    run_bot1_397488583,
    run_bot1_310431964,
    run_bot2_855902063,
    run_bot3_1535698560,
    run_bot3_1843894178,
    run_bot3_481801781,
    run_bot3_514941984,
    run_bot3_1898460187,
    run_bot3_1284634184,
    run_bot3_1828716508,
    run_bot3_2036086117,
]


def _fit_text() -> None:
    """Keep source lines, legends and axis titles inside the canvas: wrap long source lines onto two
    lines (>= 15 pt), shrink legends only down to 15 pt, and widen margins for clipped axis titles."""
    from matplotlib.figure import Figure
    if getattr(Figure, "_w3b4_fit", False):
        return
    orig_save = Figure.savefig

    def save(self, *a, **k):
        self.canvas.draw()
        rend = self.canvas.get_renderer()
        W, H = self.bbox.width, self.bbox.height
        changed = False
        for t in list(self.texts):
            if not t.get_text().startswith("Source:"):
                continue
            x0 = t.get_position()[0] * W
            avail = W * 0.985 - x0
            if t.get_window_extent(rend).width > avail:
                words = t.get_text().split()
                best = None
                for i in range(1, len(words)):
                    l1, l2 = " ".join(words[:i]), " ".join(words[i:])
                    t.set_text(l1)
                    w1 = t.get_window_extent(rend).width
                    t.set_text(l2)
                    w2 = t.get_window_extent(rend).width
                    if w1 <= avail and w2 <= avail:
                        score = abs(len(l1) - len(l2))
                        if best is None or score < best[0]:
                            best = (score, l1 + "\n" + l2)
                t.set_text(best[1] if best else t.get_text())
                t.set_va("bottom")
                t.set_linespacing(1.1)
                changed = True
        legends = list(self.legends)
        for ax in self.axes:
            lg = ax.get_legend()
            if lg is not None and lg not in legends:
                legends.append(lg)
        for lg in legends:
            bb = lg.get_window_extent(rend)
            if bb.x1 > W * 0.985 or bb.x0 < W * 0.015:
                for txt in lg.get_texts():
                    s = txt.get_text()
                    if len(s) > 22 and "(" in s:
                        txt.set_text(s[:s.index("(")].strip())
                changed = True
        # axis titles clipped at the canvas edge
        for ax in self.axes:
            yl = ax.yaxis.label
            if yl.get_text():
                bb = yl.get_window_extent(rend)
                if bb.x0 < 2:
                    self.subplots_adjust(left=min(0.2, self.subplotpars.left + (6 - bb.x0) / W))
                    changed = True
                if bb.x1 > W - 2:
                    self.subplots_adjust(right=max(0.7, self.subplotpars.right - (bb.x1 - W + 6) / W))
                    changed = True
        src = [t for t in self.texts if t.get_text().startswith("Source:")]
        if src:
            self.canvas.draw()
            rend = self.canvas.get_renderer()
            top_src = max(t.get_window_extent(rend).y1 for t in src)
            low = None
            for ax in self.axes:
                for lab in ax.get_xticklabels():
                    if lab.get_text():
                        y0 = lab.get_window_extent(rend).y0
                        low = y0 if low is None else min(low, y0)
            gap = 10.0
            if low is not None and low < top_src + gap:
                shift = (top_src + gap - low) / H
                self.subplots_adjust(bottom=min(0.45, self.subplotpars.bottom + shift))
                changed = True
        if changed:
            self.canvas.draw()
        return orig_save(self, *a, **k)

    Figure.savefig = save
    Figure._w3b4_fit = True


def run_all(repo: str = REPO_DEFAULT) -> List[dict]:
    _guard_layout()
    _fit_text()
    cache: dict = {}
    return [fn(repo, cache) for fn in RUNNERS]


if __name__ == "__main__":
    print(json.dumps(run_all(REPO_DEFAULT), indent=2))
