"""Tesla Deliveries by Quarter and by Year must show in the Sheets library.

The My Bot's Sheets tab "TSLA Quarterly Deliveries" (gid 573914758) has two
native column charts, but the library PNGs are Steve's Python renders (red
bars: quarterly Q1 2018–Q3 2026, and annual 2018–2025 plus 2026 YTD). Pin
the tab so a truncated spreadsheets.get cannot drop it, list it when "Has
a chart" is on, keep Monday's importer from overwriting either Python PNG
with a native-chart export, leave Open in Sheets on because the tab is
real (not sheetless), and keep both charts in the Charts of the day pool.
This is not Tesla Delivery Growth (bot3 gid 1642407363, YoY %).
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
GID = 573914758
TAB = "TSLA Quarterly Deliveries"
CHART_Q = "Tesla Deliveries by Quarter"
CHART_Y = "Tesla Deliveries by Year"
NATIVE_Q = 1968962205
NATIVE_Y = 316680809
GROWTH_GID = 1642407363
SOURCES = "sheets/full/bot3/573914758.SOURCES.md"
PNG_Q_SHA256 = "a9e2e2ddd933826aad30c3069ef7a507dad62877fcbaf568c62cabb9e229166b"
PNG_Y_SHA256 = "1bb435c3e3d11876ef24b65dacf62d2dbbefdaebaf819dc14da50a4793aef3ae"
PNG_Q_SIZE = 207511
PNG_Y_SIZE = 112798
THUMB_SIZE = 14497
PNG_DIM = (2500, 1080)


def _dump(path, sheets, spreadsheet_id=BOT3, title="My Bot's Sheets"):
    with open(path, "w", encoding="utf-8") as f:
        json.dump({
            "spreadsheetId": spreadsheet_id,
            "properties": {"title": title},
            "sheets": sheets,
        }, f)
    return path


def _chart(title, chart_id, row=None, col=None):
    ch = {"spec": {"title": title}, "chartId": chart_id}
    if row is not None or col is not None:
        anchor = {}
        if row is not None:
            anchor["rowIndex"] = row
        if col is not None:
            anchor["columnIndex"] = col
        ch["position"] = {"overlayPosition": {"anchorCell": anchor}}
    return ch


def _sheet(title, gid, charts=None, hidden=False, index=0):
    props = {"title": title, "sheetId": gid, "index": index}
    if hidden:
        props["hidden"] = True
    return {"properties": props, "charts": list(charts or [])}


def _catalog():
    with open(os.path.join(ROOT, "static", "sheets", "catalog.json"), encoding="utf-8") as f:
        return json.load(f)


class TeslaDeliveriesTest(unittest.TestCase):
    def test_tab_is_pinned_and_not_sheetless_or_excluded(self):
        self.assertIn(("bot3", GID), sheets_catalog.PINNED_TABS)
        self.assertEqual(sheets_catalog.PINNED_TABS[("bot3", GID)], TAB)
        self.assertNotIn(("bot3", GID), sheets_catalog.SHEETLESS_TABS)
        self.assertLess(GID, sheets_catalog.SYNTHETIC_GID_MIN)
        self.assertFalse(sheets_catalog.tab_excluded("bot3", GID))
        self.assertNotIn(("bot3", GID), retired_charts.library_pairs())
        self.assertNotIn(("bot3", GID), retired_charts.cotd_pairs())
        self.assertNotIn(("bot3", GID), cotd_build.COTD_EXCLUDED)
        for key in sheets_catalog.PINNED_TABS:
            self.assertNotIn(key, sheets_catalog.EXCLUDED_TABS)
        # Distinct from the existing Tesla Delivery Growth (YoY %) chart.
        self.assertEqual(sheets_catalog.PINNED_TABS[("bot3", GROWTH_GID)], "Tesla Delivery Growth")
        self.assertNotIn(("bot3", GROWTH_GID), sheets_catalog.SHEETLESS_TABS)

    def test_committed_catalog_includes_both_charts(self):
        cat = _catalog()
        hit = next((t for t in cat["tabs"] if t.get("book") == "bot3" and t.get("gid") == GID), None)
        self.assertIsNotNone(hit, "catalog.json is missing TSLA Quarterly Deliveries")
        self.assertEqual(hit.get("tab"), TAB)
        self.assertEqual(hit.get("charts"), [CHART_Q, CHART_Y])
        self.assertEqual(hit.get("chartList"), [
            {"n": 1, "title": CHART_Q},
            {"n": 2, "title": CHART_Y},
        ])
        self.assertTrue(hit.get("pin"))
        self.assertFalse(hit.get("sheetless"))
        self.assertEqual(hit.get("thumb"), "sheets/thumbs/bot3/%d.jpg" % GID)
        self.assertEqual(len(cat["tabs"]), 374)
        full_q = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % GID)
        full_y = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d_2.png" % GID)
        thumb = os.path.join(ROOT, "static", "sheets", "thumbs", "bot3", "%d.jpg" % GID)
        sources = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.SOURCES.md" % GID)
        self.assertTrue(os.path.isfile(full_q))
        self.assertTrue(os.path.isfile(full_y))
        self.assertTrue(os.path.isfile(thumb))
        self.assertTrue(os.path.isfile(sources))
        self.assertFalse(os.path.isfile(
            os.path.join(ROOT, "static", "sheets", "thumbs", "bot3", "%d_2.jpg" % GID)
        ))
        for path, size, digest in (
            (full_q, PNG_Q_SIZE, PNG_Q_SHA256),
            (full_y, PNG_Y_SIZE, PNG_Y_SHA256),
        ):
            with open(path, "rb") as f:
                data = f.read()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(len(data), size)
            self.assertEqual(hashlib.sha256(data).hexdigest(), digest)
            self.assertFalse(cotd_build.file_is_blank(path))
            with Image.open(path) as im:
                self.assertEqual(im.size, PNG_DIM)
        self.assertLessEqual(os.path.getsize(thumb), 20_000)
        self.assertEqual(os.path.getsize(thumb), THUMB_SIZE)
        text = open(sources, encoding="utf-8").read()
        self.assertIn("Tesla", text)
        self.assertIn("8-K", text)
        self.assertIn("10-K", text)
        self.assertIn("KEEP_MANUAL_PNGS", text)
        self.assertIn("/workspace/tsla_qdeliv/plot.py", text)
        self.assertIn("1968962205", text)
        self.assertIn("316680809", text)
        self.assertIn("486,532", text)
        self.assertIn("1,324,681", text)
        keys = {(t.get("book"), t.get("gid")) for t in cat["tabs"]}
        self.assertEqual(len(keys), len(cat["tabs"]))
        self.assertIn(("bot3", GID), keys)
        growth = next(t for t in cat["tabs"] if t.get("book") == "bot3" and t.get("gid") == GROWTH_GID)
        self.assertEqual(growth.get("tab"), "Tesla Delivery Growth")
        self.assertFalse(growth.get("sheetless"))

    def test_generator_keeps_both_native_charts_from_the_dump(self):
        book, rows, hidden, excluded = sheets_catalog.one({
            "spreadsheetId": BOT3,
            "properties": {"title": "My Bot's Sheets"},
            "sheets": [
                _sheet("Other", 1, [{"spec": {"title": "A chart"}}], index=0),
                _sheet(TAB, GID, [
                    # API order is already quarterly then annual; anchors
                    # still decide n (quarterly at row 0 / col 8, annual at
                    # row 21 / col 8), matching on-sheet position.
                    _chart(CHART_Q, NATIVE_Q, col=8),
                    _chart(CHART_Y, NATIVE_Y, row=21, col=8),
                ], index=1),
            ],
        })
        self.assertEqual(book["id"], "bot3")
        self.assertEqual(hidden, 0)
        self.assertEqual(excluded, 0)
        hit = next(t for t in rows if t["gid"] == GID)
        self.assertEqual(hit["tab"], TAB)
        self.assertEqual(hit["charts"], [CHART_Q, CHART_Y])
        self.assertEqual(hit["chartList"], [
            {"n": 1, "title": CHART_Q},
            {"n": 2, "title": CHART_Y},
        ])

    def test_generator_orders_charts_by_anchor_not_api_order(self):
        book, rows, hidden, excluded = sheets_catalog.one({
            "spreadsheetId": BOT3,
            "properties": {"title": "My Bot's Sheets"},
            "sheets": [
                _sheet(TAB, GID, [
                    _chart(CHART_Y, NATIVE_Y, row=21, col=8),
                    _chart(CHART_Q, NATIVE_Q, col=8),
                ], index=0),
            ],
        })
        self.assertEqual(book["id"], "bot3")
        hit = next(t for t in rows if t["gid"] == GID)
        self.assertEqual(hit["chartList"], [
            {"n": 1, "title": CHART_Q},
            {"n": 2, "title": CHART_Y},
        ])

    def test_rebuild_keeps_the_tab_when_the_dump_omits_it(self):
        repo = tempfile.mkdtemp(prefix="tesla-deliveries-pin-")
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
                    "charts": [CHART_Q, CHART_Y],
                    "chartList": [
                        {"n": 1, "title": CHART_Q},
                        {"n": 2, "title": CHART_Y},
                    ],
                    "pin": True, "thumb": thumb_rel,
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
            self.assertEqual(by_gid[GID].get("charts"), [CHART_Q, CHART_Y])
            self.assertEqual(by_gid[GID].get("chartList"), [
                {"n": 1, "title": CHART_Q},
                {"n": 2, "title": CHART_Y},
            ])
            self.assertEqual(by_gid[GID].get("thumb"), thumb_rel)
            self.assertTrue(by_gid[GID].get("pin"))
            self.assertFalse(by_gid[GID].get("sheetless"))
            self.assertTrue(any(str(GID) in w and "kept the existing catalog entry" in w for w in warns), warns)
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_rebuild_adds_a_fallback_row_when_no_prior_catalog(self):
        repo = tempfile.mkdtemp(prefix="tesla-deliveries-fallback-")
        try:
            os.makedirs(os.path.join(repo, "static", "sheets"))
            dump = _dump(os.path.join(repo, "bot3.json"), [
                _sheet("Solo", 42, [{"spec": {"title": "Only chart"}}], index=0),
            ])
            built, warns = sheets_catalog.build_catalog([dump], repo, allow_partial=True)
            hit = next(t for t in built["tabs"] if t["gid"] == GID)
            self.assertEqual(hit["book"], "bot3")
            self.assertEqual(hit["tab"], TAB)
            self.assertEqual(hit["charts"], [])
            self.assertEqual(hit["chartList"], [])
            self.assertTrue(hit.get("pin"))
            self.assertFalse(hit.get("sheetless"))
            self.assertTrue(any(str(GID) in w and "added the pinned table tab" in w for w in warns), warns)
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_importer_skips_both_native_chart_exports(self):
        self.assertIn(("bot3", GID), import_full_pngs.KEEP_MANUAL_PNGS)
        tabs = [{"book": "bot3", "gid": GID, "chartList": [
            {"n": 1, "title": CHART_Q},
            {"n": 2, "title": CHART_Y},
        ]}]
        self.assertTrue(import_full_pngs.skip_chart_image(tabs, "bot3", GID, 1))
        self.assertTrue(import_full_pngs.skip_chart_image(tabs, "bot3", GID, 2))
        self.assertTrue(import_full_pngs.skip_chart_image(tabs, "bot3", str(GID), 1))
        self.assertTrue(import_full_pngs.skip_chart_image(tabs, "bot3", str(GID), 2))
        other = [{"book": "bot3", "gid": 1618426207, "chartList": [{"n": 1, "title": "ASST 30-Day Average Daily Trading Volume"}]}]
        self.assertFalse(import_full_pngs.skip_chart_image(other, "bot3", 1618426207, 1))

    def test_charts_of_the_day_pool_includes_both_python_pngs(self):
        cat = _catalog()
        pool = cotd_build.pool_items(cat, ROOT)
        hits = [it for it in pool if it["book"] == "bot3" and it["gid"] == GID]
        self.assertEqual(sorted(it["chart_n"] for it in hits), [1, 2], hits)
        by_n = {it["chart_n"]: it for it in hits}
        self.assertEqual(by_n[1]["kind"], "chart")
        self.assertEqual(by_n[1]["title"], CHART_Q)
        self.assertEqual(by_n[1]["spreadsheetId"], BOT3)
        self.assertEqual(by_n[2]["kind"], "chart")
        self.assertEqual(by_n[2]["title"], CHART_Y)
        self.assertIsNone(cotd_build.explain_ineligible("bot3", GID, 1, cat, ROOT))
        self.assertIsNone(cotd_build.explain_ineligible("bot3", GID, 2, cat, ROOT))
        self.assertEqual(
            cotd_build.library_preview(ROOT, "bot3", GID, 1),
            os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % GID),
        )
        self.assertEqual(
            cotd_build.library_preview(ROOT, "bot3", GID, 2),
            os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d_2.png" % GID),
        )

    def test_sheets_search_finds_the_tab_and_keeps_open_in_sheets(self):
        with open(os.path.join(ROOT, "static", "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        self.assertIn("function sheetListedWithCharts(t){", html)
        self.assertIn("Number(t.gid)===573914758", html)
        self.assertIn(
            "if(need&&!sheetCharts(t).some(c=>!c.synthetic)&&!sheetListedWithCharts(t))return false;",
            html,
        )
        # Open in Sheets is hidden only for sheetless / synthetic gids.
        self.assertIn("if(tab&&(tab.sheetless||Number(tab.gid)>=2147483648))return '';", html)
        tab = {
            "book": "bot3", "tab": TAB, "gid": GID,
            "charts": [CHART_Q, CHART_Y],
            "chartList": [{"n": 1, "title": CHART_Q}, {"n": 2, "title": CHART_Y}],
        }
        self.assertFalse(bool(tab.get("sheetless")))
        self.assertLess(tab["gid"], 2147483648)
        blob = (tab["tab"] + " " + CHART_Q + " " + CHART_Y + " My Bot's Sheets").lower()
        self.assertIn("tesla", blob)
        self.assertIn("deliveries", blob)
        self.assertIn("quarter", blob)
        self.assertIn("year", blob)
        readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
        self.assertIn(SOURCES, readme)
        self.assertIn("must not overwrite", readme)
        self.assertIn("573914758", readme)
        self.assertIn("573914758_2.png", readme)
        self.assertIn("/workspace/tsla_qdeliv/plot.py", readme)


if __name__ == "__main__":
    unittest.main()
