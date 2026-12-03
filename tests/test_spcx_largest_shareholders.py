"""SPCX Largest Shareholders must show Steve's styled PNG in the Sheets library.

The My Bot's Sheets tab (gid 1088933824) has no native chart, so Chartmaker
used to render it as a TABLE placeholder. The library serves Steve's dark
"Who Owns SpaceX (SPCX)?" card from /workspace/spcx_holders/png_x.py, not a
plain table render. Monday's exporter skips the tab because it is chartless;
KEEP_MANUAL_PNGS and STYLE_LOCKED_PNGS block the importer, the thumbs script,
and Charts of the day from overwriting that card. The tab is real, so it is
not sheetless and Open in Sheets stays on. Pin it so a truncated dump cannot
drop it.
"""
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
GID = 1088933824
TAB = "SPCX Largest Shareholders"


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


class SpcxLargestShareholdersTest(unittest.TestCase):
    def test_tab_is_pinned_and_not_sheetless_or_excluded(self):
        self.assertIn(("bot3", GID), sheets_catalog.PINNED_TABS)
        self.assertEqual(sheets_catalog.PINNED_TABS[("bot3", GID)], TAB)
        self.assertNotIn(("bot3", GID), sheets_catalog.SHEETLESS_TABS)
        self.assertFalse(sheets_catalog.tab_excluded("bot3", GID))
        for key in sheets_catalog.PINNED_TABS:
            self.assertNotIn(key, sheets_catalog.EXCLUDED_TABS)

    def test_committed_catalog_includes_the_tab_and_png(self):
        path = os.path.join(ROOT, "static", "sheets", "catalog.json")
        with open(path, encoding="utf-8") as f:
            cat = json.load(f)
        hit = next((t for t in cat["tabs"] if t.get("book") == "bot3" and t.get("gid") == GID), None)
        self.assertIsNotNone(hit, "catalog.json is missing SPCX Largest Shareholders")
        self.assertEqual(hit.get("tab"), TAB)
        self.assertEqual(hit.get("charts") or [], [])
        self.assertEqual(hit.get("chartList") or [], [])
        self.assertTrue(hit.get("pin"))
        self.assertFalse(hit.get("sheetless"))
        self.assertEqual(hit.get("thumb"), "sheets/thumbs/bot3/%d.jpg" % GID)
        full = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % GID)
        thumb = os.path.join(ROOT, "static", "sheets", "thumbs", "bot3", "%d.jpg" % GID)
        self.assertTrue(os.path.isfile(full))
        self.assertTrue(os.path.isfile(thumb))
        with open(full, "rb") as f:
            self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")
        self.assertLessEqual(os.path.getsize(thumb), 20_000)

    def test_full_png_is_steves_styled_card(self):
        from PIL import Image, ImageStat
        full = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % GID)
        with Image.open(full) as im:
            w, h = im.size
            luma = ImageStat.Stat(im.convert("L")).mean[0]
        # Steve's "Who Owns SpaceX (SPCX)?" card is a dark square, not a
        # wide white table render.
        self.assertEqual((w, h), (1200, 1200))
        self.assertLess(luma, 80)

    def test_keep_manual_png_blocks_importer(self):
        self.assertIn(("bot3", GID), import_full_pngs.KEEP_MANUAL_PNGS)
        self.assertTrue(sheets_catalog.style_locked("bot3", GID))
        self.assertTrue(sheets_catalog.style_locked("bot3", str(GID)))
        self.assertIn(("bot3", GID), sheets_catalog.STYLE_LOCKED_PNGS)
        self.assertTrue(import_full_pngs.skip_chart_image(
            [{"book": "bot3", "gid": GID, "chartList": []}], "bot3", GID, 1))
        self.assertTrue(import_full_pngs.skip_chart_image(
            [{"book": "bot3", "gid": GID, "chartList": []}], "bot3", str(GID), 1))

    def test_generator_keeps_a_chartless_tab_from_the_dump(self):
        book, rows, hidden, excluded = sheets_catalog.one({
            "spreadsheetId": BOT3,
            "properties": {"title": "My Bot's Sheets"},
            "sheets": [
                _sheet("Other", 1, [{"spec": {"title": "A chart"}}], index=0),
                _sheet(TAB, GID, [], index=1),
            ],
        })
        self.assertEqual(book["id"], "bot3")
        self.assertEqual(hidden, 0)
        self.assertEqual(excluded, 0)
        hit = next(t for t in rows if t["gid"] == GID)
        self.assertEqual(hit["tab"], TAB)
        self.assertEqual(hit["charts"], [])
        self.assertEqual(hit["chartList"], [])

    def test_rebuild_keeps_the_tab_when_the_dump_omits_it(self):
        repo = tempfile.mkdtemp(prefix="spcx-holders-pin-")
        try:
            cat_dir = os.path.join(repo, "static", "sheets")
            os.makedirs(os.path.join(repo, "static", "sheets", "thumbs", "bot3"))
            thumb_rel = "sheets/thumbs/bot3/%d.jpg" % GID
            with open(os.path.join(repo, "static", thumb_rel), "wb") as f:
                f.write(b"thumb")
            prev = {
                "books": [{"id": "bot3", "name": "My Bot's Sheets", "spreadsheetId": BOT3}],
                "tabs": [{
                    "book": "bot3", "tab": TAB, "gid": GID,
                    "charts": [], "chartList": [], "thumb": thumb_rel,
                }],
            }
            with open(os.path.join(cat_dir, "catalog.json"), "w", encoding="utf-8") as f:
                json.dump(prev, f)
            dump = _dump(os.path.join(repo, "bot3.json"), [
                _sheet("Solo", 42, [{"spec": {"title": "Only chart"}}], index=0),
            ])
            built, warns = sheets_catalog.build_catalog([dump], repo, allow_partial=True)
            by_gid = {t["gid"]: t for t in built["tabs"]}
            self.assertIn(42, by_gid)
            self.assertIn(GID, by_gid)
            self.assertEqual(by_gid[GID]["tab"], TAB)
            self.assertEqual(by_gid[GID].get("charts") or [], [])
            self.assertEqual(by_gid[GID].get("chartList") or [], [])
            self.assertEqual(by_gid[GID].get("thumb"), thumb_rel)
            self.assertTrue(by_gid[GID].get("pin"))
            self.assertFalse(by_gid[GID].get("sheetless"))
            self.assertTrue(any(str(GID) in w and "kept the existing catalog entry" in w for w in warns), warns)
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_sheets_search_and_open_in_sheet_stay_tied_to_the_tab(self):
        with open(os.path.join(ROOT, "static", "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        self.assertIn("function sheetListedWithCharts(t){", html)
        self.assertIn("Number(t.gid)===1088933824", html)
        self.assertIn(
            "if(tab&&(tab.sheetless||Number(tab.gid)>=2147483648))return '';",
            html,
        )
        tab = {"book": "bot3", "tab": TAB, "gid": GID, "charts": [], "chartList": []}
        self.assertFalse(bool(tab.get("sheetless")))
        blob = (tab["tab"] + " My Bot's Sheets").lower()
        self.assertIn("spcx largest shareholders", blob)

    def test_today_cotd_card_has_a_preview_when_present(self):
        path = os.path.join(ROOT, "static", "cotd", "today.json")
        with open(path, encoding="utf-8") as f:
            today = json.load(f)
        cards = list(today.get("picks") or []) + list(today.get("items") or [])
        hit = next((c for c in cards if "SPCX Largest Shareholders" in json.dumps(c)), None)
        if hit is None:
            return
        image = hit.get("image")
        self.assertTrue(image, "COTD card for SPCX Largest Shareholders has no preview image")
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "static", image)), image)

    def test_thumbs_ignores_a_table_export_and_uses_the_library_png(self):
        import sheets_thumbs
        from PIL import Image
        repo = tempfile.mkdtemp(prefix="spcx-holders-thumbs-")
        try:
            full_dir = os.path.join(repo, "static", "sheets", "full", "bot3")
            thumb_dir = os.path.join(repo, "static", "sheets", "thumbs", "bot3")
            os.makedirs(full_dir)
            os.makedirs(thumb_dir)
            src = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % GID)
            shutil.copy2(src, os.path.join(full_dir, "%d.png" % GID))
            # A white "table export" that would otherwise match by gid name.
            export_dir = os.path.join(repo, "exports")
            os.makedirs(export_dir)
            Image.new("RGB", (800, 400), "white").save(
                os.path.join(export_dir, "%d.png" % GID), "PNG")
            cat_dir = os.path.join(repo, "static", "sheets")
            catalog = {
                "books": [{"id": "bot3", "name": "My Bot's Sheets", "spreadsheetId": BOT3}],
                "tabs": [{
                    "book": "bot3", "tab": TAB, "gid": GID,
                    "charts": [], "chartList": [],
                    "thumb": "sheets/thumbs/bot3/%d.jpg" % GID,
                }],
            }
            with open(os.path.join(cat_dir, "catalog.json"), "w", encoding="utf-8") as f:
                json.dump(catalog, f)
            chosen = {( "bot3", GID): [{
                "path": os.path.join(export_dir, "%d.png" % GID),
                "how": "gid",
            }]}
            sheets_thumbs.publish(repo, chosen, dry=False)
            thumb = os.path.join(thumb_dir, "%d.jpg" % GID)
            self.assertTrue(os.path.isfile(thumb))
            with Image.open(thumb) as im:
                from PIL import ImageStat
                luma = ImageStat.Stat(im.convert("L")).mean[0]
                self.assertEqual(im.size[0], im.size[1])
                self.assertLess(luma, 80)
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_cotd_ignores_a_png_override_and_uses_the_library_file(self):
        import cotd_build
        from PIL import Image, ImageStat
        repo = tempfile.mkdtemp(prefix="spcx-holders-cotd-")
        try:
            full_dir = os.path.join(repo, "static", "sheets", "full", "bot3")
            os.makedirs(full_dir)
            src = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % GID)
            shutil.copy2(src, os.path.join(full_dir, "%d.png" % GID))
            cat_dir = os.path.join(repo, "static", "sheets")
            os.makedirs(cat_dir, exist_ok=True)
            catalog = {
                "generated": "2099-01-01T00:00:00Z",
                "books": [{"id": "bot3", "name": "My Bot's Sheets", "spreadsheetId": BOT3}],
                "tabs": [{
                    "book": "bot3", "tab": TAB, "gid": GID,
                    "charts": [], "chartList": [],
                }],
            }
            with open(os.path.join(cat_dir, "catalog.json"), "w", encoding="utf-8") as f:
                json.dump(catalog, f)
            fake = os.path.join(repo, "plain_table.png")
            Image.new("RGB", (800, 400), "white").save(fake, "PNG")
            cotd_build.publish({
                "date": "2099-06-01",
                "theme": "test",
                "items": [{
                    "sheet": "My Bot's Sheets",
                    "spreadsheetId": BOT3,
                    "book": "bot3",
                    "tab": TAB,
                    "gid": GID,
                    "title": TAB,
                    "kind": "table",
                    "chart_n": 1,
                    "png": fake,
                }],
            }, repo, 0)
            dest = os.path.join(repo, "static", "cotd", "2099-06-01", "01.png")
            self.assertTrue(os.path.isfile(dest))
            with Image.open(dest) as im:
                luma = ImageStat.Stat(im.convert("L")).mean[0]
                # Letterboxed onto the 1600x900 COTD canvas, but still dark
                # in the card area — not a white table.
                self.assertLess(luma, 160)
                px = im.getpixel((800, 450))
                self.assertLess(sum(px) / 3, 80)
        finally:
            shutil.rmtree(repo, ignore_errors=True)



if __name__ == "__main__":
    unittest.main()
