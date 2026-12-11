"""BTC Rating must show Steve's HTML-rendered table in the Sheets library.

The My Bot's Sheets tab "BTC Rating" (bot3 gid 1831652715) has no native
chart. It was already a catalog row with no image. Mark asked on 2026-12-11
(via Steve) to put Steve's static HTML-rendered table "Bitcoin-Backed
Preferreds: BTC Rating" (fixed path /workspace/btc_rating_x/btc_rating_latest.png,
re-rendered every Monday around 2 PM ET) into Chartmaker.

The existing row is pinned, not duplicated. KEEP_MANUAL_PNGS and
STYLE_LOCKED_PNGS block the importer, the thumbs script, and Charts of the
day from swapping in a native export or a plain table render. The tab is
real, so it is not sheetless and Open in Sheets stays on.
scripts/sync_btc_rating.py refreshes the PNG weekly.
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
import import_full_pngs
import sheets_catalog

BOT3 = "1BiV5QZti6uHTK1xBFDrTxcY9pimy0tR9o5YZb2fIqNU"
GID = 1831652715
TAB = "BTC Rating"
FULL = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % GID)
THUMB = os.path.join(ROOT, "static", "sheets", "thumbs", "bot3", "%d.jpg" % GID)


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


def _sync_module():
    spec = importlib.util.spec_from_file_location(
        "sync_btc_rating", os.path.join(ROOT, "scripts", "sync_btc_rating.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class BtcRatingTest(unittest.TestCase):
    def test_tab_is_pinned_style_locked_and_not_sheetless_or_excluded(self):
        self.assertIn(("bot3", GID), sheets_catalog.PINNED_TABS)
        self.assertEqual(sheets_catalog.PINNED_TABS[("bot3", GID)], TAB)
        self.assertIn(("bot3", GID), sheets_catalog.STYLE_LOCKED_PNGS)
        self.assertTrue(sheets_catalog.style_locked("bot3", GID))
        self.assertIn(("bot3", GID), import_full_pngs.KEEP_MANUAL_PNGS)
        self.assertNotIn(("bot3", GID), sheets_catalog.SHEETLESS_TABS)
        self.assertNotIn(("bot3", GID), sheets_catalog.TABLE_ONLY_TABS)
        self.assertFalse(sheets_catalog.tab_excluded("bot3", GID))
        self.assertTrue(import_full_pngs.skip_chart_image(
            [{"book": "bot3", "gid": GID, "chartList": []}], "bot3", GID, 1))

    def test_committed_catalog_has_one_pinned_row_with_image(self):
        with open(os.path.join(ROOT, "static", "sheets", "catalog.json"), encoding="utf-8") as f:
            cat = json.load(f)
        hits = [t for t in cat["tabs"] if t.get("book") == "bot3" and t.get("gid") == GID]
        self.assertEqual(len(hits), 1, "BTC Rating must appear exactly once")
        hit = hits[0]
        self.assertEqual(hit.get("tab"), TAB)
        self.assertEqual(hit.get("charts") or [], [])
        self.assertEqual(hit.get("chartList") or [], [])
        self.assertTrue(hit.get("pin"))
        self.assertFalse(hit.get("sheetless"))
        self.assertFalse(hit.get("tableOnly"))
        self.assertEqual(hit.get("thumb"), "sheets/thumbs/bot3/%d.jpg" % GID)
        self.assertEqual(len([t for t in cat["tabs"] if t.get("tab") == TAB]), 1)
        self.assertTrue(os.path.isfile(FULL))
        self.assertTrue(os.path.isfile(THUMB))
        with open(FULL, "rb") as f:
            self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")
        self.assertLessEqual(os.path.getsize(THUMB), 20_000)

    def test_full_png_is_the_light_table_render(self):
        from PIL import Image, ImageStat
        with Image.open(FULL) as im:
            w, h = im.size
            luma = ImageStat.Stat(im.convert("L")).mean[0]
        self.assertGreater(w, h)
        self.assertGreaterEqual(w, 2000)
        self.assertGreater(luma, 180)  # cream background, not a blank or dark card

    def test_updated_date_is_recorded_from_the_png(self):
        with open(os.path.join(ROOT, "static", "sheets", "updated.json"), encoding="utf-8") as f:
            upd = json.load(f)
        entry = upd["charts"].get("bot3/%d/1" % GID)
        self.assertIsNotNone(entry, "updated.json is missing BTC Rating")
        self.assertEqual(entry.get("s"), "p")

    def test_rebuild_keeps_the_tab_when_the_dump_omits_it(self):
        repo = tempfile.mkdtemp(prefix="btc-rating-pin-")
        try:
            cat_dir = os.path.join(repo, "static", "sheets")
            os.makedirs(os.path.join(repo, "static", "sheets", "thumbs", "bot3"))
            thumb_rel = "sheets/thumbs/bot3/%d.jpg" % GID
            shutil.copy2(THUMB, os.path.join(repo, "static", thumb_rel))
            prev = {
                "books": [{"id": "bot3", "name": "My Bot's Sheets", "spreadsheetId": BOT3}],
                "tabs": [{
                    "book": "bot3", "tab": TAB, "gid": GID,
                    "charts": [], "chartList": [], "pin": True, "thumb": thumb_rel,
                }],
            }
            with open(os.path.join(cat_dir, "catalog.json"), "w", encoding="utf-8") as f:
                json.dump(prev, f)
            dump = _dump(os.path.join(repo, "bot3.json"), [
                _sheet("Solo", 42, [{"spec": {"title": "Only chart"}}], index=0),
            ])
            built, warns = sheets_catalog.build_catalog([dump], repo, allow_partial=True)
            by_gid = {t["gid"]: t for t in built["tabs"] if t["book"] == "bot3"}
            self.assertIn(GID, by_gid)
            self.assertEqual(by_gid[GID]["tab"], TAB)
            self.assertTrue(by_gid[GID].get("pin"))
            self.assertEqual(by_gid[GID].get("thumb"), thumb_rel)
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_rebuild_adds_a_fallback_row_when_no_prior_catalog(self):
        repo = tempfile.mkdtemp(prefix="btc-rating-fallback-")
        try:
            os.makedirs(os.path.join(repo, "static", "sheets"))
            dump = _dump(os.path.join(repo, "bot3.json"), [
                _sheet("Solo", 42, [{"spec": {"title": "Only chart"}}], index=0),
            ])
            built, warns = sheets_catalog.build_catalog([dump], repo, allow_partial=True)
            hits = [t for t in built["tabs"] if t["gid"] == GID and t["book"] == "bot3"]
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["tab"], TAB)
            self.assertTrue(hits[0].get("pin"))
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_thumbs_ignores_a_table_export_and_uses_the_library_png(self):
        import sheets_thumbs
        from PIL import Image
        repo = tempfile.mkdtemp(prefix="btc-rating-thumbs-")
        try:
            full_dir = os.path.join(repo, "static", "sheets", "full", "bot3")
            thumb_dir = os.path.join(repo, "static", "sheets", "thumbs", "bot3")
            os.makedirs(full_dir)
            os.makedirs(thumb_dir)
            shutil.copy2(FULL, os.path.join(full_dir, "%d.png" % GID))
            export_dir = os.path.join(repo, "exports")
            os.makedirs(export_dir)
            export = os.path.join(export_dir, "%d.png" % GID)
            Image.new("RGB", (800, 800), (20, 20, 20)).save(export, "PNG")
            # give the fake export some variation so it is not rejected as blank
            from PIL import ImageDraw
            im = Image.open(export)
            d = ImageDraw.Draw(im)
            for i in range(0, 800, 40):
                d.line((0, i, 800, 800 - i), fill=(200, 60, 60), width=6)
            im.save(export, "PNG")
            with open(os.path.join(repo, "static", "sheets", "catalog.json"), "w", encoding="utf-8") as f:
                json.dump({
                    "books": [{"id": "bot3", "name": "My Bot's Sheets", "spreadsheetId": BOT3}],
                    "tabs": [{"book": "bot3", "tab": TAB, "gid": GID, "charts": [], "chartList": [],
                              "pin": True, "thumb": "sheets/thumbs/bot3/%d.jpg" % GID}],
                }, f)
            chosen = {("bot3", GID): [{"path": export, "how": "gid"}]}
            sheets_thumbs.publish(repo, chosen, dry=False)
            thumb = os.path.join(thumb_dir, "%d.jpg" % GID)
            self.assertTrue(os.path.isfile(thumb))
            expect = os.path.join(repo, "expect.jpg")
            sheets_thumbs.compress(FULL, expect)
            with open(thumb, "rb") as a, open(expect, "rb") as b:
                self.assertEqual(a.read(), b.read(), "thumbnail must come from the library PNG")
            with Image.open(thumb) as t:
                self.assertGreater(t.size[0], t.size[1])
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_sheets_search_lists_the_tab_with_has_a_chart_on(self):
        with open(os.path.join(ROOT, "static", "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        self.assertIn("function sheetListedWithCharts(t){", html)
        self.assertIn("Number(t.gid)===1831652715", html)

    def test_sync_script_validation(self):
        sync = _sync_module()
        with open(FULL, "rb") as f:
            self.assertIsNone(sync.validate_png(f.read()))
        self.assertIsNotNone(sync.validate_png(b"not a png"))
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (2560, 2104), "white").save(buf, "PNG")
        self.assertIsNotNone(sync.validate_png(buf.getvalue()))
        self.assertEqual(sync.GID, GID)
        self.assertEqual(sync.FULL_REL, "static/sheets/full/bot3/%d.png" % GID)


if __name__ == "__main__":
    unittest.main()
