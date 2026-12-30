"""Drop Yahoo Finance mentions from rendered chart source footers.

Mark, 2026-12-30: "if the source is yahoo finance please drop it".
- Yahoo Finance is the only source: drop the whole footer line (including any
  "Latest <date>: value" text), but keep non-source notes that share the line
  (legends, formulas, definitions, the @thepowerfulHRV credit).
- Other sources are cited too: remove only the Yahoo mention, keep the rest.
Applied centrally when a figure is saved (see install()), so refreshes keep it.
"""
from __future__ import annotations

import re

D = r"[^()]*?"  # inside a parenthetical

# (pattern, replacement). Applied in order to the text after "Source(s):".
# replacement None means: Yahoo is the only source -> drop the line, keep group "note" if any.
RULES: list[tuple[str, str | None]] = [
    # ---- mixed sources: remove only the Yahoo mention ----
    (r"^Yahoo Finance SI=F \(monthly avg of daily closes\), (?P<r>FRED .*)$", r"\g<r>"),
    (r"^Yahoo Finance \^SP500TR month-end, (?P<r>FRED .*)$", r"\g<r>"),
    (r"^Yahoo Finance GC=F, (?P<r>FRED .*)$", r"\g<r>"),
    (r"^(?P<r>FRED \(CBBTCUSD\)), Yahoo Finance \(GC=F\)(?P<t>, .*)$", r"\g<r>\g<t>"),
    (r"^(?P<r>FRED MSPUS \(Census\)), Yahoo Finance BTC-USD, GC=F(?P<t> .*)$", r"\g<r>, gold (GC=F)\g<t>"),
    (r"^(?P<r>mempool\.space / mempool\.emzy\.de Lightning statistics), Yahoo Finance \(BTC-USD\)(?P<t>, .*)$", r"\g<r>\g<t>"),
    (r"^Yahoo Finance \(SPCX\), (?P<r>SpaceX .*)$", r"\g<r>"),
    (r"^Yahoo Finance \(TSLA\), (?P<r>SEC XBRL .*)$", r"\g<r>"),
    (r"^(?P<r>Aswath Damodaran \(NYU Stern\), BLS CPI-U), Yahoo Finance BTC-USD$", r"\g<r>"),
    (r"^(?P<r>Robert Shiller \(Yale\)) \+ Yahoo Finance \^GSPC (?P<t>price-scaled .*)$", r"\g<r>, \g<t>"),
    (r"^Yahoo Finance BTC-USD & (?P<r>CoinMetrics historical .*)$", r"\g<r>"),
    (r"^(?P<r>IMF WEO 2025 GDP), Yahoo Finance NVDA & (?P<t>SEC 10-Q shares .*)$", r"\g<r>, NVDA price & \g<t>"),
    (r"^(?P<r>Tesla IR) & Yahoo Finance TSLA(?P<t> \(through .*)$", r"\g<r>\g<t>"),
    (r"^Yahoo Finance, (?P<r>SpaceX valuation, BTC circulating supply .*)$", r"\g<r>"),
    (r"^Yahoo Finance \((?:STRC|SATA)\), (?P<r>(?:Strategy|Strive) filings .*)$", r"\g<r>"),
    (r"^Yahoo Finance \(BTC-USD\), (?P<r>(?:Strive|Strategy) SEC 8-K filings .*)$", r"\g<r>"),
    (r"^(?P<r>Company SEC filings), Yahoo Finance BTC-USD \(\$[\d,]+\)(?P<t> .*)$", r"\g<r>\g<t>"),
    (r"^Yahoo Finance \(BTC-USD\) & (?P<r>Bitcoin issuance schedule)\..*$", r"\g<r>"),
    (r"^(?P<r>Farside Investors \(ETF net flows\)) & Yahoo Finance \(BTC-USD\)(?P<t>\. .*)$", r"\g<r>\g<t>"),
    (r"^Yahoo Finance \(BTC-USD through (?P<d>[^)]*)\); (?P<r>2014 canonical history)$", r"\g<r>, through \g<d>"),
    (r"^(?P<r>Farside Investors \(ETF flows\)), Yahoo Finance \(BTC-USD\), (?P<t>.*)$", r"\g<r>, \g<t>"),
    (r"^(?P<r>CoinGecko public treasuries, bitcointreasuries\.net groups), Yahoo Finance \(BTC-USD\)(?P<t>, .*)$", r"\g<r>\g<t>"),
    (r"^(?P<r>strategy\.com/debt, Strategy 10-Q) & Yahoo Finance MSTR \([^)]*\)(?P<t>; .*)$", r"\g<r>\g<t>"),
    (r"^Yahoo Finance \((?P<d>[A-Z][a-z]{2} \d+ 2026)\), (?P<r>2025 global vehicle sales via company reports)$", r"\g<r> (\g<d>)"),
    (r"^(?P<r>SEC 8-K/10-Q filings, btctop100\.json) & Yahoo Finance BTC-USD(?P<t> \(through [^)]*\))$", r"\g<r>\g<t>"),
    (r"^(?P<r>SEC 10-Q balance sheet debt) & Yahoo Finance market cap(?P<t> \([^)]*\))$", r"\g<r> and market cap\g<t>"),
    (r"^(?P<r>SEC/TSE/RNS filings, btctop100\.json) & Yahoo BTC-USD \(\$[\d,]+\)(?P<t>; .*)$", r"\g<r>\g<t>"),
    (r"^(?P<r>Strategy SEC 8-K filings, btctop100\.json \([^)]*\)) & Yahoo BTC-USD \(\$[\d,]+\)$", r"\g<r>"),
    (r"^(?P<r>Strategy SEC 8-K filings) & Yahoo Finance BTC-USD \(\$[\d,]+ on (?P<d>[^)]*)\)$", r"\g<r> (\g<d>)"),
    (r"^(?P<r>SpaceX 424B4 prospectus \(SEC\); analyst consensus avg): Yahoo Finance & Koyfin(?P<t>, .*)$", r"\g<r>: Koyfin\g<t>"),
    (r"^(?P<a>company SEC filings \(8-K/10-Q/10-K/6-K\), press releases & TDnet notices); BTC-USD month-end close \(Yahoo\)(?P<t>, through .*)$", r"\g<a>\g<t>"),
    (r"^Yahoo Finance \((?P<s>STRF, STRC, STRK, STRD)\) & (?P<r>FRED .*)$", r"\g<r>"),
    (r"^Yahoo Finance adjusted closes, (?P<t>trailing .*)$", r"Adjusted closes, \g<t>"),
    (r"^Yahoo Finance BTC-USD; (?P<r>Global M2 = .*)$", r"\g<r>"),
    (r"^(?P<r>company filings \(BTC held, shares outstanding\)), Yahoo Finance closes (?P<d>.+?), BTC \$[\d,]+$", r"\g<r>, closes \g<d>"),
    (r"^(?P<r>SEC EDGAR 13F-HR filings, .*?only)\s+·\s+Price: Yahoo Finance$", r"\g<r>"),
    (r"^(?P<r>Nasdaq\.com option chains & prices); market caps: Yahoo Finance \(MSTR: Strategy\.com\)(?P<t> .*)$", r"\g<r>; market caps: Strategy.com (MSTR)\g<t>"),
    (r"^Coinbase and Yahoo Finance\. Bitcoin over 90 calendar days;\nETFs(?P<t> .*)$", r"Coinbase. Bitcoin over 90 calendar days.\nETFs\g<t>"),
    (r"^Coinbase and Yahoo Finance\.(?P<t>\n?.*)$", r"Coinbase.\g<t>"),
    # ---- Yahoo only, with a non-source note to keep ----
    (r"^Yahoo Finance \(MSTR, split-adjusted\); (?P<note>red dots = Mark's buys \(\d+ buys\)), through .*$", None),
    (r"^Yahoo Finance daily closes, .*?; (?P<note>BYD = 1211\.HK\. Price return only\.)$", None),
    (r"^Yahoo Finance daily closes, .*?\. (?P<note>YTD = .*)$", None),
    (r"^Yahoo Finance BTC-USD Saturday weekly closes .*?\. (?P<note>Non-overlapping 13-week windows\.)$", None),
    (r"^Yahoo Finance \(BTC-USD\)\. (?P<note>Current range highlighted in orange \([^)]*\)\.)$", None),
    (r"^Yahoo Finance \(BTC-USD\)\. (?P<note>Trend = .*?)\. Latest .*$", None),
    (r"^Yahoo Finance \((?:BTC-USD|\^IXIC)\)\. (?P<note>\d{4} YTD through [^.]*\.) (?P<note2>@thepowerfulHRV)$", None),
    (r"^Yahoo Finance \(BTC-USD \$[\d,]+ on [^)]*\)\. (?P<note>@thepowerfulHRV)$", None),
    (r"^Yahoo Finance\. (?P<note>\d{4} YTD returns through [^.]*\.)$", None),
    (r"^Yahoo Finance \(BTC-USD\), (?P<note>90-day realized volatility), .*$", None),
    (r"^Yahoo Finance \([^)]*\), (?P<note>90-calendar-day correlation of daily returns), .*$", None),
    # ---- Yahoo only: drop the line ----
    (r"^Yahoo Finance\b.*$", None),
]
COMPILED = [(re.compile(p, re.S), r) for p, r in RULES]


def clean_source_text(text: str) -> tuple[str, bool]:
    """Return (new_text, matched). new_text == '' means drop the footer."""
    if not isinstance(text, str) or "yahoo" not in text.lower():
        return text, False
    m = re.match(r"^(\s*)(Sources?:\s*)(.*)$", text, re.S)
    if not m:
        return text, False
    lead, prefix, body = m.groups()
    for rx, rep in COMPILED:
        mm = rx.match(body)
        if not mm:
            continue
        if rep is None:
            notes = [v for k, v in mm.groupdict().items() if k.startswith("note") and v]
            return " ".join(n.strip() for n in notes), True
        rest = mm.expand(rep).strip()
        label = "Sources: " if prefix.strip().lower().startswith("sources") and re.search(r"\band\b", rest) else "Source: "
        return lead + label + rest, True
    return text, False


def clean_footer(text):
    """clean_source_text, tolerant of line wrapping inserted by layout helpers."""
    new, ok = clean_source_text(text)
    if ok or not isinstance(text, str) or "yahoo" not in text.lower():
        return new, ok
    flat = re.sub(r"\s*\n\s*", " ", text)
    if flat != text:
        new, ok = clean_source_text(flat)
    return new, ok


_INSTALLED = False
LOG = []


def _texts(fig):
    from matplotlib.text import Text
    return [t for t in fig.findobj(lambda o: isinstance(o, Text))]


def _process(fig):
    """Rewrite Yahoo source texts. Returns list of (text, old, new, bbox_before)."""
    import sys
    changed = []
    cands = [t for t in _texts(fig) if t.get_text() and "yahoo" in t.get_text().lower()
             and re.match(r"^\s*Sources?:", t.get_text())]
    if not cands:
        return changed
    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    for t in cands:
        old = t.get_text()
        new, ok = clean_footer(old)
        if not ok:
            LOG.append(("UNMATCHED", old))
            print("yahoo_source: unmatched footer: %r" % old, file=sys.stderr)
            continue
        if new == old:
            continue
        bb = t.get_window_extent(rend)
        changed.append((t, old, new, (bb.x0, bb.y0, bb.x1, bb.y1)))
        t.set_text(new)
        LOG.append(("CHANGED", old, new))
    return changed


def _trim(fig, fname, changed, dpi):
    """Crop empty bottom space when a removed footer sat below everything else."""
    import os
    removed = [c for c in changed if c[2] == ""]
    if not removed:
        return
    if not isinstance(fname, (str, os.PathLike)):
        return
    if not str(fname).lower().endswith(".png"):
        return
    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    H = fig.bbox.height
    for t, old, new, (x0, y0, x1, y1) in removed:
        if y1 > 0.16 * H:
            return
        for o in _texts(fig):
            if o is t or not o.get_visible() or not o.get_text().strip():
                continue
            ob = o.get_window_extent(rend)
            if ob.y0 < y1 and ob.y1 > y0 - 2:
                return  # something else shares the footer row (e.g. a legend)
    from PIL import Image, ImageChops
    with Image.open(fname) as saved:
        im = saved.copy()
        info = dict(saved.info)
    rgb = im.convert("RGB")
    bg = rgb.getpixel((2, rgb.height - 2))
    bbox = ImageChops.difference(rgb, Image.new("RGB", rgb.size, bg)).getbbox()
    if not bbox:
        return
    out_dpi = dpi if isinstance(dpi, (int, float)) else (info.get("dpi") or (fig.dpi,))[0]
    pad = int(round(0.25 * out_dpi))
    new_h = min(im.height, bbox[3] + pad)
    if new_h < im.height - 4:
        im.crop((0, 0, im.width, new_h)).save(fname, dpi=(out_dpi, out_dpi))


def install():
    """Patch matplotlib so every saved figure drops Yahoo Finance footer text."""
    global _INSTALLED
    if _INSTALLED:
        return
    _INSTALLED = True
    import sys
    import matplotlib.figure

    orig = matplotlib.figure.Figure.savefig

    def savefig(self, fname, *args, **kwargs):
        try:
            changed = _process(self)
        except Exception as exc:  # never break a render
            print("yahoo_source: skipped (%s)" % exc, file=sys.stderr)
            changed = []
        result = orig(self, fname, *args, **kwargs)
        if changed:
            try:
                _trim(self, fname, changed, kwargs.get("dpi"))
            except Exception as exc:
                print("yahoo_source: trim skipped (%s)" % exc, file=sys.stderr)
        return result

    savefig._yahoo_source = True
    matplotlib.figure.Figure.savefig = savefig
