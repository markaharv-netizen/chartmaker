"""Bangers builder: morning edition, 1 PM picks swap, no-repeat window, pick validation."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "bangers_build.py")


def run(repo, *args):
    return subprocess.run([sys.executable, SCRIPT, "--repo", repo, *args], capture_output=True, text=True)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class BangersBuildTest(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="bangers-test-")
        root = os.path.join(self.repo, "static", "bangers", "img")
        os.makedirs(root)
        posts = []
        for i in range(1, 61):
            pid = str(1000 + i)
            with open(os.path.join(root, pid + ".webp"), "wb") as f:
                f.write(b"RIFF")
            posts.append({"rank": i, "id": pid, "date": "2025-01-%02d" % (i % 28 + 1), "impressions": 100000 - i,
                          "likes": i, "text": "post %d <b>&</b>" % i, "url": "https://x.com/thepowerfulHRV/status/" + pid,
                          "image": "bangers/img/%s.webp" % pid, "width": 1132, "height": 600,
                          "filename": "%04d_2025-01-01_%d_%s.png" % (i, 100000 - i, pid)})
        with open(os.path.join(self.repo, "static", "bangers", "manifest.json"), "w") as f:
            json.dump({"posts": posts}, f)
        self.posts = posts

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def picks(self, ranks, name="picks.json"):
        path = os.path.join(self.repo, name)
        with open(path, "w") as f:
            json.dump([{"rank": r, "description": "desc %d" % r, "reason": "reason %d" % r} for r in ranks], f)
        return path

    def day(self, date, name="cards.json"):
        return load(os.path.join(self.repo, "static", "bangers", date, name))

    def test_morning_then_1pm_swap_keeps_random(self):
        r = run(self.repo, "--date", "2026-03-10", "--picks", self.picks([1, 2, 3, 4, 5]))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        today = load(os.path.join(self.repo, "static", "bangers", "today.json"))
        self.assertEqual(len(today["picks"]), 5)
        self.assertEqual(len(today["items"]), 20)
        morning = self.day("2026-03-10")
        self.assertEqual(len(morning["items"]), 25)
        ids = [c["id"] for c in morning["items"]]
        self.assertEqual(len(set(ids)), 25)
        self.assertTrue(all(c["text"] for c in morning["items"]))
        morning_random = [c["id"] for c in morning["random"]]
        with open(os.path.join(self.repo, "static", "bangers", "2026-03-10", "cards.json"), "rb") as f:
            before = f.read()
        # morning rerun is deterministic
        r = run(self.repo, "--date", "2026-03-10", "--picks", self.picks([1, 2, 3, 4, 5]))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([c["id"] for c in self.day("2026-03-10")["random"]], morning_random)
        # 1 PM swap: five posts that were not shown this morning
        shown = {c["rank"] for c in morning["items"]}
        fresh = [r for r in range(1, 61) if r not in shown][:5]
        r = run(self.repo, "--date", "2026-03-10", "--picks", self.picks(fresh), "--edition", "1pm")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(os.path.join(self.repo, "static", "bangers", "2026-03-10", "cards.json"), "rb") as f:
            self.assertEqual(f.read(), before)
        pm = self.day("2026-03-10", "cards-1pm.json")
        self.assertEqual([c["rank"] for c in pm["picks"]], fresh)
        self.assertEqual([c["id"] for c in pm["random"]], morning_random)
        today = load(os.path.join(self.repo, "static", "bangers", "today.json"))
        self.assertEqual(today["edition"], "1pm")
        self.assertEqual([c["rank"] for c in today["picks"]], fresh)
        self.assertEqual(today["picks"][0]["description"], "desc %d" % fresh[0])

    def test_1pm_rejects_morning_cards(self):
        run(self.repo, "--date", "2026-03-10", "--picks", self.picks([1, 2, 3, 4, 5]))
        morning = self.day("2026-03-10")
        r = run(self.repo, "--date", "2026-03-10", "--picks", self.picks([1, 7, 8, 9, 10]), "--edition", "1pm")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("this morning", r.stderr + r.stdout)
        rnd = morning["random"][0]["rank"]
        r = run(self.repo, "--date", "2026-03-10", "--picks", self.picks([rnd, 7, 8, 9, 10]), "--edition", "1pm")
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.repo, "static", "bangers", "2026-03-10", "cards-1pm.json")))

    def test_three_day_no_repeat(self):
        r = run(self.repo, "--date", "2026-03-10", "--picks", self.picks([1, 2, 3, 4, 5]))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        shown = {c["rank"] for c in self.day("2026-03-10")["items"]}
        for d in ("2026-03-11", "2026-03-12", "2026-03-13"):
            r = run(self.repo, "--date", d)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertFalse(shown & {c["rank"] for c in self.day(d)["items"]}, d)
            shown |= {c["rank"] for c in self.day(d)["items"]}
        r = run(self.repo, "--date", "2026-03-13", "--picks", self.picks([1, 50, 51, 52, 53]))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("repeats a post shown on 2026-03-10", r.stdout + r.stderr)
        # day 4 later, the 2026-03-10 posts are eligible again
        r = run(self.repo, "--date", "2026-03-14", "--picks", self.picks([1, 2, 3, 4, 5]))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_pick_validation(self):
        bad = os.path.join(self.repo, "bad.json")
        with open(bad, "w") as f:
            json.dump([{"rank": 1, "description": "d", "reason": "r"}] * 4, f)
        r = run(self.repo, "--date", "2026-03-10", "--picks", bad)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("exactly 5", r.stdout + r.stderr)
        r = run(self.repo, "--date", "2026-03-10", "--picks", self.picks([1, 1, 2, 3, 4]))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("repeats pick 1", r.stdout + r.stderr)
        r = run(self.repo, "--date", "2026-03-10", "--picks", self.picks([999, 1, 2, 3, 4]))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unknown post", r.stdout + r.stderr)
        with open(bad, "w") as f:
            json.dump([{"rank": i, "description": "", "reason": "r"} for i in range(1, 6)], f)
        r = run(self.repo, "--date", "2026-03-10", "--picks", bad)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("description", r.stdout + r.stderr)
        # id, url, and filename identify a post too
        p = self.posts
        with open(bad, "w") as f:
            json.dump({"picks": [
                {"id": p[0]["id"], "description": "d", "reason": "r"},
                {"url": p[1]["url"], "description": "d", "reason": "r"},
                {"filename": p[2]["filename"], "description": "d", "reason": "r"},
                {"post": 4, "description": "d", "reason": "r"},
                {"rank": "5", "description": "d", "reason": "r"}]},
                f)
        r = run(self.repo, "--date", "2026-03-10", "--picks", bad)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([c["rank"] for c in self.day("2026-03-10")["picks"]], [1, 2, 3, 4, 5])

    def test_1pm_without_morning_fails(self):
        r = run(self.repo, "--date", "2026-03-10", "--picks", self.picks([1, 2, 3, 4, 5]), "--edition", "1pm")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no morning edition", r.stdout + r.stderr)


class BangersRepoTest(unittest.TestCase):
    def test_committed_library_and_edition(self):
        root = os.path.join(ROOT, "static", "bangers")
        manifest = load(os.path.join(root, "manifest.json"))
        posts = manifest["posts"]
        self.assertEqual(len(posts), manifest["count"])
        self.assertGreater(len(posts), 0)
        self.assertEqual(len({p["id"] for p in posts}), len(posts))
        self.assertEqual(len({p["rank"] for p in posts}), len(posts))
        self.assertEqual([p["rank"] for p in posts], list(range(1, len(posts) + 1)))
        for p in posts:
            for k in ("rank", "date", "impressions", "likes", "text", "url", "image"):
                self.assertIn(k, p)
            self.assertTrue(os.path.isfile(os.path.join(ROOT, "static", p["image"])), p["image"])
        today = load(os.path.join(root, "today.json"))
        self.assertEqual(len(today["picks"]), 5)
        self.assertEqual(len(today["items"]), 20)
        ids = [c["id"] for c in today["picks"] + today["items"]]
        self.assertEqual(len(set(ids)), 25)
        for c in today["picks"]:
            self.assertTrue(c["description"] and c["reason"])

    def test_tab_in_index(self):
        with open(os.path.join(ROOT, "static", "index.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertIn('id="mBangers"', html)
        self.assertIn("bangers:'bangers'", html)
        self.assertIn("function bangersEnter", html)
        start = html.find("// ---------- Bangers")
        body = html[start:html.find("// ---------- Sheets library", start)]
        self.assertIn("escHtml", body)
        self.assertIn('loading="lazy"', body)
        self.assertNotIn("favButton", body)


if __name__ == "__main__":
    unittest.main()
