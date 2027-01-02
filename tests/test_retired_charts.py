"""One retirement list, the retire tool, and the published-tree check."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import check_retired
import cotd_build
import retired_charts
import retire_chart
import sheets_catalog
import sheets_data

# Every library gid that used to live in EXCLUDED_TABS, RETIRED_2026_11_17, or
# server.py's favorite list. Losing one of these is a failed migration.
LIBRARY = {
    ("bot1", 333185169), ("bot1", 1547332232), ("bot1", 643299192),
    ("bot1", 1791345316), ("bot1", 1370617918), ("bot1", 1024131985),
    ("bot2", 418894352), ("bot1", 292208014), ("bot1", 2119398138),
    ("bot1", 1584345646), ("bot1", 1186940001), ("bot1", 501919598),
    ("bot1", 579853621), ("bot1", 1308503061), ("bot1", 748431671),
    ("bot1", 254001772), ("bot1", 1238930141), ("bot1", 1835714359),
    ("bot1", 492285771), ("bot1", 220064271), ("bot1", 79264442),
    ("bot1", 1755343475), ("bot1", 1067583608), ("bot1", 1924976898),
    ("bot1", 1978525586), ("bot1", 1255387315), ("bot1", 1522766504),
    ("bot1", 1163669375), ("bot1", 1576800449), ("bot1", 1192979444),
    ("bot1", 1912487083), ("bot1", 664060481), ("bot1", 1778640335),
    ("bot1", 1476428159), ("bot1", 1459587255), ("bot1", 687897000),
    ("bot1", 546391999), ("bot1", 195161343), ("bot1", 321339250),
    ("bot1", 2128724732), ("bot1", 189736118), ("bot1", 1981719475),
    ("bot1", 519508812), ("bot1", 45161413), ("bot2", 1794999542),
    ("bot1", 567489150), ("bot1", 601460115), ("bot1", 1024470894),
    ("bot1", 1771590089), ("bot1", 1566394978), ("bot1", 780786735),
    ("bot1", 248629477), ("bot2", 971499761), ("bot1", 1965360503),
    ("bot1", 583946273), ("bot1", 327679061), ("bot1", 909478550),
    ("bot1", 1828414017), ("bot1", 902803117), ("bot1", 949971563),
    ("bot1", 1234832613), ("bot1", 727565635), ("bot1", 626951791),
    ("bot1", 673256883), ("bot1", 711603553), ("bot1", 254194955),
    ("bot2", 1149583871), ("bot2", 2047295555), ("bot2", 84709656),
    ("bot1", 1328859831), ("bot1", 125248111), ("bot1", 208477863),
    ("bot1", 1834386145), ("bot1", 1635736949), ("bot1", 747711957),
    ("bot1", 378380409), ("bot2", 4940912), ("bot2", 1188646727),
    ("bot1", 847095656), ("bot1", 1694432360),
    # 2026-11-19
    ("bot2", 1229225245), ("bot1", 1229759147), ("bot1", 145827481),
    ("bot1", 972156540), ("bot1", 2037404230), ("bot1", 1457832817),
    ("bot1", 620817139), ("bot1", 1589445755), ("bot1", 1973893486),
    ("bot3", 251431790),
    # 2026-11-20
    ("bot1", 1421725187), ("bot1", 1607076800), ("bot1", 1924940296),
    ("bot1", 1966044875), ("bot1", 1161030254), ("bot2", 841222865),
    # 2026-11-21
    ("bot1", 1540677114), ("bot1", 100750083), ("bot1", 1266156625),
    ("bot1", 2132226252), ("bot1", 722028700), ("bot1", 1483938898),
    ("bot1", 965739722), ("bot1", 1708270675), ("bot1", 995219650),
    ("bot1", 1173797512),
    # 2026-11-22
    ("bot1", 2026015579), ("bot1", 1254747964), ("bot2", 1714490525),
    ("bot1", 440691485), ("bot1", 200447618), ("bot1", 895253454),
    ("bot1", 441584127), ("bot1", 1770579175), ("bot1", 117148574),
    ("bot2", 1152913412), ("bot1", 730955080), ("bot1", 700703307),
    # 2026-11-23
    ("bot1", 992343092), ("bot1", 609140004), ("bot1", 1809420114),
    ("bot1", 829703707), ("bot2", 474108036), ("bot2", 1901004927),
    ("bot1", 557813776), ("bot1", 1444647589), ("bot1", 1754119588),
    # 2026-11-24
    ("bot1", 1554167260), ("bot1", 978859168), ("bot1", 1085148301),
    ("bot1", 1112919588), ("bot1", 100580780), ("bot1", 300777512),
    ("bot1", 550839420), ("bot1", 102043516), ("bot2", 1942752546),
    # 2026-11-25
    ("bot1", 924884708), ("bot1", 2000805977), ("bot1", 1652000524),
    ("bot1", 1692929819), ("bot1", 1027143376),
    # 2026-11-26
    ("bot1", 477622448), ("bot1", 1856724711), ("bot1", 281767151),
    ("bot1", 1720888818), ("bot1", 1747865584), ("bot2", 270617286),
    ("bot1", 1425972109),
    ("bot1", 1846413225),  # 149 BTC vs S&P vs gold Sharpe (retired 2026-11-26)
    ("bot1", 1363241271),  # 321 Capex % of cash flow, qtrly (retired 2026-11-27)
    ("bot1", 928247042),  # 251 Fed deferred asset (retired 2026-11-27)
    ("bot1", 1718545259),  # 54 Trimmed vs core PCE (retired 2026-11-28)
    ("bot1", 2061031585),  # 154 Semis vs S&P 500 (retired 2026-11-28)
    ("bot1", 261268035),  # 133 Gold miners vs gold (retired 2026-11-28)
    ("bot1", 499197860),  # 245 Household debt vs income (retired 2026-11-28)
    ("bot1", 794507932),  # 06 Mortgage-10Y spread (retired 2026-11-28)
    ("bot3", 1064087884),  # NASDAQ price data (excluded 2026-11-28; tab kept)
    ("bot3", 1643569414),  # Reference Stock Prices (excluded 2026-11-28; tab kept)
    ("bot2", 98936326),  # 28 Robotaxi promises vs reality (retired 2026-11-29)
    ("bot3", 1020524065),  # Cloud Backlog RPO (retired 2026-11-29)
    ("bot1", 14803985),  # 187 Young grads jobless rate (retired 2026-11-29)
    ("bot1", 1538787023),  # 238 Health care job gains (retired 2026-11-30)
    ("bot1", 1358538622),  # 208 Depreciation vs revenue (retired 2026-11-30)
    ("bot2", 640768342),  # 54 Tesla vs legacy stocks 2026 YTD (retired 2026-11-30)
    ("bot1", 875924121),  # 58 Import prices vs dollar (retired 2026-11-30)
    ("bot1", 345236488),  # 197 BTC 4-year rolling return (retired 2026-11-30)
    ("bot1", 1690203185),  # 40 Europe vs US natgas (retired 2026-12-01)
    ("bot1", 1136586665),  # 78 Software & IP investment (retired 2026-12-01)
    ("bot1", 595180551),  # 183 Fed net liquidity vs S&P (retired 2026-12-01)
    ("bot1", 1114766401),  # 20 AI equipment capex (retired 2026-12-02)
    ("bot1", 1931780454),  # 114 High beta vs low vol (retired 2026-12-02)
    ("bot1", 1303544197),  # 168 Debt service split (retired 2026-12-02)
    ("bot1", 1167074374),  # 299 Real yield vs breakeven (retired 2026-12-03)
    ("bot1", 2014366922),  # 39 Oil-to-gas ratio (retired 2026-12-03)
    ("bot1", 852521452),  # 170 Real credit card debt (retired 2026-12-03)
    ("bot1", 962992394),  # 89 TSLA P-E vs Mag 7 (retired 2026-12-03)
    ("bot1", 1030630302),  # 48 AUD vs copper (retired 2026-12-03)
    ("bot1", 1048508082),  # 175 Apartment share of starts (retired 2026-12-03)
    ("bot1", 2032880030),  # 10 Stock-bond corr (retired 2026-12-03)
    ("bot3", 1487555736),  # A22. Gold Price Data (retired 2026-12-03)
    ("bot1", 856959974),  # 280 Quantum computing stocks (retired 2026-12-04)
    ("bot1", 788240941),  # 166 Tuition & childcare vs CPI (retired 2026-12-04)
    ("bot1", 1450839973),  # 65 Price-to-income (retired 2026-12-04)
    ("bot1", 1324255202),  # 242 Goods vs services spending (retired 2026-12-04)
    ("bot1", 520996938),  # 64 Price-to-rent (retired 2026-12-04)
    ("bot1", 1081306527),  # 116 REITs vs S&P vs 10Y (retired 2026-12-04)
    ("bot1", 1864361152),  # 200 Stablecoins vs T-bills (retired 2026-12-04)
    ("bot1", 364521704),  # 72 Corporate debt % GDP (retired 2026-12-04)
    ("bot1", 762190162),  # 82 TSLA vs Mag 7 (retired 2026-12-07)
    ("bot1", 854627153),  # 102 SpaceX valuation path (retired 2026-12-07)
    ("bot1", 1927664203),  # 59 Inflation expectations (retired 2026-12-07)
    ("bot3", 978356289),  # Anthropic Revenue vs Compute (retired 2026-12-07)
    ("bot1", 1659539939),  # 134 Platinum vs gold (retired 2026-12-07)
    ("bot1", 1983689450),  # 230 Hyperscaler capex by co (retired 2026-12-07)
    ("bot1", 1224590616),  # 47 USDCAD vs oil (retired 2026-12-07)
    ("bot1", 1943923593),  # 81 TSLA vs Nasdaq (retired 2026-12-08)
    ("bot1", 1144375750),  # 146 USDT vs USDC share (retired 2026-12-08)
    ("bot1", 2007650510),  # 241 Real income ex transfers (retired 2026-12-08)
    ("bot1", 505091898),  # 297 Stock-bond correlation (retired 2026-12-08)
    ("bot1", 1284986570),  # 95 MSTR beta to BTC (retired 2026-12-08)
    ("bot1", 1628691761),  # 108 SPCX vs space stocks (retired 2026-12-10)
    ("bot2", 2055282175),  # 22 Big Tech unbooked leases by co (retired 2026-12-10)
    ("bot1", 1636664411),  # 272 Midterm-year S&P path (retired 2026-12-10)
    ("bot1", 509379210),  # 90 TSLA gross margin vs price (retired 2026-12-10)
    ("bot1", 1617027486),  # 189 Real wage growth (retired 2026-12-10)
    ("bot1", 1701983428),  # 93 MSTR mNAV premium (retired 2026-12-11)
    ("bot1", 78031299),  # 05 BTC vs dollar corr (retired 2026-12-11)
    ("bot1", 391793469),  # 117 Homebuilders vs S&P (retired 2026-12-11)
    ("bot1", 187474099),  # 92 MSTR priced in BTC (retired 2026-12-11)
    ("bot1", 2017265191),  # 75 Freight vs industry (retired 2026-12-11)
    ("bot1", 123795134),  # 50 Nikkei in USD (retired 2026-12-11)
    ("bot1", 2092406374),  # 231 Prime-age employment rate (retired 2026-12-11)
    ("bot1", 1011438506),  # 302 Tesla profit ex credits (retired 2026-12-11)
    ("bot1", 735148827),  # 19 Semis vs industry (retired 2026-12-11)
    ("bot1", 1424667465),  # 268 Gas storage vs 5-yr avg (retired 2026-12-13)
    ("bot1", 1435363732),  # 250 Homeownership vs vacancy (retired 2026-12-13)
    ("bot1", 448314317),  # 71 Net worth to income (retired 2026-12-13)
    ("bot1", 727384462),  # 176 Misery index vs sentiment (retired 2026-12-14)
    ("bot2", 552939387),  # 80 Neocloud stocks 2026 YTD (retired 2026-12-14)
    ("bot2", 2073270825),  # 44 EV deliveries Q3 2026 (retired 2026-12-14)
    ("bot1", 619315429),  # 210 AI backlog RPO (retired 2026-12-14)
    ("bot1", 1164178367),  # 132 Energy stocks vs oil (retired 2026-12-14)
    ("bot2", 503606624),  # 21 Oracle share count (retired 2026-12-15)
    ("bot1", 1019005330),  # 246 Households all-in on stocks (retired 2026-12-15)
    ("bot1", 97827248),  # 79 Chip capacity utilization (retired 2026-12-15)
    ("bot1", 1340091746),  # 157 Real chip prices (retired 2026-12-15)
    ("bot2", 1652743943),  # 11 MSTR since Jun 29 table (retired 2026-12-15)
    ("bot1", 525849373),  # 174 Home listings vs pre-COVID (retired 2026-12-15)
    ("bot1", 358971003),  # 155 Software vs semis (retired 2026-12-17)
    ("bot2", 1713824403),  # 55 Capex intensity vs legacy (retired 2026-12-17)
    ("bot1", 558277085),  # 332 Capex to depreciation (retired 2026-12-17)
    ("bot1", 792488210),  # 165 Used vs new car prices (retired 2026-12-17)
    ("bot2", 1452925484),  # 46 EV revenue mix Q2 2026 (retired 2026-12-17)
    ("bot1", 1039927709),  # 188 Tech jobs since ChatGPT (retired 2026-12-17)
    ("bot1", 602735567),  # 15 Profits share of GDP (retired 2026-12-18)
    ("bot1", 131301263),  # 212 Big Tech capex vs buybacks (retired 2026-12-18)
    ("bot1", 1697134713),  # 60 Real retail sales (retired 2026-12-23)
    ("bot1", 792345439),  # 267 LNG export boom (retired 2026-12-23)
    ("bot1", 868237201),  # 49 CRE loans vs office build (retired 2026-12-23)
    ("bot1", 733691549),  # 80 Productivity vs labor costs (retired 2026-12-23)
    ("bot1", 594760140),  # 262 China tech vs Nasdaq (retired 2026-12-25)
    ("bot1", 1414734123),  # 144 BTC miners AI pivot (retired 2026-12-26)
    ("bot1", 426431229),  # 308 Tesla revenue per car (retired 2026-12-28)
    ("bot1", 1226066028),  # 169 Non-mortgage interest (retired 2026-12-29)
    ("bot1", 1925440514),  # 278 Defense stocks vs S&P (retired 2026-12-30)
    ("bot2", 1938278543),  # 42 NASA lunar lander contracts (retired 2026-12-30)
    ("bot3", 1863510679),  # S&P 500 Market Caps (retired 2026-12-31)
    ("bot1", 1121141532),  # 273 S&P 500 by calendar month (retired 2026-12-31)
    ("bot1", 1836327978),  # 85 TSLA deliveries vs price (retired 2026-12-31)
    ("bot1", 1286532189),  # 143 Coinbase vs BTC (retired 2027-01-01)
    ("bot2", 818663135),  # 96 SpaceX revenue by year (retired 2026-12-31)
    ("bot2", 749256220),  # 47 EV market cap per car (retired 2026-12-25)
}
DATED_2026_11_17 = {
    ("bot1", 909478550), ("bot1", 1828414017), ("bot1", 902803117),
    ("bot1", 949971563), ("bot1", 1234832613), ("bot1", 727565635),
    ("bot1", 673256883), ("bot1", 254194955), ("bot1", 626951791),
    ("bot1", 711603553), ("bot2", 1149583871), ("bot2", 2047295555),
    ("bot2", 84709656),
}
DATED_2026_11_18 = {
    ("bot1", 1328859831), ("bot1", 125248111), ("bot1", 208477863),
    ("bot1", 1834386145), ("bot1", 1635736949), ("bot1", 747711957),
    ("bot1", 378380409), ("bot2", 4940912), ("bot2", 1188646727),
    ("bot1", 847095656), ("bot1", 1694432360),
}


def _png(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")


class LoaderTest(unittest.TestCase):
    def test_library_migration_keeps_every_gid(self):
        self.assertEqual(retired_charts.library_pairs(), LIBRARY)
        self.assertEqual(set(sheets_catalog.EXCLUDED_TABS), LIBRARY)
        self.assertEqual(set(sheets_data.RETIRED_2026_11_17), DATED_2026_11_17)
        self.assertEqual(set(sheets_data.RETIRED_2026_11_18), DATED_2026_11_18)
        self.assertTrue(DATED_2026_11_17 <= LIBRARY)
        self.assertTrue(DATED_2026_11_18 <= LIBRARY)
        self.assertEqual(retired_charts.cotd_pairs(), {("bot2", 645072508), ("bot2", 1690294676)})
        self.assertEqual(set(cotd_build.COTD_EXCLUDED), {("bot2", 645072508), ("bot2", 1690294676)})
        self.assertNotIn(("bot2", 645072508), sheets_catalog.EXCLUDED_TABS)
        self.assertFalse(sheets_catalog.tab_excluded("bot2", 645072508))
        self.assertTrue(sheets_catalog.tab_excluded("bot1", 333185169))
        self.assertTrue(cotd_build.pick_excluded({
            "spreadsheetId": "1wlWT_RRprgy3KrvWuBR49xr_LVxZAZCxSLZ_bBolbdQ",
            "gid": 645072508,
        }))

    def test_known_fields_and_table_chart_id(self):
        row = retired_charts.find("bot1", 1547332232)
        self.assertEqual(row["chartId"], 727606877)
        self.assertEqual(row["tab"], "161 Nvidia P-S and P-E")
        self.assertEqual(row["retiredOn"], "2026-11-07")
        self.assertEqual(row["reason"], "retired")
        self.assertIn("161 Nvidia P-S and P-E.png", row["drivePngs"])
        self.assertEqual(row["scope"], "library")
        table = retired_charts.find("bot2", 2047295555)
        self.assertIsNone(table["chartId"])
        self.assertEqual(table["tab"], "23 Nvidia commitments table")
        self.assertIsNone(table["chartTitle"])
        kept = retired_charts.find("bot1", 333185169)
        self.assertEqual(kept["reason"], "excluded")
        self.assertEqual(kept["scope"], "library")
        cotd = retired_charts.find("bot2", 645072508)
        self.assertEqual(cotd["scope"], "cotd")
        self.assertEqual(cotd["reason"], "excluded")
        self.assertNotIn(("bot2", 645072508), retired_charts.library_pairs())

    def test_duplicate_record_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "retired_charts.json")
            row = {
                "book": "bot1", "gid": 1, "chartId": None, "tab": "t",
                "chartTitle": None, "retiredOn": "2026-11-18", "reason": "retired",
                "drivePngs": [], "scope": "library",
            }
            retired_charts.save([row, dict(row)], path)
            with self.assertRaises(ValueError):
                retired_charts.load(path)


class RetireChartTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = self.tmp.name
        os.makedirs(os.path.join(self.repo, "config"))
        retired_charts.save([{
            "book": "bot1", "gid": 10, "chartId": None, "tab": "already",
            "chartTitle": "Already gone", "retiredOn": "2026-11-01", "reason": "retired",
            "drivePngs": [], "scope": "library",
        }], os.path.join(self.repo, "config", "retired_charts.json"), note="test")
        catalog = {
            "tabs": [
                {"book": "bot1", "gid": 20, "tab": "stay", "charts": ["Stay"],
                 "chartList": [{"n": 1, "title": "Stay"}]},
                {"book": "bot1", "gid": 30, "tab": "go", "charts": ["Go"],
                 "chartList": [{"n": 1, "title": "Go"}]},
            ]
        }
        os.makedirs(os.path.join(self.repo, "static", "sheets"))
        with open(os.path.join(self.repo, "static", "sheets", "catalog.json"), "w", encoding="utf-8") as f:
            json.dump(catalog, f)
        _png(os.path.join(self.repo, "static", "sheets", "full", "bot1", "30.png"))
        _png(os.path.join(self.repo, "static", "sheets", "full", "bot1", "30_2.png"))
        _png(os.path.join(self.repo, "static", "sheets", "full", "bot1", "20.png"))
        os.makedirs(os.path.join(self.repo, "static", "sheets", "thumbs", "bot1"))
        with open(os.path.join(self.repo, "static", "sheets", "thumbs", "bot1", "30.jpg"), "wb") as f:
            f.write(b"jpg")
        data = os.path.join(self.repo, "static", "sheets", "data", "bot1")
        os.makedirs(data)
        with open(os.path.join(data, "30.json"), "w", encoding="utf-8") as f:
            f.write("{}\n")
        with open(os.path.join(self.repo, "static", "sheets", "data", "index.json"), "w", encoding="utf-8") as f:
            json.dump({"charts": [
                {"book": "bot1", "gid": 30, "n": 1, "file": "sheets/data/bot1/30.json"},
                {"book": "bot1", "gid": 20, "n": 1, "file": "sheets/data/bot1/20.json"},
            ]}, f)
        edition = "2026-11-18"
        os.makedirs(os.path.join(self.repo, "static", "cotd", edition))
        _png(os.path.join(self.repo, "static", "cotd", edition, "02.png"))
        _png(os.path.join(self.repo, "static", "cotd", edition, "03.png"))
        items = [
            {"sheet": "Bot experiments", "tab": "go", "title": "Go",
             "sheet_url": "https://docs.google.com/spreadsheets/d/abc/edit#gid=30",
             "image": "cotd/2026-11-18/02.png", "chart_n": 1},
            {"sheet": "Bot experiments", "tab": "stay", "title": "Stay",
             "sheet_url": "https://docs.google.com/spreadsheets/d/abc/edit#gid=20",
             "image": "cotd/2026-11-18/03.png", "chart_n": 1},
        ]
        today = {"date": edition, "items": items, "picks": []}
        cards = {"date": edition, "items": [
            {"book": "bot1", "gid": 30, "chart_n": 1, "tab": "go", "title": "Go", "image": "cotd/2026-11-18/02.png"},
            {"book": "bot1", "gid": 20, "chart_n": 1, "tab": "stay", "title": "Stay", "image": "cotd/2026-11-18/03.png"},
        ], "random": [
            {"book": "bot1", "gid": 30, "chart_n": 1, "tab": "go", "title": "Go"},
            {"book": "bot1", "gid": 20, "chart_n": 1, "tab": "stay", "title": "Stay"},
        ]}
        with open(os.path.join(self.repo, "static", "cotd", "today.json"), "w", encoding="utf-8") as f:
            json.dump(today, f)
        with open(os.path.join(self.repo, "static", "cotd", edition, "cards.json"), "w", encoding="utf-8") as f:
            json.dump(cards, f)

    def tearDown(self):
        self.tmp.cleanup()

    def test_dry_run_writes_nothing(self):
        before = open(os.path.join(self.repo, "config", "retired_charts.json"), encoding="utf-8").read()
        code = retire_chart.main(["--repo", self.repo, "--book", "bot1", "--gid", "30", "--tab", "go", "--date", "2026-11-18"])
        self.assertEqual(code, 0)
        after = open(os.path.join(self.repo, "config", "retired_charts.json"), encoding="utf-8").read()
        self.assertEqual(before, after)
        self.assertTrue(os.path.isfile(os.path.join(self.repo, "static", "sheets", "full", "bot1", "30.png")))
        catalog = json.load(open(os.path.join(self.repo, "static", "sheets", "catalog.json"), encoding="utf-8"))
        self.assertEqual(sorted(t["gid"] for t in catalog["tabs"]), [20, 30])

    def test_apply_removes_assets_and_does_not_renumber_cards(self):
        code = retire_chart.main([
            "--repo", self.repo, "--book", "bot1", "--gid", "30", "--chart-id", "99",
            "--tab", "go", "--chart-title", "Go", "--drive-png", "go.png",
            "--date", "2026-11-18", "--apply",
        ])
        self.assertEqual(code, 0)
        rows = retired_charts.charts(os.path.join(self.repo, "config", "retired_charts.json"))
        added = [r for r in rows if r["gid"] == 30]
        self.assertEqual(len(added), 1)
        self.assertEqual(added[0]["chartId"], 99)
        self.assertEqual(added[0]["drivePngs"], ["go.png"])
        self.assertEqual(added[0]["scope"], "library")
        self.assertFalse(os.path.exists(os.path.join(self.repo, "static", "sheets", "full", "bot1", "30.png")))
        self.assertFalse(os.path.exists(os.path.join(self.repo, "static", "sheets", "full", "bot1", "30_2.png")))
        self.assertFalse(os.path.exists(os.path.join(self.repo, "static", "sheets", "thumbs", "bot1", "30.jpg")))
        self.assertFalse(os.path.exists(os.path.join(self.repo, "static", "sheets", "data", "bot1", "30.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.repo, "static", "sheets", "full", "bot1", "20.png")))
        catalog = json.load(open(os.path.join(self.repo, "static", "sheets", "catalog.json"), encoding="utf-8"))
        self.assertEqual([t["gid"] for t in catalog["tabs"]], [20])
        index = json.load(open(os.path.join(self.repo, "static", "sheets", "data", "index.json"), encoding="utf-8"))
        self.assertEqual([c["gid"] for c in index["charts"]], [20])
        today = json.load(open(os.path.join(self.repo, "static", "cotd", "today.json"), encoding="utf-8"))
        self.assertEqual([it["image"] for it in today["items"]], ["cotd/2026-11-18/03.png"])
        self.assertFalse(os.path.exists(os.path.join(self.repo, "static", "cotd", "2026-11-18", "02.png")))
        self.assertTrue(os.path.isfile(os.path.join(self.repo, "static", "cotd", "2026-11-18", "03.png")))
        cards = json.load(open(os.path.join(self.repo, "static", "cotd", "2026-11-18", "cards.json"), encoding="utf-8"))
        self.assertEqual([it["gid"] for it in cards["items"]], [20])
        self.assertEqual([it["gid"] for it in cards["random"]], [20])
        self.assertEqual(check_retired.problems(self.repo), [])

    def test_second_apply_does_not_duplicate_or_blank_the_title(self):
        retire_chart.main(["--repo", self.repo, "--book", "bot1", "--gid", "30", "--tab", "go", "--date", "2026-11-18", "--apply"])
        retire_chart.main(["--repo", self.repo, "--book", "bot1", "--gid", "30", "--date", "2026-11-18", "--apply"])
        rows = [r for r in retired_charts.charts(os.path.join(self.repo, "config", "retired_charts.json")) if r["gid"] == 30]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["tab"], "go")


class CheckRetiredTest(unittest.TestCase):
    def test_live_repo_is_clean(self):
        hits = check_retired.problems(ROOT)
        self.assertEqual(hits, [], hits)

    def test_script_exits_nonzero_when_a_retired_png_remains(self):
        with tempfile.TemporaryDirectory() as repo:
            os.makedirs(os.path.join(repo, "config"))
            os.makedirs(os.path.join(repo, "static", "sheets"))
            retired_charts.save([{
                "book": "bot1", "gid": 30, "chartId": 5, "tab": "go",
                "chartTitle": "Go", "retiredOn": "2026-11-18", "reason": "retired",
                "drivePngs": [], "scope": "library",
            }, {
                "book": "bot2", "gid": 645072508, "chartId": None, "tab": "red dot",
                "chartTitle": "Mark's Red Dot Tracker: MSTR", "retiredOn": None,
                "reason": "excluded", "drivePngs": [], "scope": "cotd",
            }], os.path.join(repo, "config", "retired_charts.json"))
            with open(os.path.join(repo, "static", "sheets", "catalog.json"), "w", encoding="utf-8") as f:
                json.dump({"tabs": [
                    {"book": "bot1", "gid": 30, "tab": "go", "chartList": [{"n": 1, "title": "Go", "chartId": 5}]},
                    {"book": "bot2", "gid": 645072508, "tab": "red dot", "charts": ["Mark's Red Dot Tracker: MSTR"]},
                ]}, f)
            self.assertTrue(any(hit.startswith("catalog:") for hit in check_retired.problems(repo)))
            run = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "check_retired.py"), "--repo", repo],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
            self.assertIn("FAIL", run.stdout)
            # The CotD-only chart is allowed to stay in the catalog.
            self.assertNotIn("645072508", run.stdout)


if __name__ == "__main__":
    unittest.main()
