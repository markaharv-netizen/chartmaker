"""Remove Yahoo Finance attribution from interactive chart data."""
from __future__ import annotations

import importlib.util
import os
import re
import sys

_FOOTER = None


def _footer_module():
    global _FOOTER
    if "native_charts.yahoo_source" in sys.modules:
        return sys.modules["native_charts.yahoo_source"]
    if _FOOTER is None:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(root, "native_charts", "yahoo_source.py")
        # Load without importing the native_charts package (no matplotlib needed on the server).
        spec = importlib.util.spec_from_file_location("_chartmaker_yahoo_source", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _FOOTER = mod
    return _FOOTER


_RULES = [
    (r"^Yahoo Finance (?:SI=F|GC=F|\^SP500TR), (?P<r>FRED .*)$", r"\g<r>"),
    (r"^Yahoo Finance TSLA, (?P<r>SEC XBRL .*)$", r"\g<r>"),
    (r"^Yahoo Finance SPCX, (?P<r>SpaceX SEC filings .*)$", r"\g<r>"),
    (r"^Yahoo Finance adjusted closes, (?P<r>FRED .*)$", r"\g<r>"),
    (r"^Yahoo Finance MSTR; (?P<r>Mark's buy list.*)$", r"\g<r>"),
    (r"^Yahoo Finance \(BTC-USD\) & (?P<r>Power Law formula|Bitcoin issuance schedule)$", r"\g<r>"),
    (r"^(?P<r>FRED MSPUS), Yahoo Finance BTC-USD, GC=F$", r"\g<r>, gold (GC=F)"),
    (r"^(?P<a>Farside Investors), Yahoo Finance BTC-USD, (?P<b>.+)$", r"\g<a>, \g<b>"),
    (r"^(?P<r>FRED CBBTCUSD), Yahoo Finance GC=F (?P<t>.*)$", r"\g<r>, \g<t>"),
    (r"^(?P<r>.+?), Yahoo Finance(?: BTC-USD)?$", r"\g<r>"),
    (r"^(?P<r>.+?) \+ Yahoo(?: Finance)?(?: BTC-USD| market caps)?$", r"\g<r>"),
    (r"^Yahoo Finance(?: .*)?$", None),
]
_COMPILED = [(re.compile(p, re.S), r) for p, r in _RULES]

# Yahoo-only data followed by a separate source or a methodology note.
_M2 = "12-country Global M2 in USD"


def clean_interactive_source(source):
    if not isinstance(source, str) or "yahoo" not in source.lower():
        return source

    m = re.match(r"^\s*(Sources?:\s*)(.*)$", source, re.S)
    prefix, body = (m.group(1), m.group(2)) if m else ("", source)

    fm = _footer_module()
    # Prefer existing detailed footer rules for shared source wording.
    text = "Source: " + body
    for rx, rep in fm.COMPILED[:-1]:
        mm = rx.match(body)
        if mm:
            new, ok = fm.clean_footer(text)
            if ok:
                if not new:
                    return ""
                rest = re.sub(r"^Sources?:\s*", "", new)
                if "yahoo" not in rest.lower():
                    # Notes retained by the image renderer without a Source prefix
                    # are still retained as attribution-free notes here only if mixed.
                    if rep is None:
                        return ""
                    return prefix + rest

    parts = [p.strip() for p in body.split(" · ")]
    first = parts[0]
    for rx, rep in _COMPILED:
        mm = rx.match(first)
        if not mm:
            continue
        if rep is None:
            tail = parts[1:]
            other = [p for p in tail if p == _M2]
            if other:
                return prefix + " · ".join(p for p in tail if "yahoo" not in p.lower())
            # Any future separate source after Yahoo should not be silently dropped.
            other = [p for p in tail if p != "native Python pipeline"
                     and not p.startswith("Updated ")
                     and not p.startswith("90-calendar-day correlation")
                     and "yahoo" not in p.lower()]
            if other:
                return prefix + " · ".join(p for p in tail if "yahoo" not in p.lower())
            return ""
        rest = mm.expand(rep).strip()
        out = " · ".join([rest] + parts[1:])
        if "yahoo" in out.lower():
            break
        return prefix + out

    # Fallback for new or unrecognized wording: never publish Yahoo attribution.
    print("interactive_sources: unrecognized Yahoo source: %r" % source, file=sys.stderr)
    remaining = []
    for part in re.split(r"\s*;\s*|\s+·\s+", body):
        if "yahoo" not in part.lower():
            remaining.append(part)
            continue
        pieces = re.split(r"\s*,\s*|\s+(?:&|\+|and)\s+", part)
        # If any piece itself mixes parentheses, preserve only pieces without Yahoo.
        kept = [p.strip() for p in pieces if p.strip() and "yahoo" not in p.lower()]
        if kept:
            remaining.append(", ".join(kept))
    remaining = [p for p in remaining if p]
    if not any(p != "native Python pipeline" for p in remaining):
        return ""
    return prefix + " · ".join(remaining)
