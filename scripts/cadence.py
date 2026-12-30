#!/usr/bin/env python3
"""How often each library chart really updates: static/sheets/cadence.json.

The page prints it beside the "Updated <date>" line, for example
"Updated Nov 9, 2026 · updates weekly". Only these labels exist:

  updates daily | updates weekdays | updates weekly | updates twice a month |
  updates monthly | updates quarterly | not on a schedule

"not on a schedule" (amber on the page) means no refresh job feeds the chart,
so it needs one. It is the default for any chart nothing claims.

The label is when the chart's data gets new rows, not when its PNG is
re-exported. The Monday PNG export re-exports every bot1 chart weekly, but most
bot1 tabs are hardcoded, so they stay "not on a schedule" until a job feeds them.

Inputs, lowest to highest priority:
  1. config/cadence_rules.json  curated rules: {book, gids, cadence, source}.
     Edit this when a routine is added or changed, then run `sync`.
  2. bot1 inventory.csv from the bot1 refresh framework
     (/workspace/bot1-refresh/inventory.csv, or --inventory / $BOT1_INVENTORY).
     When the file exists, a bot1 row that has a cadence and is refreshed or
     scheduled replaces the rule. Columns are found by header name: a gid (or
     sheetId) column or a tab/name column, a column with "cadence" in its name,
     and optionally a status column (status, refreshed, scheduled, state). A row
     whose status says not refreshed, static, hardcoded, pending, retired and
     similar is ignored. Cadence words: daily, weekdays, weekly, twice a month
     (or semimonthly), monthly, quarterly. Annual and unknown words match no label,
     so that row is ignored and the tab stays on its rule or "not on a schedule".
  3. native_charts/registry.py plus the "native" section of config/cadence_rules.json.
     Registered native charts use their configured data frequency. This replaces
     an older rule or inventory label that describes a different frequency, and
     the source notes the conflict.
  4. "charts" overrides in config/cadence_rules.json ({"book","gid","n","cadence"})
     for one chart on a multi-chart tab.

Output, static/sheets/cadence.json:
  tabs    "book/gid"      -> {"c": label, "s": source}
  charts  "book/gid/n"    -> {"c": label, "s": source}   (only overrides)
Every tab in static/sheets/catalog.json has a "tabs" entry. `sync` adds a
"not on a schedule" entry for a new tab and drops entries for tabs that are gone,
and the catalog and retire scripts call it, so no chart is left without an entry.

  python3 scripts/cadence.py sync [--inventory PATH]   rewrite cadence.json
  python3 scripts/cadence.py check                      exit 1 when a catalog chart has no valid entry
  python3 scripts/cadence.py summary                    counts per label and book, and the unscheduled bot1 tabs
"""
import argparse, ast, csv, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_REL = "static/sheets/cadence.json"
RULES_REL = "config/cadence_rules.json"
CATALOG_REL = "static/sheets/catalog.json"
DEFAULT_INVENTORY = "/workspace/bot1-refresh/inventory.csv"
REGISTRY_REL = "native_charts/registry.py"
LABELS = ("updates daily", "updates weekdays", "updates weekly", "updates twice a month",
          "updates monthly", "updates quarterly", "not on a schedule")
NONE = "not on a schedule"
DEFAULT_SOURCE = "no refresh job found"
NOTE = ("How often each chart's data gets new rows, by book/gid (and book/gid/n for a one-chart "
        "override). Built by scripts/cadence.py from config/cadence_rules.json, the bot1 "
        "refresh inventory, and the native Python refresh registry. c is the label, s says where it came from.")

WORDS = [  # (regex on the lowercased inventory cadence, label); first match wins
    (r"twice\s*(a|per)?[\s-]*month|semi[\s-]?monthly|2x\s*(a\s*)?month|1st\s*(and|&)\s*15th|3rd\s*(and|&)\s*17th", "updates twice a month"),
    (r"week\s*days?|weekdays?|mon[\s-]*fri|business\s*days?", "updates weekdays"),
    (r"quarter", "updates quarterly"),
    (r"month", "updates monthly"),
    (r"week", "updates weekly"),
    (r"dail|every\s*day|nightly", "updates daily"),
]
BAD_STATUS = re.compile(r"\b(not|no|never|un|none|static|hardcod|hard-cod|pending|todo|to do|retire|skip|paused|blocked|broken|failed|manual|planned|draft)", re.I)


def cadence_word(text):
    """Map an inventory cadence word to a label, or None when no allowed label fits."""
    t = (text or "").strip().lower()
    if not t or re.search(r"bi[\s-]?weekly|fortnight|every\s*(two|2)\s*weeks|annual|yearly|every\s*year", t):
        return None
    for rx, label in WORDS:
        if re.search(rx, t):
            return label
    return None


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def catalog_tabs(repo):
    return (_read_json(os.path.join(repo, CATALOG_REL), {}) or {}).get("tabs") or []


def chart_numbers(tab):
    nums = [c.get("n", i + 1) for i, c in enumerate(tab.get("chartList") or [])]
    return nums or [1]


def load_rules(repo):
    doc = _read_json(os.path.join(repo, RULES_REL), {}) or {}
    tab_rules, chart_rules = {}, {}
    for rule in doc.get("rules") or []:
        if rule.get("cadence") not in LABELS:
            raise ValueError("bad cadence %r in %s" % (rule.get("cadence"), RULES_REL))
        for gid in rule.get("gids") or []:
            tab_rules["%s/%d" % (rule["book"], int(gid))] = (rule["cadence"], rule.get("source") or "")
    for rule in doc.get("charts") or []:
        if rule.get("cadence") not in LABELS:
            raise ValueError("bad cadence %r in %s" % (rule.get("cadence"), RULES_REL))
        chart_rules["%s/%d/%d" % (rule["book"], int(rule["gid"]), int(rule["n"]))] = (rule["cadence"], rule.get("source") or "")
    return tab_rules, chart_rules


def read_inventory(path, tabs):
    """{ 'bot1/<gid>': (label, source) } for bot1 rows that are refreshed or scheduled."""
    if not path or not os.path.isfile(path):
        return {}
    by_gid = {int(t["gid"]): t for t in tabs if t.get("book") == "bot1"}
    by_name = {}
    for t in tabs:
        if t.get("book") == "bot1":
            by_name[(t.get("tab") or "").strip().lower()] = t
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    if not rows:
        return out
    head = [h.strip().lower() for h in rows[0]]

    def col(*pats):
        for i, h in enumerate(head):
            if any(re.search(p, h) for p in pats):
                return i
        return None
    c_gid = col(r"^gid$", r"sheet.?id")
    c_name = col(r"^tab$", r"^name$", r"tab.?name", r"^title$")
    c_cad = col(r"cadence")
    c_stat = col(r"^status$", r"refreshed", r"scheduled", r"^state$")
    if c_cad is None or (c_gid is None and c_name is None):
        return out
    for row in rows[1:]:
        if len(row) <= c_cad:
            continue
        label = cadence_word(row[c_cad])
        if not label:
            continue
        if c_stat is not None and c_stat < len(row):
            status = row[c_stat].strip()
            if not status or BAD_STATUS.search(status):
                continue
        tab = None
        if c_gid is not None and c_gid < len(row) and row[c_gid].strip().isdigit():
            tab = by_gid.get(int(row[c_gid].strip()))
        if tab is None and c_name is not None and c_name < len(row):
            tab = by_name.get(row[c_name].strip().lower())
        if tab is None:
            continue
        out["bot1/%d" % int(tab["gid"])] = (label, "bot1 refresh inventory: %s" % row[c_cad].strip())
    return out


def native_registry(repo):
    """Read this repo's native registry without importing the chart builders."""
    path = os.path.join(repo, REGISTRY_REL)
    if not os.path.isfile(path):
        return set()
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=path)
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else (
            [node.target] if isinstance(node, ast.AnnAssign) else [])
        if any(isinstance(t, ast.Name) and t.id == "NATIVE_CHARTS" for t in targets):
            return {"%s/%d" % (book, int(gid)) for book, gid in ast.literal_eval(node.value)}
    raise ValueError("NATIVE_CHARTS not found in %s" % REGISTRY_REL)


def load_native(repo):
    """Native cadence by book/gid. Explicit entries win; new registered tabs use the default."""
    doc = _read_json(os.path.join(repo, RULES_REL), {}) or {}
    cfg = doc.get("native")
    if not cfg:
        return {}
    registry = native_registry(repo)
    default = cfg.get("default") or {}
    overrides = cfg.get("overrides") or {}
    daily = cfg.get("daily_data") or {}
    for key, value in [("default", default)] + list(overrides.items()):
        cad = value.get("cadence")
        if cad not in LABELS or (cad == NONE and (key == "default" or not value.get("manual"))):
            raise ValueError("bad native cadence %r for %s in %s" % (cad, key, RULES_REL))
    overlap = set(overrides) & set(daily)
    if overlap:
        raise ValueError("native cadence claimed twice: %s" % ", ".join(sorted(overlap)))
    source = cfg.get("source") or "native Python refresh"
    out = {}
    for key in registry:
        if key in overrides:
            rule = overrides[key]
        elif key in daily:
            rule = {"cadence": default["cadence"], "data": daily[key]}
        else:
            rule = dict(default, unclassified=True)
        out[key] = (rule["cadence"], "%s: %s" % (source, rule.get("data") or "registered chart"),
                    bool(rule.get("unclassified")))
    return out


def native_entry(native, previous):
    cadence_label, source, unclassified = native
    old_label, old_source = previous
    if old_label == NONE:
        return {"c": cadence_label, "s": source}
    if unclassified:
        # A new native chart may already have an explicit schedule; honor it
        # until its data frequency is recorded in the native configuration.
        return {"c": old_label, "s": "%s; existing schedule: %s" % (source.split(":")[0], old_source)}
    if old_label == cadence_label:
        return {"c": cadence_label, "s": source}
    return {"c": cadence_label, "s": "%s (overrides conflicting %s from %s)" % (source, old_label, old_source)}


def build(repo=ROOT, inventory=None):
    tabs = catalog_tabs(repo)
    tab_rules, chart_rules = load_rules(repo)
    native = load_native(repo)
    inventory_path = inventory if inventory is not None else os.environ.get("BOT1_INVENTORY", DEFAULT_INVENTORY)
    inventory_available = bool(inventory_path and os.path.isfile(inventory_path))
    inv = read_inventory(inventory_path, tabs)
    rules_doc = _read_json(os.path.join(repo, RULES_REL), {}) or {}
    recorded_inventory = (rules_doc.get("native") or {}).get("recorded_inventory_conflicts") or {}
    out_tabs, out_charts = {}, {}
    for t in sorted(tabs, key=lambda t: (t["book"], int(t["gid"]))):
        key = "%s/%d" % (t["book"], int(t["gid"]))
        label, source = tab_rules.get(key, (NONE, DEFAULT_SOURCE))
        if key in inv:
            label, source = inv[key]
        elif key in native and not inventory_available and key in recorded_inventory:
            saved = recorded_inventory[key]
            label, source = saved["cadence"], saved["source"]
        previous = (label, source)
        out_tabs[key] = native_entry(native[key], previous) if key in native else {"c": label, "s": source}
        for n in chart_numbers(t):
            ck = "%s/%d" % (key, n)
            if ck in chart_rules:
                # A chart-specific rule remains the most specific setting.
                out_charts[ck] = {"c": chart_rules[ck][0], "s": chart_rules[ck][1]}
    return {"note": NOTE, "labels": list(LABELS), "tabs": out_tabs, "charts": out_charts}


def dump(doc):
    lines = ["{", ' "note": %s,' % json.dumps(doc["note"]), ' "labels": %s,' % json.dumps(doc["labels"])]
    for name in ("tabs", "charts"):
        items = doc[name]
        lines.append(' "%s": {' % name)
        keys = sorted(items)
        for i, k in enumerate(keys):
            lines.append("  %s: %s%s" % (json.dumps(k), json.dumps(items[k], separators=(",", ":"), ensure_ascii=False),
                                          "," if i < len(keys) - 1 else ""))
        lines.append(" }" + ("," if name == "tabs" else ""))
    lines.append("}")
    return "\n".join(lines) + "\n"


def sync(repo=ROOT, inventory=None, quiet=False):
    text = dump(build(repo, inventory))
    path = os.path.join(repo, OUT_REL)
    try:
        with open(path, encoding="utf-8") as f:
            same = f.read() == text
    except OSError:
        same = False
    if not same:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    if not quiet:
        print("cadence: %s" % ("unchanged" if same else "updated " + OUT_REL))
    return not same


def refresh(repo=ROOT):
    """sync() for other scripts: never raises."""
    try:
        sync(repo)
    except Exception as exc:  # pragma: no cover
        print("warning: cadence.json not updated (%s). Run python3 scripts/cadence.py sync" % exc)


def resolve(doc, book, gid, n=1):
    """(label, source) for one chart, or None."""
    e = (doc.get("charts") or {}).get("%s/%d/%d" % (book, int(gid), int(n))) or (doc.get("tabs") or {}).get("%s/%d" % (book, int(gid)))
    return (e["c"], e.get("s", "")) if e and e.get("c") in LABELS else None


def check(repo=ROOT):
    doc = _read_json(os.path.join(repo, OUT_REL), None)
    if not isinstance(doc, dict):
        return ["%s is missing or not JSON" % OUT_REL]
    problems = []
    for t in catalog_tabs(repo):
        for n in chart_numbers(t):
            if resolve(doc, t["book"], t["gid"], n) is None:
                problems.append("%s/%s/%s (%s): no valid cadence entry" % (t["book"], t["gid"], n, t.get("tab")))
    native = load_native(repo)
    for t in catalog_tabs(repo):
        key = "%s/%d" % (t["book"], int(t["gid"]))
        if key not in native:
            continue
        for n in chart_numbers(t):
            res = resolve(doc, t["book"], t["gid"], n)
            if res and res[0] == NONE and native[key][0] != NONE:
                problems.append("%s/%s (%s): native Python chart is not on a schedule" % (key, n, t.get("tab")))
    for sect in ("tabs", "charts"):
        for k, e in (doc.get(sect) or {}).items():
            if e.get("c") not in LABELS:
                problems.append("%s: bad label %r" % (k, e.get("c")))
    return problems


def summary(repo=ROOT):
    doc = _read_json(os.path.join(repo, OUT_REL), {}) or {}
    tabs = catalog_tabs(repo)
    counts = {}
    for t in tabs:
        for n in chart_numbers(t):
            res = resolve(doc, t["book"], t["gid"], n)
            lab = res[0] if res else "(none)"
            counts.setdefault(t["book"], {}).setdefault(lab, 0)
            counts[t["book"]][lab] += 1
    return counts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("sync", "check", "summary"), nargs="?", default="sync")
    ap.add_argument("--inventory", default=None, help="bot1 inventory.csv (default /workspace/bot1-refresh/inventory.csv)")
    ap.add_argument("--repo", default=ROOT)
    a = ap.parse_args(argv)
    if a.cmd == "sync":
        sync(a.repo, a.inventory)
        return 0
    if a.cmd == "check":
        problems = check(a.repo)
        for p in problems[:50]:
            print("error: " + p)
        print("cadence ok" if not problems else "%d problem(s); run python3 scripts/cadence.py sync" % len(problems))
        return 1 if problems else 0
    counts = summary(a.repo)
    for book in sorted(counts):
        print(book, "  ".join("%s=%d" % (l, counts[book].get(l, 0)) for l in LABELS + ("(none)",) if counts[book].get(l)))
    doc = _read_json(os.path.join(a.repo, OUT_REL), {}) or {}
    print("bot1 not on a schedule:")
    for t in sorted(catalog_tabs(a.repo), key=lambda t: t["tab"]):
        if t["book"] == "bot1" and (doc.get("tabs", {}).get("bot1/%d" % int(t["gid"])) or {}).get("c") == NONE:
            print("  " + t["tab"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
