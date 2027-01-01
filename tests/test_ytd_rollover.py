import csv
import datetime as dt
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from native_charts import dec30_approved_charts as approved
from native_charts import dec30_preview_batch_a as currency
from native_charts import wave2_batch3 as stocks
from native_charts import wave2_batch4 as mag7

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHARTS = [("bot2", "2117483213"), ("bot2", "35106055"), ("bot3", "194766241"), ("bot3", "9000000044")]


class TestYTDRollover(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = self.tmp.name
        for sub in ["data/charts", "static/sheets/data", "static/sheets/full", "static/sheets/thumbs"]:
            for book in ["bot2", "bot3"]:
                os.makedirs(os.path.join(self.repo, sub, book), exist_ok=True)
        for book, gid in CHARTS:
            rel = f"static/sheets/data/{book}/{gid}.json"
            shutil.copyfile(os.path.join(REPO, rel), os.path.join(self.repo, rel))

    def tearDown(self):
        self.tmp.cleanup()

    def clock(self, when):
        class Clock(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                value = dt.datetime.fromisoformat(when)
                if tz:
                    return value.replace(tzinfo=tz)
                return value
        class Dates:
            datetime = Clock
            date = dt.date
            timedelta = dt.timedelta
            timezone = dt.timezone
        return Dates

    def csv(self, book, gid):
        with open(os.path.join(self.repo, "data", "charts", book, gid + ".csv"), newline="") as f:
            rd = csv.DictReader(f)
            return rd.fieldnames, list(rd)

    def doc(self, book, gid):
        with open(os.path.join(self.repo, "static", "sheets", "data", book, gid + ".json")) as f:
            return json.load(f)

    def run_stocks(self, year, include_next=False, when=None):
        def data(cache, sym):
            prices = {"2025-12-31": 50.0, "2026-12-31": 100.0}
            if include_next:
                prices["2027-01-04"] = 110.0
            if sym == "1211.HK":
                prices["2027-01-04"] = 110.0
            adjusted = {d: v * 2 for d, v in prices.items()}
            return prices, adjusted
        when = when or ("2027-01-01T07:30:00" if year == 2026 else "2027-01-04T17:00:00")
        with mock.patch.object(stocks, "_yahoo", data), mock.patch.object(mag7, "_yahoo", data), \
             mock.patch.object(stocks, "dt", self.clock(when)):
            results = [stocks.run_bot2_2117483213(self.repo, {}), stocks.run_bot2_35106055(self.repo, {}),
                       mag7.run_bot3_194766241(self.repo, {})]
        latest = "2026-12-31" if year == 2026 else "2027-01-04"
        expected = 1.0 if year == 2026 else 0.1
        for r in results:
            self.assertEqual(r["latest"], latest)
        for book, gid in CHARTS[:2]:
            headers, rows = self.csv(book, gid)
            self.assertEqual(headers[2], f"close_{year - 1}_12_31")
            for row in rows:
                self.assertEqual(float(row[headers[2]]), 50.0 if year == 2026 else 100.0)
                self.assertAlmostEqual(float(row["ytd_return"]), expected)
            self.assertIn(str(year), self.doc(book, gid)["title"])
        ev = self.doc("bot2", "2117483213")
        self.assertEqual(ev["y"][0]["title"], f"Share price change, {year} YTD (%)")
        self.assertEqual(ev["series"][0]["name"], f"Share price change, {year} YTD (%)")
        _, rows = self.csv("bot3", "194766241")
        for row in rows:
            self.assertEqual(row["base_date"], f"{year - 1}-12-31")
            self.assertAlmostEqual(float(row["ytd_pct"]), expected * 100)
        self.assertEqual(self.doc("bot3", "194766241")["title"], f"Magnificent 7 — {year} YTD Returns")
        self.assertEqual(self.doc("bot2", "35106055")["title"], f"Neocloud Stocks: {year} Return YTD")

    def test_holiday_preserves_completed_2026(self):
        self.run_stocks(2026)

    def test_intraday_first_session_does_not_roll_over(self):
        self.run_stocks(2026, include_next=True, when="2027-01-04T10:00:00")

    def test_completed_first_session_rolls_over(self):
        self.run_stocks(2027, include_next=True)

    def test_currency_rollover_waits_for_all_sources(self):
        cm = {"2025-12-31": 100.0, "2026-12-31": 60.0, "2027-01-04": 66.0}
        cases = [
            ({k: v for k, v in cm.items() if k < "2027"}, None, 2026, "2025-12-31", "2026-12-31", -40.0),
            (cm, None, 2026, "2025-12-31", "2026-12-31", -40.0),
            (cm, "partial", 2026, "2025-12-31", "2026-12-31", -40.0),
            (cm, "all", 2027, "2026-12-31", "2027-01-04", 10.0),
        ]
        for prices, mode, year, start, end, expected in cases:
            def fred(sid):
                s = {"2025-12-31": 2.0, "2026-12-31": 2.0}
                if mode == "all" or (mode == "partial" and sid != "DEXMXUS"):
                    s["2027-01-04"] = 2.0
                return s
            def save(gid, headers, rows):
                stocks.write_csv(os.path.join(self.repo, "data", "charts", "bot3", f"{gid}.csv"), headers, rows)
            with mock.patch.object(currency, "fred", fred), mock.patch.object(currency, "save_csv", save), \
                 mock.patch.object(currency, "OUT_DIR", self.repo):
                result = currency.chart_04(prices)
            approved._publish(self.repo, 9000000044, os.path.join(self.repo, "9000000044.png"))
            self.assertEqual(result["start"], start)
            self.assertEqual(result["end"], end)
            self.assertEqual(result["title"], f"Bitcoin's {year} Return by Currency")
            self.assertEqual(self.doc("bot3", "9000000044")["title"], result["title"])
            _, rows = self.csv("bot3", "9000000044")
            self.assertEqual(len(rows), 12)
            for row in rows:
                self.assertEqual(row["fx_start_date"], start)
                self.assertEqual(row["fx_end_date"], end)
                self.assertAlmostEqual(float(row["btc_return_pct"]), expected)


if __name__ == "__main__":
    unittest.main()
