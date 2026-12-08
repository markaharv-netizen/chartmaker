"""bot2 "98 ETF buyers paper losses" (gid 2038679142): light Python render.

Chartmaker shows a light-style Python render (off-white background, orange
#F7931A BTC price line, thick deep-teal #1F5F6B ETF cost-basis line, soft rose
shading where price is below cost basis, end labels, source line) titled
"Spot Bitcoin ETF Buyers Are Underwater". The tab is pinned, and
KEEP_MANUAL_PNGS stops Monday's native Sheets export from overwriting the PNG.
The interactive bundle has the two lines in the same colors; the renderer has
no between-series shading, so the shading lives in the PNG only. The cadence
label is "updates weekly" (Steve's Saturday refresh). The PNG itself is not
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

GID = 2038679142
TAB = "98 ETF buyers paper losses"
CHART = "Spot Bitcoin ETF Buyers Are Underwater"


def _load(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return json.load(f)


class EtfPaperLossesTest(unittest.TestCase):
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

    def test_interactive_lines_use_the_light_style_colors(self):
        doc = _load("static", "sheets", "data", "bot2", "%d.json" % GID)
        self.assertEqual(doc.get("type"), "line")
        self.assertEqual(doc.get("title"), CHART)
        self.assertEqual(doc["x"].get("title"), "")
        colors = [s.get("color") for s in doc["series"]]
        self.assertEqual(colors, ["#F7931A", "#1F5F6B"])
        self.assertEqual(len(doc["categories"]), len(doc["series"][0]["data"]))
        self.assertEqual(doc["categories"][0], "2024-01-11")
        idx = _load("static", "sheets", "data", "index.json")
        self.assertTrue(any(c.get("book") == "bot2" and c.get("gid") == GID for c in idx["charts"]))

    def test_cadence_is_weekly(self):
        doc = _load("static", "sheets", "cadence.json")
        self.assertEqual(cadence.resolve(doc, "bot2", GID, 1)[0], "updates weekly")


if __name__ == "__main__":
    unittest.main()
