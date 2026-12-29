"""Charts of the day is a random draw of 20 charts and table tabs.

The builder self-test writes a temporary edition. This module checks the
exclusions, the 3-day no-repeat rule, table eligibility, and the count of 20.
It also opens the Charts of the day tab and checks that every card is shown
without the old recommendation notes.
"""
import ast
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import cotd_build
import retired_charts
import sheets_catalog

SCRIPT = os.path.join(ROOT, "scripts", "cotd_build.py")
INDEX = os.path.join(ROOT, "static", "index.html")
BOT1 = "1m_YlKV3YiOLy4b94xcBu04wkqlc7dBeUhlufw9f6mGY"
BOT2 = "1wlWT_RRprgy3KrvWuBR49xr_LVxZAZCxSLZ_bBolbdQ"
RETIRED = (
    "1547332232",  # 161 Nvidia P-S and P-E
    "643299192",   # 202 Nvidia revenue by geography
    "333185169",   # 87 TSLA beta to Nasdaq
    "1024131985",  # 99 MSTR BTC per share (Strategy)
    "1791345316",  # 158 Korea & Taiwan vs S&P
    "1370617918",  # 163 Supercore vs core CPI
    "292208014",   # 98 MSTR vs BTC drawdowns
    "2119398138",  # 151 Big Tech capex vs Nvidia
    "1584345646",  # 223 Micron revenue & margin
    "1186940001",  # 226 OpenAI vs Anthropic revenue
    "501919598",   # 263 Tariff pass-through
    "579853621",   # 12 Breakeven vs CPI
    "418894352",   # 81 CoreWeave margins (bot2)
    "1308503061",  # 122 Bond vol vs stock vol
    "748431671",   # 232 Quits vs wage growth
    "254001772",   # 162 Factory construction boom
    "1238930141",  # 153 Big Tech capex intensity
    "1835714359",  # 43 Nasdaq vs S&P ratio
    "492285771",   # 109 Equal vs cap-weight S&P
    "220064271",   # 135 Real coffee & cocoa
    "79264442",    # 173 Continuing/initial claims
    "1755343475",  # 239 Foreign vs native-born jobs
    "1067583608",  # 233 Older workers participation
    "1538787023",  # 238 Health care job gains
    "1358538622",  # 208 Depreciation vs revenue
    "640768342",   # 54 Tesla vs legacy stocks 2026 YTD
    "875924121",   # 58 Import prices vs dollar
    "345236488",   # 197 BTC 4-year rolling return
)
RETIRED_TABS = (
    "161 Nvidia P-S and P-E",
    "202 Nvidia revenue by geography",
    "87 TSLA beta to Nasdaq",
    "99 MSTR BTC per share",
    "158 Korea & Taiwan vs S&P",
    "163 Supercore vs core CPI",
    "98 MSTR vs BTC drawdowns",
    "151 Big Tech capex vs Nvidia",
    "223 Micron revenue & margin",
    "226 OpenAI vs Anthropic revenue",
    "263 Tariff pass-through",
    "12 Breakeven vs CPI",
    "81 CoreWeave margins",
    "122 Bond vol vs stock vol",
    "232 Quits vs wage growth",
    "162 Factory construction boom",
    "153 Big Tech capex intensity",
    "43 Nasdaq vs S&P ratio",
    "109 Equal vs cap-weight S&P",
    "135 Real coffee & cocoa",
    "173 Continuing/initial claims",
    "239 Foreign vs native-born jobs",
    "233 Older workers participation",
    "238 Health care job gains",
    "208 Depreciation vs revenue",
    "54 Tesla vs legacy stocks 2026 YTD",
    "58 Import prices vs dollar",
    "197 BTC 4-year rolling return",
)


def cotd_source():
    with open(INDEX, encoding="utf-8") as f:
        html = f.read()
    start = html.find("// ---------- Charts of the day")
    end = html.find("// ---------- Sheets library", start)
    if start < 0 or end < 0 or "function cotdenter" not in html[start:end]:
        raise AssertionError("cotdenter() is missing from static/index.html")
    return html[start:end]


class CotdBuildTest(unittest.TestCase):
    def test_builder_accepts_twenty_and_rejects_excluded_gids(self):
        today = os.path.join(ROOT, "static", "cotd", "today.json")
        with open(today, "rb") as f:
            before = f.read()
        run = subprocess.run([sys.executable, SCRIPT, "--self-test"], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + "\n" + run.stderr)
        self.assertIn("self-test ok", run.stdout)
        with open(today, "rb") as f:
            after = f.read()
        self.assertEqual(after, before)
        blob = after.decode("utf-8")
        for gid in RETIRED:
            self.assertNotIn(gid, blob)
        for tab in RETIRED_TABS:
            self.assertNotIn(tab, blob)
        self.assertNotIn("Chart 2", blob)
        self.assertNotIn("1536200109", blob)
        self.assertNotIn("Bitcoin correlation with gold", blob)

    def test_ui_source_renders_every_item(self):
        body = cotd_source()
        self.assertIn("(j.items||[]).map", body.replace(" ", ""))
        self.assertNotIn(".slice(", body)
        self.assertNotIn("nth-child", body)
        self.assertIn("Today's picks", body)
        self.assertIn("Random from the library", body)
        self.assertIn("Why it was picked", body)
        self.assertIn("cotdSplit", body)
        self.assertNotIn("Why it matters", body)
        self.assertNotIn("What you should know", body)
        self.assertNotIn("recommended", body.lower())
        self.assertNotIn("curated", body.lower())
        self.assertIn("tablepreview", body)
        self.assertIn("Open this table", body)
        self.assertIn("data-kind", body)
        with open(INDEX, encoding="utf-8") as f:
            html = f.read()
        css = html.split("</style>", 1)[0]
        cotd_css = "\n".join(line for line in css.splitlines() if "#cotd" in line)
        self.assertNotIn("nth-child", cotd_css)
        self.assertNotIn("max-height", cotd_css)


class CotdDisplayTest(unittest.TestCase):
    def test_tab_shows_twenty_fixture_cards_and_the_saved_edition(self):
        chrome = shutil.which("google-chrome") or shutil.which("google-chrome-stable")
        if not chrome:
            self.fail("google-chrome is required to check Charts of the day layout")
        with tempfile.TemporaryDirectory(prefix="cotd-ui-") as tmp:
            fixture = os.path.join(tmp, "fixture")
            os.makedirs(os.path.join(fixture, "cotd"))
            os.symlink(INDEX, os.path.join(fixture, "index.html"))
            os.symlink(os.path.join(ROOT, "static", "echarts.min.js"), os.path.join(fixture, "echarts.min.js"))
            os.makedirs(os.path.join(fixture, "sheets"))
            os.symlink(os.path.join(ROOT, "static", "sheets", "catalog.json"),
                       os.path.join(fixture, "sheets", "catalog.json"))
            items = []
            for i in range(1, 18):
                items.append({
                    "sheet": "Bot experiments",
                    "tab": f"sample tab {i}",
                    "title": f"Fixture chart {i:02d}",
                    "kind": "chart",
                    "chart_n": 1,
                    "image": f"cotd/2099-01-15/{i:02d}.png",
                    "picked": f"picked note {i} should stay off the card",
                    "matters": f"matters note {i}",
                    "know": f"know note {i} stays off the card",
                    "sheet_url": f"https://docs.google.com/spreadsheets/d/sheet/edit#gid={900000 + i}",
                })
            items.append({
                "sheet": "bot experiments 2",
                "tab": "13 BTC cost basis by holder",
                "title": "Average acquisition cost: treasury companies vs. miners",
                "kind": "chart",
                "chart_n": 2,
                "image": "cotd/2099-01-15/18.png",
                "picked": "picked note 18 should stay off the card",
                "matters": "matters note 18",
                "know": "know note 18 stays off the card",
                "sheet_url": "https://docs.google.com/spreadsheets/d/%s/edit#gid=1078237833" % BOT2,
            })
            items.append({
                "sheet": "bot experiments 2",
                "tab": "Sample table with preview",
                "title": "Sample table with preview",
                "kind": "table",
                "chart_n": 1,
                "image": "cotd/2099-01-15/19.png",
                "picked": "picked note table should stay off the card",
                "matters": "matters note table",
                "know": "know note table stays off the card",
                "sheet_url": "https://docs.google.com/spreadsheets/d/sheet/edit#gid=42",
            })
            items.append({
                "sheet": "bot experiments 2",
                "tab": "10 MSTR convertibles table",
                "title": "10 MSTR convertibles table",
                "kind": "table",
                "chart_n": 1,
                "picked": "picked note bare table should stay off the card",
                "matters": "matters note bare",
                "know": "know note bare stays off the card",
                "sheet_url": "https://docs.google.com/spreadsheets/d/%s/edit#gid=1132545646" % BOT2,
            })
            with open(os.path.join(fixture, "cotd", "today.json"), "w", encoding="utf-8") as f:
                json.dump({
                    "date": "2099-01-15",
                    "random": True,
                    "theme": "20 items drawn at random from the sheet library.",
                    "items": items,
                }, f)
            roots = {"fixture": fixture, "real": os.path.join(ROOT, "static")}
            server = _serve(roots)
            port = server.server_address[1]
            host = f"http://127.0.0.1:{port}"
            try:
                with Chrome(chrome) as browser:
                    shown = browser.cards(f"{host}/fixture/index.html")
                    self.assertEqual(shown["n"], 20, shown)
                    self.assertEqual(shown["hidden"], 0, shown)
                    self.assertEqual(shown["display"], "block")
                    self.assertEqual(shown["titles"][0], "1. Fixture chart 01")
                    self.assertEqual(shown["titles"][9], "10. Fixture chart 10")
                    self.assertEqual(shown["titles"][17], "18. Average acquisition cost: treasury companies vs. miners")
                    self.assertEqual(shown["titles"][18], "19. Sample table with preview")
                    self.assertEqual(shown["titles"][19], "20. 10 MSTR convertibles table")
                    self.assertEqual(shown["imgs"], 19, shown)
                    self.assertEqual(shown["tables"], 2, shown)
                    self.assertEqual(shown["previews"], 1, shown)
                    self.assertEqual(shown["kinds"][18], "table")
                    self.assertEqual(shown["kinds"][19], "table")
                    self.assertIn("20 items drawn at random from the sheet library.", shown["text"])
                    self.assertIn("Bot experiments", shown["text"])
                    self.assertIn("Open this table", shown["text"])
                    self.assertIn("open in sheet", shown["text"])
                    self.assertNotIn("picked note", shown["text"])
                    self.assertNotIn("matters note", shown["text"])
                    self.assertNotIn("know note", shown["text"])
                    self.assertEqual(shown["headings"], [])
                    self.assertEqual(shown["picks"], 0)
                    self.assertEqual(shown["whys"], [])
                    self.assertNotIn("Today's picks", shown["text"])
                    self.assertNotIn("Random from the library", shown["text"])
                    self.assertNotIn("Why it was picked", shown["text"])
                    self.assertNotIn("Why it matters", shown["text"])
                    self.assertNotIn("What you should know", shown["text"])
                    self.assertNotIn("recommended", shown["text"].lower())
                    self.assertNotIn("curated", shown["text"].lower())
                    self.assertEqual(shown["favs"][17], "bot2/1078237833/2")
                    self.assertEqual(shown["favs"][19], "bot2/1132545646/1")
                    narrow = browser.cards(f"{host}/fixture/index.html", width=390, height=800, mobile=True)
                    self.assertEqual(narrow["n"], 20, narrow)
                    self.assertEqual(narrow["hidden"], 0, narrow)
                    with open(os.path.join(ROOT, "static", "cotd", "today.json"), encoding="utf-8") as f:
                        saved = json.load(f)
                    live = browser.cards(f"{host}/real/index.html")
                    picks = saved["picks"] if isinstance(saved.get("picks"), list) else []
                    shown = (picks + saved["items"]) if picks else saved["items"]
                    self.assertEqual(live["n"], len(shown), live["titles"])
                    self.assertEqual(live["hidden"], 0)
                    self.assertEqual(live["imgs"], sum(1 for it in shown if it.get("image")))
                    if saved.get("random"):
                        self.assertIn(saved["theme"], live["text"])
                    else:
                        self.assertNotIn(saved["theme"][:48], live["text"])
                    picked_note = (shown[0].get("picked") or "") if shown else ""
                    if picked_note:
                        self.assertNotIn(picked_note[:48], live["text"])
                    if picks:
                        self.assertEqual(live["headings"], ["Today's picks", "Random from the library"])
                        self.assertEqual(live["picks"], len(picks))
                        self.assertIn("Today's picks", live["text"])
                        self.assertIn("Random from the library", live["text"])
                        self.assertIn("Why it was picked", live["text"])
                        self.assertEqual(live["titles"][0], "1. " + picks[0]["title"])
                        self.assertEqual(
                            live["titles"][-1],
                            f"{len(saved['items'])}. " + saved["items"][-1]["title"])
                    else:
                        self.assertEqual(live["headings"], [])
                        self.assertEqual(live["picks"], 0)
                        self.assertNotIn("Today's picks", live["text"])
                        self.assertNotIn("Random from the library", live["text"])
                        self.assertNotIn("Why it was picked", live["text"])
                        self.assertEqual(live["titles"][0], "1. " + saved["items"][0]["title"])
                        self.assertEqual(
                            live["titles"][-1],
                            f"{len(saved['items'])}. " + saved["items"][-1]["title"])
                    self.assertNotIn("Why it matters", live["text"])
                    self.assertNotIn("What you should know", live["text"])
                    self.assertTrue(any(live["favs"]), live["favs"])
                    for gid in RETIRED:
                        self.assertNotIn(gid, live["text"])
                    for tab in RETIRED_TABS:
                        self.assertNotIn(tab, live["text"])
            finally:
                server.shutdown()
                server.server_close()

    def test_picks_render_above_random_and_notes_stay_on_the_card(self):
        chrome = shutil.which("google-chrome") or shutil.which("google-chrome-stable")
        if not chrome:
            self.fail("google-chrome is required to check Charts of the day layout")
        with tempfile.TemporaryDirectory(prefix="cotd-picks-ui-") as tmp:
            fixture = os.path.join(tmp, "fixture")
            os.makedirs(os.path.join(fixture, "cotd"))
            os.symlink(INDEX, os.path.join(fixture, "index.html"))
            os.symlink(os.path.join(ROOT, "static", "echarts.min.js"), os.path.join(fixture, "echarts.min.js"))
            os.makedirs(os.path.join(fixture, "sheets"))
            os.symlink(os.path.join(ROOT, "static", "sheets", "catalog.json"),
                       os.path.join(fixture, "sheets", "catalog.json"))
            picks = []
            for i in range(1, 6):
                picks.append({
                    "sheet": "Bot experiments",
                    "tab": f"pick tab {i}",
                    "title": f"Pick chart {i}",
                    "kind": "chart",
                    "chart_n": 1,
                    "section": "picks",
                    "description": f"Pick {i} shows the spread.",
                    "reason": f"Pick {i} moved today.",
                    "image": f"cotd/2099-02-02/{i:02d}.png",
                    "sheet_url": f"https://docs.google.com/spreadsheets/d/sheet/edit#gid={800000 + i}",
                    "picked": "old picked note must stay off the card",
                })
            random_items = []
            for i in range(1, 5):
                random_items.append({
                    "sheet": "Bot experiments",
                    "tab": f"random tab {i}",
                    "title": f"Random chart {i}",
                    "kind": "chart",
                    "chart_n": 1,
                    "section": "random",
                    "image": f"cotd/2099-02-02/{i + 10:02d}.png",
                    "picked": f"picked note {i} should stay off the card",
                    "matters": f"matters note {i}",
                    "know": f"know note {i} stays off the card",
                    "sheet_url": f"https://docs.google.com/spreadsheets/d/sheet/edit#gid={810000 + i}",
                })
            with open(os.path.join(fixture, "cotd", "today.json"), "w", encoding="utf-8") as f:
                json.dump({
                    "date": "2099-02-02",
                    "random": True,
                    "theme": "5 picks, plus 4 items drawn at random from the sheet library.",
                    "picks": picks,
                    "items": random_items,
                }, f)
            embedded = os.path.join(tmp, "embedded")
            os.makedirs(os.path.join(embedded, "cotd"))
            os.symlink(INDEX, os.path.join(embedded, "index.html"))
            os.symlink(os.path.join(ROOT, "static", "echarts.min.js"), os.path.join(embedded, "echarts.min.js"))
            os.makedirs(os.path.join(embedded, "sheets"))
            os.symlink(os.path.join(ROOT, "static", "sheets", "catalog.json"),
                       os.path.join(embedded, "sheets", "catalog.json"))
            with open(os.path.join(embedded, "cotd", "today.json"), "w", encoding="utf-8") as f:
                json.dump({
                    "date": "2099-02-03",
                    "items": picks + random_items,
                }, f)
            server = _serve({"fixture": fixture, "embedded": embedded})
            host = f"http://127.0.0.1:{server.server_address[1]}"
            try:
                with Chrome(chrome) as browser:
                    shown = browser.cards(f"{host}/fixture/index.html")
                    self.assertEqual(shown["headings"], ["Today's picks", "Random from the library"])
                    self.assertEqual(shown["picks"], 5)
                    self.assertEqual(shown["n"], 9, shown["titles"])
                    self.assertEqual(shown["titles"][0], "1. Pick chart 1")
                    self.assertEqual(shown["titles"][4], "5. Pick chart 5")
                    self.assertEqual(shown["titles"][5], "1. Random chart 1")
                    self.assertEqual(shown["titles"][8], "4. Random chart 4")
                    self.assertEqual(shown["descs"], [f"Pick {i} shows the spread." for i in range(1, 6)])
                    self.assertEqual(shown["whys"], [f"Why it was picked\nPick {i} moved today." for i in range(1, 6)])
                    self.assertEqual(shown["pickTitlePx"], "20px")
                    self.assertEqual(shown["randTitlePx"], "17px")
                    self.assertIn("5 picks, plus 4 items drawn at random from the sheet library.", shown["text"])
                    self.assertNotIn("old picked note", shown["text"])
                    self.assertNotIn("picked note", shown["text"])
                    self.assertNotIn("matters note", shown["text"])
                    self.assertNotIn("know note", shown["text"])
                    self.assertNotIn("Why it matters", shown["text"])
                    narrow = browser.cards(f"{host}/fixture/index.html", width=390, height=800, mobile=True)
                    self.assertEqual(narrow["n"], 9, narrow)
                    self.assertEqual(narrow["headings"], ["Today's picks", "Random from the library"])
                    self.assertEqual(narrow["hidden"], 0, narrow)
                    old = browser.cards(f"{host}/embedded/index.html")
                    self.assertEqual(old["headings"], ["Today's picks", "Random from the library"])
                    self.assertEqual(old["picks"], 5)
                    self.assertEqual(old["titles"][0], "1. Pick chart 1")
                    self.assertEqual(old["titles"][5], "1. Random chart 1")
                    self.assertIn("Pick 1 shows the spread.", old["text"])
                    self.assertIn("Why it was picked", old["text"])
            finally:
                server.shutdown()
                server.server_close()


def _color_png(path):
    from PIL import Image
    im = Image.new("RGB", (64, 36))
    px = im.load()
    for y in range(im.height):
        for x in range(im.width):
            px[x, y] = ((x * 17 + y * 3) % 256, (x * 5 + y * 13) % 256, (x * y + 40) % 256)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.save(path)


def _write_catalog(repo, tabs):
    dest = os.path.join(repo, "static", "sheets")
    os.makedirs(dest, exist_ok=True)
    doc = {
        "books": [
            {"id": "bot1", "name": "Bot experiments", "spreadsheetId": BOT1},
            {"id": "bot2", "name": "bot experiments 2", "spreadsheetId": BOT2},
        ],
        "tabs": tabs,
    }
    with open(os.path.join(dest, "catalog.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f)
    return doc


def _chart(gid, title, book="bot1"):
    return {
        "book": book, "tab": title, "gid": gid,
        "charts": [title], "chartList": [{"n": 1, "title": title}],
    }


def _write_cards(repo, date, rows):
    folder = os.path.join(repo, "static", "cotd", date)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "cards.json"), "w", encoding="utf-8") as f:
        json.dump({"date": date, "items": rows}, f)


class CotdRandomTest(unittest.TestCase):
    def test_pool_drops_exclusions_and_includes_tables(self):
        catalog = {
            "books": [
                {"id": "bot1", "name": "Bot experiments", "spreadsheetId": BOT1},
                {"id": "bot2", "name": "bot experiments 2", "spreadsheetId": BOT2},
            ],
            "tabs": [
                _chart(1547332232, "161 Nvidia P-S and P-E"),
                _chart(645072508, "69 Mark MSTR red dot tracker", book="bot2"),
                {"book": "bot1", "tab": "retired table", "gid": 333185169, "charts": [], "chartList": []},
                {"book": "bot1", "tab": "plain table", "gid": 810001, "charts": [], "chartList": []},
                {"book": "bot1", "tab": "two", "gid": 810002, "charts": ["Alpha", "Beta"],
                 "chartList": [{"n": 1, "title": "Alpha"}, {"n": 2, "title": "Beta"}]},
                _chart(171599627, "160 China vs Mexico vs Taiwan"),
            ],
        }
        # Catalog order must not change the pool. Reversed tabs draw the same way.
        forward = cotd_build.pool_items(catalog)
        backward = cotd_build.pool_items({**catalog, "tabs": list(reversed(catalog["tabs"]))})
        self.assertEqual(forward, backward)
        keys = {(it["book"], it["gid"], it["chart_n"], it["kind"]) for it in forward}
        self.assertNotIn(("bot1", 1547332232, 1, "chart"), keys)
        self.assertNotIn(("bot2", 645072508, 1, "chart"), keys)
        self.assertNotIn(("bot1", 333185169, 1, "table"), keys)
        self.assertIn(("bot1", 810001, 1, "table"), keys)
        self.assertIn(("bot1", 810002, 1, "chart"), keys)
        self.assertIn(("bot1", 810002, 2, "chart"), keys)
        self.assertIn(("bot1", 171599627, 1, "chart"), keys)
        table = next(it for it in forward if it["kind"] == "table")
        self.assertEqual(table["title"], "plain table")
        self.assertEqual(table["chart_n"], 1)
        self.assertEqual(table["sheet"], "Bot experiments")

    def test_draw_is_twenty_and_skips_the_previous_three_days(self):
        tabs = [_chart(700000 + i, "chart %02d" % i) for i in range(1, 18)]
        tabs.append({"book": "bot1", "tab": "the table", "gid": 700100, "charts": [], "chartList": []})
        tabs.append({"book": "bot1", "tab": "two", "gid": 700200, "charts": ["Alpha", "Beta"],
                     "chartList": [{"n": 1, "title": "Alpha"}, {"n": 2, "title": "Beta"}]})
        tabs.append(_chart(700300, "blocked whole tab"))
        tabs.append(_chart(700301, "blocked on day 3"))
        tabs.append(_chart(700304, "four days ago"))
        tabs.append(_chart(1547332232, "161 Nvidia P-S and P-E"))
        with tempfile.TemporaryDirectory(prefix="cotd-draw-") as repo:
            _write_catalog(repo, tabs)
            _write_cards(repo, "2099-07-04", [{"book": "bot1", "gid": 700200, "chart_n": 2, "tab": "two", "title": "Beta"}])
            _write_cards(repo, "2099-07-03", [{"book": "bot1", "gid": 700300, "tab": "blocked whole tab", "title": "blocked whole tab"}])
            _write_cards(repo, "2099-07-02", [{"book": "bot1", "gid": 700301, "chart_n": 1, "tab": "blocked on day 3", "title": "blocked on day 3"}])
            _write_cards(repo, "2099-07-01", [{"book": "bot1", "gid": 700304, "chart_n": 1, "tab": "four days ago", "title": "four days ago"}])
            drawn = cotd_build.select_edition(repo, "2099-07-05")
            got = {(it["gid"], it.get("chart_n"), it["kind"]) for it in drawn}
            self.assertEqual(len(drawn), 20, sorted(got))
            self.assertEqual(got, {
                *{(700000 + i, 1, "chart") for i in range(1, 18)},
                (700100, 1, "table"),
                (700200, 1, "chart"),
                (700304, 1, "chart"),
            })
            self.assertNotIn((700200, 2, "chart"), got)
            self.assertNotIn((700300, 1, "chart"), got)
            self.assertNotIn((700301, 1, "chart"), got)
            self.assertNotIn((1547332232, 1, "chart"), got)
            self.assertEqual(drawn, cotd_build.select_edition(repo, "2099-07-05"))
            self.assertNotEqual(drawn, cotd_build.select_edition(repo, "2099-07-05", seed="other-seed"))

    def test_fewer_than_twenty_publishes_tables_and_no_notes(self):
        tabs = [
            _chart(810001, "good chart"),
            _chart(810002, "blank chart"),
            {"book": "bot1", "tab": "thumb table", "gid": 810003, "charts": [], "chartList": []},
            {"book": "bot1", "tab": "bare table", "gid": 810004, "charts": [], "chartList": []},
            {"book": "bot1", "tab": "multi", "gid": 810005, "charts": ["A", "B"],
             "chartList": [{"n": 1, "title": "A"}, {"n": 2, "title": "B"}]},
            _chart(645072508, "69 Mark MSTR red dot tracker", book="bot2"),
        ]
        with tempfile.TemporaryDirectory(prefix="cotd-short-") as repo:
            _write_catalog(repo, tabs)
            _color_png(os.path.join(repo, "static", "sheets", "full", "bot1", "810001.png"))
            from PIL import Image
            blank = os.path.join(repo, "static", "sheets", "full", "bot1", "810002.png")
            os.makedirs(os.path.dirname(blank), exist_ok=True)
            Image.new("RGB", (32, 32), "white").save(blank)
            thumb = os.path.join(repo, "static", "sheets", "thumbs", "bot1", "810003.jpg")
            os.makedirs(os.path.dirname(thumb), exist_ok=True)
            _color_png(os.path.join(repo, "static", "sheets", "full", "bot1", "810005.png"))
            im = Image.new("RGB", (40, 24))
            px = im.load()
            for y in range(24):
                for x in range(40):
                    px[x, y] = ((x * 9) % 256, (y * 11) % 256, (x + y * 3) % 256)
            im.save(thumb, "JPEG")
            doc = cotd_build.publish_random(repo, "2099-08-01", 0)
            self.assertTrue(doc["random"])
            # The white PNG is a blank chart, so it is not drawn. The other five are.
            self.assertEqual(len(doc["items"]), 5, doc["items"])
            self.assertEqual(doc["theme"], "5 items drawn at random from the sheet library.")
            by_gid = {}
            for row in doc["items"]:
                self.assertNotIn("picked", row)
                self.assertNotIn("matters", row)
                self.assertNotIn("know", row)
                self.assertGreaterEqual(row["chart_n"], 1)
                gid = int(row["sheet_url"].rsplit("gid=", 1)[1])
                by_gid[(gid, row["chart_n"])] = row
            self.assertEqual(set(by_gid), {(810001, 1), (810003, 1), (810004, 1), (810005, 1), (810005, 2)})
            self.assertNotIn((810002, 1), by_gid)
            self.assertEqual(by_gid[(810001, 1)]["kind"], "chart")
            self.assertTrue(by_gid[(810001, 1)]["image"].endswith(".png"))
            self.assertEqual(by_gid[(810003, 1)]["kind"], "table")
            self.assertTrue(by_gid[(810003, 1)]["image"].endswith(".png"))
            self.assertEqual(by_gid[(810004, 1)]["kind"], "table")
            self.assertEqual(by_gid[(810004, 1)]["title"], "bare table")
            self.assertNotIn("image", by_gid[(810004, 1)])
            self.assertIn("image", by_gid[(810005, 1)])
            self.assertNotIn("image", by_gid[(810005, 2)])
            self.assertNotIn(645072508, {gid for gid, _n in by_gid})
            with open(os.path.join(repo, "static", "cotd", "2099-08-01", "cards.json"), encoding="utf-8") as f:
                cards = json.load(f)
            self.assertTrue(any(it.get("kind") == "table" and it.get("chart_n") == 1 for it in cards["items"]))
            again = cotd_build.publish_random(repo, "2099-08-01", 0)
            self.assertEqual([row["title"] for row in again["items"]], [row["title"] for row in doc["items"]])
            run = subprocess.run(
                [sys.executable, SCRIPT, "--repo", repo, "--date", "2099-08-01", "--keep-old", "0"],
                capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            with open(os.path.join(repo, "static", "cotd", "today.json"), encoding="utf-8") as f:
                saved = json.load(f)
            self.assertEqual(len(saved["items"]), 5)
            self.assertNotIn("picks", saved)
            self.assertNotIn("810002", json.dumps(saved))
            refused = subprocess.run(
                [sys.executable, SCRIPT, os.path.join(repo, "picks.json")],
                capture_output=True, text=True)
            self.assertNotEqual(refused.returncode, 0, refused.stdout)
            self.assertRegex(cotd_build.today_et(), r"^\d{4}-\d{2}-\d{2}$")

    def test_order_is_a_shuffle_and_a_single_draw_can_hit_every_item(self):
        tabs = [_chart(600000 + i, "item %d" % i) for i in range(5)]
        with tempfile.TemporaryDirectory(prefix="cotd-shuffle-") as repo:
            _write_catalog(repo, tabs)
            orders = []
            from collections import Counter
            hits = Counter()
            for seed in range(300):
                got = cotd_build.select_edition(repo, "2099-09-01", seed=seed)
                orders.append(tuple(it["gid"] for it in got))
                self.assertEqual(set(orders[-1]), {600000 + i for i in range(5)})
                one = cotd_build.select_edition(repo, "2099-09-02", seed=seed, size=1)
                self.assertEqual(len(one), 1)
                hits[one[0]["gid"]] += 1
            self.assertGreater(len(set(orders)), 1)
            self.assertEqual(set(hits), {600000 + i for i in range(5)})
            for gid, n in hits.items():
                self.assertGreater(n, 20, (gid, n, hits))

    def test_live_catalog_draws_twenty_outside_the_last_three_editions(self):
        pool = cotd_build.pool_items(cotd_build.load_catalog_doc(ROOT))
        pairs = {(it["book"], it["gid"]) for it in pool}
        self.assertNotIn(("bot2", 645072508), pairs)
        for gid in RETIRED:
            self.assertNotIn(("bot1", int(gid)), pairs)
            self.assertNotIn(("bot2", int(gid)), pairs)
        self.assertTrue(any(it["kind"] == "table" for it in pool))
        self.assertGreaterEqual(len(pool), 20)
        with open(os.path.join(ROOT, "static", "cotd", "today.json"), encoding="utf-8") as f:
            edition = json.load(f)["date"]
        items = cotd_build.select_edition(ROOT, edition)
        self.assertEqual(len(items), 20)
        recent = cotd_build.recent_charts(ROOT, edition)
        day = cotd_build.datetime.date.fromisoformat(edition)
        history_on_disk = any(
            os.path.isfile(os.path.join(ROOT, "static", "cotd", (day - cotd_build.datetime.timedelta(days=delta)).isoformat(), "cards.json"))
            for delta in (1, 2, 3))
        if history_on_disk:
            self.assertTrue(recent)
        for it in items:
            self.assertIsNone(cotd_build.repeated_recent(it, recent))
            self.assertFalse(cotd_build.pick_excluded(it))
            self.assertIn(it["kind"], ("chart", "table"))
            self.assertGreaterEqual(it["chart_n"], 1)
        self.assertEqual(items, cotd_build.select_edition(ROOT, edition))

    def test_unreadable_history_excludes_nothing(self):
        with tempfile.TemporaryDirectory(prefix="cotd-badhist-") as repo:
            _write_catalog(repo, [
                _chart(42, "only chart"),
                {"book": "bot1", "tab": "only table", "gid": 43, "charts": [], "chartList": []},
            ])
            folder = os.path.join(repo, "static", "cotd", "2099-11-01")
            os.makedirs(folder)
            with open(os.path.join(folder, "cards.json"), "w", encoding="utf-8") as f:
                f.write("{")
            drawn = cotd_build.select_edition(repo, "2099-11-02")
            self.assertEqual({(it["gid"], it["kind"]) for it in drawn}, {(42, "chart"), (43, "table")})

    def test_history_uses_items_when_present_and_arrays_otherwise(self):
        with tempfile.TemporaryDirectory(prefix="cotd-histshape-") as repo:
            _write_catalog(repo, [_chart(1, "only")])
            both = os.path.join(repo, "static", "cotd", "2099-04-01")
            os.makedirs(both)
            with open(os.path.join(both, "cards.json"), "w", encoding="utf-8") as f:
                json.dump({
                    "date": "2099-04-01",
                    "items": [{"book": "bot1", "gid": 11, "chart_n": 1, "tab": "in items", "title": "in items"}],
                    "picks": [{"book": "bot1", "gid": 22, "chart_n": 1, "tab": "only in array", "title": "only in array"}],
                    "random": [{"book": "bot1", "gid": 33, "chart_n": 1, "tab": "also array", "title": "also array"}],
                }, f)
            arrays = os.path.join(repo, "static", "cotd", "2099-04-02")
            os.makedirs(arrays)
            with open(os.path.join(arrays, "cards.json"), "w", encoding="utf-8") as f:
                json.dump({
                    "date": "2099-04-02",
                    "picks": [{"book": "bot1", "gid": 44, "chart_n": 2, "section": "picks", "tab": "pick", "title": "pick"}],
                    "random": [{"book": "bot1", "gid": 55, "chart_n": 1, "section": "random", "tab": "rand", "title": "rand"}],
                }, f)
            recent = cotd_build.recent_charts(repo, "2099-04-03")
            got = {(row["gid"], row["chart_n"]) for row in recent}
            self.assertIn((11, 1), got)
            self.assertNotIn((22, 1), got)
            self.assertNotIn((33, 1), got)
            self.assertIn((44, 2), got)
            self.assertIn((55, 1), got)

    def test_empty_pool_publishes_an_empty_edition(self):
        with tempfile.TemporaryDirectory(prefix="cotd-empty-") as repo:
            _write_catalog(repo, [_chart(1547332232, "161 Nvidia P-S and P-E")])
            doc = cotd_build.publish_random(repo, "2099-10-01", 0)
            self.assertEqual(doc["items"], [])
            self.assertEqual(doc["theme"], "0 items drawn at random from the sheet library.")
            self.assertTrue(doc["random"])


def _run_build(repo, date, picks=None, edition=None):
    cmd = [sys.executable, SCRIPT, "--repo", repo, "--date", date, "--keep-old", "0"]
    if picks:
        cmd += ["--picks", picks]
    if edition:
        cmd += ["--edition", edition]
    return subprocess.run(cmd, capture_output=True, text=True)


def _read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class CotdEditionHistoryTest(unittest.TestCase):
    """Morning cards.json survives the 1 PM run, and both editions count for 3 days."""

    def _repo(self, tmp, n=40):
        tabs = [_chart(600000 + i, "Series %02d" % i) for i in range(1, n + 1)]
        _write_catalog(tmp, tabs)
        return tmp

    def _picks(self, repo, gids, name="picks.json"):
        path = os.path.join(repo, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump([{"book": "bot1", "gid": g, "description": "Shows %s." % g,
                        "reason": "Chosen for %s." % g} for g in gids], f)
        return path

    def test_1pm_build_keeps_the_morning_cards(self):
        with tempfile.TemporaryDirectory(prefix="cotd-1pm-") as repo:
            self._repo(repo)
            morning_picks = self._picks(repo, [600001, 600002, 600003, 600004, 600005], "morning.json")
            run = _run_build(repo, "2099-07-10", morning_picks)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            folder = os.path.join(repo, "static", "cotd", "2099-07-10")
            with open(os.path.join(folder, "cards.json"), "rb") as f:
                morning_bytes = f.read()
            self.assertFalse(os.path.exists(os.path.join(folder, "cards-1pm.json")))
            morning_gids = {c["gid"] for c in json.loads(morning_bytes)["items"]}
            fresh = [g for g in range(600001, 600041) if g not in morning_gids][:5]
            pm_picks = self._picks(repo, fresh, "pm.json")
            run = _run_build(repo, "2099-07-10", pm_picks, edition="1pm")
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            with open(os.path.join(folder, "cards.json"), "rb") as f:
                self.assertEqual(f.read(), morning_bytes)
            pm_cards = _read_json(os.path.join(folder, "cards-1pm.json"))
            today = _read_json(os.path.join(repo, "static", "cotd", "today.json"))
            self.assertEqual(pm_cards["items"], cotd_build.cards_from_published(today)["items"])
            self.assertEqual([c["gid"] for c in pm_cards["picks"]], fresh)
            # The 1 PM edition leaves out every morning card.
            morning_keys = {(c["gid"], c.get("chart_n")) for c in json.loads(morning_bytes)["items"]}
            pm_keys = {(c["gid"], c.get("chart_n")) for c in pm_cards["items"]}
            self.assertTrue(morning_keys.isdisjoint(pm_keys), morning_keys & pm_keys)
            # A rerun of the 1 PM edition without the flag still keeps the morning file.
            run = _run_build(repo, "2099-07-10", pm_picks)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            with open(os.path.join(folder, "cards.json"), "rb") as f:
                self.assertEqual(f.read(), morning_bytes)
            # The next morning counts both of D-1's editions.
            recent = {(r["gid"], r["chart_n"]) for r in cotd_build.recent_charts(repo, "2099-07-11")}
            self.assertTrue(morning_keys <= recent)
            self.assertTrue(pm_keys <= recent)
            drawn = {(it["gid"], it["chart_n"]) for it in cotd_build.select_edition(repo, "2099-07-11")}
            self.assertTrue(drawn.isdisjoint(morning_keys | pm_keys))

    def test_1pm_without_a_morning_file_writes_cards_json(self):
        with tempfile.TemporaryDirectory(prefix="cotd-1pm-nomorning-") as repo:
            self._repo(repo)
            run = _run_build(repo, "2099-07-20", edition="1pm")
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            folder = os.path.join(repo, "static", "cotd", "2099-07-20")
            self.assertTrue(os.path.isfile(os.path.join(folder, "cards.json")))
            self.assertFalse(os.path.exists(os.path.join(folder, "cards-1pm.json")))

    def test_pick_repeating_a_d1_morning_card_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix="cotd-d1-morning-") as repo:
            self._repo(repo)
            # D-1: the morning edition had 600021, the 1 PM edition replaced it with 600022.
            _write_cards(repo, "2099-07-09", [
                {"book": "bot1", "gid": 600021, "chart_n": 1, "tab": "Series 21", "title": "Series 21"}])
            folder = os.path.join(repo, "static", "cotd", "2099-07-09")
            with open(os.path.join(folder, "cards-1pm.json"), "w", encoding="utf-8") as f:
                json.dump({"date": "2099-07-09", "items": [
                    {"book": "bot1", "gid": 600022, "chart_n": 1, "tab": "Series 22", "title": "Series 22"}]}, f)
            for gid in (600021, 600022):
                path = self._picks(repo, [gid, 600031, 600032, 600033, 600034])
                run = _run_build(repo, "2099-07-10", path)
                self.assertNotEqual(run.returncode, 0)
                self.assertIn("repeats a chart from 2099-07-09", run.stdout + run.stderr)
            ok = self._picks(repo, [600030, 600031, 600032, 600033, 600034])
            run = _run_build(repo, "2099-07-10", ok)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_1pm_pick_repeating_that_morning_card_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix="cotd-same-morning-") as repo:
            self._repo(repo)
            _write_cards(repo, "2099-07-10", [
                {"book": "bot1", "gid": 600021, "chart_n": 1, "tab": "Series 21", "title": "Series 21"}])
            path = self._picks(repo, [600021, 600031, 600032, 600033, 600034])
            run = _run_build(repo, "2099-07-10", path, edition="1pm")
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("repeats a chart from 2099-07-10", run.stdout + run.stderr)


class CotdUntitledAndMetaTest(unittest.TestCase):
    def _catalog(self, repo):
        tabs = [_chart(700000 + i, "Series %02d" % i) for i in range(1, 31)]
        tabs.append({"book": "bot1", "tab": "dup three", "gid": 700050,
                     "charts": ["Same title", "Same title", "Same title"],
                     "chartList": [{"n": 1, "title": "Same title"}, {"n": 2, "title": "Same title"},
                                   {"n": 3, "title": "Same title"}]})
        tabs.append({"book": "bot3", "tab": "Sources", "gid": 665200033, "charts": [], "chartList": []})
        tabs.append({"book": "bot3", "tab": " sheet calendar ", "gid": 970854457, "charts": [], "chartList": []})
        tabs.append({"book": "bot1", "tab": "SOURCES", "gid": 700060, "charts": [], "chartList": []})
        doc = _write_catalog(repo, tabs)
        doc["books"].append({"id": "bot3", "name": "My Bot's Sheets",
                            "spreadsheetId": "1BiV5QZti6uHTK1xBFDrTxcY9pimy0tR9o5YZb2fIqNU"})
        with open(os.path.join(repo, "static", "sheets", "catalog.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f)
        # "Chart 3" has a library PNG of its own.
        _color_png(os.path.join(repo, "static", "sheets", "full", "bot1", "700050_3.png"))
        return doc

    def test_chart_n_label_with_its_own_png_is_not_in_the_pool(self):
        with tempfile.TemporaryDirectory(prefix="cotd-chartn-") as repo:
            doc = self._catalog(repo)
            rows = cotd_build.chart_rows(next(t for t in doc["tabs"] if t["gid"] == 700050))
            self.assertEqual(rows[2]["label"], "Chart 3")
            self.assertTrue(cotd_build.library_preview(repo, "bot1", 700050, 3))
            pool = {(it["gid"], it["chart_n"]) for it in cotd_build.pool_items(doc, repo)}
            for n in (1, 2, 3):
                self.assertNotIn((700050, n), pool)
            why = cotd_build.explain_ineligible("bot1", 700050, 3, doc, repo)
            self.assertTrue(why and "cannot be picked" in why, why)

    def test_sources_and_sheet_calendar_never_appear(self):
        with tempfile.TemporaryDirectory(prefix="cotd-meta-") as repo:
            doc = self._catalog(repo)
            pool = cotd_build.pool_items(doc, repo)
            names = {" ".join(it["tab"].split()).lower() for it in pool}
            self.assertNotIn("sources", names)
            self.assertNotIn("sheet calendar", names)
            for book, gid in (("bot3", 665200033), ("bot3", 970854457), ("bot1", 700060)):
                self.assertTrue(cotd_build.explain_ineligible(book, gid, None, doc, repo))
            path = os.path.join(repo, "picks.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump([{"book": "bot3", "gid": 665200033, "description": "d", "reason": "r"}] +
                          [{"book": "bot1", "gid": 700000 + i, "description": "d", "reason": "r"} for i in range(1, 5)], f)
            run = _run_build(repo, "2099-09-01", path)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("Sheet Calendar", run.stdout + run.stderr)
            run = _run_build(repo, "2099-09-01")
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            today = json.dumps(_read_json(os.path.join(repo, "static", "cotd", "today.json")))
            self.assertNotIn("665200033", today)
            self.assertNotIn("970854457", today)
            self.assertNotIn("700060", today)
            self.assertNotIn("700050", today)


class CotdPicksTest(unittest.TestCase):
    def test_picks_are_validated_and_kept_out_of_the_random_twenty(self):
        tabs = [_chart(500000 + i, "Series %02d" % i) for i in range(1, 31)]
        tabs.append({"book": "bot1", "tab": "plain table", "gid": 500060, "charts": [], "chartList": []})
        tabs.append({"book": "bot1", "tab": "two charts", "gid": 500050, "charts": ["Alpha", "Beta"],
                     "chartList": [{"n": 1, "title": "Alpha"}, {"n": 2, "title": "Beta"}]})
        tabs.append(_chart(1547332232, "161 Nvidia P-S and P-E"))
        tabs.append(_chart(500070, "Chart 2"))
        with tempfile.TemporaryDirectory(prefix="cotd-picks-") as repo:
            _write_catalog(repo, tabs)
            _write_cards(repo, "2099-12-02", [
                {"book": "bot1", "gid": 500001, "chart_n": 1, "tab": "Series 01", "title": "Series 01"},
            ])
            from PIL import Image
            blank = os.path.join(repo, "static", "sheets", "full", "bot1", "500020.png")
            os.makedirs(os.path.dirname(blank), exist_ok=True)
            Image.new("RGB", (40, 24), "white").save(blank)

            def row(gid, **kw):
                item = {"book": "bot1", "gid": gid, "description": "Shows %s." % gid, "reason": "Chosen for %s." % gid}
                item.update(kw)
                return item

            def five(*extra):
                base = [row(500010), row(500011), row(500012), row(500013), row(500014)]
                for i, item in enumerate(extra):
                    base[i] = item
                return base

            def refuse(rows, needle):
                path = os.path.join(repo, "bad-picks.json")
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(rows, f)
                with self.assertRaises(SystemExit) as caught:
                    cotd_build.load_picks(path, repo, "2099-12-04")
                self.assertIn(needle, str(caught.exception))
                self.assertFalse(os.path.exists(os.path.join(repo, "static", "cotd", "today.json")))

            refuse(five()[:4], "exactly 5")
            refuse({"picks": five()[:4]}, "exactly 5")
            refuse({"nope": True}, "JSON array")
            refuse(five(row(1547332232)), "excluded")
            refuse(five(row(999999)), "unknown tab")
            refuse(five(row(1, book="no-such-book")), "unknown book")
            refuse(five(row(500020)), "blank")
            refuse(five(row(500070)), "no title")
            refuse(five(row(500001)), "2099-12-02")
            refuse(five(row(500010, description="  ")), "description")
            refuse(five(row(500010, reason=12)), "reason")
            refuse(five(row(500010), row(500010)), "repeats pick 1")
            refuse(five(row(500050)), "set chart")
            refuse(five(row(500050, chart=9)), "chart 9")
            refuse(five(row(500010, chart="2")), "integer")
            missing = os.path.join(repo, "missing-picks.json")
            with self.assertRaises(SystemExit) as caught:
                cotd_build.load_picks(missing, repo, "2099-12-04")
            self.assertIn("could not read picks file", str(caught.exception))

            good = [
                row(500010),
                row(500011, chart=1),
                row(500060),
                row(500050, chart=2),
                row(500012, description="Series twelve in one sentence.", reason="It belongs in today's five."),
            ]
            path = os.path.join(repo, "picks.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"picks": good}, f)
            run = subprocess.run(
                [sys.executable, SCRIPT, "--repo", repo, "--date", "2099-12-04", "--picks", path, "--keep-old", "0"],
                capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + "\n" + run.stderr)
            with open(os.path.join(repo, "static", "cotd", "today.json"), encoding="utf-8") as f:
                doc = json.load(f)
            self.assertTrue(doc["random"])
            self.assertEqual(len(doc["picks"]), 5)
            self.assertEqual(len(doc["items"]), 20)
            self.assertTrue(doc["theme"].startswith("5 picks, plus 20 items"))
            pick_keys = {(int(item["sheet_url"].rsplit("gid=", 1)[1]), item["chart_n"]) for item in doc["picks"]}
            random_keys = {(int(item["sheet_url"].rsplit("gid=", 1)[1]), item["chart_n"]) for item in doc["items"]}
            self.assertEqual(pick_keys, {(500010, 1), (500011, 1), (500060, 1), (500050, 2), (500012, 1)})
            self.assertTrue(pick_keys.isdisjoint(random_keys))
            self.assertNotIn((500001, 1), random_keys)
            self.assertNotIn((1547332232, 1), random_keys)
            self.assertNotIn((500020, 1), random_keys)
            self.assertNotIn((500070, 1), random_keys)
            table = next(item for item in doc["picks"] if item["chart_n"] == 1 and item["kind"] == "table")
            self.assertEqual(table["title"], "plain table")
            self.assertEqual(table["section"], "picks")
            self.assertNotIn("image", table)
            noted = next(item for item in doc["picks"] if "gid=500012" in item["sheet_url"])
            self.assertEqual(noted["description"], "Series twelve in one sentence.")
            self.assertEqual(noted["reason"], "It belongs in today's five.")
            for item in doc["items"]:
                self.assertEqual(item["section"], "random")
                self.assertNotIn("description", item)
                self.assertNotIn("reason", item)
                self.assertNotIn("picked", item)
            panel = next(item for item in doc["picks"] if item["chart_n"] == 2)
            self.assertEqual(panel["title"], "Beta")
            with open(os.path.join(repo, "static", "cotd", "2099-12-04", "cards.json"), encoding="utf-8") as f:
                cards = json.load(f)
            self.assertEqual(len(cards["items"]), 25)
            self.assertEqual(len(cards["picks"]), 5)
            self.assertEqual(len(cards["random"]), 20)
            self.assertEqual(cards["items"][0]["section"], "picks")
            self.assertEqual(cards["picks"][0]["description"], cards["items"][0]["description"])
            self.assertEqual(cards["picks"][3]["chart_n"], 2)
            self.assertEqual(cotd_build.cards_from_published(doc)["items"], cards["items"])
            again = subprocess.run(
                [sys.executable, SCRIPT, "--repo", repo, "--date", "2099-12-04", "--picks", path, "--keep-old", "0"],
                capture_output=True, text=True)
            self.assertEqual(again.returncode, 0, again.stdout + "\n" + again.stderr)
            with open(os.path.join(repo, "static", "cotd", "today.json"), encoding="utf-8") as f:
                saved = json.load(f)
            self.assertEqual([item["title"] for item in saved["picks"]], [item["title"] for item in doc["picks"]])
            self.assertEqual([item["title"] for item in saved["items"]], [item["title"] for item in doc["items"]])
            later = cotd_build.select_edition(repo, "2099-12-05")
            later_keys = {(it["gid"], it["chart_n"]) for it in later}
            self.assertTrue(pick_keys.isdisjoint(later_keys))
            self.assertNotIn((500001, 1), later_keys)
            # The other panel on the picked tab stays available once chart 2 has aged out of the window,
            # and it stays available the next day too because only chart 2 was picked.
            self.assertIn((500050, 1), random_keys | later_keys)


def _serve(roots):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            parts = parsed.path.lstrip("/").split("/", 1)
            root = roots.get(parts[0]) if parts and parts[0] else None
            rel = parts[1] if root and len(parts) > 1 and parts[1] else "index.html"
            path = None
            if root:
                rel_path = os.path.normpath(urllib.parse.unquote(rel))
                if not rel_path.startswith("..") and not os.path.isabs(rel_path):
                    candidate = os.path.join(root, rel_path)
                    parent = os.path.realpath(os.path.dirname(candidate))
                    base = os.path.realpath(root)
                    if os.path.commonpath([base, parent]) == base and os.path.isfile(candidate):
                        path = candidate
            if not path:
                self.send_error(404)
                return
            ext = os.path.splitext(path)[1].lower()
            ctype = {".html": "text/html", ".js": "text/javascript", ".json": "application/json", ".png": "image/png"}.get(ext, "application/octet-stream")
            with open(path, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, fmt, *args):
            return

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


class Chrome:
    def __init__(self, binary):
        self.binary = binary
        self.proc = None
        self.tmpdir = None

    def __enter__(self):
        self.tmpdir = tempfile.mkdtemp(prefix="cotd-chrome-")
        port = _free_port()
        self.proc = subprocess.Popen(
            [self.binary, "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage",
             f"--remote-debugging-port={port}", f"--user-data-dir={self.tmpdir}", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.cdp = _connect_browser(port, self.proc)
        return self

    def __exit__(self, *exc):
        sock = getattr(getattr(self, "cdp", None), "sock", None)
        if sock:
            try:
                sock.close()
            except OSError:
                pass
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self.tmpdir:
            shutil.rmtree(self.tmpdir, ignore_errors=True)

    def cards(self, url, width=1280, height=900, mobile=False):
        self.cdp.call("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height, "deviceScaleFactor": 1, "mobile": mobile})
        self.cdp.call("Page.navigate", {"url": url})
        deadline = time.time() + 20
        ready = False
        while time.time() < deadline:
            state = self.cdp.evaluate("document.readyState")
            has = self.cdp.evaluate("typeof setMode === 'function'")
            if state == "complete" and has:
                ready = True
                break
            time.sleep(0.1)
        if not ready:
            raise AssertionError("page did not load " + url)
        self.cdp.evaluate("document.getElementById('mCotd').click()")
        deadline = time.time() + 10
        last = None
        while time.time() < deadline:
            last = self.cdp.evaluate(_CARD_JS)
            if last and last.get("n"):
                return last
            time.sleep(0.1)
        raise AssertionError("no charts rendered: %r" % (last,))


_CARD_JS = r"""
(() => {
  const root = document.getElementById('cotd');
  const cards = [...root.querySelectorAll('.card')];
  const pick = root.querySelector('.card.pick h3');
  const rand = root.querySelector('.card:not(.pick) h3');
  return {
    n: cards.length,
    display: getComputedStyle(root).display,
    titles: cards.map(c => c.querySelector('h3').textContent),
    kinds: cards.map(c => c.getAttribute('data-kind')),
    favs: cards.map(c => { const b = c.querySelector('button.fav'); return b ? (b.dataset.fav || '') : ''; }),
    imgs: root.querySelectorAll('img').length,
    tables: root.querySelectorAll('[data-kind=table]').length,
    previews: root.querySelectorAll('.tablepreview').length,
    hidden: cards.filter(c => getComputedStyle(c).display === 'none' || c.offsetHeight === 0).length,
    headings: [...root.querySelectorAll('h3.sec')].map(h => h.textContent),
    picks: root.querySelectorAll('.card.pick').length,
    whys: [...root.querySelectorAll('.why')].map(n => n.innerText),
    descs: [...root.querySelectorAll('.desc')].map(n => n.textContent),
    pickTitlePx: pick ? getComputedStyle(pick).fontSize : '',
    randTitlePx: rand ? getComputedStyle(rand).fontSize : '',
    text: root.innerText,
  };
})()
"""


def _free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def _connect_browser(port, proc):
    deadline = time.time() + 20
    last = None
    while time.time() < deadline:
        if proc.poll() is not None:
            raise AssertionError("chrome exited before DevTools was ready")
        try:
            targets = json.load(urllib_request(f"http://127.0.0.1:{port}/json/list"))
        except OSError as e:
            last = e
            time.sleep(0.1)
            continue
        page = next((t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")), None)
        if page:
            cdp = Cdp(page["webSocketDebuggerUrl"])
            cdp.call("Page.enable")
            cdp.call("Runtime.enable")
            return cdp
        time.sleep(0.1)
    raise AssertionError("chrome DevTools did not come up: %r" % (last,))


def urllib_request(url):
    import urllib.request
    return urllib.request.urlopen(url, timeout=2)


class Cdp:
    def __init__(self, wsurl):
        parsed = urllib.parse.urlparse(wsurl)
        self.sock = socket.create_connection((parsed.hostname, parsed.port), timeout=20)
        key = base64.b64encode(os.urandom(16)).decode()
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        req = (f"GET {path} HTTP/1.1\r\nHost: {parsed.hostname}:{parsed.port}\r\n"
               "Upgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("websocket handshake failed")
            buf += chunk
        head, _, extra = buf.partition(b"\r\n\r\n")
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError(head.decode("utf-8", "replace"))
        self.buf = extra
        self.n = 0

    def call(self, method, params=None, timeout=20):
        self.n += 1
        mid = self.n
        self._send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = self._recv()
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg.get("result")
        raise TimeoutError(method)

    def evaluate(self, expression):
        result = self.call("Runtime.evaluate", {"expression": expression, "returnByValue": True})
        details = result.get("exceptionDetails")
        if details:
            raise RuntimeError(json.dumps(details)[:500])
        return result["result"].get("value")

    def _send(self, text):
        data = text.encode()
        mask = os.urandom(4)
        n = len(data)
        header = bytearray([0x81])
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack(">H", n))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack(">Q", n))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(bytes(header) + masked)

    def _recv(self):
        while True:
            frame = self._frame()
            if frame is None:
                continue
            return json.loads(frame)

    def _frame(self):
        def take(n):
            while len(self.buf) < n:
                chunk = self.sock.recv(65536)
                if not chunk:
                    raise ConnectionError("websocket closed")
                self.buf += chunk
            out, self.buf = self.buf[:n], self.buf[n:]
            return out
        b0, b1 = take(2)
        opcode = b0 & 0x0F
        ln = b1 & 0x7F
        if ln == 126:
            ln = struct.unpack(">H", take(2))[0]
        elif ln == 127:
            ln = struct.unpack(">Q", take(8))[0]
        if b1 & 0x80:
            mask = take(4)
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(take(ln)))
        else:
            payload = take(ln)
        if opcode == 8:
            raise ConnectionError("websocket closed by chrome")
        if opcode == 9:
            self._pong(payload)
            return None
        if opcode == 10:
            return None
        return payload.decode()

    def _pong(self, payload):
        mask = os.urandom(4)
        header = bytearray([0x8A, 0x80 | len(payload)])
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)


def _self_test_banned_charts():
    """Read banned charts from self_test itself, including direct today.json checks.

    Reading the assertions independently catches a new ban that was never added
    to the exclusion filter.
    """
    with open(SCRIPT, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "self_test")
    books = {sid: pair[0] for sid, pair in sheets_catalog.BY_ID.items()}

    def value(node, env):
        if isinstance(node, ast.Name):
            return env[node.id]
        if isinstance(node, (ast.Tuple, ast.List)):
            return tuple(value(e, env) for e in node.elts)
        if isinstance(node, ast.Dict):
            return {value(k, env): value(v, env) for k, v in zip(node.keys, node.values)}
        return ast.literal_eval(node)

    banned = set()
    published = set()
    global_env = dict(cotd_build.__dict__)
    for n in fn.body:
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant):
            for target in n.targets:
                if isinstance(target, ast.Name):
                    global_env[target.id] = n.value.value

    retired_live = ()
    for n in ast.walk(fn):
        if isinstance(n, ast.Assign):
            for target in n.targets:
                if isinstance(target, ast.Name) and target.id == "retired_live":
                    retired_live = ast.literal_eval(n.value)
    global_env["retired_live"] = retired_live

    def record(test, env):
        if isinstance(test, ast.Call) and isinstance(test.func, ast.Name) and test.func.id == "pick_excluded":
            try:
                item = value(test.args[0], env)
            except (KeyError, ValueError):
                raise AssertionError("unrecognized pick_excluded assertion on line %d" % test.lineno)
            banned.add((books[item["spreadsheetId"]], int(item["gid"])))
        elif isinstance(test, ast.Compare) and len(test.ops) == 1:
            right = test.comparators[0]
            if isinstance(test.ops[0], ast.In) and isinstance(right, ast.Name) and right.id == "COTD_EXCLUDED":
                try:
                    key = value(test.left, env)
                except (KeyError, ValueError):
                    return
                banned.add(tuple(key))
            elif isinstance(test.ops[0], ast.NotIn):
                target = ast.unparse(right)
                if target in ("today_blob", "blob"):
                    left = test.left
                    if isinstance(left, ast.Call) and isinstance(left.func, ast.Name) and left.func.id == "str":
                        left = left.args[0]
                    try:
                        published.add(str(value(left, env)))
                    except (KeyError, ValueError):
                        pass

    def visit(body, env):
        for n in body:
            if isinstance(n, ast.Assert):
                record(n.test, env)
            elif isinstance(n, ast.For):
                iterable = None
                try:
                    it = n.iter
                    if (isinstance(it, ast.Call) and isinstance(it.func, ast.Name)
                            and it.func.id == "sorted"):
                        iterable = sorted(value(it.args[0], env))
                    elif (isinstance(it, ast.Call) and isinstance(it.func, ast.Attribute)
                          and it.func.attr == "items"):
                        iterable = value(it.func.value, env).items()
                    else:
                        iterable = value(it, env)
                except (KeyError, ValueError, TypeError):
                    # Keep looking inside other loops, such as the one over published files.
                    visit(n.body, env)
                    continue
                for entry in iterable:
                    child = dict(env)
                    if isinstance(n.target, ast.Name):
                        child[n.target.id] = entry
                    elif isinstance(n.target, ast.Tuple):
                        for target, part in zip(n.target.elts, entry):
                            if isinstance(target, ast.Name):
                                child[target.id] = part
                    else:
                        continue
                    for stmt in n.body:
                        if isinstance(stmt, ast.Call) or (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)):
                            call = stmt.value if isinstance(stmt, ast.Expr) else stmt
                            if isinstance(call.func, ast.Name) and call.func.id == "rejected":
                                if "gid" in child and "sid" in child:
                                    banned.add((books[child["sid"]], int(child["gid"])))
                    visit(n.body, child)
            else:
                for field in ("body", "orelse", "finalbody"):
                    nested = getattr(n, field, None)
                    if isinstance(nested, list):
                        visit(nested, env)

    visit(fn.body, global_env)

    rows = retired_charts.charts()
    live = cotd_build.load_catalog_doc(ROOT)
    for text in published:
        matches = set()
        if text.isdigit():
            gid = int(text)
            matches = {(r["book"], int(r["gid"])) for r in rows if int(r["gid"]) == gid}
            matches |= {(t["book"], int(t["gid"])) for t in live["tabs"] if int(t["gid"]) == gid}
        else:
            matches = {key for key, labels in cotd_build.COTD_EXCLUDED_LABELS.items() if text in labels}
            for t in live["tabs"]:
                titles = [t.get("tab") or ""] + [c.get("title") or "" for c in t.get("chartList") or []]
                if any(text in title for title in titles):
                    matches.add((t["book"], int(t["gid"])))
        if not matches:
            raise AssertionError("could not identify chart banned by self_test: %r" % text)
        banned |= matches
    return banned, published


class CotdSelfTestExclusionsTest(unittest.TestCase):
    def test_every_self_test_ban_is_filtered_before_random_selection(self):
        from unittest.mock import patch

        banned, published = _self_test_banned_charts()
        self.assertIn(("bot2", 645072508), banned)
        self.assertIn(("bot2", 1690294676), banned)
        self.assertIn(("bot3", 1536200109), banned)

        live = cotd_build.load_catalog_doc(ROOT)
        live_tabs = {(t["book"], int(t["gid"])): t for t in live["tabs"]}
        # Reinsert every banned tab, including retired tabs already absent from
        # the live catalog, so a missing filter cannot pass unnoticed.
        tabs = []
        for book, gid in sorted(banned):
            if (book, gid) == ("bot3", 1536200109):
                # Gold Priced in BTC stays in the library; its duplicate titles
                # are what keep its charts out of the random pool.
                tabs.append(dict(live_tabs[(book, gid)]))
            else:
                tabs.append(_chart(gid, "Banned candidate %s %s" % (book, gid), book=book))
        allowed = [_chart(720000 + i, "Eligible chart %02d" % i) for i in range(21)]
        tabs.extend(allowed)

        with tempfile.TemporaryDirectory(prefix="cotd-self-test-bans-") as repo:
            doc = _write_catalog(repo, tabs)
            doc["books"] = live["books"]
            with open(os.path.join(repo, "static", "sheets", "catalog.json"), "w", encoding="utf-8") as f:
                json.dump(doc, f)

            for catalog, path in ((doc, None), (live, None)):
                pool = cotd_build.pool_items(catalog, path)
                pairs = {(it["book"], int(it["gid"])) for it in pool}
                self.assertEqual(pairs & banned, set())
                blob = json.dumps(pool)
                for text in published:
                    self.assertNotIn(text, blob)

            real_sample = cotd_build.random.Random.sample
            sampled = []

            def capture(rng, population, k):
                population = list(population)
                sampled.append(population)
                return real_sample(rng, population, k)

            with patch.object(cotd_build.random.Random, "sample", capture):
                drawn = cotd_build.select_edition(repo, "2026-12-28")
            self.assertEqual(len(sampled), 1)
            expected = {(t["book"], t["gid"]) for t in allowed}
            self.assertEqual({(it["book"], it["gid"]) for it in sampled[0]}, expected)
            self.assertEqual(len(drawn), 20)

    def test_default_seed_for_2026_12_28_no_longer_draws_leverage_chart(self):
        from unittest.mock import patch

        date = "2026-12-28"
        leverage = _chart(
            1690294676,
            "Strategy vs Strive leverage: Strategy 31% of its bitcoin, Strive 65%",
            book="bot2",
        )
        leverage["tab"] = "6 MSTR vs ASST leverage"
        tabs = [_chart(720000 + i, "Eligible chart %02d" % i) for i in range(29)]
        tabs.append(leverage)
        key = ("bot2", 1690294676)

        with tempfile.TemporaryDirectory(prefix="cotd-dec28-") as repo:
            _write_catalog(repo, tabs)
            # Show that this same fixture and default seed drew the chart before
            # it was added to the filter.
            without_leverage_ban = set(cotd_build.COTD_EXCLUDED) - {key}
            with patch.object(cotd_build, "COTD_EXCLUDED", without_leverage_ban):
                previous = cotd_build.select_edition(repo, date)
            self.assertIn(key, {(it["book"], it["gid"]) for it in previous})

            drawn = cotd_build.select_edition(repo, date)
            self.assertEqual(len(drawn), 20)
            self.assertNotIn(key, {(it["book"], it["gid"]) for it in drawn})
            self.assertNotIn(key, {
                (it["book"], it["gid"])
                for it in cotd_build.pool_items(cotd_build.load_catalog_doc(repo))
            })


if __name__ == "__main__":
    unittest.main()
