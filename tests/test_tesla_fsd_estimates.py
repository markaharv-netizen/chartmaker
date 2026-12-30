import csv
import json
import os
import shutil
import sys
import tempfile
import unittest

import matplotlib.text as mtext
from matplotlib.colors import to_rgb
from matplotlib.figure import Figure

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from native_charts import wave3_batch4 as w


class TeslaFSDEstimatesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.files = [
            "data/charts/bot3/2036086117.csv",
            "data/charts/bot3/2036086117_estimates.json",
            "static/sheets/data/bot3/2036086117.json",
        ]
        for rel in self.files:
            dst = os.path.join(self.root, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(os.path.join(ROOT, rel), dst)
        self.actual, self.estimates = [os.path.join(self.root, f) for f in self.files[:2]]
        with open(self.actual, encoding="utf-8") as f:
            rows = list(csv.reader(f))
        with open(self.actual, "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows([r for r in rows if r and r[0] < "2026-12-31" or r[0] == "quarter_end"])
        with open(self.estimates, "w", encoding="utf-8") as f:
            json.dump({"Q4 2026": {
                "active_fsd_subscriptions": 1900000,
                "approximate": True,
                "source": "J.P. Morgan estimate",
                "legend": "J.P. Morgan estimate",
                "published": "2026-12-21",
            }}, f)

    def tearDown(self):
        self.tmp.cleanup()

    def append(self, value):
        with open(self.actual, "a", encoding="utf-8", newline="") as f:
            f.write("\n" if not self._ends_newline() else "")
            csv.writer(f, lineterminator="\n").writerow(["2026-12-31", "12/31/2026", value])

    def _ends_newline(self):
        with open(self.actual, "rb") as f:
            return f.read().endswith(b"\n")

    def set_estimate(self, value):
        with open(self.estimates, encoding="utf-8") as f:
            d = json.load(f)
        d["Q4 2026"]["active_fsd_subscriptions"] = value
        with open(self.estimates, "w", encoding="utf-8") as f:
            json.dump(d, f)

    def render(self, name=None):
        captured = {}
        original = Figure.savefig

        def capture(fig, *args, **kwargs):
            result = original(fig, *args, **kwargs)
            fig.canvas.draw()
            ax = fig.axes[0]
            renderer = fig.canvas.get_renderer()
            texts = [t for t in fig.findobj(mtext.Text) if t.get_visible() and t.get_text()]
            captured.update({
                "bars": [(p.get_height(), p.get_facecolor(), p.get_linestyle()) for p in ax.patches],
                "ticks": [t.get_text() for t in ax.get_xticklabels()],
                "text": [t.get_text() for t in texts],
                "fonts": [t.get_fontsize() for t in texts],
                "legend": [t.get_text() for t in ax.get_legend().get_texts()] if ax.get_legend() else [],
                "ylim": ax.get_ylim(),
            })
            labels = list(ax.get_xticklabels()) + list(ax.texts) + list(fig.texts)
            for lg in ([ax.get_legend()] if ax.get_legend() else []):
                labels.extend(lg.get_texts())
            boxes = [(t.get_text(), t.get_window_extent(renderer)) for t in labels if t.get_text()]
            overlaps = []
            for i, (ta, a) in enumerate(boxes):
                for tb, b in boxes[i + 1:]:
                    if min(a.x1, b.x1) - max(a.x0, b.x0) > 1 and min(a.y1, b.y1) - max(a.y0, b.y0) > 1:
                        overlaps.append((ta, tb))
            captured["overlaps"] = overlaps
            captured["outside"] = [
                t for t, b in boxes
                if b.x0 < -1 or b.y0 < -1 or b.x1 > fig.bbox.width + 1 or b.y1 > fig.bbox.height + 1
            ]
            bar_overlaps = []
            for i, patch in enumerate(ax.patches):
                pb = patch.get_window_extent(renderer)
                for t in ax.texts:
                    tb = t.get_window_extent(renderer)
                    if min(pb.x1, tb.x1) - max(pb.x0, tb.x0) > 1 and min(pb.y1, tb.y1) - max(pb.y0, tb.y0) > 1:
                        bar_overlaps.append((t.get_text(), i))
            captured["bar_overlaps"] = bar_overlaps
            captured["bar_boxes"] = [patch.get_window_extent(renderer) for patch in ax.patches]
            captured["annotation_boxes"] = {t.get_text(): t.get_window_extent(renderer) for t in ax.texts}
            return result

        Figure.savefig = capture
        try:
            captured_result = w.run_bot3_2036086117(self.root, {})
        finally:
            Figure.savefig = original
        png = w._full_png(self.root, "bot3", 2036086117)
        out = os.environ.get("FSD_TEST_RENDER_DIR")
        if out and name:
            os.makedirs(out, exist_ok=True)
            shutil.copyfile(png, os.path.join(out, name + ".png"))
        doc = w._read_json(self.root, "bot3", 2036086117)
        captured["result"] = captured_result
        return captured, doc

    def assert_clean(self, chart):
        self.assertEqual(chart["overlaps"], [])
        self.assertEqual(chart["outside"], [])
        self.assertGreaterEqual(min(chart["fonts"]), 15)
        for t in chart["text"]:
            self.assertNotRegex(t, r"\+-|\+\-|NaN|nan|000s|thepowerfulHRV|Roxom")

    def assert_estimate(self, name=None):
        chart, doc = self.render(name)
        height, color, linestyle = chart["bars"][-1]
        self.assertEqual(height, 1900000)
        self.assertNotEqual(linestyle, "solid")
        expected = tuple(1 + 0.4 * (c - 1) for c in to_rgb("#F4331E"))
        for got, want in zip(color[:3], expected):
            self.assertAlmostEqual(got, want, places=5)
        self.assertEqual(chart["ticks"][-1].replace("\n", " "), "Q4 2026E")
        self.assertIn("J.P. Morgan estimate", chart["legend"])
        text = " ".join(chart["text"])
        self.assertIn("1.74M", chart["text"])
        self.assertIn("~1.9M", chart["text"])
        self.assertIn("Q4 2026E: J.P. Morgan estimate (Dec 21, 2026)", text)
        self.assertEqual(doc["categories"][-1], "Q4 2026E")
        self.assertEqual(doc["series"][0]["data"][-1], 1900000)
        self.assertEqual(chart["result"]["latest"], "2026-09-30")
        self.assert_clean(chart)
        return chart

    def test_estimate_is_faded_and_does_not_change_actual_data(self):
        with open(self.actual, "rb") as f:
            before = f.read()
        chart = self.assert_estimate()
        self.assertEqual(chart["bar_overlaps"], [])
        q3, q4 = chart["bar_boxes"][-2:]
        label = chart["annotation_boxes"]["1.74M"]
        estimate_label = chart["annotation_boxes"]["~1.9M"]
        self.assertAlmostEqual((label.x0 + label.x1) / 2, (q3.x0 + q3.x1) / 2, delta=1)
        self.assertGreater(label.y0, q3.y1)
        # At least 10 pt between the latest actual label and the estimate bar.
        self.assertGreaterEqual(q4.x0 - label.x1, 10 * 150 / 72)
        self.assertGreaterEqual(estimate_label.x0 - label.x1, 10 * 150 / 72)
        with open(self.actual, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_blank_actual_keeps_estimate(self):
        self.append("")
        self.assert_estimate()

    def test_actual_replaces_estimate(self):
        for value in (0, -250000, 1950000, 4000000):
            with self.subTest(value=value):
                with open(self.actual, "rb") as f:
                    before = f.read()
                try:
                    self.append(value)
                    chart, doc = self.render("actual_%s" % value)
                    self.assertEqual(chart["bars"][-1][0], value)
                    self.assertEqual(chart["bars"][-1][1][:3], to_rgb("#F4331E"))
                    self.assertEqual(chart["bars"][-1][2], "solid")
                    self.assertEqual(chart["ticks"][-1], "Q4\n2026")
                    self.assertEqual(chart["legend"], [])
                    self.assertNotIn("J.P. Morgan", " ".join(chart["text"]))
                    self.assertNotIn("J.P. Morgan", doc["source"])
                    self.assertEqual(doc["categories"][-1], "12/31/2026")
                    self.assertEqual(doc["categories"].count("12/31/2026"), 1)
                    self.assertEqual(doc["series"][0]["data"][-1], value)
                    self.assert_clean(chart)
                finally:
                    with open(self.actual, "wb") as f:
                        f.write(before)

    def test_estimate_zero_negative_and_new_high(self):
        for value in (0, -250000, 4000000):
            with self.subTest(value=value):
                self.set_estimate(value)
                chart, doc = self.render("estimate_%s" % value)
                self.assertEqual(chart["bars"][-1][0], value)
                self.assertLessEqual(chart["ylim"][0], value)
                self.assertGreaterEqual(chart["ylim"][1], value)
                self.assertLessEqual(doc["y"][0]["min"], value)
                self.assertGreaterEqual(doc["y"][0]["max"], value)
                self.assert_clean(chart)

    def test_missing_estimates_file_keeps_actual_only_chart(self):
        os.remove(self.estimates)
        chart, doc = self.render()
        self.assertEqual(doc["categories"][-1], "9/30/2026")
        self.assertEqual(chart["bars"][-1][0], 1740000)
        self.assertEqual(chart["legend"], [])


if __name__ == "__main__":
    unittest.main()
