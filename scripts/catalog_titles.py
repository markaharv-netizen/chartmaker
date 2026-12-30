#!/usr/bin/env python3
"""Keep catalog and current daily card titles in sync with native rendered charts.

The rendered title wins when it differs from interactive metadata
(config/rendered_titles.json records those differences). Otherwise the native
interactive JSON provides the title. Tab names and chartless table tabs keep
their existing library convention. Never changes an image or its rendered title.

  python3 scripts/catalog_titles.py --repo .          # sync
  python3 scripts/catalog_titles.py --repo . --check  # report drift
"""
import argparse
import datetime
import importlib.util
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RENDERED = os.path.join("config", "rendered_titles.json")


def norm(value):
    return " ".join(str(value or "").split())


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(path, doc):
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.read()
    except OSError:
        raw = ""
    options = [(1, False), (2, True), (2, False), (1, True), (4, False), (4, True)]
    chosen = options[0]
    if raw:
        try:
            old = json.loads(raw)
        except ValueError:
            old = None
        for opt in options:
            text = json.dumps(old, indent=opt[0], ensure_ascii=opt[1])
            if raw in (text, text + "\n"):
                chosen = opt
                break
    text = json.dumps(doc, indent=chosen[0], ensure_ascii=chosen[1])
    if not raw or raw.endswith("\n"):
        text += "\n"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def native_charts():
    root = ROOT
    path = os.path.join(root, "native_charts", "registry.py")
    spec = importlib.util.spec_from_file_location("_catalog_native_registry", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.NATIVE_CHARTS


def suffix(n):
    return "" if int(n) == 1 else "_" + str(int(n))


def interactive_title(repo, book, gid, n):
    path = os.path.join(repo, "static", "sheets", "data", str(book), str(gid) + suffix(n) + ".json")
    doc = load(path)
    if not isinstance(doc, dict):
        return ""
    if doc.get("book", book) != book:
        return ""
    try:
        if int(doc.get("gid", gid)) != int(gid) or int(doc.get("n", n)) != int(n):
            return ""
    except (TypeError, ValueError):
        return ""
    return norm(doc.get("title"))


def current_title(repo, book, gid, n, rendered):
    interactive = interactive_title(repo, book, gid, n)
    rec = rendered.get(f"{book}/{int(gid)}/{int(n)}") if isinstance(rendered, dict) else None
    if isinstance(rec, dict) and norm(rec.get("title")):
        # An interactive title rewritten independently supersedes an older capture.
        if "interactive" not in rec or norm(rec.get("interactive")) == interactive:
            return norm(rec["title"])
    return interactive


def apply_native_titles(tabs, repo):
    """Update native chart titles in catalog rows. Returns a list of changes."""
    rendered = load(os.path.join(repo, RENDERED), {}) or {}
    native = native_charts()
    changes = []
    for t in tabs or []:
        if not isinstance(t, dict):
            continue
        try:
            book, gid = str(t.get("book")), int(t.get("gid"))
        except (TypeError, ValueError):
            continue
        if (book, gid) not in native:
            continue
        listed = t.get("chartList")
        if not isinstance(listed, list) or not listed:
            continue  # chartless tables are labeled by their tab name
        changed = False
        for ch in listed:
            if not isinstance(ch, dict):
                continue
            try:
                n = int(ch.get("n", 1))
            except (TypeError, ValueError):
                continue
            new = current_title(repo, book, gid, n, rendered)
            if not new or norm(ch.get("title")) == new:
                continue
            changes.append({"book": book, "gid": gid, "n": n, "old": ch.get("title") or "", "new": new})
            ch["title"] = new
            changed = True
        if changed:
            titles = []
            for ch in listed:
                if isinstance(ch, dict):
                    title = ch.get("title")
                    if title and title not in titles:
                        titles.append(title)
                if len(titles) >= 6:
                    break
            old = t.get("charts")
            # Preserve any legacy catalog-only entries that chartList does not contain.
            known = {ch.get("title") for ch in listed if isinstance(ch, dict)}
            replaced = {c["old"] for c in changes if c["book"] == book and c["gid"] == gid}
            if isinstance(old, list):
                for title in old:
                    if title and title not in known and title not in replaced and title not in titles and len(titles) < 6:
                        titles.append(title)
            t["charts"] = titles
    return changes


def sync_index(repo, write=True):
    path = os.path.join(repo, "static", "sheets", "data", "index.json")
    doc = load(path)
    if not isinstance(doc, dict):
        return 0
    native = native_charts()
    count = 0
    for row in doc.get("charts") or []:
        try:
            book, gid, n = str(row["book"]), int(row["gid"]), int(row["n"])
        except (KeyError, TypeError, ValueError):
            continue
        if (book, gid) not in native:
            continue
        title = interactive_title(repo, book, gid, n)
        if title and norm(row.get("title")) != title:
            row["title"] = title
            count += 1
    if count and write:
        save(path, doc)
    return count


def today_et():
    from zoneinfo import ZoneInfo
    return datetime.datetime.now(ZoneInfo("America/New_York")).date().isoformat()


def sync_cards(repo, catalog, date=None, write=True):
    """Retitle today's published cards without changing their selection or order."""
    date = date or today_et()
    books = {str(b.get("spreadsheetId")): str(b.get("id")) for b in catalog.get("books") or []}
    tabs = {}
    for t in catalog.get("tabs") or []:
        try:
            tabs[(str(t.get("book")), int(t.get("gid")))] = t
        except (TypeError, ValueError, AttributeError):
            continue
    native = native_charts()
    changes = []
    for folder in ("cotd", "bangers"):
        paths = [
            os.path.join(repo, "static", folder, date, "cards.json"),
            os.path.join(repo, "static", folder, date, "cards-1pm.json"),
            os.path.join(repo, "static", folder, "today.json"),
        ]
        for path in paths:
            doc = load(path)
            if not isinstance(doc, dict) or str(doc.get("date") or "") != date:
                continue
            changed = False

            def walk(x):
                nonlocal changed
                if isinstance(x, list):
                    for v in x:
                        walk(v)
                    return
                if not isinstance(x, dict):
                    return
                if "title" in x and x.get("kind") != "table":
                    book, gid = x.get("book"), x.get("gid")
                    url = str(x.get("sheet_url") or "")
                    m = re.search(r"/spreadsheets/d/([^/]+)/[^#]*#gid=(\d+)", url)
                    if (not book or gid in (None, "")) and m:
                        book, gid = books.get(m.group(1)), int(m.group(2))
                    try:
                        key = (str(book), int(gid))
                    except (TypeError, ValueError):
                        key = None
                    tab = tabs.get(key) if key else None
                    if tab and key in native:
                        listed = tab.get("chartList") or []
                        n = x.get("chart_n")
                        if n is None and len(listed) == 1:
                            n = listed[0].get("n", 1)
                        match = next((c for c in listed if isinstance(c, dict) and c.get("n") == n), None)
                        if match:
                            title = norm(match.get("title"))
                            duplicates = sum(1 for c in listed if isinstance(c, dict) and norm(c.get("title")) == title)
                            if title and duplicates == 1 and norm(x.get("title")) != title:
                                changes.append({
                                    "file": os.path.relpath(path, repo),
                                    "book": key[0], "gid": key[1], "n": n,
                                    "old": x.get("title"), "new": title,
                                })
                                x["title"] = title
                                changed = True
                for k in ("items", "picks", "random"):
                    if isinstance(x.get(k), list):
                        walk(x[k])

            walk(doc)
            if changed and write:
                save(path, doc)
    return changes


def sync(repo, write=True, cards=True, date=None):
    path = os.path.join(repo, "static", "sheets", "catalog.json")
    catalog = load(path)
    if not isinstance(catalog, dict):
        return {"catalog": [], "cards": [], "index": 0}
    changes = apply_native_titles(catalog.get("tabs") or [], repo)
    if changes and write:
        save(path, catalog)
    index = sync_index(repo, write=write)
    card_changes = sync_cards(repo, catalog, date=date, write=write) if cards else []
    return {"catalog": changes, "cards": card_changes, "index": index}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", default=ROOT)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--no-cards", action="store_true")
    ap.add_argument("--date", default=None)
    a = ap.parse_args()
    result = sync(os.path.abspath(a.repo), write=not a.check, cards=not a.no_cards, date=a.date)
    for c in result["catalog"]:
        print(f'{c["book"]}/{c["gid"]} #{c["n"]}: {c["old"]} -> {c["new"]}')
    seen = set()
    for c in result["cards"]:
        key = (c["file"], c["book"], c["gid"], c["n"])
        if key not in seen:
            seen.add(key)
            print(f'{c["file"]}: {c["book"]}/{c["gid"]} #{c["n"]}: {c["old"]} -> {c["new"]}')
    print(f'catalog titles: {len(result["catalog"])}; card entries: {len(result["cards"])}; index titles: {result["index"]}')
    if a.check and (result["catalog"] or result["cards"] or result["index"]):
        sys.exit(1)


if __name__ == "__main__":
    main()
