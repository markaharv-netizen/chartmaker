"""Tests for the reusable native_charts pipeline and STRC 30d avg volume pilot."""
import json
import os
import shutil
import tempfile
import unittest

from native_charts import pipeline, strc_30d_avg_volume

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestNativeChartsPilot(unittest.TestCase):
    def test_forbidden_x_title_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                pipeline.render_minimalist_line_chart(
                    out_png=os.path.join(td, "bad.png"),
                    title="Test",
                    y_title="USD",
                    series=[pipeline.LineSeries("s", ["2026-01-01"], [1.0])],
                    source_line="Source: test",
                    x_title="Date",
                )

    def test_strc_30d_avg_math_and_offline_render(self):
        csv_path = os.path.join(REPO, "data", "charts", "bot2", "1333746591.csv")
        self.assertTrue(os.path.isfile(csv_path))
        rows = strc_30d_avg_volume.load_csv(csv_path)
        self.assertGreaterEqual(len(rows), 351)
        computed = strc_30d_avg_volume.compute_30d_avg(rows)
        # First 29 trading days have None; 30th day (index 29) has first 30-day average
        self.assertIsNone(computed[28][4])
        self.assertIsNotNone(computed[29][4])
        # Verify 2026-12-18 matches sheet exact dollar value 241,835,362
        by_date = {r[0]: r[4] for r in computed}
        self.assertEqual(by_date["2026-12-18"], 241835362)

        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "static", "sheets", "data"), exist_ok=True)
            shutil.copy2(
                os.path.join(REPO, "static", "sheets", "data", "index.json"),
                os.path.join(td, "static", "sheets", "data", "index.json"),
            )
            info = strc_30d_avg_volume.run(td, offline_csv=csv_path)
            self.assertTrue(os.path.isfile(info["full_png"]))
            self.assertTrue(os.path.isfile(info["thumb_jpg"]))
            self.assertLessEqual(info["thumb_bytes"], 20_000)
            with open(info["json_path"], encoding="utf-8") as f:
                doc = json.load(f)
            self.assertEqual(doc["book"], "bot2")
            self.assertEqual(doc["gid"], 1333746591)
            self.assertEqual(doc["x"]["title"], "")
            self.assertGreaterEqual(doc["categories"][-1], "2026-12-18")


if __name__ == "__main__":
    unittest.main()
