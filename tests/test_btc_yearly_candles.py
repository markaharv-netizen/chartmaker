import csv
import datetime as dt
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from native_charts import btc_yearly_candles as btc
from native_charts import wave1_batch3 as annual


class BitcoinYearlyCandlesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = self.tmp.name
        d = Path(self.repo, "data/charts/bot3")
        d.mkdir(parents=True)
        self.path = d / "9000000069.csv"
        with open(ROOT / "data/charts/bot3/9000000069.csv", newline="") as f:
            rows = list(csv.DictReader(f))
        # Start from the approved, frozen 2011–2026 history.
        with open(self.path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=btc.FIELDS)
            w.writeheader()
            w.writerows(r for r in rows if int(r["year"]) <= 2026)

    def tearDown(self):
        self.tmp.cleanup()

    def rows(self):
        with open(self.path, newline="") as f:
            return list(csv.DictReader(f))

    def refresh(self, day, multiplier=1.0, fail=False):
        now = dt.datetime.combine(dt.date.fromisoformat(day), dt.time(12), dt.timezone.utc)

        class Clock(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return now if tz is None else now.astimezone(tz)

        def yahoo(*args, **kwargs):
            if fail:
                raise OSError("offline")
            out = {}
            d = dt.date(2026, 1, 1)
            while d <= now.date():
                price = (50000 + (d - dt.date(2027, 1, 1)).days * 10) * multiplier
                out[d.isoformat()] = {"c": price, "h": price + 500, "l": price - 500, "v": 1}
                d += dt.timedelta(days=1)
            return out

        def bitstamp(start, end):
            if fail:
                raise OSError("offline")
            out = {}
            d = start
            while d <= end:
                price = (50000 + (d - dt.date(2027, 1, 1)).days * 10) * multiplier
                out[d.isoformat()] = {"h": price + 500, "l": price - 500, "c": price}
                d += dt.timedelta(days=1)
            return out

        class Dates:
            datetime = Clock
            date = dt.date
            timezone = dt.timezone

        with patch.object(btc, "_now", return_value=now), \
             patch.object(annual, "dt", Dates), \
             patch.object(annual, "_get_yahoo", side_effect=yahoo), \
             patch.object(annual, "_fetch_yahoo_period", side_effect=yahoo), \
             patch.object(btc, "fetch_bitstamp", side_effect=bitstamp), \
             patch.object(btc, "render"):
            # Thumbnail creation needs the PNG; keep the test focused on data behavior.
            with patch.object(btc, "build_thumbnail"):
                return btc.run(self.repo, {})

    def test_current_year_rollover_and_frozen_history(self):
        original = self.rows()
        self.assertEqual(self.refresh("2027-01-01")["mode"], "live")
        self.assertEqual(self.rows()[-1]["year"], "2027")
        self.assertEqual(self.rows()[:16], original)

        self.refresh("2027-12-31")
        before = self.rows()
        self.assertEqual(self.refresh("2028-01-01")["mode"], "live")
        after = self.rows()
        self.assertEqual(after[16], before[16])
        self.assertEqual(after[17]["year"], "2028")
        self.assertEqual(after[17]["open"], after[16]["close"])

        self.refresh("2028-06-01", multiplier=2)
        later = self.rows()
        self.assertEqual(later[:17], after[:17])
        self.assertNotEqual(later[17]["close"], after[17]["close"])

    def test_first_refresh_after_missed_year_end_finalizes_previous_year(self):
        self.refresh("2027-12-20")
        partial = self.rows()[-1]
        self.refresh("2028-01-02")
        rows = self.rows()
        self.assertNotEqual(rows[-2]["close"], partial["close"])
        self.assertGreater(float(rows[-2]["high"]), float(partial["high"]))
        self.assertEqual(rows[-1]["open"], rows[-2]["close"])
        self.assertEqual(rows[-1]["year"], "2028")

    def test_failed_fetch_renders_saved_csv_without_changing_it(self):
        self.refresh("2027-01-02")
        saved = self.path.read_bytes()
        state = Path(self.repo, "data/charts/bot3/9000000069_state.json").read_bytes()
        result = self.refresh("2028-01-02", fail=True)
        self.assertEqual(result["mode"], "saved CSV fallback")
        self.assertEqual(self.path.read_bytes(), saved)
        self.assertEqual(Path(self.repo, "data/charts/bot3/9000000069_state.json").read_bytes(), state)

    def test_registered_for_daily_native_run(self):
        from native_charts.registry import NATIVE_CHARTS
        self.assertIn(("bot3", 9000000069), NATIVE_CHARTS)


if __name__ == "__main__":
    unittest.main()
