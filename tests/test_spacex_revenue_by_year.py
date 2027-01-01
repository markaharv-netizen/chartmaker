"""The older SpaceX revenue by year chart is retired from Chartmaker.

Its Google Sheets tab was retained, so rebuilding the catalog must not restore it.
The newer SpaceX revenue vs. capex chart remains.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import cotd_build
import import_full_pngs
import retired_charts
import sheets_catalog

BOT2 = "1wlWT_RRprgy3KrvWuBR49xr_LVxZAZCxSLZ_bBolbdQ"
GID = 818663135
CHART_ID = 354143861
TAB = "96 SpaceX revenue by year"
CHART = "SpaceX revenue by year: actuals (2023–2025) & estimates (2026–2028)"


def load(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return json.load(f)


class SpacexRevenueByYearTest(unittest.TestCase):
    def test_retired_chart_is_absent_and_replacement_remains(self):
        pair = ("bot2", GID)
        self.assertIn(pair, retired_charts.library_pairs())
        self.assertTrue(sheets_catalog.tab_excluded(*pair))
        self.assertNotIn(pair, sheets_catalog.PINNED_TABS)
        self.assertNotIn(pair, import_full_pngs.KEEP_MANUAL_PNGS)
        cat = load("static", "sheets", "catalog.json")
        keys = {(t.get("book"), t.get("gid")) for t in cat["tabs"]}
        self.assertEqual(len(keys), len(cat["tabs"]))
        self.assertNotIn(pair, keys)
        self.assertIn(("bot3", 9000000067), keys)
        self.assertEqual(len(cat["tabs"]), 356)
        for rel in (
            "data/charts/bot2/818663135.csv",
            "static/sheets/data/bot2/818663135.json",
            "static/sheets/full/bot2/818663135.png",
            "static/sheets/thumbs/bot2/818663135.jpg",
        ):
            self.assertFalse(os.path.exists(os.path.join(ROOT, rel)), rel)
        index = load("static", "sheets", "data", "index.json")
        self.assertFalse(any((c.get("book"), c.get("gid")) == pair for c in index["charts"]))
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "static", "sheets", "full", "bot3", "9000000067.png")))
        pool = cotd_build.pool_items(cat, ROOT)
        self.assertFalse(any((it["book"], it["gid"]) == pair for it in pool))

    def test_rebuild_does_not_restore_retained_sheet_tab(self):
        book, rows, hidden, excluded = sheets_catalog.one({
            "spreadsheetId": BOT2,
            "properties": {"title": "bot experiments 2"},
            "sheets": [{
                "properties": {"title": TAB, "sheetId": GID, "index": 0, "hidden": False},
                "charts": [{"spec": {"title": CHART}, "chartId": CHART_ID}],
            }],
        })
        self.assertFalse(any(t["gid"] == GID for t in rows))
        self.assertEqual(excluded, 1)
        with tempfile.TemporaryDirectory(prefix="spacex-revenue-retired-") as repo:
            os.makedirs(os.path.join(repo, "static", "sheets"))
            dump = os.path.join(repo, "bot2.json")
            with open(dump, "w", encoding="utf-8") as f:
                json.dump({
                    "spreadsheetId": BOT2,
                    "properties": {"title": "bot experiments 2"},
                    "sheets": [{
                        "properties": {"title": "Solo", "sheetId": 42, "index": 0},
                        "charts": [{"spec": {"title": "Only chart"}}],
                    }],
                }, f)
            built, warns = sheets_catalog.build_catalog([dump], repo, allow_partial=True)
            self.assertFalse(any(t.get("book") == "bot2" and t["gid"] == GID for t in built["tabs"]))


if __name__ == "__main__":
    unittest.main()
