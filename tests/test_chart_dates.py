"""Per-chart "Updated" dates: static/sheets/updated.json built by scripts/chart_dates.py."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import chart_dates

PNG = "static/sheets/full/bot1/111.png"
DATA = "static/sheets/data/bot1/222.json"
THUMB = "static/sheets/thumbs/bot1/333.jpg"


class Repo:
    def __init__(self, tmp):
        self.dir = tmp
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")

    def git(self, *args, **env):
        e = dict(os.environ, **env)
        subprocess.run(["git", "-C", self.dir] + list(args), check=True, capture_output=True, env=e)

    def write(self, rel, data):
        path = os.path.join(self.dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode())

    def commit(self, when, msg="c"):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg, GIT_COMMITTER_DATE=when, GIT_AUTHOR_DATE=when)

    def charts(self):
        return chart_dates.load(self.dir)


def data_doc(generated, values=(1, 2, 3), title="t"):
    return json.dumps({"version": 1, "generated": generated, "title": title, "values": list(values)})


class ChartDatesTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.repo = Repo(self._t.name)

    def update(self, today="2026-12-20"):
        return chart_dates.update(self.repo.dir, today=today, quiet=True)

    def test_backfill_uses_commit_date_of_the_png(self):
        r = self.repo
        r.write(PNG, b"one")
        r.commit("2026-11-02T12:00:00-05:00")
        r.write(PNG, b"two")
        r.commit("2026-12-07T16:18:58-05:00")
        r.write("README.md", "x")
        r.commit("2026-12-09T09:00:00-05:00")
        self.update()
        e = r.charts()["bot1/111/1"]
        self.assertEqual((e["u"], e["s"]), ("2026-12-07", "p"))

    def test_commit_time_is_converted_to_new_york_days(self):
        r = self.repo
        r.write(PNG, b"one")
        r.commit("2026-12-08T03:30:00+00:00")  # 10:30pm Dec 7 in New York
        self.update()
        self.assertEqual(r.charts()["bot1/111/1"]["u"], "2026-12-07")

    def test_same_bytes_rewritten_keeps_the_date(self):
        r = self.repo
        r.write(PNG, b"one")
        r.commit("2026-11-02T12:00:00-05:00")
        self.update()
        r.write(PNG, b"one")
        r.write("static/sheets/full/bot1/other.txt", "noise")
        r.commit("2026-12-01T12:00:00-05:00")
        self.update(today="2026-12-20")
        self.assertEqual(r.charts()["bot1/111/1"]["u"], "2026-11-02")

    def test_uncommitted_new_or_edited_png_is_dated_today(self):
        r = self.repo
        r.write(PNG, b"one")
        r.commit("2026-11-02T12:00:00-05:00")
        self.update()
        r.write(PNG, b"edited")  # import ran, nothing committed yet
        r.write("static/sheets/full/bot1/444.png", b"brand new")
        self.update(today="2026-12-20")
        c = r.charts()
        self.assertEqual(c["bot1/111/1"]["u"], "2026-12-20")
        self.assertEqual(c["bot1/444/1"]["u"], "2026-12-20")

    def test_png_committed_without_update_gets_its_commit_date_later(self):
        r = self.repo
        r.write(PNG, b"one")
        r.commit("2026-11-02T12:00:00-05:00")
        self.update()
        r.write(PNG, b"two")
        r.commit("2026-12-05T12:00:00-05:00")
        self.assertTrue(chart_dates.check(r.dir))
        self.update(today="2026-12-20")
        self.assertEqual(r.charts()["bot1/111/1"]["u"], "2026-12-05")
        self.assertEqual(chart_dates.check(r.dir), [])

    def test_data_generated_stamp_is_not_an_update(self):
        r = self.repo
        r.write(DATA, data_doc("2026-11-17T10:00:00Z"))
        r.commit("2026-11-17T12:00:00-05:00")
        r.write(DATA, data_doc("2026-11-23T10:00:00Z"))
        r.commit("2026-11-23T12:00:00-05:00")
        r.write(DATA, data_doc("2026-11-30T10:00:00Z"))
        r.commit("2026-11-30T12:00:00-05:00")
        self.update()
        e = r.charts()["bot1/222/1"]
        self.assertEqual((e["u"], e["s"]), ("2026-11-17", "j"))
        r.write(DATA, data_doc("2026-12-07T10:00:00Z", values=(1, 2, 4)))
        r.commit("2026-12-07T12:00:00-05:00")
        self.update(today="2026-12-20")
        self.assertEqual(r.charts()["bot1/222/1"]["u"], "2026-12-07")

    def test_png_beats_data_and_thumb_for_the_shown_date(self):
        r = self.repo
        r.write(PNG, b"png")
        r.write("static/sheets/data/bot1/111.json", data_doc("x"))
        r.write("static/sheets/thumbs/bot1/111.jpg", b"jpg")
        r.commit("2026-11-02T12:00:00-05:00")
        r.write("static/sheets/data/bot1/111.json", data_doc("y", values=(9,)))
        r.write("static/sheets/thumbs/bot1/111.jpg", b"jpg2")
        r.commit("2026-12-01T12:00:00-05:00")
        self.update()
        e = r.charts()["bot1/111/1"]
        self.assertEqual((e["u"], e["s"]), ("2026-11-02", "p"))

    def test_chart_number_in_key_and_thumb_only_chart(self):
        r = self.repo
        r.write("static/sheets/full/bot1/111_3.png", b"x")
        r.write(THUMB, b"t")
        r.commit("2026-11-09T12:00:00-05:00")
        self.update()
        c = r.charts()
        self.assertEqual(c["bot1/111/3"]["u"], "2026-11-09")
        self.assertEqual((c["bot1/333/1"]["s"], c["bot1/333/1"]["u"]), ("t", "2026-11-09"))

    def test_removed_chart_is_dropped_on_update(self):
        r = self.repo
        r.write(PNG, b"one")
        r.commit("2026-11-02T12:00:00-05:00")
        self.update()
        os.remove(os.path.join(r.dir, PNG))
        self.assertEqual(chart_dates.check(r.dir), [])  # a retired chart's leftover entry is harmless
        self.update()
        self.assertEqual(r.charts(), {})

    def test_update_is_idempotent(self):
        r = self.repo
        r.write(PNG, b"one")
        r.commit("2026-11-02T12:00:00-05:00")
        self.assertEqual(self.update()[0], True)
        self.assertEqual(self.update(today="2027-01-01")[0], False)

    def test_not_a_git_repo_falls_back_to_today(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, PNG)
            os.makedirs(os.path.dirname(path))
            with open(path, "wb") as f:
                f.write(b"one")
            chart_dates.update(d, today="2026-12-20", quiet=True)
            self.assertEqual(chart_dates.load(d)["bot1/111/1"]["u"], "2026-12-20")

    def test_label(self):
        self.assertEqual(chart_dates.label("2026-12-07"), "Dec 7, 2026")


class RepoStateTest(unittest.TestCase):
    def test_committed_dates_match_the_files(self):
        problems = chart_dates.check(ROOT)
        self.assertEqual(problems[:5], [], "run python3 scripts/chart_dates.py update and commit static/sheets/updated.json")

    def test_every_catalog_chart_with_an_image_has_a_date(self):
        rec = chart_dates.load(ROOT)
        with open(os.path.join(ROOT, "static/sheets/catalog.json"), encoding="utf-8") as f:
            tabs = json.load(f)["tabs"]
        missing = []
        for t in tabs:
            for n in {c.get("n", 1) for c in (t.get("chartList") or [{"n": 1}])}:
                png = os.path.join(ROOT, "static/sheets/full", t["book"], "%d%s.png" % (t["gid"], "" if n == 1 else "_%d" % n))
                if os.path.exists(png) and "%s/%d/%d" % (t["book"], t["gid"], n) not in rec:
                    missing.append("%s/%s/%s" % (t["book"], t["gid"], n))
        self.assertEqual(missing, [])

    def test_dates_are_iso_days_and_not_in_the_future(self):
        today = chart_dates._today()
        for key, e in chart_dates.load(ROOT).items():
            self.assertRegex(e["u"], r"^\d{4}-\d{2}-\d{2}$", key)
            self.assertLessEqual(e["u"], today, key)

    def test_page_reads_updated_json_for_both_views(self):
        with open(os.path.join(ROOT, "static/index.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertIn("sheets/updated.json", html)
        self.assertIn("chartUpdated(hit.tab.book,hit.tab.gid,hit.ch.n)", html)  # Charts of the day card
        self.assertIn("chartUpdated(t.book,t.gid,ch.n", html)  # Sheets list
        self.assertIn("chartUpdated(h.tab.book,h.tab.gid,h.ch.n", html)  # Sheets favorites

    def test_import_scripts_refresh_the_dates(self):
        for name in ("import_full_pngs", "sheets_data", "sheets_thumbs", "cotd_build", "retire_chart"):
            with open(os.path.join(ROOT, "scripts", name + ".py"), encoding="utf-8") as f:
                self.assertIn("chart_dates.refresh(", f.read(), name)


if __name__ == "__main__":
    unittest.main()
