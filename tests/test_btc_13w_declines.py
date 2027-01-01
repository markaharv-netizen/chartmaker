"""Worst Bitcoin Quarters must stay in the Sheets library as a chartless table tab.

The My Bot's Sheets tab "BTC Quarterly Declines" (gid 1231662205) has no
native Google Sheets chart. The library title is "Worst Bitcoin Quarters".
The library PNG is Steve's dark Python table of the 15 worst calendar-quarter
Bitcoin declines and their forward returns, from Q4 2014 to Q4 2026 initially,
using Yahoo Finance BTC-USD daily closes.
Pin the tab so a truncated spreadsheets.get cannot drop it, list it when
"Has a chart" is on, keep Monday's importer from overwriting the Python PNG,
and leave Open in Sheets on because the tab is real (not sheetless).
"""
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import import_full_pngs
import retired_charts
import sheets_catalog

BOT3 = "1BiV5QZti6uHTK1xBFDrTxcY9pimy0tR9o5YZb2fIqNU"
GID = 1231662205
TAB = "BTC Quarterly Declines"
TITLE = "Worst Bitcoin Quarters"
SOURCES = "sheets/full/bot3/1231662205.SOURCES.md"
PNG_SHA256 = "167d561772279c1d4cd96c83934117eb66b107f37e1307e855082aa300b61e3f"
PNG_SIZE = 692736
THUMB_SIZE = 19741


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


class Btc13wDeclinesTest(unittest.TestCase):
    def test_tab_is_pinned_and_not_sheetless_or_excluded(self):
        self.assertIn(("bot3", GID), sheets_catalog.PINNED_TABS)
        self.assertEqual(sheets_catalog.PINNED_TABS[("bot3", GID)], TITLE)
        self.assertNotIn(("bot3", GID), sheets_catalog.SHEETLESS_TABS)
        self.assertNotIn(("bot3", GID), sheets_catalog.TABLE_ONLY_TABS)
        self.assertLess(GID, sheets_catalog.SYNTHETIC_GID_MIN)
        self.assertFalse(sheets_catalog.tab_excluded("bot3", GID))
        self.assertNotIn(("bot3", GID), retired_charts.library_pairs())
        for key in sheets_catalog.PINNED_TABS:
            self.assertNotIn(key, sheets_catalog.EXCLUDED_TABS)

    def test_committed_catalog_includes_the_tab(self):
        path = os.path.join(ROOT, "static", "sheets", "catalog.json")
        with open(path, encoding="utf-8") as f:
            cat = json.load(f)
        hit = next((t for t in cat["tabs"] if t.get("book") == "bot3" and t.get("gid") == GID), None)
        self.assertIsNotNone(hit, "catalog.json is missing BTC Quarterly Declines")
        self.assertEqual(hit.get("tab"), TITLE)
        self.assertEqual(hit.get("charts") or [], [])
        self.assertEqual(hit.get("chartList") or [], [])
        self.assertTrue(hit.get("pin"))
        self.assertFalse(hit.get("sheetless"))
        self.assertFalse(hit.get("tableOnly"))
        self.assertEqual(hit.get("thumb"), "sheets/thumbs/bot3/%d.jpg" % GID)
        self.assertEqual(len(cat["tabs"]), 358)
        full = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % GID)
        thumb = os.path.join(ROOT, "static", "sheets", "thumbs", "bot3", "%d.jpg" % GID)
        sources = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.SOURCES.md" % GID)
        self.assertTrue(os.path.isfile(full))
        self.assertTrue(os.path.isfile(thumb))
        self.assertTrue(os.path.isfile(sources))
        with open(full, "rb") as f:
            data = f.read()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(len(data), PNG_SIZE)
        self.assertEqual(hashlib.sha256(data).hexdigest(), PNG_SHA256)
        self.assertLessEqual(os.path.getsize(thumb), 20_000)
        self.assertEqual(os.path.getsize(thumb), THUMB_SIZE)
        text = open(sources, encoding="utf-8").read()
        self.assertIn("Yahoo Finance", text)
        self.assertIn("KEEP_MANUAL_PNGS", text)
        self.assertIn("calendar-quarter", text.lower())
        self.assertIn("Q4 2014", text)
        self.assertIn("Q4 2026", text)
        self.assertIn("12/31/2026", text)
        keys = {(t.get("book"), t.get("gid")) for t in cat["tabs"]}
        self.assertEqual(len(keys), len(cat["tabs"]))
        self.assertIn(("bot3", GID), keys)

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
        repo = tempfile.mkdtemp(prefix="btc-13w-pin-")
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
                    "charts": [], "chartList": [], "pin": True, "thumb": thumb_rel,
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
            self.assertEqual(by_gid[GID]["tab"], TITLE)
            self.assertEqual(by_gid[GID].get("charts") or [], [])
            self.assertEqual(by_gid[GID].get("chartList") or [], [])
            self.assertEqual(by_gid[GID].get("thumb"), thumb_rel)
            self.assertTrue(by_gid[GID].get("pin"))
            self.assertFalse(by_gid[GID].get("sheetless"))
            self.assertTrue(any(str(GID) in w and "kept the existing catalog entry" in w for w in warns), warns)
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_rebuild_adds_a_fallback_row_when_no_prior_catalog(self):
        repo = tempfile.mkdtemp(prefix="btc-13w-fallback-")
        try:
            os.makedirs(os.path.join(repo, "static", "sheets"))
            dump = _dump(os.path.join(repo, "bot3.json"), [
                _sheet("Solo", 42, [{"spec": {"title": "Only chart"}}], index=0),
            ])
            built, warns = sheets_catalog.build_catalog([dump], repo, allow_partial=True)
            hit = next(t for t in built["tabs"] if t["gid"] == GID)
            self.assertEqual(hit["book"], "bot3")
            self.assertEqual(hit["tab"], TITLE)
            self.assertEqual(hit["charts"], [])
            self.assertEqual(hit["chartList"], [])
            self.assertTrue(hit.get("pin"))
            self.assertFalse(hit.get("sheetless"))
            self.assertTrue(any(str(GID) in w and "added the pinned table tab" in w for w in warns), warns)
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_importer_skips_a_native_export(self):
        self.assertIn(("bot3", GID), import_full_pngs.KEEP_MANUAL_PNGS)
        tabs = [{"book": "bot3", "gid": GID, "chartList": [{"n": 1, "title": "Worst Bitcoin Quarters"}]}]
        self.assertTrue(import_full_pngs.skip_chart_image(tabs, "bot3", GID, 1))
        self.assertTrue(import_full_pngs.skip_chart_image(tabs, "bot3", str(GID), 1))
        other = [{"book": "bot2", "gid": 983027961, "chartList": [{"n": 1, "title": "Robotaxi cost per mile"}]}]
        self.assertFalse(import_full_pngs.skip_chart_image(other, "bot2", 983027961, 1))

    def test_sheets_search_finds_the_tab_and_keeps_open_in_sheets(self):
        with open(os.path.join(ROOT, "static", "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        self.assertIn("function sheetListedWithCharts(t){", html)
        self.assertIn("Number(t.gid)===1231662205", html)
        self.assertIn(
            "if(need&&!sheetCharts(t).some(c=>!c.synthetic)&&!sheetListedWithCharts(t))return false;",
            html,
        )
        self.assertIn("if(tab&&(tab.sheetless||Number(tab.gid)>=2147483648))return '';", html)
        tab = {"book": "bot3", "tab": TAB, "gid": GID, "charts": [], "chartList": []}
        self.assertFalse(bool(tab.get("sheetless")))
        self.assertLess(tab["gid"], 2147483648)
        blob = (tab["tab"] + " My Bot's Sheets").lower()
        self.assertIn("btc quarterly declines", blob)
        self.assertIn(SOURCES, open(os.path.join(ROOT, "README.md"), encoding="utf-8").read())

    def test_full_png_is_a_wide_table_render(self):
        from PIL import Image
        full = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % GID)
        with Image.open(full) as im:
            w, h = im.size
        self.assertGreater(w, h)
        self.assertGreaterEqual(w, 2000)
        self.assertEqual((w, h), (3200, 2230))


    def test_rebuild_from_original_sheet_name_keeps_library_title(self):
        repo = tempfile.mkdtemp(prefix="btc-quarters-title-")
        try:
            dump = _dump(os.path.join(repo, "bot3.json"), [_sheet(TAB, GID, [], index=0)])
            built, _ = sheets_catalog.build_catalog([dump], repo, allow_partial=True)
            hits = [t for t in built["tabs"] if t.get("book") == "bot3" and t.get("gid") == GID]
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["tab"], TITLE)
            self.assertEqual(hits[0]["chartList"], [])
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_data_and_refresh_use_calendar_quarters(self):
        import csv
        import datetime as dt
        from unittest import mock

        if ROOT not in sys.path:
            sys.path.insert(0, ROOT)
        from native_charts import btc_worst_quarters, wave4_batch1

        with open(os.path.join(ROOT, "data", "charts", "bot3", "%d.csv" % GID), encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 15)
        self.assertTrue(all(re.fullmatch(r"Q[1-4] \d{4}", r["quarter"]) for r in rows))
        self.assertNotIn("decline_13w_pct", rows[0])
        self.assertFalse(os.path.exists(os.path.join(ROOT, "static", "sheets", "data", "bot3", "%d.json" % GID)))

        daily = {
            "2014-09-17": 450.0,
            "2014-09-30": 400.0,
            "2014-12-31": 320.0,
            "2015-03-31": 336.0,
            "2015-06-30": 300.0,
            "2015-07-01": 100.0,
        }
        now = dt.datetime(2015, 7, 1, 12, tzinfo=dt.timezone.utc)
        res = btc_worst_quarters.calculate(daily, now=now)
        self.assertEqual([r["label"] for r in res["all_quarters"]], ["Q4 2014", "Q1 2015", "Q2 2015"])
        self.assertEqual(res["rows"][0]["label"], "Q4 2014")
        self.assertAlmostEqual(res["rows"][0]["decline"], -0.20)
        self.assertAlmostEqual(res["rows"][0]["1-Quarter"], 0.05)

        with mock.patch.object(wave4_batch1, "_fetch_btc_daily_full", return_value=daily), \
             mock.patch.object(btc_worst_quarters, "build", return_value={"ok": True}) as build:
            self.assertEqual(wave4_batch1.build_btc_quarterly_declines("/unused"), {"ok": True})
            build.assert_called_once_with("/unused", daily)

    def test_old_favorite_title_is_preserved_under_new_name(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("_chartmaker_server_btc", os.path.join(ROOT, "server.py"))
        server = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(server)
        key = "bot3/%d/1" % GID
        fav = server._norm_fav({"items": [{"k": key, "title": TAB, "rev": 1}], "rev": 1})
        self.assertEqual(fav["items"], [{"k": key, "title": TITLE, "rev": 1}])


if __name__ == "__main__":
    unittest.main()
