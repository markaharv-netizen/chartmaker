"""bot2 "99 TSLA per SPCX ratio" (gid 8440843): violet Python render.

Chartmaker shows a Python render (violet #6D28D9 line on a lavender-white
#F5F3FA background, end label with the latest ratio, "Merger talks ended"
annotation at Dec 7, 2026, y-axis title, source "Source: Yahoo Finance") titled
"TSLA/SPCX price ratio: SPCX shares per 1 TSLA share". The sheet tab has no
native chart; the tab is pinned and KEEP_MANUAL_PNGS protects the PNG. The
interactive bundle has the one ratio line in violet. The cadence label is
"updates daily" (daily native Python refresh from Yahoo Finance closes). The PNG is not
hash-locked because the Saturday refresh replaces it.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import cadence
import import_full_pngs
import sheets_catalog

GID = 8440843
TAB = "99 TSLA per SPCX ratio"
CHART = "TSLA/SPCX price ratio: SPCX shares per 1 TSLA share"


def _load(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return json.load(f)


class TslaSpcxRatioTest(unittest.TestCase):
    def test_pinned_and_manual_png(self):
        self.assertEqual(sheets_catalog.PINNED_TABS.get(("bot2", GID)), TAB)
        self.assertIn(("bot2", GID), import_full_pngs.KEEP_MANUAL_PNGS)

    def test_catalog_row(self):
        cat = _load("static", "sheets", "catalog.json")
        hit = next((t for t in cat["tabs"] if t.get("book") == "bot2" and t.get("gid") == GID), None)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.get("tab"), TAB)
        self.assertEqual(hit.get("chartList"), [{"n": 1, "title": CHART}])
        self.assertTrue(hit.get("pin"))
        self.assertEqual(hit.get("thumb"), "sheets/thumbs/bot2/%d.jpg" % GID)
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "static", "sheets", "full", "bot2", "%d.png" % GID)))
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "static", "sheets", "thumbs", "bot2", "%d.jpg" % GID)))

    def test_interactive_line_is_violet(self):
        doc = _load("static", "sheets", "data", "bot2", "%d.json" % GID)
        self.assertEqual(doc.get("type"), "line")
        self.assertEqual(doc.get("title"), CHART)
        self.assertEqual(doc["x"].get("title"), "")
        self.assertEqual(doc["y"][0].get("title"), "SPCX shares per 1 TSLA share")
        self.assertEqual(len(doc["series"]), 1)
        self.assertEqual(doc["series"][0].get("color"), "#6D28D9")
        cats = doc["categories"]
        data = doc["series"][0]["data"]
        self.assertEqual(len(cats), len(data))
        self.assertEqual(cats[0], "2026-06-12")
        self.assertEqual(cats, sorted(cats))
        idx = _load("static", "sheets", "data", "index.json")
        self.assertTrue(any(c.get("book") == "bot2" and c.get("gid") == GID for c in idx["charts"]))

    def test_cadence_is_daily(self):
        doc = _load("static", "sheets", "cadence.json")
        self.assertEqual(cadence.resolve(doc, "bot2", GID, 1)[0], "updates daily")


if __name__ == "__main__":
    unittest.main()
