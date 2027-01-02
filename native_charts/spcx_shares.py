"""SpaceX quarter-end shares outstanding from SEC filings, for bot3/1921102868."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import xml.etree.ElementTree as ET
from typing import Dict, Iterable, Optional

from native_charts.live_fetchers import SEC_UA, _curl_text

CIK = "0001181412"


def q_key(q: str):
    p = q.split()
    return int(p[1]), int(p[0][1:])


def date_quarter(s: str) -> Optional[str]:
    try:
        d = dt.date.fromisoformat(s)
    except (TypeError, ValueError):
        return None
    if (d.month, d.day) not in ((3, 31), (6, 30), (9, 30), (12, 31)):
        return None
    return f"Q{(d.month - 1) // 3 + 1} {d.year}"


def data_path(repo: str) -> str:
    return os.path.join(repo, "data", "charts", "bot3", "1921102868_spcx.json")


def load(repo: str) -> dict:
    with open(data_path(repo), encoding="utf-8") as f:
        return json.load(f)


def save(repo: str, doc: dict) -> None:
    with open(data_path(repo), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, ensure_ascii=False)
        f.write("\n")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _name(s: str) -> str:
    return (s or "").split(":")[-1]


def _number(el) -> Optional[float]:
    if any(_local(k) == "nil" and v in ("true", "1") for k, v in el.attrib.items()):
        return None
    text = "".join(el.itertext()).strip()
    fmt = el.get("format", "")
    if fmt.endswith("fixed-zero") or text in ("—", "–", "-", "no", "none", ""):
        if not text and not fmt.endswith("fixed-zero"):
            return None
        return 0.0
    try:
        value = float(text.replace(",", "").replace("\u00a0", "").replace(" ", ""))
    except ValueError as exc:
        raise ValueError(f"Unrecognized SEC share value: {text!r}") from exc
    value *= 10 ** int(el.get("scale") or 0)
    if el.get("sign") == "-":
        value = -value
    return value / 1_000_000.0


def parse_filing(raw, period_end: str) -> dict:
    """Extract quarter-end common shares (all classes) and preferred equivalents, in millions."""
    root = ET.fromstring(raw.encode("utf-8") if isinstance(raw, str) else raw)
    contexts = {}
    for c in root.iter():
        if _local(c.tag) != "context":
            continue
        end = None
        dims = []
        for x in c.iter():
            ln = _local(x.tag)
            if ln in ("instant", "endDate"):
                end = (x.text or "").strip()
            elif ln == "explicitMember":
                dims.append((_name(x.get("dimension", "")), _name(x.text or "")))
            elif ln == "typedMember":
                dims.append((_name(x.get("dimension", "")), "".join(x.itertext()).strip()))
        contexts[c.get("id")] = (end, tuple(dims))

    aggregate = {}
    classes: Dict[str, dict] = {}
    preferred: Dict[str, list] = {}
    preferred_equiv: Dict[str, dict] = {}

    for el in root.iter():
        if _local(el.tag) != "nonFraction":
            continue
        name = _name(el.get("name", ""))
        if name not in (
            "CommonStockSharesOutstanding",
            "TemporaryEquitySharesOutstanding",
            "PreferredStockSharesOutstanding",
            "AntidilutiveSecuritiesExcludedFromComputationOfEarningsPerShareAmount",
        ):
            continue
        end, dims = contexts.get(el.get("contextRef"), (None, ()))
        q = date_quarter(end)
        if not q:
            continue
        if name == "CommonStockSharesOutstanding":
            if dims == (("StatementEquityComponentsAxis", "CommonStockMember"),):
                v = _number(el)
                if v is not None:
                    aggregate.setdefault(q, v)
            elif len(dims) == 1 and dims[0][0] == "StatementClassOfStockAxis" and "Common" in dims[0][1]:
                v = _number(el)
                if v is not None:
                    classes.setdefault(q, {}).setdefault(dims[0][1], v)
        elif name in ("TemporaryEquitySharesOutstanding", "PreferredStockSharesOutstanding"):
            if not dims:
                v = _number(el)
                if v is not None:
                    preferred.setdefault(q, []).append(v)
        else:
            pref_dims = [m for _, m in dims if "Preferred" in m]
            if len(dims) == 1 and pref_dims:
                v = _number(el)
                if v is not None:
                    preferred_equiv.setdefault(q, {}).setdefault(pref_dims[0], v)

    common = dict(aggregate)
    for q, by_class in classes.items():
        if q not in common:
            common[q] = sum(by_class.values())

    current = date_quarter(period_end)
    if not current or current not in common or common[current] <= 0:
        raise ValueError(f"SpaceX filing has no quarter-end common shares for {period_end}")

    added = 0.0
    if any(v != 0 for v in preferred.get(current, [])):
        equiv = preferred_equiv.get(current, {})
        added = sum(equiv.values())
        if added <= 0:
            raise ValueError(f"SpaceX has preferred shares in {current} but no disclosed common-equivalent count")
    return {
        "quarter": current,
        "common": common,
        "preferred_equivalent": added,
        "total": common[current] + added,
    }


def _get(url: str) -> str:
    raw = _curl_text(url, headers=[f"User-Agent: {SEC_UA}"], timeout=40)
    if not raw:
        raise RuntimeError(f"SEC request failed: {url}")
    return raw


def fetch_new(doc: dict, needed: Iterable[str]) -> dict:
    """Return newly parsed SEC observations for the requested quarter labels."""
    needed = set(needed)
    if not needed:
        return {}
    sub = json.loads(_get(f"https://data.sec.gov/submissions/CIK{CIK}.json"))
    recent = sub["filings"]["recent"]
    filings: Dict[str, list] = {}
    for i, form in enumerate(recent["form"]):
        if form not in ("10-Q", "10-K", "10-Q/A", "10-K/A"):
            continue
        period = recent["reportDate"][i]
        q = date_quarter(period)
        if q in needed:
            filings.setdefault(q, []).append(
                (recent["filingDate"][i], recent["accessionNumber"][i], recent["primaryDocument"][i], period)
            )
    out = {}
    for q in sorted(filings, key=q_key):
        error = None
        for _, acc, primary, period in sorted(filings[q], reverse=True):
            url = f"https://www.sec.gov/Archives/edgar/data/{int(CIK)}/{acc.replace('-', '')}/{primary}"
            try:
                parsed = parse_filing(_get(url), period)
                parsed["source"] = url
                out[q] = parsed
                error = None
                break
            except (ValueError, ET.ParseError) as exc:
                error = exc
        if error is not None:
            raise error
    return out


def add_observation(doc: dict, parsed: dict) -> float:
    """Normalize a filing to the baseline split basis using an overlapping common-stock count."""
    obs = doc["observations"]
    q = parsed["quarter"]
    overlaps = [old for old in obs if q_key(old) < q_key(q) and parsed["common"].get(old, 0) > 0]
    if not overlaps:
        raise ValueError(f"SpaceX {q} filing has no overlapping quarter to check for stock splits")
    anchor = max(overlaps, key=q_key)
    factor = obs[anchor]["normalized_common_millions"] / parsed["common"][anchor]
    # Reported counts are rounded to millions; ignore small rounding differences.
    if abs(factor - 1.0) <= 0.01:
        factor = 1.0
    # A reverse or forward split should also remain plausible. If the factor is
    # materially different, accept only a change consistent with another overlap
    # when one exists.
    elif len(overlaps) > 1:
        other = max((o for o in overlaps if o != anchor), key=q_key)
        other_factor = obs[other]["normalized_common_millions"] / parsed["common"][other]
        if abs(other_factor / factor - 1.0) > 0.03:
            raise ValueError(f"Inconsistent SpaceX split adjustment for {q}")

    common = parsed["common"][q]
    normalized = parsed["total"] * factor
    previous = max(obs, key=q_key)
    ratio = normalized / obs[previous]["normalized_millions"]
    if not (0.7 <= ratio <= 1.5):
        raise ValueError(f"Unexpected SpaceX share-count change in {q}: {ratio:.3f}")
    obs[q] = {
        "common_millions": common,
        "preferred_equivalent_millions": parsed["preferred_equivalent"],
        "normalized_common_millions": round(common * factor, 6),
        "normalized_millions": round(normalized, 6),
        "source": parsed["source"],
    }
    return percentage(doc, q)


def percentage(doc: dict, q: str) -> float:
    base = doc["observations"][doc["base_quarter"]]["normalized_millions"]
    return round((doc["observations"][q]["normalized_millions"] / base - 1.0) * 100.0, 3)


def warn(exc: Exception) -> None:
    print(f"SpaceX share-count refresh: {exc}", file=sys.stderr)
