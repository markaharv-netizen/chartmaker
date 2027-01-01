#!/usr/bin/env python3
"""bot3/9000000081: trailing-twelve-month total returns of the 11 US stock sectors.

Sources, in order: Nasdaq historical closes and dividends, State Street NAV and
distributions, Yahoo Finance dividend-adjusted closes. A source that has not yet
published the latest completed session yields to the next one.
"""
from __future__ import annotations

import bisect
import csv
import datetime as dt
import io
import json
import math
import os
import re
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET_
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Rectangle
from matplotlib.ticker import FixedLocator, FuncFormatter

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from native_charts.pipeline import build_thumbnail, write_csv, write_interactive_json

GID = 9000000081
BOOK = "bot3"
TITLE = "Sector Performance, Last 12 Months"
SECTORS = {
    "XLK": "Technology",
    "XLE": "Energy",
    "XLF": "Financials",
    "XLV": "Health Care",
    "XLY": "Consumer Discretionary",
    "XLP": "Consumer Staples",
    "XLI": "Industrials",
    "XLB": "Materials",
    "XLU": "Utilities",
    "XLRE": "Real Estate",
    "XLC": "Communication Services",
}
TICKERS = list(SECTORS) + ["SPY"]
FIELDS = ["date"] + TICKERS + ["source"]
ET = ZoneInfo("America/New_York")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
NASDAQ = "Nasdaq"
SSGA = "State Street"
YAHOO = "Yahoo Finance"
SOURCE_TEXT = {
    NASDAQ: "Nasdaq closes and dividends, dividends reinvested",
    SSGA: "State Street NAV and distributions, dividends reinvested",
    YAHOO: "Yahoo Finance dividend-adjusted closes",
}
SSGA_BASE = "https://www.ssga.com/library-content/products/fund-data/etfs/us/"

BG = "#F1F5F8"
INK = "#172A46"
HEADER = "#18324F"
GAIN = "#176B87"
LOSS = "#C6503E"
BENCH = "#8A929C"


def _paths(repo):
    return (
        os.path.join(repo, "data", "charts", BOOK, f"{GID}.csv"),
        os.path.join(repo, "static", "sheets", "full", BOOK, f"{GID}.png"),
        os.path.join(repo, "static", "sheets", "thumbs", BOOK, f"{GID}.jpg"),
    )


def label(ticker):
    if ticker == "SPY":
        return "S&P 500 (SPY)"
    return f"{SECTORS[ticker]} ({ticker})"


def color(ticker, value):
    if ticker == "SPY":
        return BENCH
    if pct(value) == "0.0%":
        return "#6B7785"
    return GAIN if value > 0 else LOSS


def pct(value):
    d = Decimal(str(value))
    if not d.is_finite():
        raise ValueError("Cannot label a non-finite value")
    rounded = d.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    if rounded == 0:
        return "0.0%"
    return f"{'-' if rounded < 0 else '+'}{abs(rounded):.1f}%"


def _nth_weekday(year, month, weekday, n):
    first = dt.date(year, month, 1)
    return first + dt.timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def _last_weekday(year, month, weekday):
    nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
    last = nxt - dt.timedelta(days=1)
    return last - dt.timedelta(days=(last.weekday() - weekday) % 7)


def holidays(year):
    def observed(month, day):
        d = dt.date(year, month, day)
        if d.weekday() == 5:
            return d - dt.timedelta(days=1)
        if d.weekday() == 6:
            return d + dt.timedelta(days=1)
        return d

    # Anonymous Gregorian algorithm for Easter Sunday.
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    easter = dt.date(year, month, day + 1)

    out = {
        _nth_weekday(year, 1, 0, 3),
        _nth_weekday(year, 2, 0, 3),
        easter - dt.timedelta(days=2),
        _last_weekday(year, 5, 0),
        observed(7, 4),
        _nth_weekday(year, 9, 0, 1),
        _nth_weekday(year, 11, 3, 4),
        observed(12, 25),
    }
    new_year = dt.date(year, 1, 1)
    if new_year.weekday() == 6:
        out.add(new_year + dt.timedelta(days=1))
    elif new_year.weekday() != 5:
        out.add(new_year)
    if year >= 2022:
        out.add(observed(6, 19))
    return out


def is_trading_day(day):
    return day.weekday() < 5 and day not in holidays(day.year)


def previous_trading_day(day):
    while not is_trading_day(day):
        day -= dt.timedelta(days=1)
    return day


def latest_completed(now=None):
    now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(ET)
    day = now.date()
    if (now.hour, now.minute) < (16, 30):
        day -= dt.timedelta(days=1)
    return previous_trading_day(day)


def one_year_before(day):
    try:
        return day.replace(year=day.year - 1)
    except ValueError:
        return day.replace(year=day.year - 1, day=28)


def _positive(value):
    v = float(str(value).replace("$", "").replace(",", "").strip())
    if not math.isfinite(v) or v <= 0:
        raise ValueError(f"Invalid price: {value}")
    return v


def _get(url, timeout=25, tries=2):
    last = None
    cmd = ["curl", "-4", "-g", "-fsSL", "--connect-timeout", str(min(timeout, 10)),
           "--max-time", str(timeout), "-A", UA]
    if "api.nasdaq.com" in url:
        cmd += ["-H", "Accept: application/json, text/plain, */*",
                "-H", "Origin: https://www.nasdaq.com", "-H", "Referer: https://www.nasdaq.com/"]
    for _ in range(tries):
        try:
            return subprocess.run(cmd + [url], capture_output=True, check=True,
                                  timeout=timeout + 5).stdout
        except Exception as exc:
            last = exc
    raise last


def reinvest(prices, dividends, splits=None):
    """Index starting at 100; cash distributions are reinvested on the ex-date."""
    days = sorted(prices)
    if len(days) < 2:
        raise ValueError("Not enough price history")
    splits = splits or {}
    by_day = {}
    for ex, amount in dividends.items():
        if not math.isfinite(amount) or amount < 0:
            raise ValueError(f"Invalid distribution on {ex}")
        if ex <= days[0] or ex > days[-1]:
            continue
        i = bisect.bisect_left(days, ex)
        by_day[days[i]] = by_day.get(days[i], 0.0) + amount
    out = {days[0]: 100.0}
    for prev, day in zip(days, days[1:]):
        factor = (prices[day] + by_day.get(day, 0.0)) * splits.get(day, 1.0) / prices[prev]
        # An unexplained jump usually means an unrecorded split. Do not chart it.
        if factor < 0.65 or factor > 1.5:
            raise ValueError(f"Unexplained price jump on {day}")
        out[day] = out[prev] * factor
    return out


def _date_us(value):
    return dt.datetime.strptime(str(value).strip(), "%m/%d/%Y").date()


def _fetch_nasdaq_one(ticker, begin, cutoff):
    base = f"https://api.nasdaq.com/api/quote/{ticker}"
    url = (f"{base}/historical?assetclass=etf&fromdate={begin.isoformat()}"
           f"&todate={cutoff.isoformat()}&limit=9999")
    payload = json.loads(_get(url, timeout=12, tries=1))["data"]
    rows = payload["tradesTable"]["rows"]
    total = payload.get("totalRecords")
    if total is not None and int(total) > len(rows):
        raise ValueError(f"Incomplete Nasdaq history for {ticker}")
    prices = {_date_us(r["date"]): _positive(r["close"]) for r in rows}
    div = json.loads(_get(f"{base}/dividends?assetclass=etf", timeout=12, tries=1))["data"]
    div_rows = div["dividends"]["rows"]
    if not div_rows:
        raise ValueError(f"Missing Nasdaq dividends for {ticker}")
    dividends = {}
    for r in div_rows:
        ex = _date_us(r["exOrEffDate"])
        amount = float(str(r["amount"]).replace("$", "").replace(",", "").strip())
        dividends[ex] = dividends.get(ex, 0.0) + amount
    return reinvest(prices, dividends)


def fetch_nasdaq(begin, cutoff):
    out = {"XLK": _fetch_nasdaq_one("XLK", begin, cutoff)}  # fail fast if Nasdaq is down
    with ThreadPoolExecutor(max_workers=6) as pool:
        rest = [t for t in TICKERS if t != "XLK"]
        out.update(zip(rest, pool.map(lambda t: _fetch_nasdaq_one(t, begin, cutoff), rest)))
    return out


def _xlsx_rows(raw):
    """Read the first worksheet without requiring an extra spreadsheet library."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET_.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
                shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
        book = ET_.fromstring(z.read("xl/workbook.xml"))
        first = book.find("m:sheets/m:sheet", ns)
        rid = first.attrib["{%s}id" % ns["r"]]
        rels = ET_.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        target = next(r.attrib["Target"] for r in rels if r.attrib["Id"] == rid)
        path = target.lstrip("/") if target.startswith("/") else "xl/" + target
        sheet = ET_.fromstring(z.read(path))
    out = []
    for row in sheet.findall("m:sheetData/m:row", ns):
        cells = {}
        for c in row.findall("m:c", ns):
            letters = re.match(r"[A-Z]+", c.attrib.get("r", "A")).group(0)
            col = 0
            for ch in letters:
                col = col * 26 + ord(ch) - 64
            kind = c.attrib.get("t")
            v = c.find("m:v", ns)
            if kind == "inlineStr":
                value = "".join(t.text or "" for t in c.iter("{%s}t" % ns["m"]))
            elif v is None or v.text is None:
                value = ""
            elif kind == "s":
                value = shared[int(v.text)]
            else:
                value = v.text
            cells[col - 1] = value
        out.append([cells.get(i, "") for i in range(max(cells) + 1)] if cells else [])
    return out


def _cell(row, i):
    return str(row[i]).strip() if i < len(row) and row[i] is not None else ""


def _ssga_date(value):
    value = str(value).strip()
    for fmt in ("%d-%b-%Y", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    try:
        n = float(value)
    except ValueError:
        return None
    if 20000 < n < 80000:
        return dt.date(1899, 12, 30) + dt.timedelta(days=int(n))
    return None


def parse_ssga_nav(raw, ticker, begin):
    rows = _xlsx_rows(raw)
    if not any(_cell(r, 0) == "Ticker Symbol:" and _cell(r, 1) == ticker for r in rows[:5]):
        raise ValueError(f"State Street file does not match {ticker}")
    prices, shares = {}, {}
    for r in rows:
        day = _ssga_date(_cell(r, 0))
        if day is not None and day >= begin:
            prices[day] = _positive(_cell(r, 1))
            if _cell(r, 2):
                shares[day] = float(_cell(r, 2).replace(",", ""))
    if not prices:
        raise ValueError(f"Empty State Street history for {ticker}")
    # State Street NAV history is not split-adjusted. Recognize a split when the
    # NAV and shares outstanding move inversely by the same standard ratio.
    splits = {}
    ratios = [1.5, 2, 3, 4, 5, 6, 8, 10, 15, 20, 25, 50]
    ratios += [1 / r for r in ratios]
    days = sorted(prices)
    for prev, day in zip(days, days[1:]):
        change = prices[prev] / prices[day]
        if 0.7 <= change <= 1.35:
            continue
        if prev not in shares or day not in shares or shares[prev] <= 0:
            continue
        share_change = shares[day] / shares[prev]
        for ratio in ratios:
            if abs(change / ratio - 1) < 0.08 and abs(share_change / ratio - 1) < 0.08:
                splits[day] = ratio
                break
    return prices, splits


def parse_ssga_distributions(raw):
    rows = _xlsx_rows(raw)
    if not rows:
        raise ValueError("Empty State Street distributions")
    header = [str(x).strip() for x in rows[0]]
    ti, di = header.index("TICKER"), header.index("EX-DATE")
    amounts = [header.index(h) for h in ("DIVIDEND ($)", "SHORT TERM CAPITAL GAIN ($)", "LONG TERM CAPITAL GAIN ($)")]
    out = {t: {} for t in TICKERS}
    for r in rows[1:]:
        t = _cell(r, ti)
        if t not in out:
            continue
        day = _ssga_date(_cell(r, di))
        if day is None:
            raise ValueError(f"Invalid State Street distribution date for {t}")
        value = sum(float(_cell(r, i) or 0) for i in amounts)
        out[t][day] = out[t].get(day, 0.0) + value
    for t in TICKERS:
        if not out[t]:
            raise ValueError(f"Missing State Street distributions for {t}")
    return out


def fetch_ssga(begin, cutoff):
    distributions = parse_ssga_distributions(_get(SSGA_BASE + "spdr-etf-historical-distributions.xlsx"))

    def one(t):
        raw = _get(SSGA_BASE + f"navhist-us-en-{t.lower()}.xlsx")
        prices, splits = parse_ssga_nav(raw, t, begin)
        prices = {d: v for d, v in prices.items() if d <= cutoff}
        return reinvest(prices, distributions[t], splits)

    with ThreadPoolExecutor(max_workers=6) as pool:
        return dict(zip(TICKERS, pool.map(one, TICKERS)))


def parse_yahoo(payload, ticker):
    res = payload["chart"]["result"][0]
    symbol = res.get("meta", {}).get("symbol")
    if symbol and symbol.upper() != ticker:
        raise ValueError(f"Yahoo response does not match {ticker}")
    ts = res["timestamp"]
    adj = res["indicators"]["adjclose"][0]["adjclose"]
    if len(ts) != len(adj):
        raise ValueError(f"Incomplete Yahoo data for {ticker}")
    return {dt.datetime.fromtimestamp(t, ET).date(): v for t, v in zip(ts, adj)}


def fetch_yahoo(begin, cutoff):
    p1 = int(dt.datetime.combine(begin, dt.time(), tzinfo=dt.timezone.utc).timestamp())
    p2 = int(dt.datetime.combine(cutoff + dt.timedelta(days=1), dt.time(12), tzinfo=dt.timezone.utc).timestamp())

    def one(t):
        last = None
        for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
            url = (f"https://{host}/v8/finance/chart/{t}?period1={p1}&period2={p2}"
                   "&interval=1d&includeAdjustedClose=true")
            try:
                return parse_yahoo(json.loads(_get(url, tries=1)), t)
            except Exception as exc:
                last = exc
        raise last

    with ThreadPoolExecutor(max_workers=6) as pool:
        return dict(zip(TICKERS, pool.map(one, TICKERS)))


def build_data(series, source, cutoff):
    """Use one identical set of trading days for all sectors and SPY."""
    cleaned = {}
    for t in TICKERS:
        values = {d: v for d, v in series.get(t, {}).items() if d <= cutoff}
        if not values:
            raise ValueError(f"Missing data for {t}")
        cleaned[t] = values
    # All funds must agree on the end date, so no fund is silently shortened.
    ends = {t: max(v) for t, v in cleaned.items()}
    end = ends["SPY"]
    if any(d != end for d in ends.values()):
        raise ValueError(f"Latest dates differ across funds: { {t: d.isoformat() for t, d in ends.items()} }")
    if (cutoff - end).days > 10:
        raise ValueError(f"Data is stale: {end}")
    expected_start = previous_trading_day(one_year_before(end))
    starts = [d for d in cleaned["SPY"] if d <= one_year_before(end)]
    if not starts:
        raise ValueError("Missing starting price one year earlier")
    start = max(starts)
    if start > expected_start or (expected_start - start).days > 5:
        raise ValueError(f"Unexpected starting date: {start}")
    days = sorted(d for d in cleaned["SPY"] if start <= d <= end)
    if len(days) < 200:
        raise ValueError("Incomplete twelve-month history")
    for t in TICKERS:
        own = sorted(d for d in cleaned[t] if start <= d <= end)
        if own != days:
            raise ValueError(f"Trading dates for {t} do not match SPY")
    rows = []
    for d in days:
        row = {"date": d.isoformat(), "source": source}
        for t in TICKERS:
            row[t] = _positive(cleaned[t][d])
        rows.append(row)
    for a, b in zip(days, days[1:]):
        if (b - a).days > 7:
            raise ValueError(f"Gap in price history between {a} and {b}")
    return rows


def fetch_live(now=None):
    cutoff = latest_completed(now)
    begin = one_year_before(cutoff) - dt.timedelta(days=20)
    errors = []
    best = None
    for source, fetch in ((NASDAQ, fetch_nasdaq), (SSGA, fetch_ssga), (YAHOO, fetch_yahoo)):
        try:
            rows = build_data(fetch(begin, cutoff), source, cutoff)
        except Exception as exc:
            errors.append(f"{source}: {type(exc).__name__}: {exc}")
            continue
        if rows[-1]["date"] == cutoff.isoformat():
            best = rows
            break
        errors.append(f"{source}: latest date {rows[-1]['date']}, expected {cutoff}")
        if best is None or rows[-1]["date"] > best[-1]["date"]:
            best = rows
    if best is None:
        raise ValueError("; ".join(errors))
    return best, errors


def save_rows(path, rows):
    write_csv(path, FIELDS, [
        [r["date"]] + [f"{r[t]:.6f}" for t in TICKERS] + [r["source"]]
        for r in rows
    ])


def read_rows(path):
    with open(path, encoding="utf-8", newline="") as f:
        saved = list(csv.DictReader(f))
    if len(saved) < 2:
        raise ValueError("Empty saved sector data")
    rows = []
    for r in saved:
        day = dt.date.fromisoformat(r["date"]).isoformat()
        if rows and day <= rows[-1]["date"]:
            raise ValueError("Saved sector dates are not increasing")
        if r["source"] not in SOURCE_TEXT:
            raise ValueError("Unknown saved data source")
        row = {"date": day, "source": r["source"]}
        for t in TICKERS:
            row[t] = _positive(r[t])
        rows.append(row)
    if len({r["source"] for r in rows}) != 1:
        raise ValueError("Mixed data sources in saved sector data")
    return rows


def returns(rows):
    if not rows or len(rows) < 2:
        raise ValueError("No data to render")
    out = []
    for t in TICKERS:
        a, b = float(rows[0][t]), float(rows[-1][t])
        if not (math.isfinite(a) and math.isfinite(b) and a > 0 and b > 0):
            raise ValueError(f"Invalid prices for {t}")
        out.append((t, (b / a - 1.0) * 100.0))
    return sorted(out, key=lambda x: (-x[1], TICKERS.index(x[0])))


def date_text(value):
    d = dt.date.fromisoformat(value)
    return d.strftime("%b %-d, %Y")


def footer_text(rows):
    source = rows[-1]["source"]
    period = f"{date_text(rows[0]['date'])} to {date_text(rows[-1]['date'])}"
    if source == YAHOO:
        # Mark's standing rule: don't name Yahoo Finance in chart footers.
        return f"Total return with dividends reinvested · SPDR Select Sector ETFs and SPY · {period}"
    return f"Source: {SOURCE_TEXT[source]} · SPDR Select Sector ETFs and SPY · {period}"


def check_layout(fig, ax):
    from matplotlib.text import Text

    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    issues = []
    texts = [t for t in fig.findobj(lambda o: isinstance(o, Text))
             if t.get_visible() and t.get_text().strip()]
    boxes = []
    for t in texts:
        s = t.get_text()
        if t.get_fontsize() < 15:
            issues.append(f"Small font: {s}")
        if re.search(r"\+-|\+−|--|-\s*[−-]|NaN|nan$|inf%|-0\.0%|\+0\.0%", s):
            issues.append(f"Malformed label: {s}")
        if "thepowerfulhrv" in s.lower() or "roxom" in s.lower():
            issues.append(f"Unwanted branding: {s}")
        b = t.get_window_extent(renderer)
        if b.x0 < 0 or b.y0 < 0 or b.x1 > fig.bbox.width or b.y1 > fig.bbox.height:
            issues.append(f"Outside image: {s}")
        boxes.append((t, b))
    for i, (a, ba) in enumerate(boxes):
        for b, bb in boxes[i + 1:]:
            if ba.overlaps(bb):
                issues.append(f"Overlap: {a.get_text()!r} / {b.get_text()!r}")
    bar_boxes = [p.get_window_extent(renderer) for p in ax.patches if p.get_width() != 0]
    for a, ba in boxes:
        for bb in bar_boxes:
            if min(ba.x1, bb.x1) - max(ba.x0, bb.x0) > 1 and min(ba.y1, bb.y1) - max(ba.y0, bb.y0) > 1:
                issues.append(f"Text overlaps bar: {a.get_text()!r}")
    return issues


def _tick(v, _=None):
    if abs(v) < 1e-9:
        return "0%"
    sign = "-" if v < 0 else ""
    a = abs(v)
    text = f"{a:.0f}" if abs(a - round(a)) < 1e-9 else f"{a:g}"
    return f"{sign}{text}%"


def build_figure(rows):
    ranked = returns(rows)
    vals = [v for _, v in ranked]
    available = {f.name for f in font_manager.fontManager.ttflist}
    family = "Alegreya Sans" if "Alegreya Sans" in available else "DejaVu Sans"
    title_family = "Libre Baskerville" if "Libre Baskerville" in available else family

    with plt.rc_context({
        "font.family": family, "font.size": 17, "text.usetex": False,
        "text.parse_math": False, "text.color": INK,
    }):
        fig = plt.figure(figsize=(14.0, 11.6), dpi=120, facecolor=BG)
        try:
            fig.add_artist(Rectangle((0, 0.875), 1, 0.125, transform=fig.transFigure,
                                     facecolor=HEADER, edgecolor="none", zorder=0))
            fig.text(0.04, 0.936, TITLE, fontsize=36, color="white", va="center",
                     fontfamily=title_family, fontweight="normal")

            ax = fig.add_axes([0.325, 0.150, 0.635, 0.685], facecolor=BG)
            ys = list(range(len(ranked)))
            ax.barh(ys, vals, height=0.64, color=[color(t, v) for t, v in ranked], zorder=3)

            high = max(0.0, max(vals))
            low = min(0.0, min(vals))
            span = high - low
            if span == 0:
                high, span = 1.0, 1.0

            longest = max(len(pct(v)) for v in vals)
            ax_width_pt = 14.0 * 72 * 0.635
            # 18 pt bold digits are under about 0.72 em wide.
            label_fraction = min(0.30, (longest * 18 * 0.72 + 18) / ax_width_pt)
            right_pad = label_fraction if any(v >= 0 for v in vals) else 0.02
            left_pad = label_fraction if low < 0 else 0.0
            width = span / (1.0 - right_pad - left_pad)
            left = low - left_pad * width
            right = high + right_pad * width
            ax.set_xlim(left, right)
            ax.set_ylim(len(ranked) - 0.5, -0.5)

            # Left-aligned sector names, positioned in figure coordinates.
            from matplotlib.transforms import blended_transform_factory
            trans = blended_transform_factory(fig.transFigure, ax.transData)
            ax.set_yticks(ys)
            ax.set_yticklabels([])
            for y, (t, v) in zip(ys, ranked):
                ax.text(0.04, y, label(t), transform=trans, ha="left", va="center",
                        fontsize=18, color="#45515E" if t == "SPY" else INK,
                        fontweight="bold" if t == "SPY" else "normal", clip_on=False)
                negative = v < 0 and pct(v).startswith("-")
                anchor = v if (negative or v > 0) else 0.0
                if v < 0 and not negative:
                    anchor = 0.0
                ax.annotate(pct(v), xy=(anchor, y), xytext=(-8 if negative else 8, 0),
                            textcoords="offset points", ha="right" if negative else "left",
                            va="center", fontsize=18, fontweight="bold",
                            color="#45515E" if t == "SPY" else (LOSS if negative else INK),
                            zorder=5, annotation_clip=False, bbox={"facecolor": BG, "edgecolor": "none", "pad": 0.6})

            raw_step = (right - left) / 7
            magnitude = 10 ** math.floor(math.log10(raw_step))
            step = next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw_step)
            ticks = []
            k = math.ceil(left / step - 1e-9)
            while k * step <= right + 1e-9:
                ticks.append(k * step)
                k += 1
            ax.xaxis.set_major_locator(FixedLocator(ticks))
            ax.xaxis.set_major_formatter(FuncFormatter(_tick))
            ax.set_xlabel("Total return", fontsize=17, color="#45515E", labelpad=10)
            ax.tick_params(axis="both", labelsize=16, length=0, pad=9, colors="#45515E")
            for side in ax.spines.values():
                side.set_visible(False)
            ax.axvline(0, color=INK, linewidth=1.4, zorder=4)
            ax.grid(axis="x", color="#D5DEE5", linewidth=1, zorder=0)
            ax.set_axisbelow(True)

            fig.add_artist(plt.Line2D([0.04, 0.96], [0.063, 0.063], transform=fig.transFigure,
                                      color="#CBD5DE", linewidth=1))
            fig.text(0.04, 0.034, footer_text(rows), fontsize=15, color="#45515E", va="center")

            issues = check_layout(fig, ax)
            if issues:
                raise ValueError("Chart layout check failed: " + "; ".join(issues))
            return fig
        except Exception:
            plt.close(fig)
            raise


def render(out_png, rows):
    fig = build_figure(rows)
    try:
        os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
        fig.savefig(out_png, dpi=120, facecolor=BG)
    finally:
        plt.close(fig)


def run(repo, now=None):
    csv_path, png, thumb = _paths(repo)
    saved = read_rows(csv_path) if os.path.exists(csv_path) else None
    try:
        rows, errors = fetch_live(now)
        if saved and rows[-1]["date"] < saved[-1]["date"]:
            raise ValueError("live data ends before saved data")
        mode = f"live {rows[-1]['source']}"
        if errors:
            mode += " (" + "; ".join(errors) + ")"
        live = True
    except Exception as exc:
        if saved is None:
            raise
        rows = saved
        mode = f"canonical CSV ({exc})"
        live = False

    if live:
        # Render from the same precision that is saved, so later offline renders match.
        for r in rows:
            for t in TICKERS:
                r[t] = float(f"{r[t]:.6f}")

    render(png, rows)
    if live:
        save_rows(csv_path, rows)
    build_thumbnail(png, thumb)

    ranked = returns(rows)
    source = rows[-1]["source"]
    out = write_interactive_json(
        repo=repo, book=BOOK, gid=GID, n=1, chart_id=GID, title=TITLE, tab=TITLE,
        workbook="My Bot's Sheets", source=SOURCE_TEXT[source],
        categories=[label(t) for t, _ in ranked],
        y_title="Total return (%)", y_format="number",
        series_list=[{
            "name": "Trailing 12-month total return", "type": "bar", "axis": "left",
            "color": GAIN, "data": [round(v, 6) for _, v in ranked],
            "labels": True, "smooth": False, "step": False,
        }],
        chart_type="bar", y_min=None,
    )
    with open(out, encoding="utf-8") as f:
        doc = json.load(f)
    doc["horizontal"] = True
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    return {
        "key": f"{BOOK}/{GID}", "title": TITLE, "mode": mode,
        "latest": rows[-1]["date"],
        "val": f"{label(ranked[0][0])} {pct(ranked[0][1])}",
        "rows": len(rows),
    }


def run_all(repo):
    try:
        return [run(repo)]
    except Exception as exc:
        return [{"key": f"{BOOK}/{GID}", "error": f"{type(exc).__name__}: {exc}"}]


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1] if len(sys.argv) > 1 else REPO_ROOT), indent=2))
