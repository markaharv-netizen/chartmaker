import csv
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from native_charts import spcx_shares, wave4_batch1
import matplotlib.figure


def filing(period, common, preferred=0):
    contexts = []
    facts = []
    for i, (q, value) in enumerate(common.items()):
        year, quarter = spcx_shares.q_key(q)
        end = f"{year}-{ {1:'03-31', 2:'06-30', 3:'09-30', 4:'12-31'}[quarter] }"
        contexts.append(
            f'<xbrli:context id="c{i}"><xbrli:entity><xbrli:segment>'
            '<xbrldi:explicitMember dimension="us-gaap:StatementEquityComponentsAxis">us-gaap:CommonStockMember</xbrldi:explicitMember>'
            f'</xbrli:segment></xbrli:entity><xbrli:period><xbrli:instant>{end}</xbrli:instant></xbrli:period></xbrli:context>'
            f'<xbrli:context id="p{i}"><xbrli:period><xbrli:instant>{end}</xbrli:instant></xbrli:period></xbrli:context>'
        )
        facts.append(f'<ix:nonFraction name="us-gaap:CommonStockSharesOutstanding" contextRef="c{i}" scale="6">{value:,}</ix:nonFraction>')
        if end == period:
            if preferred:
                facts.append(f'<ix:nonFraction name="us-gaap:PreferredStockSharesOutstanding" contextRef="p{i}" scale="6">{preferred}</ix:nonFraction>')
            else:
                facts.append(f'<ix:nonFraction name="us-gaap:PreferredStockSharesOutstanding" contextRef="p{i}" scale="6" format="ixt:fixed-zero">—</ix:nonFraction>')
    return (
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL" '
        'xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi">'
        + "".join(contexts + facts) + "</html>"
    )


class HyperscalerSpcxSharesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = self.tmp.name
        for rel in (
            "data/charts/bot3/1921102868.csv",
            "data/charts/bot3/1921102868_spcx.json",
            "static/sheets/data/bot3/1921102868.json",
        ):
            dst = os.path.join(self.repo, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy(os.path.join(ROOT, rel), dst)

    def tearDown(self):
        self.tmp.cleanup()

    def read(self):
        with open(os.path.join(self.repo, "data/charts/bot3/1921102868.csv"), newline="") as f:
            return list(csv.DictReader(f))

    def test_history_starts_at_first_disclosure(self):
        doc = spcx_shares.load(self.repo)
        self.assertEqual(doc["base_quarter"], "Q4 2022")
        self.assertEqual(next(iter(doc["observations"])), "Q4 2022")
        rows = {r["quarter"]: r for r in self.read()}
        self.assertTrue(all(r["SPCX"] == "" for q, r in rows.items() if spcx_shares.q_key(q) < (2022, 4)))
        self.assertEqual(float(rows["Q4 2022"]["SPCX"]), 0.0)
        self.assertEqual(doc["observations"]["Q2 2026"]["normalized_millions"], 7607 + 5569)
        self.assertEqual(doc["observations"]["Q3 2026"]["normalized_millions"], 8240 + 5339)
        for q, obs in doc["observations"].items():
            self.assertTrue(obs["source"].startswith("https://www.sec.gov/Archives/edgar/data/1181412/"))
            self.assertAlmostEqual(float(rows[q]["SPCX"]), spcx_shares.percentage(doc, q), places=3)

    def test_annual_filing_split_adjustment(self):
        doc = spcx_shares.load(ROOT)
        # Freeze at the original Q3 2026 observations.
        doc["observations"] = {q: v for q, v in doc["observations"].items() if spcx_shares.q_key(q) <= (2026, 3)}
        raw = filing("2026-12-31", {"Q4 2025": 3079 * 2, "Q4 2026": 14000 * 2})
        parsed = spcx_shares.parse_filing(raw, "2026-12-31")
        parsed["source"] = "https://www.sec.gov/Archives/edgar/data/1181412/test.htm"
        value = spcx_shares.add_observation(doc, parsed)
        self.assertAlmostEqual(value, (14000 / 9542 - 1) * 100, places=3)

    def test_unknown_preferred_stock_is_not_ignored(self):
        raw = filing("2026-12-31", {"Q4 2025": 3079, "Q4 2026": 14000}, preferred=10)
        with self.assertRaises(ValueError):
            spcx_shares.parse_filing(raw, "2026-12-31")

    def test_quarterly_refresh_adds_spcx_and_keeps_sources_removed(self):
        initial = self.read()
        last = initial[-1]["quarter"]
        y, q = spcx_shares.q_key(last)
        ny, nq = (y + 1, 1) if q == 4 else (y, q + 1)
        nxt = f"Q{nq} {ny}"
        end = f"{ny}-{ {1:'03-31', 2:'06-30', 3:'09-30', 4:'12-31'}[nq] }"
        doc = spcx_shares.load(self.repo)
        previous = doc["observations"][last]["normalized_millions"]
        raw = filing(end, {last: previous, nxt: round(previous * 1.02)})
        submissions = {"filings": {"recent": {
            "form": ["10-K" if nq == 4 else "10-Q"],
            "reportDate": [end],
            "filingDate": [end],
            "accessionNumber": ["0000000000-00-000001"],
            "primaryDocument": ["test.htm"],
        }}}

        def get(url):
            return json.dumps(submissions) if "submissions" in url else raw

        jp = os.path.join(self.repo, "static/sheets/data/bot3/1921102868.json")
        with open(jp) as f:
            interactive = json.load(f)
        interactive["source"] = "Source: old source"
        with open(jp, "w") as f:
            json.dump(interactive, f)

        captured = []
        original_save = matplotlib.figure.Figure.savefig

        def save(fig, *args, **kwargs):
            captured.append(True)
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
            ax = fig.axes[0]
            self.assertEqual(ax.get_xlabel(), "")
            texts = list(fig.texts) + list(ax.texts) + [ax.yaxis.label, ax.title] 
            texts += list(ax.get_xticklabels()) + list(ax.get_yticklabels())
            visible = [t for t in texts if t.get_visible() and t.get_text()]
            self.assertFalse(any("source" in t.get_text().lower() for t in visible))
            for t in visible:
                self.assertGreaterEqual(t.get_fontsize(), 15, t.get_text())
            boxes = [t.get_window_extent(renderer) for t in ax.texts]
            for i, box in enumerate(boxes):
                self.assertGreaterEqual(box.x0, 0)
                self.assertGreaterEqual(box.y0, 0)
                self.assertLessEqual(box.x1, fig.bbox.width)
                self.assertLessEqual(box.y1, fig.bbox.height)
                for other in boxes[i + 1:]:
                    self.assertFalse(box.overlaps(other))

            return original_save(fig, *args, **kwargs)

        def shares(_cik):
            return {last: 100.0, nxt: 101.0}

        # If SpaceX has not filed, wait rather than publishing an incomplete quarter.
        with mock.patch.object(wave4_batch1, "sec_quarterly_shares_by_cyq", side_effect=shares), \
             mock.patch.object(spcx_shares, "fetch_new", return_value={}):
            wave4_batch1.build_share_count_change(self.repo)
        self.assertEqual(self.read(), initial)

        with mock.patch.object(wave4_batch1, "sec_quarterly_shares_by_cyq", side_effect=shares), \
             mock.patch.object(spcx_shares, "_get", side_effect=get), \
             mock.patch.object(matplotlib.figure.Figure, "savefig", new=save):
            wave4_batch1.build_share_count_change(self.repo)

        rows = self.read()
        self.assertEqual(rows[-1]["quarter"], nxt)
        base = doc["observations"][doc["base_quarter"]]["normalized_millions"]
        self.assertAlmostEqual(float(rows[-1]["SPCX"]), (round(previous * 1.02) / base - 1) * 100, places=2)
        with open(jp) as f:
            interactive = json.load(f)
        self.assertEqual(interactive["source"], "")
        self.assertEqual(len(interactive["series"]), 6)
        colors = [s["color"] for s in interactive["series"]]
        self.assertEqual(len(set(colors)), 6)
        self.assertEqual(interactive["series"][-1]["data"][-1], float(rows[-1]["SPCX"]))

        self.assertTrue(captured)

if __name__ == "__main__":
    unittest.main()
