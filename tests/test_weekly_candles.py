"""Weekly candlestick charts must show as sheetless, pinned library charts.

"Bitcoin Weekly Candles" is Steve's static Python candlestick chart of the
last 12 completed weekly BTC-USD candles from Coinbase (black background,
native 16:9 landscape, 2400x1350). There is no Google Sheet tab behind it,
so the bot3 row (reserved gid 9000000013) is sheetless and Open in Sheets is
hidden. Mark asked on 2026-12-13 (via Steve) to put it in Chartmaker.
PINNED_TABS keeps the row through catalog rebuilds; KEEP_MANUAL_PNGS and
STYLE_LOCKED_PNGS block the importer, the thumbs script, and Charts of the
day from swapping in another image. scripts/sync_weekly_candles.py
refreshes the PNG weekly after Steve's Sunday re-render.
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
CHARTS = [(9000000013, "Bitcoin Weekly Candles", "btc"), (9000000014, "MSTR Weekly Candles", "mstr"),
          (9000000015, "SPCX Weekly Candles", "spcx"), (9000000016, "TSLA Weekly Candles", "tsla")]
GID = 9000000013
TITLE = "Bitcoin Weekly Candles"
FULL = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % GID)
THUMB = os.path.join(ROOT, "static", "sheets", "thumbs", "bot3", "%d.jpg" % GID)


def _sync_module():
    spec = importlib.util.spec_from_file_location(
        "sync_weekly_candles", os.path.join(ROOT, "scripts", "sync_weekly_candles.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class BtcWeeklyCandlesTest(unittest.TestCase):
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
        self.assertIn(("bot3", 9000000012), sheets_catalog.SHEETLESS_TABS)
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
        self.assertEqual(len(cat["tabs"]), 326)
        self.assertTrue(os.path.isfile(FULL))
        self.assertTrue(os.path.isfile(THUMB))
        with open(FULL, "rb") as f:
            self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")
        self.assertLessEqual(os.path.getsize(THUMB), 20_000)
        self.assertFalse(cotd_build.file_is_blank(FULL))

    def test_full_png_is_steves_16x9_candlestick_chart(self):
        from PIL import Image, ImageDraw
        with Image.open(FULL) as im:
            w, h = im.size
        self.assertGreater(w, h)
        self.assertAlmostEqual(w / h, 16 / 9, delta=0.04)
        self.assertGreaterEqual(w, 1200)

    def test_updated_date_and_cadence(self):
        with open(os.path.join(ROOT, "static", "sheets", "updated.json"), encoding="utf-8") as f:
            upd = json.load(f)
        entry = upd["charts"].get("bot3/%d/1" % GID)
        self.assertIsNotNone(entry)
        self.assertEqual(entry.get("s"), "p")
        with open(os.path.join(ROOT, "static", "sheets", "cadence.json"), encoding="utf-8") as f:
            cad = json.load(f)
        self.assertEqual(cad["tabs"]["bot3/%d" % GID]["c"], "updates weekly")

    def test_rebuild_restores_the_sheetless_row(self):
        repo = tempfile.mkdtemp(prefix="btc-weekly-candles-pin-")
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
        repo = tempfile.mkdtemp(prefix="btc-weekly-candles-thumbs-")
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
        for gid, _, _ in CHARTS:
            self.assertIn("Number(t.gid)===%d" % gid, html)

    def test_sync_script_targets_and_validation(self):
        sync = _sync_module()
        # The four weekly candles come first; Tesla Robotaxi miles (9000000010) was added 2026-12-13.
        self.assertEqual([c["gid"] for c in sync.CHARTS][:4], [c[0] for c in CHARTS])
        self.assertEqual([c["gid"] for c in sync.CHARTS][4:], [9000000010])
        self.assertEqual([c["source"] for c in sync.CHARTS][1:4], ["/workspace/btc_weekly_candles/%s_weekly_candles.png" % c[2] for c in CHARTS[1:]])
        self.assertEqual(sync.CHARTS[4]["source"], "/workspace/robotaxi_miles/robotaxi_miles.png")
        self.assertTrue(sync.SHEETLESS)
        self.assertEqual(sync.CHARTS[0]["source"], "/workspace/btc_weekly_candles/btc_weekly_candles.png")
        self.assertEqual(sync.STATE_DIR, "/workspace/btc_weekly_candles_chartmaker_sync")
        self.assertEqual(sync.full_rel(GID), "static/sheets/full/bot3/%d.png" % GID)
        with open(FULL, "rb") as f:
            self.assertIsNone(sync.validate_png(f.read()))
        self.assertIsNotNone(sync.validate_png(b"not a png"))
        from PIL import Image, ImageDraw
        buf = io.BytesIO()
        Image.new("RGB", (1920, 1080), "white").save(buf, "PNG")
        self.assertIsNotNone(sync.validate_png(buf.getvalue()))

    def test_sync_accepts_16x9_landscape_and_refuses_other_shapes(self):
        sync = _sync_module()
        from PIL import Image, ImageDraw

        def png(w, h):
            with Image.open(FULL) as src:
                im = src.convert("RGB").resize((w, h))
            buf = io.BytesIO()
            im.save(buf, "PNG")
            return buf.getvalue()

        self.assertIsNone(sync.validate_png(png(1920, 1080)))  # 16:9 landscape
        self.assertIsNotNone(sync.validate_png(png(1350, 2400)))  # portrait
        self.assertIsNotNone(sync.validate_png(png(1600, 1600)))  # square
        self.assertIsNotNone(sync.validate_png(b""))  # empty


    def test_all_four_rows_are_registered(self):
        with open(os.path.join(ROOT, "static", "sheets", "catalog.json"), encoding="utf-8") as f:
            cat = json.load(f)
        for gid, title, key in CHARTS:
            with self.subTest(title=title):
                k = ("bot3", gid)
                self.assertEqual(sheets_catalog.PINNED_TABS.get(k), title)
                self.assertEqual(sheets_catalog.SHEETLESS_TABS.get(k), title)
                self.assertIn(k, sheets_catalog.STYLE_LOCKED_PNGS)
                self.assertIn(k, import_full_pngs.KEEP_MANUAL_PNGS)
                hits = [t for t in cat["tabs"] if t.get("gid") == gid]
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0].get("tab"), title)
                self.assertTrue(hits[0].get("pin") and hits[0].get("sheetless"))
                full = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % gid)
                from PIL import Image
                with Image.open(full) as im:
                    w, h = im.size
                self.assertGreater(w, h)
                self.assertAlmostEqual(w / h, 16 / 9, delta=0.04)
                self.assertTrue(os.path.isfile(os.path.join(ROOT, "static", "sheets", "thumbs", "bot3", "%d.jpg" % gid)))
                self.assertTrue(os.path.isfile(os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.SOURCES.md" % gid)))


if __name__ == "__main__":
    unittest.main()
