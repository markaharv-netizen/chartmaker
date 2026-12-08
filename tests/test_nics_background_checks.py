"""NSSF-adjusted NICS background-check charts must show as sheetless library charts.

There is no Google Sheet tab in Bot experiments, bot experiments 2, or My
Bot's Sheets. The reserved synthetic gids 9000000006 (November by year, bar)
and 9000000007 (monthly line) sit in bot3 above Google's int32 sheetId max,
so they cannot collide with a real tab. The library PNGs are Steve's Python
renders. Pin the rows so a catalog rebuild cannot drop them, list them when
"Has a chart" is on, keep Monday's importer from overwriting the Python
PNGs, hide Open in Sheets, and keep them in the Charts of the day pool.
Chartmaker does not add a footnote or watermark.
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

CHARTS = [
    {
        "gid": 9000000006,
        "title": "November Firearm Background Checks (NSSF-Adjusted NICS)",
        "sha256": "c8aec1850e687c19e3447d0e93d2f76060aa9d608fb3547e7f5deedc72f8ef0c",
        "png_size": 256465,
        "thumb_size": 12539,
        "dim": (3200, 1800),
        "src_path": "/workspace/nics/nics_november.png",
        "search_words": ("november", "firearm", "background", "nics"),
    },
    {
        "gid": 9000000007,
        "title": "Monthly Firearm Background Checks (NSSF-Adjusted NICS)",
        "sha256": "cdfe899b4da78b097f3685ec25472458bf7e077ad2729fdfe68e9a39956586d8",
        "png_size": 319556,
        "thumb_size": 9206,
        "dim": (3200, 1800),
        "src_path": "/workspace/nics/nics_monthly.png",
        "search_words": ("monthly", "firearm", "background", "nics"),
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


class NicsBackgroundChecksTest(unittest.TestCase):
    def test_tabs_are_pinned_sheetless_and_not_excluded(self):
        for c in CHARTS:
            key = ("bot3", c["gid"])
            self.assertIn(key, sheets_catalog.PINNED_TABS)
            self.assertEqual(sheets_catalog.PINNED_TABS[key], c["title"])
            self.assertIn(key, sheets_catalog.SHEETLESS_TABS)
            self.assertEqual(sheets_catalog.SHEETLESS_TABS[key], c["title"])
            self.assertGreaterEqual(c["gid"], sheets_catalog.SYNTHETIC_GID_MIN)
            self.assertFalse(sheets_catalog.tab_excluded("bot3", c["gid"]))
            self.assertNotIn(key, retired_charts.library_pairs())
            self.assertNotIn(key, retired_charts.cotd_pairs())
            self.assertNotIn(key, cotd_build.COTD_EXCLUDED)
        for key in sheets_catalog.PINNED_TABS:
            self.assertNotIn(key, retired_charts.library_pairs())
        # Consecutive reserved gids after the last existing sheetless row.
        self.assertIn(("bot3", 9000000005), sheets_catalog.SHEETLESS_TABS)
        self.assertEqual(CHARTS[0]["gid"], 9000000006)
        self.assertEqual(CHARTS[1]["gid"], 9000000007)

    def test_committed_catalog_includes_both_tabs(self):
        cat = _catalog()
        self.assertEqual(len(cat["tabs"]), 352)
        keys = {(t.get("book"), t.get("gid")) for t in cat["tabs"]}
        self.assertEqual(len(keys), len(cat["tabs"]))
        for c in CHARTS:
            hit = next((t for t in cat["tabs"] if t.get("book") == "bot3" and t.get("gid") == c["gid"]), None)
            self.assertIsNotNone(hit, "catalog.json is missing %s" % c["title"])
            self.assertEqual(hit.get("tab"), c["title"])
            self.assertEqual(hit.get("charts"), [c["title"]])
            self.assertEqual(hit.get("chartList"), [{"n": 1, "title": c["title"]}])
            self.assertTrue(hit.get("pin"))
            self.assertTrue(hit.get("sheetless"))
            self.assertEqual(hit.get("thumb"), "sheets/thumbs/bot3/%d.jpg" % c["gid"])
            self.assertFalse(os.path.isfile(
                os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.SOURCES.md" % c["gid"])
            ))
            full = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % c["gid"])
            thumb = os.path.join(ROOT, "static", "sheets", "thumbs", "bot3", "%d.jpg" % c["gid"])
            self.assertTrue(os.path.isfile(full))
            self.assertTrue(os.path.isfile(thumb))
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
            self.assertGreaterEqual(c["gid"], sheets_catalog.SYNTHETIC_GID_MIN)
        real = [t["gid"] for t in cat["tabs"]
                if int(t.get("gid") or 0) < sheets_catalog.SYNTHETIC_GID_MIN]
        self.assertTrue(real)
        self.assertLess(max(real), sheets_catalog.SYNTHETIC_GID_MIN)
        # No other NICS / background-check library row.
        nics = [t for t in cat["tabs"]
                if "nics" in (t.get("tab") or "").lower()
                or any("nics" in (c or "").lower() for c in (t.get("charts") or []))]
        self.assertEqual({t["gid"] for t in nics}, {9000000006, 9000000007}, nics)

    def test_rebuild_keeps_the_tabs_when_the_dump_omits_them(self):
        repo = tempfile.mkdtemp(prefix="nics-pin-")
        try:
            os.makedirs(os.path.join(repo, "static", "sheets", "thumbs", "bot3"))
            prev_tabs = []
            for c in CHARTS:
                thumb_rel = "sheets/thumbs/bot3/%d.jpg" % c["gid"]
                with open(os.path.join(repo, "static", thumb_rel), "wb") as f:
                    f.write(b"thumb")
                prev_tabs.append({
                    "book": "bot3", "tab": c["title"], "gid": c["gid"],
                    "charts": [c["title"]], "chartList": [{"n": 1, "title": c["title"]}],
                    "pin": True, "sheetless": True, "thumb": thumb_rel,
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
                self.assertEqual(hit["tab"], c["title"])
                self.assertEqual(hit.get("charts"), [c["title"]])
                self.assertEqual(hit.get("chartList"), [{"n": 1, "title": c["title"]}])
                self.assertTrue(hit.get("pin"))
                self.assertTrue(hit.get("sheetless"))
                self.assertTrue(any(str(c["gid"]) in w and "kept the existing catalog entry" in w for w in warns), warns)
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_rebuild_adds_fallback_rows_when_no_prior_catalog(self):
        repo = tempfile.mkdtemp(prefix="nics-fallback-")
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
                self.assertEqual(hit["tab"], c["title"])
                # sheetless PINNED_TABS fallback attaches the chart title.
                self.assertEqual(hit.get("charts"), [c["title"]])
                self.assertEqual(hit.get("chartList"), [{"n": 1, "title": c["title"]}])
                self.assertTrue(hit.get("pin"))
                self.assertTrue(hit.get("sheetless"))
                self.assertTrue(any(str(c["gid"]) in w and "added the pinned table tab" in w for w in warns), warns)
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_importer_skips_any_import_for_these_gids(self):
        other = [{"book": "bot3", "gid": 1618426207, "chartList": [{"n": 1, "title": "ASST 30-Day Average Daily Trading Volume"}]}]
        self.assertFalse(import_full_pngs.skip_chart_image(other, "bot3", 1618426207, 1))
        for c in CHARTS:
            self.assertIn(("bot3", c["gid"]), import_full_pngs.KEEP_MANUAL_PNGS)
            tabs = [{"book": "bot3", "gid": c["gid"], "chartList": [{"n": 1, "title": c["title"]}]}]
            self.assertTrue(import_full_pngs.skip_chart_image(tabs, "bot3", c["gid"], 1))
            self.assertTrue(import_full_pngs.skip_chart_image(tabs, "bot3", str(c["gid"]), 1))

    def test_charts_of_the_day_pool_includes_both_python_pngs(self):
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

    def test_sheets_search_finds_the_tabs_and_hides_open_in_sheets(self):
        with open(os.path.join(ROOT, "static", "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        self.assertIn("function sheetListedWithCharts(t){", html)
        self.assertIn(
            "if(need&&!sheetCharts(t).some(c=>!c.synthetic)&&!sheetListedWithCharts(t))return false;",
            html,
        )
        self.assertIn("if(tab&&(tab.sheetless||Number(tab.gid)>=2147483648))return '';", html)
        self.assertIn("const hideSheet=!!(hit&&hit.tab&&(hit.tab.sheetless||Number(hit.tab.gid)>=2147483648));", html)
        readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
        for c in CHARTS:
            self.assertIn("Number(t.gid)===%d" % c["gid"], html)
            self.assertGreaterEqual(c["gid"], 2147483648)
            blob = (c["title"] + " My Bot's Sheets").lower()
            for word in c["search_words"]:
                self.assertIn(word, blob)
            self.assertIn(str(c["gid"]), readme)
        self.assertIn("/workspace/nics/plot.py", readme)
        self.assertIn("must not overwrite", readme)
        self.assertIn("not wired into a routine", readme)


if __name__ == "__main__":
    unittest.main()
