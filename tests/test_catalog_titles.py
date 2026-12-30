import json, os, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import catalog_titles
import sheets_catalog


def write(repo, rel, doc):
    path = os.path.join(repo, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f)


def read(repo, rel):
    with open(os.path.join(repo, rel), encoding="utf-8") as f:
        return json.load(f)


class CatalogTitlesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = self.tmp.name
        self.gid = 1333746591
        self.sid = sheets_catalog.BOOKS[1][2]
        self.table = {"book": "bot2", "gid": 1132545646, "tab": "10 MSTR convertibles table", "charts": [], "chartList": []}
        write(self.repo, "static/sheets/catalog.json", {
            "books": [{"id": "bot2", "name": "bot experiments 2", "spreadsheetId": self.sid}],
            "tabs": [{"book": "bot2", "gid": self.gid, "tab": "17. Old Sheets name",
                      "charts": ["Old title"], "chartList": [{"n": 1, "title": "Old title"}]}, self.table],
        })
        self.set_data("Current title")
        today = catalog_titles.today_et()
        self.cards = "static/cotd/%s/cards.json" % today
        url = "https://docs.google.com/spreadsheets/d/%s/edit#gid=%d" % (self.sid, self.gid)
        card = {"book": "bot2", "gid": self.gid, "chart_n": 1, "title": "Old title", "kind": "chart"}
        write(self.repo, "static/cotd/today.json", {"date": today, "items": [
            {"tab": "17. Old Sheets name", "title": "Old title", "sheet_url": url, "kind": "chart", "chart_n": 1},
            {"book": "bot2", "gid": 1132545646, "title": "10 MSTR convertibles table", "kind": "table", "chart_n": 1},
        ]})
        write(self.repo, self.cards, {"date": today, "items": [card]})
        write(self.repo, "static/cotd/2020-01-01/cards.json", {"date": "2020-01-01", "items": [card]})

    def tearDown(self):
        self.tmp.cleanup()

    def set_data(self, title):
        write(self.repo, "static/sheets/data/bot2/%d.json" % self.gid,
              {"book": "bot2", "gid": self.gid, "n": 1, "title": title})

    def title(self):
        return read(self.repo, "static/sheets/catalog.json")["tabs"][0]["chartList"][0]["title"]

    def test_sync_updates_catalog_and_current_cards_only(self):
        catalog_titles.sync(self.repo)
        cat = read(self.repo, "static/sheets/catalog.json")
        self.assertEqual(self.title(), "Current title")
        self.assertEqual(cat["tabs"][0]["charts"], ["Current title"])
        self.assertEqual(cat["tabs"][0]["tab"], "17. Old Sheets name")
        self.assertEqual(cat["tabs"][1], self.table)
        self.assertEqual([x["title"] for x in read(self.repo, "static/cotd/today.json")["items"]],
                         ["Current title", "10 MSTR convertibles table"])
        self.assertEqual(read(self.repo, self.cards)["items"][0]["title"], "Current title")
        self.assertEqual(read(self.repo, "static/cotd/2020-01-01/cards.json")["items"][0]["title"], "Old title")
        self.assertEqual(catalog_titles.sync(self.repo), {"catalog": [], "cards": [], "index": 0})

    def test_sheets_rebuild_preserves_native_title(self):
        write(self.repo, "dump.json", {"spreadsheetId": self.sid, "sheets": [{
            "properties": {"sheetId": self.gid, "title": "17. Old Sheets name", "index": 0},
            "charts": [{"spec": {"title": "Old Google Sheets title"}}],
        }]})
        doc, _ = sheets_catalog.build_catalog([os.path.join(self.repo, "dump.json")], self.repo, allow_partial=True)
        row = next(t for t in doc["tabs"] if t["book"] == "bot2" and t["gid"] == self.gid)
        self.assertEqual(row["chartList"][0]["title"], "Current title")
        self.assertEqual(row["charts"], ["Current title"])

    def test_capture_actual_rendered_title(self):
        code = """
import os, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
root, repo = sys.argv[1], sys.argv[2]
sys.path.insert(0, root)
import native_charts
p = os.path.join(repo, "static", "sheets", "full", "bot2", "1333746591.png")
os.makedirs(os.path.dirname(p), exist_ok=True)
fig, ax = plt.subplots()
ax.set_title("Rendered title")
fig.savefig(p)
plt.close(fig)
"""
        subprocess.run([sys.executable, "-c", code, ROOT, self.repo], check=True, cwd=ROOT)
        catalog_titles.sync(self.repo)
        self.assertEqual(self.title(), "Rendered title")
        self.set_data("Later update")
        catalog_titles.sync(self.repo)
        self.assertEqual(self.title(), "Later update")

    def test_repository_catalog_is_synced(self):
        catalog = read(ROOT, "static/sheets/catalog.json")
        self.assertEqual(catalog_titles.apply_native_titles(catalog["tabs"], ROOT), [])


if __name__ == "__main__":
    unittest.main()
