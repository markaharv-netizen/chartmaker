"""US interest expense chart must show as a sheetless, pinned library chart.

"US interest expense on federal debt ($B, fiscal year)" is Steve's static
matplotlib column chart: FY18-FY26 actuals (U.S. Treasury Fiscal Data) plus
OMB FY2027 budget estimates for FY27-FY31. There is no Google Sheet tab
behind it, so the bot3 row (reserved gid 9000000012) is sheetless and Open
in Sheets is hidden. Mark asked on 2026-12-11 (via Steve) to put it in
Chartmaker. PINNED_TABS keeps the row through catalog rebuilds;
KEEP_MANUAL_PNGS and STYLE_LOCKED_PNGS block the importer, the thumbs
script, and Charts of the day from swapping in another image.
scripts/sync_us_interest.py refreshes the PNG when Steve's file changes.
The older bot experiments 2 tab "89 US interest expense" (gid 1135406116)
has the same title but actuals only and is a separate row.
"""
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import cotd_build
import import_full_pngs
import retired_charts
import sheets_catalog

BOT3 = "1BiV5QZti6uHTK1xBFDrTxcY9pimy0tR9o5YZb2fIqNU"
GID = 9000000012
TITLE = "US interest expense on federal debt ($B, fiscal year)"
FULL = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % GID)
THUMB = os.path.join(ROOT, "static", "sheets", "thumbs", "bot3", "%d.jpg" % GID)


def _sync_module():
    spec = importlib.util.spec_from_file_location(
        "sync_us_interest", os.path.join(ROOT, "scripts", "sync_us_interest.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class UsInterestTest(unittest.TestCase):
    def test_row_is_pinned_sheetless_style_locked_and_not_excluded(self):
        key = ("bot3", GID)
        self.assertEqual(sheets_catalog.PINNED_TABS.get(key), TITLE)
        self.assertEqual(sheets_catalog.SHEETLESS_TABS.get(key), TITLE)
        self.assertIn(key, sheets_catalog.STYLE_LOCKED_PNGS)
        self.assertTrue(sheets_catalog.style_locked("bot3", GID))
        self.assertIn(key, import_full_pngs.KEEP_MANUAL_PNGS)
        self.assertFalse(sheets_catalog.tab_excluded("bot3", GID))
        self.assertNotIn(key, retired_charts.library_pairs())
        self.assertNotIn(key, retired_charts.cotd_pairs())
        self.assertTrue(import_full_pngs.skip_chart_image(
            [{"book": "bot3", "gid": GID, "chartList": [{"n": 1, "title": TITLE}]}], "bot3", GID, 1))
        # Next reserved sheetless gid, not used by another row.
        self.assertIn(("bot3", 9000000011), sheets_catalog.SHEETLESS_TABS)
        others = [k for k in sheets_catalog.SHEETLESS_TABS if k[1] == GID]
        self.assertEqual(len(others), 1)

    def test_committed_catalog_has_one_sheetless_row_with_image(self):
        with open(os.path.join(ROOT, "static", "sheets", "catalog.json"), encoding="utf-8") as f:
            cat = json.load(f)
        hits = [t for t in cat["tabs"] if t.get("gid") == GID]
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertEqual(hit.get("book"), "bot3")
        self.assertEqual(hit.get("tab"), TITLE)
        self.assertEqual(hit.get("charts"), [TITLE])
        self.assertEqual(hit.get("chartList"), [{"n": 1, "title": TITLE}])
        self.assertTrue(hit.get("pin"))
        self.assertTrue(hit.get("sheetless"))
        self.assertEqual(hit.get("thumb"), "sheets/thumbs/bot3/%d.jpg" % GID)
        self.assertEqual(len(cat["tabs"]), 341)
        self.assertTrue(os.path.isfile(FULL))
        self.assertTrue(os.path.isfile(THUMB))
        with open(FULL, "rb") as f:
            self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")
        self.assertLessEqual(os.path.getsize(THUMB), 20_000)
        self.assertFalse(cotd_build.file_is_blank(FULL))

    def test_full_png_is_steves_column_chart(self):
        from PIL import Image
        with Image.open(FULL) as im:
            self.assertEqual(im.size, (1920, 1080))

    def test_updated_date_and_cadence(self):
        with open(os.path.join(ROOT, "static", "sheets", "updated.json"), encoding="utf-8") as f:
            upd = json.load(f)
        entry = upd["charts"].get("bot3/%d/1" % GID)
        self.assertIsNotNone(entry)
        self.assertEqual(entry.get("s"), "p")
        with open(os.path.join(ROOT, "static", "sheets", "cadence.json"), encoding="utf-8") as f:
            cad = json.load(f)
        self.assertEqual(cad["tabs"]["bot3/%d" % GID]["c"], "not on a schedule")

    def test_rebuild_restores_the_sheetless_row(self):
        repo = tempfile.mkdtemp(prefix="us-interest-pin-")
        try:
            os.makedirs(os.path.join(repo, "static", "sheets"))
            dump = os.path.join(repo, "bot3.json")
            with open(dump, "w", encoding="utf-8") as f:
                json.dump({
                    "spreadsheetId": BOT3,
                    "properties": {"title": "My Bot's Sheets"},
                    "sheets": [{"properties": {"title": "Solo", "sheetId": 42, "index": 0},
                                "charts": [{"spec": {"title": "Only chart"}}]}],
                }, f)
            built, warns = sheets_catalog.build_catalog([dump], repo, allow_partial=True)
            hits = [t for t in built["tabs"] if t.get("book") == "bot3" and t.get("gid") == GID]
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["tab"], TITLE)
            self.assertTrue(hits[0].get("pin"))
            self.assertTrue(hits[0].get("sheetless"))
            self.assertEqual(hits[0].get("chartList"), [{"n": 1, "title": TITLE}])
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_thumbs_ignores_another_image_and_uses_the_library_png(self):
        import sheets_thumbs
        from PIL import Image, ImageDraw
        repo = tempfile.mkdtemp(prefix="us-interest-thumbs-")
        try:
            full_dir = os.path.join(repo, "static", "sheets", "full", "bot3")
            thumb_dir = os.path.join(repo, "static", "sheets", "thumbs", "bot3")
            os.makedirs(full_dir)
            os.makedirs(thumb_dir)
            shutil.copy2(FULL, os.path.join(full_dir, "%d.png" % GID))
            export_dir = os.path.join(repo, "exports")
            os.makedirs(export_dir)
            export = os.path.join(export_dir, "%d.png" % GID)
            im = Image.new("RGB", (800, 800), (20, 20, 20))
            d = ImageDraw.Draw(im)
            for i in range(0, 800, 40):
                d.line((0, i, 800, 800 - i), fill=(200, 60, 60), width=6)
            im.save(export, "PNG")
            with open(os.path.join(repo, "static", "sheets", "catalog.json"), "w", encoding="utf-8") as f:
                json.dump({
                    "books": [{"id": "bot3", "name": "My Bot's Sheets", "spreadsheetId": BOT3}],
                    "tabs": [{"book": "bot3", "tab": TITLE, "gid": GID, "charts": [TITLE],
                              "chartList": [{"n": 1, "title": TITLE}], "pin": True, "sheetless": True,
                              "thumb": "sheets/thumbs/bot3/%d.jpg" % GID}],
                }, f)
            sheets_thumbs.publish(repo, {("bot3", GID): [{"path": export, "how": "gid"}]}, dry=False)
            thumb = os.path.join(thumb_dir, "%d.jpg" % GID)
            self.assertTrue(os.path.isfile(thumb))
            expect = os.path.join(repo, "expect.jpg")
            sheets_thumbs.compress(FULL, expect)
            with open(thumb, "rb") as a, open(expect, "rb") as b:
                self.assertEqual(a.read(), b.read(), "thumbnail must come from the library PNG")
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_page_hides_open_in_sheets_for_sheetless_rows(self):
        with open(os.path.join(ROOT, "static", "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        self.assertIn("if(tab&&(tab.sheetless||Number(tab.gid)>=2147483648))return '';", html)
        self.assertIn("Number(t.gid)===9000000012", html)

    def test_sync_script_targets_and_validation(self):
        sync = _sync_module()
        self.assertEqual(sync.GID, GID)
        self.assertTrue(sync.SHEETLESS)
        self.assertEqual(sync.SOURCE, "/workspace/us_interest/steve/us_interest_latest.png")
        self.assertEqual(sync.STATE_DIR, "/workspace/us_interest_chartmaker_sync")
        self.assertEqual(sync.FULL_REL, "static/sheets/full/bot3/%d.png" % GID)
        with open(FULL, "rb") as f:
            self.assertIsNone(sync.validate_png(f.read()))
        self.assertIsNotNone(sync.validate_png(b"not a png"))
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (1920, 1080), "white").save(buf, "PNG")
        self.assertIsNotNone(sync.validate_png(buf.getvalue()))


if __name__ == "__main__":
    unittest.main()
