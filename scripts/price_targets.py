#!/usr/bin/env python3
"""Build Chartmaker's Price targets snapshot. Runs where the sheet can be read, not on Render.

Render has no Google credentials. The Price targets tab reads static/price_targets.json only.

Sheet: "DCF price target summary"
  https://docs.google.com/spreadsheets/d/10rRnxxpVrv5A2kUWrxiGSysG--S_wJmmBvckjtprnj0
  tab Sheet1, range A1:Q30. Cells are formatted text ($ and %), which this script parses.
  A blank Street consensus, analyst count, consensus-vs-price, or base-vs-consensus
  is stored as null (IPO-day names such as AGLT). Base and price are still required.
  Column Q, header "Paper weight %", is optional. It is stored as paperWeight, a signed
  percent of NAV (10 = 10% long, -5 = 5% short). A missing column or a blank cell is 0.

Usage:
  python3 scripts/price_targets.py                 # link CSV export (401 if the sheet is private)
  python3 scripts/price_targets.py --csv file.csv  # Sheet1 export saved locally
  python3 scripts/price_targets.py --seed          # email-image figures, when the sheet cannot be read
  python3 scripts/price_targets.py --self-test

The scenario row "SPCX – Elon case (scenario)" is skipped. why is not a sheet column:
existing why text in the JSON is kept, and a ticker with none yet gets the short line in WHY.
subtitleNote, ptChangeNote, and ratingNote already in the JSON are kept too.

baseChangedAt is YYYY-MM-DD, parsed from the last "at Mon D, YYYY" in the
previous-update detail (the new base's date when the cell names both). The table
shows a dollar change beside Steve's Base only when that date is within the last
7 days. A brand-new ticker (previous base $0) keeps the date and the table shows
the price only.
"""
import argparse, csv, io, json, os, re, sys, datetime, urllib.request, urllib.error

SHEET_ID = "10rRnxxpVrv5A2kUWrxiGSysG--S_wJmmBvckjtprnj0"
SHEET_NAME = "DCF price target summary"
RANGE = "A1:Q30"
TAB = "Sheet1"
EXPORTS = [
    f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid=0",
    f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet={TAB}&range={RANGE}",
]
WHY = {
    "MSTR": "Bets priced in; at fair value",
    "META": "Bets priced in; near fair value",
    "MU": "HBM upside mostly priced in",
    "NVDA": "Just inside HOLD band",
    "SPCX": "Even with AI bets, price high",
    "ASTS": "Needs full constellation",
    "CRWV": "Debt still exceeds core EV",
    "RKLB": "Far above bet-adjusted value",
    "TSLA": "Far above bet-adjusted value",
    "AGLT": "IPO day; no street coverage",
}
DEFAULTS = {
    "title": "Steve's DCF Base Case vs Street Consensus vs Price",
    "subtitleNote": "Base now includes probability-weighted future bets",
    "ptChangeNote": "Steve's Base includes the dollar change versus the previous update when that change is within the last 7 days (green up, red down). A new ticker shows the price only.",
    "ratingNote": "Rating: BUY > +15% upside to Base, SELL < -15%, otherwise HOLD. Not investment advice.",
}
NOTE = (
    "Offline snapshot. Render does not call Google. Regenerate with scripts/price_targets.py. "
    "Dollar fields are numbers. Percent fields are fractions (0.051 = 5.1%). "
    "why is editable copy and is kept when the snapshot is regenerated. "
    "baseChangedAt is YYYY-MM-DD, the date the base last changed. "
    "The SPCX Elon-case scenario row is omitted."
)

def parse_money(s):
    """'$1,561.00', '-$1.79', '+$54.31', '' -> float or None."""
    if s is None: return None
    t = str(s).strip()
    if t == "" or t.lower() in ("—", "-", "n/a", "na"): return None
    neg = t.startswith("(") and t.endswith(")")
    t = t.replace("$", "").replace(",", "").replace(" ", "").strip("()")
    if t.startswith("+"): t = t[1:]
    if t.startswith("-"):
        neg = True; t = t[1:]
    if t == "": return None
    v = float(t)
    return -v if neg else v

def parse_pct(s):
    """'-19.4%' or '55.9%' -> fraction. Blank -> None."""
    if s is None: return None
    t = str(s).strip().replace(",", "").replace(" ", "")
    if t == "" or t.lower() in ("—", "-", "n/a", "na"): return None
    if t.endswith("%"): t = t[:-1]
    return float(t) / 100.0

def parse_change(s):
    """'+$54.31 (+73.3%)' or '+$23.40 (from $0)' -> (dollars, fraction or None, from_zero)."""
    raw = str(s or "").strip()
    from_zero = bool(re.search(r"from\s+\$0(?:\.0+)?\b", raw, re.I))
    md = re.search(r"[+-]?\$[\d,]+(?:\.\d+)?", raw)
    dollars = parse_money(md.group(0)) if md else None
    mp = re.search(r"([+-]?\d+(?:\.\d+)?)\s*%", raw)
    pct = float(mp.group(1)) / 100.0 if mp else None
    return dollars, pct, from_zero

def parse_prev(detail):
    m = re.search(r"Prev(?:ious)? Base\s+\$([0-9,]+(?:\.\d+)?)", str(detail or ""), re.I)
    return parse_money(m.group(1)) if m else None

_MONTHS = {}
for _i, _name in enumerate(
    ["January", "February", "March", "April", "May", "June",
     "July", "August", "September", "October", "November", "December"], 1):
    _MONTHS[_name.lower()] = _i
    _MONTHS[_name[:3].lower()] = _i

def parse_change_date(detail):
    """Last 'at Month D, YYYY' in the previous-update detail -> 'YYYY-MM-DD'.

    'Prev Base $153.35 at Oct 22, 2026 -> $149.42 at Oct 30, 2026' names the
    previous base first and the new base second, so the last dated phrase is
    the change. A later 'unchanged in Oct 23 scan' has no year and is ignored.
    One dated phrase is unchanged. None if no dated phrase is present.
    """
    found = re.findall(r"\bat\s+([A-Za-z]{3,9})\s+(\d{1,2}),\s+(\d{4})", str(detail or ""))
    if not found: return None
    name, day, year = found[-1]
    mon = _MONTHS.get(name.lower())
    if not mon: return None
    try: return datetime.date(int(year), mon, int(day)).isoformat()
    except ValueError: return None

def dollar_change(chg, base, prev, pct):
    """Dollar move vs the previous base.

    The sheet's change cell is often '+$8.55 (+5.9%)'. Prefer that dollar figure.
    If the cell is only a percent, use base - previous, then previous * percent.
    """
    if chg is not None: return q2(chg)
    if base is not None and prev is not None: return q2(base - prev)
    if prev not in (None, 0) and pct is not None: return q2(prev * pct)
    return None

def parse_int(s):
    t = str(s or "").strip().replace(",", "")
    if not t: return None
    return int(float(t))

def parse_rating(s):
    t = str(s or "").strip().upper()
    for k in ("BUY", "HOLD", "SELL"):
        if t.startswith(k): return k
    return t or None

def is_scenario(ticker):
    t = str(ticker or "").lower().replace("–", "-").replace("—", "-").replace("−", "-")
    return "elon case" in t

def weight_column(headers):
    """Index of an optional 'Paper weight %' column, or None when the sheet has no such header."""
    for i, header in enumerate(headers or []):
        name = " ".join(str(header or "").strip().lower().replace("%", " ").split())
        if "paper" in name and "weight" in name:
            return i
    return None

def parse_paper_weight(s):
    """'10', '10%', '-5%', '+10.5 %', blank -> signed percent. Blank is 0. Not a fraction."""
    if s is None:
        return 0.0
    t = str(s).strip()
    if t == "" or t.lower() in ("—", "–", "-", "n/a", "na"):
        return 0.0
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()").replace("%", "").replace(",", "").replace(" ", "")
    if t == "" or t in ("+", "-"):
        return 0.0
    if t.startswith("+"):
        t = t[1:]
    v = float(t)
    if neg:
        v = -abs(v)
    return float(f"{v:.4f}")

def headers_ok(headers):
    h = [str(x or "").strip().lower() for x in headers]
    if len(h) < 16: return False
    return all((
        h[0] == "ticker",
        "base" in h[1],
        h[2].startswith("bear"),
        h[3].startswith("bull"),
        "rating" in h[4],
        "consensus" in h[5] and "vs" not in h[5],
        "analyst" in h[6],
        "source" in h[7] or "date" in h[7],
        h[8] == "price" or h[8].startswith("current price"),
        "as-of" in h[9] or "as of" in h[9],
        "base vs price" in h[10],
        "consensus vs price" in h[11],
        "base vs consensus" in h[12],
        h[13].startswith("note"),
        "change" in h[14],
        "previous" in h[15],
    ))

def q2(v):
    return None if v is None else float(f"{v:.2f}")

def q6(v):
    return None if v is None else float(f"{v:.6f}")

def consensus_label(sources):
    labs = []
    for s in sources:
        s = " ".join(str(s or "").split())
        if not s: continue
        if "stockanalysis" in s.lower(): name = "StockAnalysis"
        else: name = s.split(",")[0].split("(")[0].strip() or "consensus"
        m = re.search(r"fetched\s+([A-Z][a-z]{2,8}\s+\d{1,2})", s)
        lab = f"mean analyst target ({name}{', ' + m.group(1) if m else ''})"
        if lab not in labs: labs.append(lab)
    return " · ".join(labs) if labs else "mean analyst target"

def clean_price_asof(value):
    text = " ".join(str(value or "").split())
    if not re.search(r"yahoo", text, re.I):
        return text

    def paren(m):
        inner = m.group(1)
        if not re.search(r"yahoo", inner, re.I):
            return m.group(0)
        rest = re.sub(r"\s*/\s*Yahoo(?: Finance)?|Yahoo(?: Finance)?\s*/\s*", "", inner, flags=re.I)
        rest = re.sub(r"Yahoo(?: Finance)?", "", rest, flags=re.I)
        rest = re.sub(r"^\s*[,;]\s*|\s*[,;]\s*$", "", rest).strip()
        rest = re.sub(r"\s*([,;])\s*[,;]\s*", r"\1 ", rest)
        return (" (" + rest + ")") if rest else ""

    text = re.sub(r"\s*\(([^()]*)\)", paren, text)
    if re.search(r"yahoo", text, re.I):
        parts = [p.strip() for p in re.split(r"\s*[;,]\s*", text)]
        text = ", ".join(p for p in parts if not re.search(r"yahoo", p, re.I))
    return text.strip()


def price_label(asofs):
    labs = []
    for s in asofs:
        raw = " ".join(str(s or "").split())
        m = re.search(r"([A-Z][a-z]{2,8}\s+\d{1,2},\s+\d{4})\s+close", raw)
        lab = (m.group(1) + " close") if m else raw
        if lab and lab not in labs: labs.append(lab)
    return labs[0] if len(labs) == 1 else "; ".join(labs)

def parse_csv(text):
    """Return (rows, skipped_tickers). rows are in sheet order, scenario row removed."""
    rows_in = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    if not rows_in: sys.exit("CSV is empty")
    headers, body = rows_in[0], rows_in[1:]
    if not headers_ok(headers):
        sys.exit("CSV header is not Sheet1 A:P of the DCF price target summary (got: " + " | ".join(headers) + ")")
    weight_at = weight_column(headers)
    out, skipped = [], []
    for i, raw in enumerate(body, start=2):
        if not any(str(c).strip() for c in raw): continue
        raw = list(raw) + [""] * (16 - len(raw))
        ticker = str(raw[0] or "").strip()
        if not ticker: continue
        if is_scenario(ticker):
            skipped.append(ticker); continue
        base, price = parse_money(raw[1]), parse_money(raw[8])
        consensus = parse_money(raw[5])
        if base is None or price is None:
            sys.exit(f"row {i} {ticker}: base and price are required")
        chg, chg_pct, from_zero = parse_change(raw[14])
        prev = parse_prev(raw[15])
        if prev is None and from_zero: prev = 0.0
        detail = " ".join(str(raw[15] or "").split())
        rating = parse_rating(raw[4])
        if rating not in ("BUY", "HOLD", "SELL"):
            sys.exit(f"row {i} {ticker}: rating must be BUY, HOLD, or SELL (got {raw[4]!r})")
        if weight_at is None:
            paper_weight = 0.0
        else:
            cell = raw[weight_at] if weight_at < len(raw) else ""
            try:
                paper_weight = parse_paper_weight(cell)
            except ValueError:
                sys.exit(f"row {i} {ticker}: Paper weight % must be a number or blank (got {cell!r})")
        out.append({
            "ticker": ticker,
            "base": q2(base),
            "bear": q2(parse_money(raw[2])),
            "bull": q2(parse_money(raw[3])),
            "rating": rating,
            "consensus": q2(consensus),
            "analysts": parse_int(raw[6]),
            "consensusSource": " ".join(str(raw[7] or "").split()),
            "price": q2(price),
            "priceAsOf": clean_price_asof(raw[9]),
            "baseVsPrice": q6(parse_pct(raw[10])),
            "consensusVsPrice": q6(parse_pct(raw[11])),
            "baseVsConsensus": q6(parse_pct(raw[12])),
            "notes": " ".join(str(raw[13] or "").split()),
            "baseChange": dollar_change(chg, base, prev, chg_pct),
            "baseChangePct": q6(chg_pct),
            "baseChangedAt": parse_change_date(detail),
            "fromZero": bool(from_zero or prev == 0),
            "previousBase": q2(prev),
            "previousDetail": detail,
            "paperWeight": paper_weight,
        })
    seen = set()
    for r in out:
        if r["ticker"] in seen: sys.exit("duplicate ticker " + r["ticker"])
        seen.add(r["ticker"])
    if not out: sys.exit("no ticker rows after skipping the scenario row")
    return out, skipped

def apply_why(rows, old_rows):
    kept = {}
    for r in old_rows or []:
        t, w = str(r.get("ticker") or "").strip(), str(r.get("why") or "").strip()
        if t and w: kept[t] = w
    missing = []
    for r in rows:
        if r["ticker"] in kept: r["why"] = kept[r["ticker"]]
        elif r["ticker"] in WHY: r["why"] = WHY[r["ticker"]]
        else:
            r["why"] = ""; missing.append(r["ticker"])
    return missing

def editorial(old):
    out = {}
    for k, v in DEFAULTS.items():
        prev = old.get(k) if isinstance(old, dict) else None
        out[k] = prev.strip() if isinstance(prev, str) and prev.strip() else v
    return out

def build_doc(rows, old, seeded=False):
    rows = [dict(r, priceAsOf=clean_price_asof(r.get("priceAsOf"))) if re.search(r"yahoo", str(r.get("priceAsOf") or ""), re.I) else r for r in rows]
    ed = editorial(old if isinstance(old, dict) else {})
    missing = apply_why(rows, (old or {}).get("rows") if isinstance(old, dict) else None)
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    doc = {
        "generated": now,
        "seeded": bool(seeded),
        "title": ed["title"],
        "subtitleNote": ed["subtitleNote"],
        "ptChangeNote": ed["ptChangeNote"],
        "ratingNote": ed["ratingNote"],
        "ratingRule": {"buyAbove": 0.15, "sellBelow": -0.15},
        "consensusLabel": consensus_label([r.get("consensusSource") for r in rows]),
        "priceLabel": price_label([r.get("priceAsOf") for r in rows]),
        "source": {
            "name": SHEET_NAME,
            "spreadsheetId": SHEET_ID,
            "sheet": TAB,
            "range": RANGE,
            "url": f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit",
        },
        "note": NOTE,
        "rows": rows,
    }
    if seeded:
        doc["consensusLabel"] = "mean analyst target (StockAnalysis, Oct 21)"
        doc["priceLabel"] = "Oct 21, 2026 close"
        doc["note"] = NOTE + " This file was seeded from the Oct 21 email table because the sheet could not be read."
    return doc, missing

def seed_rows():
    """Figures from the Oct 21 email table. PT change percents are the email's, not a later sheet scan."""
    raw = [
        ("MSTR", 153.35, 0.051, False, 239.27, 153.48, -0.001, 0.559, "HOLD"),
        ("META", 687.36, 0.085, False, 814.51, 697.52, -0.015, 0.168, "HOLD"),
        ("MU", 860.87, 0.021, False, 1561.00, 913.67, -0.058, 0.708, "HOLD"),
        ("NVDA", 189.36, 0.042, False, 328.72, 221.97, -0.147, 0.481, "HOLD"),
        ("SPCX", 128.42, 0.733, False, 222.71, 159.31, -0.194, 0.398, "SELL"),
        ("ASTS", 24.98, 2.304, False, 74.28, 40.90, -0.389, 0.816, "SELL"),
        ("CRWV", 23.40, None, True, 140.58, 61.82, -0.621, 1.274, "SELL"),
        ("RKLB", 15.47, 0.269, False, 102.26, 53.67, -0.712, 0.905, "SELL"),
        ("TSLA", 67.89, 1.493, False, 397.83, 386.47, -0.824, 0.029, "SELL"),
    ]
    rows = []
    for t, base, pct, zero, cons, px, bup, sup, rating in raw:
        prev = 0.0 if zero else q2(base / (1 + pct))
        detail = "Seeded from the Oct 21 email table. Change at Oct 21, 2026."
        rows.append({
            "ticker": t, "base": q2(base), "bear": None, "bull": None, "rating": rating,
            "consensus": q2(cons), "analysts": None,
            "consensusSource": "StockAnalysis (S&P Global), fetched Oct 21, 2026",
            "price": q2(px), "priceAsOf": "Oct 21, 2026 close, 4:00 PM ET",
            "baseVsPrice": q6(bup), "consensusVsPrice": q6(sup), "baseVsConsensus": None,
            "notes": "", "baseChange": q2(base if zero else base - prev),
            "baseChangePct": None if zero else q6(pct), "baseChangedAt": parse_change_date(detail),
            "fromZero": zero,
            "previousBase": q2(prev), "previousDetail": detail,
            "paperWeight": 0.0,
        })
    return rows

def fetch_csv():
    last = "no response"
    for url in EXPORTS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Chartmaker price-targets"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
                ctype = (r.headers.get("Content-Type") or "").lower()
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code} for {url}"; continue
        except Exception as e:
            last = f"{type(e).__name__}: {e}"; continue
        head = data[:400].lstrip().lower()
        if "text/html" in ctype or head.startswith(b"<") or b"<html" in head:
            last = "export returned HTML, not CSV (sheet is probably private)"
            continue
        text = data.decode("utf-8-sig")
        if not text.splitlines() or "ticker" not in text.splitlines()[0].lower():
            last = "export did not start with a Ticker header"; continue
        return text
    sys.exit(
        "Could not read the Google Sheet (" + last + "). The workbook is not public.\n"
        "Export Sheet1 as CSV and run: python3 scripts/price_targets.py --csv file.csv\n"
        "Or write the email-image seed: python3 scripts/price_targets.py --seed"
    )

def load_old(path):
    try: return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError): return {}

def write_doc(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)

def dest_for(repo):
    return os.path.join(repo, "static", "price_targets.json")

def self_test():
    sample = """Ticker,My Base value/share,Bear,Bull,Rating (Base vs price),Street consensus PT (mean),# analysts,Consensus source / date,Current price,Price as-of (ET),Base vs price %,Consensus vs price %,Base vs consensus %,Notes,Base change vs previous update,Previous update detail
MSTR,"$1,153.35",$89.76,$266.37,HOLD,"$1,239.27",16,"StockAnalysis (S&P Global), fetched Oct 21, 2026",$153.48,"Oct 21, 2026 close, 4:00 PM ET (Yahoo Finance)",-0.1%,55.9%,-35.9%,note,+$8.55 (+5.9%),"Prev Base $144.80 -> $153.35 at Oct 22, 2026"
SPCX – Elon case (scenario),$272.08,,,BUY (scenario),$222.71,38,"StockAnalysis (S&P Global), fetched Oct 21, 2026",$159.31,"Oct 21, 2026 close, 4:00 PM ET (Yahoo Finance)",70.8%,39.8%,22.2%,scenario,$0.00 (no change),"Scenario value unchanged"
CRWV,$23.40,$0.00,$163.77,SELL,$140.58,41,"StockAnalysis (S&P Global), fetched Oct 21, 2026",$61.82,"Oct 21, 2026 close, 4:00 PM ET (Yahoo Finance)",-62.1%,127.4%,-83.4%,floors at $0,+$23.40 (from $0),"Prev Base $0.00 -> $23.40 at Oct 22, 2026"
SPCX,$128.42,-$1.79,$291.02,SELL,$222.71,38,"StockAnalysis (S&P Global), fetched Oct 21, 2026",$159.31,"Oct 21, 2026 close, 4:00 PM ET (Yahoo Finance)",-19.4%,39.8%,-42.3%,v3,+$54.31 (+73.3%),"Prev Base $74.11 -> $128.42 at Oct 22, 2026"
"""
    # MSTR base in this fixture is $1,153.35 so the comma parser is on the path. Real sheet base is $153.35.
    rows, skipped = parse_csv(sample)
    assert skipped and "elon case" in skipped[0].lower(), skipped
    assert [r["ticker"] for r in rows] == ["MSTR", "CRWV", "SPCX"], rows
    m, c, s = rows
    assert m["base"] == 1153.35 and m["consensus"] == 1239.27, m
    assert m["baseChange"] == 8.55 and abs(m["baseChangePct"] - 0.059) < 1e-9, m
    assert m["baseChangedAt"] == "2026-10-22", m
    assert m["previousBase"] == 144.80 and m["fromZero"] is False, m
    assert m["bear"] == 89.76 and m["rating"] == "HOLD" and m["analysts"] == 16, m
    assert c["fromZero"] is True and c["previousBase"] == 0 and c["baseChangePct"] is None, c
    assert c["baseChange"] == 23.40 and c["base"] == 23.40 and c["baseChangedAt"] == "2026-10-22", c
    assert s["bear"] == -1.79 and abs(s["baseVsPrice"] + 0.194) < 1e-9 and s["baseChangedAt"] == "2026-10-22", s
    assert parse_change_date("Prev Base $144.80 -> $153.35 at Oct 22, 2026 future-bets update; unchanged in Oct 23 scan") == "2026-10-22"
    assert parse_change_date("Prev Base $153.35 at Oct 22, 2026 future-bets update -> $149.42 at Oct 30, 2026 Q3 earnings refresh") == "2026-10-30"
    assert parse_change_date("Prev Base $15.47 at Oct 22, 2026 -> $21.02 at Nov 2, 2026 v3 rebuild; unchanged in Nov 4 scan") == "2026-11-02"
    assert parse_change_date("at October 22, 2026") == "2026-10-22"
    assert parse_change_date("at Feb 31, 2026") is None and parse_change_date("no date") is None
    assert dollar_change(None, 153.35, 144.80, 0.059) == 8.55
    assert dollar_change(8.55, 1153.35, 144.80, 0.059) == 8.55
    assert dollar_change(None, None, 144.80, 0.059) == 8.54
    assert "Elon" not in "".join(r["ticker"] for r in rows)
    doc, missing = build_doc(rows, {"rows": [{"ticker": "MSTR", "why": "custom why"}], "ptChangeNote": "kept note"})
    assert doc["rows"][0]["why"] == "custom why", doc["rows"][0]
    assert doc["rows"][1]["why"] == WHY["CRWV"]
    assert doc["ptChangeNote"] == "kept note", doc["ptChangeNote"]
    assert missing == [], missing
    assert doc["priceLabel"] == "Oct 21, 2026 close", doc["priceLabel"]
    assert doc["consensusLabel"] == "mean analyst target (StockAnalysis, Oct 21)", doc["consensusLabel"]
    seeded, _ = build_doc(seed_rows(), {}, seeded=True)
    assert len(seeded["rows"]) == 9
    assert all(r["why"] for r in seeded["rows"])
    assert seeded["rows"][6]["ticker"] == "CRWV" and seeded["rows"][6]["fromZero"] is True
    assert all(r["baseChangedAt"] == "2026-10-21" for r in seeded["rows"])
    pct_csv = sample.splitlines()[0] + "\n" + (
        'MSTR,"$153.35",$89.76,$266.37,HOLD,$239.27,16,"StockAnalysis (S&P Global), fetched Oct 21, 2026",'
        '$153.48,"Oct 21, 2026 close, 4:00 PM ET (Yahoo Finance)",-0.1%,55.9%,-35.9%,note,+5.9%,'
        '"Prev Base $144.80 -> $153.35 at Oct 22, 2026"\n'
    )
    pct_rows, _ = parse_csv(pct_csv)
    assert pct_rows[0]["baseChange"] == 8.55 and pct_rows[0]["baseChangedAt"] == "2026-10-22", pct_rows[0]
    assert abs(pct_rows[0]["baseChangePct"] - 0.059) < 1e-9
    assert not any(is_scenario(r["ticker"]) for r in seeded["rows"])
    ipo = sample.splitlines()[0] + "\n" + (
        'AGLT,$10.11,$1.48,$37.07,HOLD,,,,$9.40,"Nov 5, 2026 ~10:01 AM ET (Yahoo Finance, IPO day)",7.6%,,,IPO day,new,'
        '"New model added Nov 5, 2026 (v1)"\n'
    )
    ipo_rows, ipo_skipped = parse_csv(ipo)
    assert ipo_skipped == [], ipo_skipped
    a = ipo_rows[0]
    assert a["ticker"] == "AGLT" and a["base"] == 10.11 and a["bear"] == 1.48 and a["bull"] == 37.07, a
    assert a["price"] == 9.40 and a["rating"] == "HOLD", a
    assert a["consensus"] is None and a["analysts"] is None, a
    assert a["consensusVsPrice"] is None and a["baseVsConsensus"] is None, a
    assert abs(a["baseVsPrice"] - 0.076) < 1e-9, a
    assert a["consensusSource"] == "" and a["baseChange"] is None and a["previousBase"] is None, a
    ipo_doc, ipo_missing = build_doc(ipo_rows, {})
    assert ipo_doc["rows"][0]["why"] == WHY["AGLT"] and ipo_missing == [], ipo_doc["rows"][0]
    assert all(r["paperWeight"] == 0 for r in rows), rows
    weighted = sample.splitlines()[0] + ",Paper weight %\n" + "\n".join(
        line + extra for line, extra in zip(sample.splitlines()[1:], [",10%", ",0", ",-5", ",\"\""])
    ) + "\n"
    wrows, _ = parse_csv(weighted)
    # Elon-case row is skipped, so the weights that remain are MSTR 10%, CRWV -5%, SPCX blank.
    assert [r["paperWeight"] for r in wrows] == [10.0, -5.0, 0.0], wrows
    assert parse_paper_weight("  +10.5 % ") == 10.5
    assert parse_paper_weight("") == 0 and parse_paper_weight(None) == 0 and parse_paper_weight("—") == 0
    assert weight_column(["Ticker", "Paper weight %"]) == 1
    assert weight_column(["Ticker", "Rating"]) is None
    try:
        parse_csv(sample.splitlines()[0] + ",Paper weight %\n" + sample.splitlines()[1] + ",nope\n")
        raise AssertionError("bad paper weight should exit")
    except SystemExit as e:
        assert "Paper weight" in str(e), e
    assert RANGE == "A1:Q30" and all("A1:P11" not in u for u in EXPORTS)
    try:
        parse_csv(sample.splitlines()[0] + "\n" + 'NOPE,,$1,$2,HOLD,$3,1,src,$9,asof,1%,2%,3%,n,new,detail\n')
        raise AssertionError("blank base should exit")
    except SystemExit as e:
        assert "base and price" in str(e), e
    print("self-test ok")

def main():
    ap = argparse.ArgumentParser(description="Build static/price_targets.json")
    ap.add_argument("--csv", help=f"Sheet1 CSV export ({RANGE}). Used instead of the network export.")
    ap.add_argument("--seed", action="store_true", help="Write the email-image seed (no sheet).")
    ap.add_argument("--repo", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        self_test(); return
    if a.csv and a.seed: sys.exit("pass only one of --csv and --seed")
    path = dest_for(a.repo)
    old = load_old(path)
    if a.seed:
        rows, skipped, seeded = seed_rows(), [], True
    else:
        text = open(a.csv, encoding="utf-8-sig").read() if a.csv else fetch_csv()
        rows, skipped = parse_csv(text)
        seeded = False
    doc, missing = build_doc(rows, old, seeded=seeded)
    write_doc(path, doc)
    try:
        import briefing
        briefing.archive_price_targets(a.repo, doc)
    except Exception as exc:
        print("warning: price target history not updated:", exc)
    print(f"wrote {path} ({len(rows)} tickers, seeded={seeded})")
    if skipped: print("skipped:", "; ".join(skipped))
    if missing: print("no why text for:", ", ".join(missing))
    for r in rows:
        chg = "new" if r["fromZero"] else ("" if r["baseChange"] is None else f"{r['baseChange']:+.2f}")
        when = r.get("baseChangedAt") or "undated"
        print(f"  {r['ticker']:5} base {r['base']:10.2f}  {chg:>8}  {when}  px {r['price']:10.2f}  {r['rating']:4}  {r['why']}")

if __name__ == "__main__":
    main()
