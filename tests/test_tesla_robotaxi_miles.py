"""Tesla Robotaxi miles driven autonomously must show in the Sheets library.

This is a sheetless native CSV library chart: there is no Google Sheet tab. The reserved
synthetic gid 9000000010 sits in bot3 above Google's int32 sheetId max, so it
cannot collide with a real tab. The library PNG is the repo's native Python render
of Tesla's "Miles Driven Autonomously" figures from 1 Jan 2026, with the
safety-report/prior live counter kept separate from the 2 Dec 2026 re-base.
Pin the tab so a catalog rebuild cannot drop it, list it
when "Has a chart" is on, keep Monday's importer from overwriting the Python
PNG, hide Open in Sheets, and keep it in the Charts of the day pool.

This is not bot3 gid 197035552 (Waymo vs Tesla Robotaxi Fleets), 9000000001
(Tesla Robotaxi service area in sq mi), 9000000008 (service area vs the 50
states), or 9000000009 (service area vs countries).
"""
import hashlib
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
GID = 9000000010
TAB = "Tesla Robotaxi miles driven autonomously"
CHART = "Tesla Robotaxi miles driven autonomously"
CAPTION = (
    "Tesla Robotaxi miles driven autonomously from 1 Jan 2026, with the "
    "safety-report/prior live counter kept separate from the 2 Dec 2026 "
    "re-base (10,175,060 that afternoon, then 11,093,574 on December 6)."
)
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


class TeslaRobotaxiMilesTest(unittest.TestCase):
    def test_tab_is_pinned_sheetless_and_not_excluded(self):
        self.assertIn(("bot3", GID), sheets_catalog.PINNED_TABS)
        self.assertEqual(sheets_catalog.PINNED_TABS[("bot3", GID)], TAB)
        self.assertIn(("bot3", GID), sheets_catalog.SHEETLESS_TABS)
        self.assertEqual(sheets_catalog.SHEETLESS_TABS[("bot3", GID)], CHART)
        self.assertGreaterEqual(GID, sheets_catalog.SYNTHETIC_GID_MIN)
        self.assertFalse(sheets_catalog.tab_excluded("bot3", GID))
        self.assertNotIn(("bot3", GID), retired_charts.library_pairs())
        self.assertNotIn(("bot3", GID), retired_charts.cotd_pairs())
        self.assertNotIn(("bot3", GID), cotd_build.COTD_EXCLUDED)
        for key in sheets_catalog.PINNED_TABS:
            self.assertNotIn(key, retired_charts.library_pairs())
        # Distinct from the other Robotaxi / Waymo library charts.
        self.assertNotEqual(GID, 197035552)
        self.assertNotEqual(GID, 9000000001)
        self.assertNotEqual(GID, 9000000008)
        self.assertNotEqual(GID, 9000000009)
        self.assertEqual(
            sheets_catalog.PINNED_TABS[("bot3", 197035552)],
            "Waymo vs Tesla Robotaxi Fleets",
        )
        self.assertEqual(
            sheets_catalog.PINNED_TABS[("bot3", 9000000001)],
            "Tesla Robotaxi service area (sq mi)",
        )
        self.assertEqual(
            sheets_catalog.PINNED_TABS[("bot3", 9000000008)],
            "Tesla Robotaxi service area vs the 50 states",
        )
        self.assertEqual(
            sheets_catalog.PINNED_TABS[("bot3", 9000000009)],
            "Tesla Robotaxi service area vs countries",
        )

    def test_committed_catalog_includes_the_tab(self):
        cat = _catalog()
        hit = next((t for t in cat["tabs"] if t.get("book") == "bot3" and t.get("gid") == GID), None)
        self.assertIsNotNone(hit, "catalog.json is missing Tesla Robotaxi miles driven autonomously")
        self.assertEqual(hit.get("tab"), TAB)
        self.assertEqual(hit.get("charts"), [CHART])
        self.assertEqual(hit.get("chartList"), [{"n": 1, "title": CHART}])
        self.assertTrue(hit.get("pin"))
        self.assertTrue(hit.get("sheetless"))
        self.assertEqual(hit.get("thumb"), "sheets/thumbs/bot3/%d.jpg" % GID)
        self.assertEqual(len(cat["tabs"]), 359)
        full = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % GID)
        thumb = os.path.join(ROOT, "static", "sheets", "thumbs", "bot3", "%d.jpg" % GID)
        sources = os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.SOURCES.md" % GID)
        self.assertTrue(os.path.isfile(full))
        self.assertTrue(os.path.isfile(thumb))
        self.assertTrue(os.path.isfile(sources))
        with open(full, "rb") as f:
            data = f.read()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        # The native renderer reruns whenever readings are appended to the CSV.
        from PIL import Image
        with Image.open(full) as im:
            self.assertEqual(im.size, (2240, 1344))
        self.assertGreater(len(data), 20_000)
        self.assertLessEqual(os.path.getsize(thumb), 20_000)
        self.assertFalse(cotd_build.file_is_blank(full))
        with open(sources, encoding="utf-8") as f:
            src = f.read()
        self.assertIn("tesla.com/robotaxi", src)
        self.assertIn("tesla.com/robotaxi/safety", src)
        self.assertIn("10,175,060", src)
        self.assertIn("11,093,574", src)
        self.assertIn("12,717,809", src)
        self.assertIn("16,577,630", src)
        self.assertIn("3,112,541", src)
        self.assertIn("1 Jan 2026", src)
        self.assertIn("18 Oct", src)
        self.assertIn("re-base", src)
        self.assertIn("9000000010", src)
        self.assertNotIn("is archived and is not part of this chart", src)
        keys = {(t.get("book"), t.get("gid")) for t in cat["tabs"]}
        self.assertEqual(len(keys), len(cat["tabs"]))
        self.assertIn(("bot3", GID), keys)
        real = [t["gid"] for t in cat["tabs"]
                if int(t.get("gid") or 0) < sheets_catalog.SYNTHETIC_GID_MIN]
        self.assertTrue(real)
        self.assertLess(max(real), sheets_catalog.SYNTHETIC_GID_MIN)
        self.assertGreaterEqual(GID, sheets_catalog.SYNTHETIC_GID_MIN)

    def test_rebuild_keeps_the_tab_when_the_dump_omits_it(self):
        repo = tempfile.mkdtemp(prefix="robotaxi-miles-pin-")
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
                    "charts": [CHART], "chartList": [{"n": 1, "title": CHART}],
                    "pin": True, "sheetless": True, "thumb": thumb_rel,
                }],
            }
            with open(os.path.join(cat_dir, "catalog.json"), "w", encoding="utf-8") as f:
                json.dump(prev, f)
            dump = _dump(os.path.join(repo, "bot3.json"), [
                _sheet("Solo", 42, [{"spec": {"title": "Only chart"}}], index=0),
            ])
            built, warns = sheets_catalog.build_catalog([dump], repo, allow_partial=True)
            by_key = {(t["book"], t["gid"]): t for t in built["tabs"]}
            self.assertIn(("bot3", 42), by_key)
            hit = by_key[("bot3", GID)]
            self.assertEqual(hit["tab"], TAB)
            self.assertEqual(hit.get("charts"), [CHART])
            self.assertEqual(hit.get("chartList"), [{"n": 1, "title": CHART}])
            self.assertEqual(hit.get("thumb"), thumb_rel)
            self.assertTrue(hit.get("pin"))
            self.assertTrue(hit.get("sheetless"))
            self.assertTrue(any(str(GID) in w and "kept the existing catalog entry" in w for w in warns), warns)
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_rebuild_adds_a_sheetless_chart_row_without_a_prior_catalog(self):
        repo = tempfile.mkdtemp(prefix="robotaxi-miles-bare-")
        try:
            os.makedirs(os.path.join(repo, "static", "sheets"))
            dump = _dump(os.path.join(repo, "bot3.json"), [
                _sheet("Solo", 42, [{"spec": {"title": "Only chart"}}], index=0),
            ])
            built, warns = sheets_catalog.build_catalog([dump], repo, allow_partial=True)
            hit = next(t for t in built["tabs"] if t.get("book") == "bot3" and t.get("gid") == GID)
            self.assertEqual(hit["tab"], TAB)
            self.assertEqual(hit.get("charts"), [CHART])
            self.assertEqual(hit.get("chartList"), [{"n": 1, "title": CHART}])
            self.assertTrue(hit.get("pin"))
            self.assertTrue(hit.get("sheetless"))
            self.assertTrue(any(str(GID) in w and "added the pinned table tab" in w for w in warns), warns)
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    def test_importer_skips_any_matching_export(self):
        self.assertIn(("bot3", GID), import_full_pngs.KEEP_MANUAL_PNGS)
        tabs = [{"book": "bot3", "gid": GID, "chartList": [{"n": 1, "title": CHART}]}]
        self.assertTrue(import_full_pngs.skip_chart_image(tabs, "bot3", GID, 1))
        self.assertTrue(import_full_pngs.skip_chart_image(tabs, "bot3", str(GID), 1))
        other = [{"book": "bot3", "gid": 42, "chartList": [{"n": 1, "title": "Solo"}]}]
        self.assertFalse(import_full_pngs.skip_chart_image(other, "bot3", 42, 1))

    def test_charts_of_the_day_pool_includes_the_python_png(self):
        cat = _catalog()
        pool = cotd_build.pool_items(cat, ROOT)
        hits = [it for it in pool if it["book"] == "bot3" and it["gid"] == GID]
        self.assertEqual(len(hits), 1, hits)
        item = hits[0]
        self.assertEqual(item["chart_n"], 1)
        self.assertEqual(item["kind"], "chart")
        self.assertEqual(item["title"], CHART)
        self.assertEqual(item["spreadsheetId"], BOT3)
        self.assertIsNone(cotd_build.explain_ineligible("bot3", GID, None, cat, ROOT))
        self.assertEqual(
            cotd_build.library_preview(ROOT, "bot3", GID, 1),
            os.path.join(ROOT, "static", "sheets", "full", "bot3", "%d.png" % GID),
        )

    def test_curator_pick_with_caption_resolves(self):
        cat = _catalog()
        pool = cotd_build.pool_items(cat, ROOT)
        raw = {"book": "bot3", "gid": GID, "description": CAPTION,
               "reason": "New chart in the library."}
        item = cotd_build.resolve_pick(raw, 1, cat, pool, ROOT)
        self.assertEqual(item["section"], "picks")
        self.assertEqual(item["title"], CHART)
        self.assertEqual(item["description"], CAPTION)

    def test_sheets_search_finds_the_tab_and_hides_open_in_sheets(self):
        with open(os.path.join(ROOT, "static", "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        self.assertIn("function sheetListedWithCharts(t){", html)
        self.assertIn("(String(t.book)==='bot3'&&Number(t.gid)===9000000010)", html)
        self.assertIn(
            "if(need&&!sheetCharts(t).some(c=>!c.synthetic)&&!sheetListedWithCharts(t))return false;",
            html,
        )
        self.assertIn("if(tab&&(tab.sheetless||Number(tab.gid)>=2147483648))return '';", html)
        self.assertIn("const hideSheet=!!(hit&&hit.tab&&(hit.tab.sheetless||Number(hit.tab.gid)>=2147483648));", html)
        blob = (TAB + " " + CHART + " My Bot's Sheets").lower()
        for word in ("tesla", "robotaxi", "miles", "autonomously"):
            self.assertIn(word, blob)


    def test_native_chart_data_matches_canonical_csv(self):
        import csv
        if ROOT not in sys.path:
            sys.path.insert(0, ROOT)
        from native_charts.registry import NATIVE_CHARTS
        self.assertIn(("bot3", GID), NATIVE_CHARTS)
        with open(os.path.join(ROOT, "data", "charts", "bot3", "%d.csv" % GID), newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        shown = [r for r in rows if (r.get("plot") or "y").lower() in ("y", "yes", "1", "true")]
        with open(os.path.join(ROOT, "static", "sheets", "data", "bot3", "%d.json" % GID), encoding="utf-8") as f:
            doc = json.load(f)
        self.assertFalse(doc["connectNulls"])
        self.assertEqual(len(doc["series"]), 1)
        self.assertFalse(doc["legend"])
        self.assertEqual(doc["source"], "")
        expected = sorted(
            (r["date"], int(r["miles"])) for r in shown
            if (r.get("series") or "live_counter") != "prior_counter" and r["date"] >= "2026-12-02"
        )
        self.assertTrue(any(r.get("series") == "prior_counter" for r in rows))
        self.assertEqual(doc["categories"][0], "2026-12-02")
        self.assertEqual(doc["series"][0]["data"][0], 10175060)
        actual = list(zip(doc["categories"], doc["series"][0]["data"]))
        self.assertEqual(actual, expected)
        self.assertNotIn(None, doc["series"][0]["data"])
        live = sorted(
            (r for r in shown if (r.get("series") or "live_counter") != "prior_counter"),
            key=lambda r: r["date"],
        )
        self.assertTrue(all(r["date"] >= "2026-12-02" for r in live))
        values = [int(r["miles"]) for r in live]
        self.assertEqual(values, sorted(values))

        # The old external CSV must never erase readings already in the repo,
        # nor cause stale external data to be imported again.
        from native_charts import tesla_robotaxi_miles
        with tempfile.TemporaryDirectory() as tmp:
            external = os.path.join(tmp, "data.csv")
            with open(external, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows[:3])
            _, additions = tesla_robotaxi_miles.merge_external(ROOT, external)
            self.assertEqual(additions, [])


if __name__ == "__main__":
    unittest.main()
