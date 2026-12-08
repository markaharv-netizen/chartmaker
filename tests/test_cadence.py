"""Chart update cadence: static/sheets/cadence.json built by scripts/cadence.py."""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import cadence

ALLOWED = {"updates daily", "updates weekdays", "updates weekly", "updates twice a month",
           "updates monthly", "updates quarterly", "not on a schedule"}


def mini_repo(tmp, tabs, rules=None, charts=None):
    os.makedirs(os.path.join(tmp, "static/sheets"))
    os.makedirs(os.path.join(tmp, "config"))
    with open(os.path.join(tmp, "static/sheets/catalog.json"), "w") as f:
        json.dump({"tabs": tabs}, f)
    with open(os.path.join(tmp, "config/cadence_rules.json"), "w") as f:
        json.dump({"rules": rules or [], "charts": charts or []}, f)


TABS = [
    {"book": "bot1", "gid": 11, "tab": "94 MSTR BTC holdings & cost", "chartList": [{"n": 1, "title": "a"}]},
    {"book": "bot1", "gid": 12, "tab": "01 BTC vol vs VIX", "chartList": [{"n": 1, "title": "b"}]},
    {"book": "bot1", "gid": 13, "tab": "05 Mortgage", "chartList": [{"n": 1, "title": "c"}]},
    {"book": "bot3", "gid": 21, "tab": "Two charts", "chartList": [{"n": 1, "title": "d"}, {"n": 2, "title": "e"}]},
    {"book": "bot3", "gid": 22, "tab": "New tab", "chartList": []},
]


class BuildTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.dir = self._t.name

    def test_unclaimed_charts_default_to_not_on_a_schedule(self):
        mini_repo(self.dir, TABS)
        doc = cadence.build(self.dir, inventory="")
        self.assertEqual({v["c"] for v in doc["tabs"].values()}, {"not on a schedule"})
        self.assertEqual(len(doc["tabs"]), len(TABS))

    def test_rule_sets_label_and_source(self):
        mini_repo(self.dir, TABS, rules=[{"book": "bot1", "gids": [11], "cadence": "updates weekly", "source": "Sat 9:00"}])
        doc = cadence.build(self.dir, inventory="")
        self.assertEqual(doc["tabs"]["bot1/11"], {"c": "updates weekly", "s": "Sat 9:00"})
        self.assertEqual(cadence.resolve(doc, "bot1", 11, 1)[0], "updates weekly")
        self.assertEqual(cadence.resolve(doc, "bot1", 12, 1)[0], "not on a schedule")

    def test_chart_override_beats_tab_rule(self):
        mini_repo(self.dir, TABS,
                  rules=[{"book": "bot3", "gids": [21], "cadence": "updates weekly", "source": "tab"}],
                  charts=[{"book": "bot3", "gid": 21, "n": 2, "cadence": "updates monthly", "source": "chart 2"}])
        doc = cadence.build(self.dir, inventory="")
        self.assertEqual(cadence.resolve(doc, "bot3", 21, 1)[0], "updates weekly")
        self.assertEqual(cadence.resolve(doc, "bot3", 21, 2)[0], "updates monthly")

    def test_bad_label_in_rules_is_rejected(self):
        mini_repo(self.dir, TABS, rules=[{"book": "bot1", "gids": [11], "cadence": "updates hourly", "source": "x"}])
        with self.assertRaises(ValueError):
            cadence.build(self.dir, inventory="")

    def test_inventory_overrides_bot1_rules_only_for_refreshed_rows(self):
        mini_repo(self.dir, TABS, rules=[{"book": "bot1", "gids": [11], "cadence": "updates weekly", "source": "rule"},
                                         {"book": "bot3", "gids": [21], "cadence": "updates daily", "source": "rule"}])
        inv = os.path.join(self.dir, "inventory.csv")
        with open(inv, "w") as f:
            f.write("tab,gid,status,refresh-cadence\n"
                    "94 MSTR BTC holdings & cost,11,refreshed,Monthly\n"       # replaces the weekly rule
                    "01 BTC vol vs VIX,12,hardcoded,weekly\n"                   # not refreshed: ignored
                    "05 Mortgage,13,scheduled,annual\n"                         # no allowed label: ignored
                    "Two charts,21,refreshed,weekly\n")                         # not bot1: ignored
        doc = cadence.build(self.dir, inventory=inv)
        self.assertEqual(doc["tabs"]["bot1/11"]["c"], "updates monthly")
        self.assertIn("inventory", doc["tabs"]["bot1/11"]["s"])
        self.assertEqual(doc["tabs"]["bot1/12"]["c"], "not on a schedule")
        self.assertEqual(doc["tabs"]["bot1/13"]["c"], "not on a schedule")
        self.assertEqual(doc["tabs"]["bot3/21"]["c"], "updates daily")

    def test_inventory_matches_by_tab_name_when_there_is_no_gid_column(self):
        mini_repo(self.dir, TABS)
        inv = os.path.join(self.dir, "inventory.csv")
        with open(inv, "w") as f:
            f.write("Tab,Refresh Cadence\n01 BTC vol vs VIX,twice a month\n")
        self.assertEqual(cadence.build(self.dir, inventory=inv)["tabs"]["bot1/12"]["c"], "updates twice a month")

    def test_missing_inventory_file_changes_nothing(self):
        mini_repo(self.dir, TABS)
        self.assertEqual(cadence.build(self.dir, inventory=os.path.join(self.dir, "nope.csv"))["tabs"]["bot1/12"]["c"],
                         "not on a schedule")

    def test_cadence_words(self):
        w = cadence.cadence_word
        self.assertEqual(w("Weekly (Mon)"), "updates weekly")
        self.assertEqual(w("semi-monthly"), "updates twice a month")
        self.assertEqual(w("Mon-Fri"), "updates weekdays")
        self.assertEqual(w("nightly"), "updates daily")
        for none in ("", "annual", "biweekly", "hardcoded", "static"):
            self.assertIsNone(w(none), none)

    def test_sync_adds_new_tabs_and_check_passes(self):
        mini_repo(self.dir, TABS)
        cadence.sync(self.dir, inventory="", quiet=True)
        self.assertEqual(cadence.check(self.dir), [])
        tabs = TABS + [{"book": "bot2", "gid": 31, "tab": "Brand new", "chartList": [{"n": 1, "title": "z"}]}]
        with open(os.path.join(self.dir, "static/sheets/catalog.json"), "w") as f:
            json.dump({"tabs": tabs}, f)
        self.assertTrue(any("bot2/31/1" in p for p in cadence.check(self.dir)))
        cadence.sync(self.dir, inventory="", quiet=True)
        self.assertEqual(cadence.check(self.dir), [])
        self.assertFalse(cadence.sync(self.dir, inventory="", quiet=True))  # idempotent


class RepoStateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT, "static/sheets/cadence.json"), encoding="utf-8") as f:
            cls.doc = json.load(f)
        with open(os.path.join(ROOT, "static/sheets/catalog.json"), encoding="utf-8") as f:
            cls.tabs = json.load(f)["tabs"]

    def test_every_catalog_chart_has_a_valid_entry(self):
        missing = []
        for t in self.tabs:
            for n in cadence.chart_numbers(t):
                res = cadence.resolve(self.doc, t["book"], t["gid"], n)
                if res is None or res[0] not in ALLOWED:
                    missing.append("%s/%s/%s %s" % (t["book"], t["gid"], n, t.get("tab")))
        self.assertEqual(missing[:5], [], "run python3 scripts/cadence.py sync (new tab: add a rule if a job feeds it)")

    def test_every_label_is_one_of_the_allowed_ones(self):
        self.assertEqual(set(self.doc["labels"]), ALLOWED)
        for sect in ("tabs", "charts"):
            for k, e in self.doc[sect].items():
                self.assertIn(e["c"], ALLOWED, k)
                self.assertTrue(e.get("s"), k)

    def test_committed_file_matches_the_rules_apart_from_the_inventory(self):
        built = cadence.build(ROOT, inventory="")
        for k, e in self.doc["tabs"].items():
            if str(e.get("s", "")).startswith("bot1 refresh inventory"):
                continue
            self.assertEqual(e, built["tabs"].get(k), k + ": run python3 scripts/cadence.py sync")

    def test_rules_do_not_claim_one_tab_twice(self):
        with open(os.path.join(ROOT, "config/cadence_rules.json"), encoding="utf-8") as f:
            rules = json.load(f)["rules"]
        seen = {}
        for r in rules:
            for g in r["gids"]:
                key = (r["book"], g)
                self.assertNotIn(key, seen, "%s claimed twice" % (key,))
                seen[key] = r["cadence"]

    def test_known_schedules(self):
        c = lambda b, g, n=1: cadence.resolve(self.doc, b, g, n)[0]
        self.assertEqual(c("bot1", 779854179), "updates weekly")        # 94 MSTR BTC holdings & cost
        self.assertEqual(c("bot1", 1902100886), "updates weekly")       # 21 BTC in gold
        self.assertEqual(c("bot1", 1546024641), "updates weekly")       # 01 BTC vol vs VIX: bot1-refresh weekly group (inventory.csv)
        self.assertEqual(c("bot1", 1788831373), "not on a schedule")    # 03 BTC by month: snapshot table
        self.assertEqual(c("bot3", 73825060), "updates weekdays")       # BTCTC Top 100
        self.assertEqual(c("bot3", 874288811), "updates twice a month") # Central Bank Ranking
        self.assertEqual(c("bot2", 855902063), "updates monthly")       # 94 BTC treasury monthly flows
        self.assertEqual(c("bot3", 1770358701, 3), "updates weekly")    # STRC Volume, any chart
        self.assertEqual(c("bot3", 1088933824), "updates quarterly")    # holder cards

    def test_page_shows_the_cadence_beside_the_date(self):
        with open(os.path.join(ROOT, "static/index.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertIn("sheets/cadence.json", html)
        self.assertIn("function chartCadence(", html)
        self.assertIn("not on a schedule", html)
        self.assertIn("em.upd .cad.none{color:#B45309!important}", html)

    def test_scripts_that_change_the_catalog_refresh_cadence(self):
        for name in ("sheets_catalog", "retire_chart"):
            with open(os.path.join(ROOT, "scripts", name + ".py"), encoding="utf-8") as f:
                self.assertIn("cadence.refresh(", f.read(), name)


if __name__ == "__main__":
    unittest.main()
