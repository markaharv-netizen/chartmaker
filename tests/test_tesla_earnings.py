"""Tesla CapEx, Energy Gross Margin, and Energy Revenue must show in the library.

Each My Bot's Sheets tab has a native column chart, but the library PNG is
Steve's Python render from /workspace/tsla_earn/plot.py. Pin the tabs so a
truncated spreadsheets.get cannot drop them, list them when "Has a chart"
is on, keep Monday's importer from overwriting the Python PNGs, leave Open
in Sheets on because the tabs are real (not sheetless), and keep them in
the Charts of the day pool.

Two other earnings charts were not added: "Tesla quarterly revenue, millions"
already lives on bot3 gid 481801781 (TSLA Sales), and Tesla active FSD
subscriptions already lives on bot2 gid 1936535169 (26 Tesla FSD subscriptions).
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import cotd_build
import import_full_pngs
import retired_charts
import sheets_catalog

BOT3 = "1BiV5QZti6uHTK1xBFDrTxcY9pimy0tR9o5YZb2fIqNU"

# Existing library charts that must not be duplicated or overwritten.
SALES_GID = 481801781
FSD_GID = 1936535169

CHARTS = [
    {
        "gid": 514941984,
        "tab": "TSLA CapEx",
        "title": "Tesla's CapEx (millions)",
        "native": 621992634,
        "sha256": "4dd74c6ef542b9659a74d564316ccdc97d6653771f143ebd9e59e91990abfb31",
        "png_size": 122712,
        "thumb_size": 9601,
        "dim": (2600, 1160),
        "sources_needles": ("4,732", "cash-flow", "621992634", "/workspace/tsla_earn/capex.png"),
        "search_words": ("tesla", "capex"),
    },
    {
        "gid": 1284634184,
        "tab": "TSLA Energy Gross Margin",
        "title": "Tesla Energy Gross Margin",
        "native": 2009614881,
        "sha256": "fd355fce9d521659daf63b8270c8a69efec47535171102c394d6da04d579342a",
        "png_size": 248216,
        "thumb_size": 9234,
        "dim": (3600, 1480),
        "sources_needles": ("33.1%", "2009614881", "MD&A", "/workspace/tsla_earn/energy_gm.png"),
        "search_words": ("tesla", "energy", "gross", "margin"),
    },
    {
        "gid": 1898460187,
        "tab": "TSLA Energy Revenue",
        "title": "Tesla Energy Revenue, millions",
        "native": 999462375,
        "sha256": "c31f5d20d377479e10b095ab0681d64b65d5bff4bffe5c3145eec1a4a0145e34",
        "png_size": 273156,
        "thumb_size": 10104,
        "dim": (3600, 1480),
        "sources_needles": ("2,881", "999462375", "MD&A", "/workspace/tsla_earn/energy_rev.png"),
        "search_words": ("tesla", "energy", "revenue"),
    },
]


def _dump(path, sheets, spreadsheet_id=BOT3, title="My Bot's Sheets"):
    with open(path, "w", encoding="utf-8") as f:
        json.dump({
            "spreadsheetId": spreadsheet_id,
            "properties": {"title": title},
            "sheets": sheets,
        }, f)
    return path


def _sheet(title, gid, charts=None, hidden=False, index=0):
    props = {"title": title, "sheetId": gid, "index": index}
    if hidden:
        props["hidden"] = True
    return {"properties": props, "charts": list(charts or [])}


def _catalog():
    with open(os.path.join(ROOT, "static", "sheets", "catalog.json"), encoding="utf-8") as f:
        return json.load(f)


class TeslaEarningsChartsTest(unittest.TestCase):
    def test_tabs_are_pinned_and_not_sheetless_or_excluded(self):
        for c in CHARTS:
            key = ("bot3", c["gid"])
            self.assertIn(key, sheets_catalog.PINNED_TABS)
            self.assertEqual(sheets_catalog.PINNED_TABS[key], c["tab"])
            self.assertNotIn(key, sheets_catalog.SHEETLESS_TABS)
            self.assertLess(c["gid"], sheets_catalog.SYNTHETIC_GID_MIN)
            self.assertFalse(sheets_catalog.tab_excluded("bot3", c["gid"]))
            self.assertNotIn(key, retired_charts.library_pairs())
            self.assertNotIn(key, retired_charts.cotd_pairs())
            self.assertNotIn(key, cotd_build.COTD_EXCLUDED)
        for key in sheets_catalog.PINNED_TABS:
            self.assertNotIn(key, sheets_catalog.EXCLUDED_TABS)
        # Skipped duplicates stay in the library as they already were.
        sales = next(t for t in _catalog()["tabs"] if t.get("book") == "bot3" and t.get("gid") == SALES_GID)
        self.assertEqual(sales.get("tab"), "TSLA Sales")
        self.assertEqual(sales.get("charts"), ["Tesla quarterly revenue, millions"])
        self.assertNotIn(("bot3", SALES_GID), sheets_catalog.PINNED_TABS)
        self.assertNotIn(("bot3", SALES_GID), import_full_pngs.KEEP_MANUAL_PNGS)
        fsd = next(t for t in _catalog()["tabs"] if t.get("book") == "bot2" and t.get("gid") == FSD_GID)
        self.assertEqual(fsd.get("tab"), "26 Tesla FSD subscriptions")
        self.assertNotIn(("bot3", 2036086117), sheets_catalog.PINNED_TABS)
        self.assertNotIn(("bot3", 2036086117), import_full_pngs.KEEP_MANUAL_PNGS)

    def test_committed_catalog_includes_the_three_new_tabs(self):
        cat = _catalog()
        self.assertEqual(len(cat["tabs"]), 340)
        keys = {(t.get("book"), t.get("gid")) for t in cat["tabs"]}
        self.assertEqual(len(keys), len(cat["tabs"]))
        for c in CHARTS:
            hit = next((t for t in cat["tabs"] if t.get("book") == "bot3" and t.get("gid") == c["gid"]), None)
            self.assertIsNotNone(hit, "catalog.json is missing %s" % c["tab"])
            self.assertEqual(hit.get("tab"), c["tab"])
            self.assertEqual(hit.get("charts"), [c["title"]])
            self.assertEqual(hit.get("chartList"), [{"n": 1, "title": c["title"]}])
            self.assertTrue(hit.get("pin"))
            self.assertFalse(hit.get("sheetless"))
            self.assertEqual(hit.get("thumb"), "sheets/thumbs/bot3/%d.jpg" % c["gid"])
            full = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % c["gid"])
            thumb = os.path.join(ROOT, "static", "sheets", "thumbs", "bot3", "%d.jpg" % c["gid"])
            sources = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.SOURCES.md" % c["gid"])
            self.assertTrue(os.path.isfile(full))
            self.assertTrue(os.path.isfile(thumb))
            self.assertTrue(os.path.isfile(sources))
            with open(full, "rb") as f:
                data = f.read()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(len(data), c["png_size"])
            self.assertEqual(hashlib.sha256(data).hexdigest(), c["sha256"])
            self.assertFalse(cotd_build.file_is_blank(full))
            with Image.open(full) as im:
                self.assertEqual(im.size, c["dim"])
            self.assertLessEqual(os.path.getsize(thumb), 20_000)
            self.assertEqual(os.path.getsize(thumb), c["thumb_size"])
            text = open(sources, encoding="utf-8").read()
            self.assertIn("KEEP_MANUAL_PNGS", text)
            self.assertIn("/workspace/tsla_earn/plot.py", text)
            for needle in c["sources_needles"]:
                self.assertIn(needle, text, needle)

    def test_generator_keeps_the_native_chart_from_the_dump(self):
        charts = [
            _sheet(c["tab"], c["gid"], [{"spec": {"title": c["title"]}, "chartId": c["native"]}], index=i + 1)
            for i, c in enumerate(CHARTS)
        ]
        book, rows, hidden, excluded = sheets_catalog.one({
            "spreadsheetId": BOT3,
            "properties": {"title": "My Bot's Sheets"},
            "sheets": [_sheet("Other", 1, [{"spec": {"title": "A chart"}}], index=0)] + charts,
        })
        self.assertEqual(book["id"], "bot3")
        self.assertEqual(hidden, 0)
        self.assertEqual(excluded, 0)
        by_gid = {t["gid"]: t for t in rows}
        for c in CHARTS:
            hit = by_gid[c["gid"]]
            self.assertEqual(hit["tab"], c["tab"])
            self.assertEqual(hit["charts"], [c["title"]])
            self.assertEqual(hit["chartList"], [{"n": 1, "title": c["title"]}])

    def test_rebuild_keeps_the_tabs_when_the_dump_omits_them(self):
        repo = tempfile.mkdtemp(prefix="tesla-earnings-pin-")
        try:
            os.makedirs(os.path.join(repo, "static", "sheets", "thumbs", "bot3"))
            prev_tabs = []
            for c in CHARTS:
                thumb_rel = "sheets/thumbs/bot3/%d.jpg" % c["gid"]
                with open(os.path.join(repo, "static", thumb_rel), "wb") as f:
                    f.write(b"thumb")
                prev_tabs.append({
                    "book": "bot3", "tab": c["tab"], "gid": c["gid"],
                    "charts": [c["title"]], "chartList": [{"n": 1, "title": c["title"]}],
                    "pin": True, "thumb": thumb_rel,
                })
            with open(os.path.join(repo, "static", "sheets", "catalog.json"), "w", encoding="utf-8") as f:
                json.dump({
                    "books": [{"id": "bot3", "name": "My Bot's Sheets", "spreadsheetId": BOT3}],
                    "tabs": prev_tabs,
                }, f)
            dump = _dump(os.path.join(repo, "bot3.json"), [
                _sheet("Solo", 42, [{"spec": {"title": "Only chart"}}], index=0),
            ])
            built, warns = sheets_catalog.build_catalog([dump], repo, allow_partial=True)
            by_gid = {t["gid"]: t for t in built["tabs"]}
            self.assertIn(42, by_gid)
            for c in CHARTS:
                self.assertIn(c["gid"], by_gid)
                hit = by_gid[c["gid"]]
                self.assertEqual(hit["tab"], c["tab"])
                self.assertEqual(hit.get("charts"), [c["title"]])
                self.assertEqual(hit.get("chartList"), [{"n": 1, "title": c["title"]}])
                self.assertTrue(hit.get("pin"))
                self.assertFalse(hit.get("sheetless"))
                self.assertTrue(any(str(c["gid"]) in w and "kept the existing catalog entry" in w for w in warns), warns)
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_rebuild_adds_fallback_rows_when_no_prior_catalog(self):
        repo = tempfile.mkdtemp(prefix="tesla-earnings-fallback-")
        try:
            os.makedirs(os.path.join(repo, "static", "sheets"))
            dump = _dump(os.path.join(repo, "bot3.json"), [
                _sheet("Solo", 42, [{"spec": {"title": "Only chart"}}], index=0),
            ])
            built, warns = sheets_catalog.build_catalog([dump], repo, allow_partial=True)
            by_gid = {t["gid"]: t for t in built["tabs"]}
            for c in CHARTS:
                hit = by_gid[c["gid"]]
                self.assertEqual(hit["book"], "bot3")
                self.assertEqual(hit["tab"], c["tab"])
                self.assertEqual(hit["charts"], [])
                self.assertEqual(hit["chartList"], [])
                self.assertTrue(hit.get("pin"))
                self.assertFalse(hit.get("sheetless"))
                self.assertTrue(any(str(c["gid"]) in w and "added the pinned table tab" in w for w in warns), warns)
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_importer_skips_the_native_chart_exports(self):
        other = [{"book": "bot3", "gid": 1618426207, "chartList": [{"n": 1, "title": "ASST 30-Day Average Daily Trading Volume"}]}]
        self.assertFalse(import_full_pngs.skip_chart_image(other, "bot3", 1618426207, 1))
        for c in CHARTS:
            self.assertIn(("bot3", c["gid"]), import_full_pngs.KEEP_MANUAL_PNGS)
            tabs = [{"book": "bot3", "gid": c["gid"], "chartList": [{"n": 1, "title": c["title"]}]}]
            self.assertTrue(import_full_pngs.skip_chart_image(tabs, "bot3", c["gid"], 1))
            self.assertTrue(import_full_pngs.skip_chart_image(tabs, "bot3", str(c["gid"]), 1))

    def test_charts_of_the_day_pool_includes_the_python_pngs(self):
        cat = _catalog()
        pool = cotd_build.pool_items(cat, ROOT)
        for c in CHARTS:
            hits = [it for it in pool if it["book"] == "bot3" and it["gid"] == c["gid"]]
            self.assertEqual(len(hits), 1, hits)
            item = hits[0]
            self.assertEqual(item["chart_n"], 1)
            self.assertEqual(item["kind"], "chart")
            self.assertEqual(item["title"], c["title"])
            self.assertEqual(item["spreadsheetId"], BOT3)
            self.assertIsNone(cotd_build.explain_ineligible("bot3", c["gid"], 1, cat, ROOT))
            self.assertEqual(
                cotd_build.library_preview(ROOT, "bot3", c["gid"], 1),
                os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % c["gid"]),
            )

    def test_sheets_search_finds_the_tabs_and_keeps_open_in_sheets(self):
        with open(os.path.join(ROOT, "static", "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        self.assertIn("function sheetListedWithCharts(t){", html)
        self.assertIn(
            "if(need&&!sheetCharts(t).some(c=>!c.synthetic)&&!sheetListedWithCharts(t))return false;",
            html,
        )
        self.assertIn("if(tab&&(tab.sheetless||Number(tab.gid)>=2147483648))return '';", html)
        readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
        for c in CHARTS:
            self.assertIn("Number(t.gid)===%d" % c["gid"], html)
            tab = {"book": "bot3", "tab": c["tab"], "gid": c["gid"], "charts": [c["title"]],
                   "chartList": [{"n": 1, "title": c["title"]}]}
            self.assertFalse(bool(tab.get("sheetless")))
            self.assertLess(tab["gid"], 2147483648)
            blob = (tab["tab"] + " " + c["title"] + " My Bot's Sheets").lower()
            for word in c["search_words"]:
                self.assertIn(word, blob)
            self.assertIn("sheets/full/bot3/%d.SOURCES.md" % c["gid"], readme)
            self.assertIn(str(c["gid"]), readme)
        self.assertIn("/workspace/tsla_earn/plot.py", readme)
        self.assertIn("must not overwrite", readme)


if __name__ == "__main__":
    unittest.main()
