import json
import os
import shutil
import tempfile
import unittest

from matplotlib.colors import to_rgb
from matplotlib.figure import Figure

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
sys.path.insert(0, ROOT)
from native_charts import wave3_batch4, wave3_batch5 as w


class TeslaDeliveryEstimatesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.files = [
            "data/charts/bot3/573914758.csv",
            "data/charts/bot3/573914758_annual.csv",
            "data/charts/bot3/573914758_estimates.json",
            "static/sheets/data/bot3/573914758.json",
            "static/sheets/data/bot3/573914758_2.json",
        ]
        for rel in self.files:
            dst = os.path.join(self.root, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(os.path.join(ROOT, rel), dst)
        self.actual = os.path.join(self.root, self.files[0])
        self.estimates = os.path.join(self.root, self.files[2])
        with open(self.actual, encoding="utf-8") as f:
            rows = [line for line in f if not line.startswith("Q4 2026,")]
        with open(self.actual, "w", encoding="utf-8") as f:
            f.writelines(rows)
        with open(self.estimates, "w", encoding="utf-8") as f:
            json.dump({"Q4 2026": {
                "deliveries": 481871,
                "source": "Tesla company-compiled analyst consensus",
                "published": "2026-12-29",
            }}, f)

    def tearDown(self):
        self.tmp.cleanup()

    def append(self, row):
        with open(self.actual, "a", encoding="utf-8") as f:
            f.write(row + "\n")

    def render(self):
        captured = []
        w._guard_layout()
        w._widen_left()
        wave3_batch4._fit_text()
        original = Figure.savefig

        def capture(fig, *args, **kwargs):
            result = original(fig, *args, **kwargs)
            ax = fig.axes[0]
            captured.append({
                "bars": [(p.get_height(), p.get_facecolor(), p.get_linestyle()) for p in ax.patches],
                "ticks": [t.get_text() for t in ax.get_xticklabels()],
                "text": [t.get_text() for t in list(fig.texts) + list(ax.texts)],
                "legend": [t.get_text() for t in ax.get_legend().get_texts()] if ax.get_legend() else [],
            })
            return result

        Figure.savefig = capture
        try:
            w.run_bot3_573914758(self.root, {})
        finally:
            Figure.savefig = original
        with open(os.path.join(self.root, self.files[3]), encoding="utf-8") as f:
            doc = json.load(f)
        return captured[0], doc

    def assert_estimate(self):
        chart, doc = self.render()
        height, color, linestyle = chart["bars"][-1]
        self.assertEqual(height, 481871)
        self.assertNotEqual(linestyle, "solid")
        expected = tuple(1 + 0.4 * (c - 1) for c in to_rgb("#FF2020"))
        for got, want in zip(color[:3], expected):
            self.assertAlmostEqual(got, want, places=5)
        self.assertEqual(chart["bars"][-2][0], 486532)
        self.assertEqual(chart["ticks"][0], "Q1 '18")
        self.assertEqual(chart["ticks"][-2], "Q3 '26")
        self.assertEqual(chart["ticks"][-1], "Q4 '26E")
        self.assertIn("Consensus estimate", chart["legend"])
        text = " ".join(chart["text"])
        self.assertIn("Q3 '26 actual: 486,532", text)
        self.assertIn("Q4 '26E: 481,871", text)
        self.assertNotIn("Source:", text)
        self.assertNotIn("company-compiled", text)
        self.assertEqual(doc["categories"][-1], "Q4 2026E")
        self.assertEqual(doc["series"][0]["data"][-1], 481871)

    def test_estimate_is_faded_and_does_not_change_actual_data(self):
        with open(self.actual, "rb") as f:
            before = f.read()
        self.assert_estimate()
        with open(self.actual, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_blank_actual_keeps_estimate(self):
        self.append("Q4 2026,")
        self.assert_estimate()

    def test_actual_replaces_estimate(self):
        self.append("Q4 2026,490000")
        chart, doc = self.render()
        height, color, linestyle = chart["bars"][-1]
        self.assertEqual(height, 490000)
        self.assertEqual(color[:3], to_rgb("#FF2020"))
        self.assertEqual(color[3], 1)
        self.assertEqual(linestyle, "solid")
        self.assertEqual(chart["ticks"][-1], "Q4 '26")
        self.assertEqual(chart["legend"], [])
        text = " ".join(chart["text"])
        self.assertNotIn("consensus", text.lower())
        self.assertNotIn("481,871", text)
        self.assertNotIn("Source:", text)
        self.assertNotIn("through Q4 2026", text)
        self.assertEqual(doc["categories"][-1], "Q4 2026")
        self.assertEqual(doc["categories"].count("Q4 2026"), 1)
        self.assertEqual(doc["series"][0]["data"][-1], 490000)

    def test_missing_estimates_file_keeps_actual_only_chart(self):
        os.remove(self.estimates)
        chart, doc = self.render()
        self.assertEqual(doc["categories"][-1], "Q3 2026")
        self.assertEqual(chart["bars"][-1][0], 486532)
        self.assertEqual(chart["legend"], [])


if __name__ == "__main__":
    unittest.main()
