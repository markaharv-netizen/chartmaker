#!/usr/bin/env python3
"""Weekly Chartmaker sync for Steve's four weekly candlestick charts.

There is no Google Sheet tab behind these charts. Chartmaker lists each as a
sheetless, pinned, style-locked bot3 row and serves Steve's static Python PNG
(black background, 12 weekly candles, native 16:9 landscape 2400x1350),
copied byte-for-byte from fixed paths in /workspace/btc_weekly_candles/,
which Steve's routine "BTC weekly candlestick chart" overwrites in place every
Sunday around 8:15-8:35 PM ET:

  bot3 9000000013  Bitcoin Weekly Candles  btc_weekly_candles.png   (Coinbase BTC-USD)
  bot3 9000000014  MSTR Weekly Candles     mstr_weekly_candles.png  (Yahoo Finance)
  bot3 9000000015  SPCX Weekly Candles     spcx_weekly_candles.png  (Yahoo Finance)
  bot3 9000000016  TSLA Weekly Candles     tsla_weekly_candles.png  (Yahoo Finance)

Also covered since 2026-12-13 (key "robotaxi_miles"):

  bot3 9000000010  Tesla Robotaxi miles driven autonomously
                   /workspace/robotaxi_miles/robotaxi_miles.png (2240x1344),
                   previously Steve's external render. The canonical data is now
                   data/charts/bot3/9000000010.csv. This sync merges new readings
                   from the adjacent external data.csv and renders with
                   native_charts/tesla_robotaxi_miles.py; it never copies the
                   external PNG.

Run it Sunday evening, after about 9 PM ET:

  python3 scripts/sync_weekly_candles.py
  python3 scripts/sync_weekly_candles.py --dry-run
  python3 scripts/sync_weekly_candles.py --only btc --only tsla
  python3 scripts/sync_weekly_candles.py --force        # ignore the recorded state
  python3 scripts/sync_weekly_candles.py --no-deploy-check

Steps:
  1. For each chart, read the source PNG. If its sha256 or mtime equals the
     value recorded (per image) at the last successful sync and origin/main
     still has those bytes, skip it. If the bytes match origin/main, skip it.
  2. Refuse (and fail the run, publishing nothing) a missing, non-PNG, tiny,
     blank/near-blank image, or one that is not about 2400x1350 / 16:9 landscape.
  3. If no chart changed, exit 0 with no commit.
  4. Otherwise one fresh detached worktree off origin/main: copy each changed
     PNG byte-for-byte, rebuild its thumbnail, make sure each catalog row is
     pinned and sheetless, run scripts/chart_dates.py update,
     scripts/check_retired.py and tests/test_weekly_candles.py, make ONE commit
     "Weekly candles chart refresh YYYY-MM-DD (...)", rebase onto origin/main
     and push fast-forward to main (never force).
  5. ONE scripts/check_deploy.py --expect-sha <sha>, then confirm each changed
     live PNG is byte-identical. Record per-image state only after that.

State lives outside the repo at
/workspace/btc_weekly_candles_chartmaker_sync/state.json (keyed by chart id).
Never prints secrets, never touches /workspace/chartmaker's own checkout
except for git fetch and worktree add/remove, and never writes anything in
/workspace/btc_weekly_candles/.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import json
import os
import subprocess
import sys
import time
import tempfile
from pathlib import Path

CLONE = "/workspace/chartmaker"  # only for git fetch + worktree add/remove
SRC_DIR = "/workspace/btc_weekly_candles"
STATE_DIR = "/workspace/btc_weekly_candles_chartmaker_sync"
STATE = os.path.join(STATE_DIR, "state.json")
BOOK = "bot3"
SHEETLESS = True
ROBOTAXI_SRC = "/workspace/robotaxi_miles/robotaxi_miles.png"
CHARTS = [
    {"key": "btc", "gid": 9000000013, "title": "Bitcoin Weekly Candles",
     "source": os.path.join(SRC_DIR, "btc_weekly_candles.png")},
    {"key": "mstr", "gid": 9000000014, "title": "MSTR Weekly Candles",
     "source": os.path.join(SRC_DIR, "mstr_weekly_candles.png")},
    {"key": "spcx", "gid": 9000000015, "title": "SPCX Weekly Candles",
     "source": os.path.join(SRC_DIR, "spcx_weekly_candles.png")},
    {"key": "tsla", "gid": 9000000016, "title": "TSLA Weekly Candles",
     "source": os.path.join(SRC_DIR, "tsla_weekly_candles.png")},
    {"key": "robotaxi_miles", "gid": 9000000010,
     "title": "Tesla Robotaxi miles driven autonomously",
     "source": ROBOTAXI_SRC, "size": (2240, 1344)},
]
CATALOG_REL = "static/sheets/catalog.json"
UPDATED_REL = "static/sheets/updated.json"
LIVE_ORIGIN = "https://chartmaker-8pwa.onrender.com"
SERVICE_ID = "srv-db7dsenavr4c73fsb6mg"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MIN_BYTES = 20_000
MIN_SIDE = 600
EXPECT_W, EXPECT_H = 2400, 1350
SIZE_TOL = 0.05
ASPECT = 16.0 / 9.0
ASPECT_TOL = 0.02
GIT_ID = ["-c", "user.name=Grok Bot", "-c", "user.email=marksgrokbot@gmail.com"]


# Mark, 2026-12-30: "if the source is yahoo finance please drop it". Steve's
# MSTR/SPCX/TSLA candle renders print "Source: Yahoo Finance" at the bottom
# right of the legend row (black background). Blank that spot on sync so the
# weekly refresh cannot bring the Yahoo footer back. The BTC chart cites
# Coinbase and is left alone.
YAHOO_FOOTER_KEYS = {"mstr", "spcx", "tsla"}


def drop_yahoo_footer(data):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return data
    with Image.open(io.BytesIO(data)) as im:
        im.load()
        w, h = im.size
        mode = im.mode
        rgb = im.convert("RGB")
    # Scale the box with the image (designed at 2400x1350).
    sx, sy = w / 2400.0, h / 1350.0
    box = [int(1960 * sx), int(1195 * sy), w - 1, int(1300 * sy)]
    region = rgb.crop(tuple(box))
    colors = region.getcolors(region.size[0] * region.size[1]) or []
    if not colors:
        return data
    bg = max(colors)[1]
    if sum(bg) > 60:
        return data  # not the black candle style; leave untouched
    ImageDraw.Draw(rgb).rectangle(box, fill=bg)
    if mode != "RGB":
        rgb = rgb.convert(mode)
    buf = io.BytesIO()
    rgb.save(buf, format="PNG")
    return buf.getvalue()


def full_rel(gid):
    return "static/sheets/full/%s/%d.png" % (BOOK, gid)


def thumb_rel(gid):
    return "static/sheets/thumbs/%s/%d.jpg" % (BOOK, gid)


def log(msg):
    print(msg, flush=True)


def run(cmd, cwd=None, check=True, capture=False):
    kw = {"cwd": cwd, "check": check}
    if capture:
        kw.update(stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return subprocess.run(cmd, **kw)


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            st = json.load(f)
        return st if isinstance(st, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(st):
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1)
    os.replace(tmp, STATE)


def record(st, c, mtime_ns, digest, commit):
    st.setdefault("charts", {})[c["key"]] = {
        "gid": c["gid"], "source": c["source"], "mtime_ns": int(mtime_ns),
        "mtime_et": datetime.datetime.fromtimestamp(mtime_ns / 1e9).isoformat(timespec="seconds"),
        "sha256": digest, "commit": commit,
        "synced_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }


def validate_png(data, expect=None):
    """Return None when the image looks usable, else a reason string."""
    if not data.startswith(PNG_MAGIC):
        return "not a PNG"
    if len(data) < MIN_BYTES:
        return "only %d bytes" % len(data)
    try:
        from PIL import Image, ImageStat
    except ImportError:
        return None
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            w, h = im.size
            sd = ImageStat.Stat(im.convert("L")).stddev[0]
            colors = len(im.convert("RGB").getcolors(w * h) or [None] * 999)
    except Exception as e:  # unreadable image
        return "unreadable PNG (%s)" % e
    if w < MIN_SIDE or h < MIN_SIDE:
        return "too small (%dx%d)" % (w, h)
    if sd < 5 or colors < 12:
        return "blank or near-blank (stddev %.1f, %d colors)" % (sd, colors)
    if expect:
        ew, eh = expect
        if abs(w - ew) > SIZE_TOL * ew or abs(h - eh) > SIZE_TOL * eh:
            return "wrong size (%dx%d); expected about %dx%d" % (w, h, ew, eh)
        return None
    near_size = abs(w - EXPECT_W) <= SIZE_TOL * EXPECT_W and abs(h - EXPECT_H) <= SIZE_TOL * EXPECT_H
    ratio = w / float(h)
    near_169 = w > h and abs(ratio - ASPECT) <= ASPECT_TOL * ASPECT
    if not (near_size or near_169):
        return ("wrong size (%dx%d, ratio %.3f); expected about %dx%d or 16:9 landscape"
                % (w, h, ratio, EXPECT_W, EXPECT_H))
    return None


def origin_png(gid):
    r = subprocess.run(["git", "show", "origin/main:" + full_rel(gid)], cwd=CLONE,
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return r.stdout if r.returncode == 0 else b""


def ensure_catalog_rows(wt, charts):
    path = os.path.join(wt, CATALOG_REL)
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    cat = json.loads(raw)
    changed = False
    for c in charts:
        rows = [t for t in cat.get("tabs", []) if t.get("book") == BOOK and int(t.get("gid", -1)) == c["gid"]]
        if len(rows) != 1:
            raise SystemExit("catalog has %d rows for %s/%d; fix by hand" % (len(rows), BOOK, c["gid"]))
        row = rows[0]
        want = thumb_rel(c["gid"])[len("static/"):]
        if row.get("pin") is True and row.get("thumb") == want and row.get("sheetless") and not row.get("tableOnly"):
            continue
        row.update({"pin": True, "thumb": want, "sheetless": True})
        row.pop("tableOnly", None)
        changed = True
        log("catalog row for %s re-pinned" % c["title"])
    if changed:
        out = json.dumps(cat, indent=1, ensure_ascii=False)
        if raw.endswith("\n"):
            out += "\n"
        with open(path, "w", encoding="utf-8") as f:
            f.write(out)


def update_pin_test(wt, c, data, thumb_path):
    """Update the pinned PNG sha256/size and thumbnail size in the chart's test."""
    import re
    path = os.path.join(wt, c["pin_test"])
    with open(path, encoding="utf-8") as f:
        s = f.read()
    subs = [
        (r'^(PNG_SHA256 = ")[0-9a-f]{64}(")', r"\g<1>%s\g<2>" % sha256(data)),
        (r'^(PNG_SIZE = )\d+', r"\g<1>%d" % len(data)),
        (r'^(THUMB_SIZE = )\d+', r"\g<1>%d" % os.path.getsize(thumb_path)),
    ]
    for pat, repl in subs:
        s, n = re.subn(pat, repl, s, count=1, flags=re.M)
        if n != 1:
            raise SystemExit("could not update %s in %s; fix by hand" % (pat, c["pin_test"]))
    with open(path, "w", encoding="utf-8") as f:
        f.write(s)


def push_ff(wt, tries=4):
    for i in range(tries):
        run(["git", "fetch", "-q", "origin", "main"], cwd=wt)
        run(["git", "rebase", "-q", "origin/main"], cwd=wt)
        r = run(["git", "push", "-q", "origin", "HEAD:main"], cwd=wt, check=False, capture=True)
        if r.returncode == 0:
            return
        log("push rejected (attempt %d); rebasing onto origin/main" % (i + 1))
        time.sleep(3)
    raise SystemExit("could not push fast-forward to main after %d tries" % tries)


def verify_live(wt, items):
    sys.path.insert(0, os.path.join(wt, "scripts"))
    import check_deploy as cd  # noqa: E402
    password = os.environ.get("CHARTMAKER_APP_PASSWORD") or ""
    if not password:
        raise SystemExit("CHARTMAKER_APP_PASSWORD is not set; cannot verify the live PNGs")
    cookie = cd.login(LIVE_ORIGIN, password, cd.urllib_request)
    for c, data in items:
        live = full_rel(c["gid"])[len("static/"):]
        res = cd.urllib_request("GET", LIVE_ORIGIN + "/" + live, {"Cookie": cookie}, None, 60)
        if res.status != 200 or res.body != data:
            raise SystemExit("live %s is not byte-identical to the commit (HTTP %s)" % (live, res.status))
        log("live %s matches the commit (%d bytes)" % (live, len(data)))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Sync Steve's weekly candlestick and Tesla Robotaxi miles chart PNGs into Chartmaker.")
    ap.add_argument("--only", action="append", choices=[c["key"] for c in CHARTS],
                    help="limit to these charts (repeatable)")
    ap.add_argument("--dry-run", action="store_true", help="report what would change; no commit, no state write")
    ap.add_argument("--force", action="store_true", help="ignore the recorded state")
    ap.add_argument("--no-deploy-check", action="store_true")
    ap.add_argument("--keep-worktree", action="store_true")
    a = ap.parse_args(argv)
    charts = [c for c in CHARTS if not a.only or c["key"] in a.only]

    state = load_state()
    rec = state.get("charts", {})
    run(["git", "fetch", "-q", "origin", "main"], cwd=CLONE)
    todo, state_dirty = [], False
    for c in charts:
        if c["key"] == "robotaxi_miles":
            sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            from native_charts import tesla_robotaxi_miles as robotaxi
            external_csv = os.path.join(os.path.dirname(c["source"]), "data.csv")
            if not os.path.isfile(external_csv):
                log("unchanged: Tesla Robotaxi miles; no external CSV, native repo data retained")
                continue
            published = run(["git", "show", "origin/main:data/charts/bot3/9000000010.csv"],
                            cwd=CLONE, capture=True, check=False)
            if published.returncode != 0:
                raise SystemExit("native Robotaxi CSV missing from origin/main")
            with tempfile.TemporaryDirectory(prefix="robotaxi-sync-") as tmp:
                cp = os.path.join(tmp, "data", "charts", "bot3", "9000000010.csv")
                os.makedirs(os.path.dirname(cp))
                with open(cp, "w", encoding="utf-8", newline="") as f:
                    f.write(published.stdout)
                _, additions = robotaxi.merge_external(tmp, external_csv)
            if not additions:
                log("unchanged: Tesla Robotaxi miles; no new CSV readings")
                continue
            log("changed: Tesla Robotaxi miles; %d new CSV reading(s)" % len(additions))
            todo.append((c, None, os.stat(external_csv).st_mtime_ns, sha256(Path(external_csv).read_bytes())))
            continue
        if not os.path.isfile(c["source"]):
            raise SystemExit("source PNG missing: %s" % c["source"])
        mtime_ns = os.stat(c["source"]).st_mtime_ns
        with open(c["source"], "rb") as f:
            data = f.read()
        if c["key"] in YAHOO_FOOTER_KEYS:
            data = drop_yahoo_footer(data)
        digest = sha256(data)
        old = origin_png(c["gid"])
        r0 = rec.get(c["key"], {})
        if not a.force and r0.get("sha256") and (r0.get("sha256") == digest or r0.get("mtime_ns") == mtime_ns) \
                and old == data:
            log("unchanged: %s (%s); no commit" % (c["title"], digest[:12]))
            if r0.get("mtime_ns") != mtime_ns and not a.dry_run:
                record(state, c, mtime_ns, digest, r0.get("commit")); state_dirty = True
            continue
        why = validate_png(data, c.get("size"))
        if why:
            raise SystemExit("refusing to publish %s: %s" % (c["source"], why))
        if data == old:
            log("unchanged: %s has the same bytes as origin/main (%s); no commit" % (c["title"], digest[:12]))
            if not a.dry_run:
                head = run(["git", "rev-parse", "origin/main"], cwd=CLONE, capture=True).stdout.strip()
                record(state, c, mtime_ns, digest, r0.get("commit") or head); state_dirty = True
            continue
        log("changed: %s %s -> %s" % (c["title"], sha256(old)[:12] if old else "(none)", digest[:12]))
        todo.append((c, data, mtime_ns, digest))
    if state_dirty:
        save_state(state)
    if not todo:
        return 0
    if a.dry_run:
        log("dry-run: would commit %d weekly candles chart(s) (no push)" % len(todo))
        return 0

    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    wt = "/workspace/cm_weekly_candles_sync_%s" % stamp
    run(["git", "worktree", "add", "-q", "--detach", wt, "origin/main"], cwd=CLONE)
    try:
        sys.path.insert(0, os.path.join(wt, "scripts"))
        import sheets_thumbs  # noqa: E402
        paths = [CATALOG_REL, UPDATED_REL]
        for i, (c, data, mtime_ns, digest) in enumerate(todo):
            fp = os.path.join(wt, full_rel(c["gid"]))
            if c["key"] == "robotaxi_miles":
                external_csv = os.path.join(os.path.dirname(c["source"]), "data.csv")
                render_code = (
                    "import sys; "
                    "from native_charts import tesla_robotaxi_miles as r; "
                    "r.append_external(sys.argv[1], sys.argv[2]); "
                    "r.run(sys.argv[1]); "
                    "from native_charts import rendered_titles; rendered_titles.flush()"
                )
                run([sys.executable, "-c", render_code, wt, external_csv], cwd=wt)
                with open(fp, "rb") as f:
                    data = f.read()
                todo[i] = (c, data, mtime_ns, digest)
                paths += [
                    "data/charts/bot3/9000000010.csv", "static/sheets/data/bot3/9000000010.json",
                    "static/sheets/data/index.json", full_rel(c["gid"]), thumb_rel(c["gid"]),
                ]
                continue
            os.makedirs(os.path.dirname(fp), exist_ok=True)
            with open(fp, "wb") as f:
                f.write(data)
            sheets_thumbs.compress(fp, os.path.join(wt, thumb_rel(c["gid"])))
            paths += [full_rel(c["gid"]), thumb_rel(c["gid"])]
            if c.get("pin_test"):
                update_pin_test(wt, c, data, os.path.join(wt, thumb_rel(c["gid"])))
                paths.append(c["pin_test"])
        ensure_catalog_rows(wt, [t[0] for t in todo])
        run([sys.executable, "scripts/chart_dates.py", "update"], cwd=wt)
        run([sys.executable, "scripts/check_retired.py"], cwd=wt)
        if os.path.isfile(os.path.join(wt, "tests/test_weekly_candles.py")):
            run([sys.executable, "-m", "unittest", "tests.test_weekly_candles"], cwd=wt)
        if any(t[0].get("pin_test") for t in todo) and os.path.isfile(
                os.path.join(wt, "tests/test_tesla_robotaxi_miles.py")):
            run([sys.executable, "-m", "unittest", "tests.test_tesla_robotaxi_miles"], cwd=wt)
        run(["git", "add", "--"] + paths, cwd=wt)
        if run(["git", "diff", "--cached", "--quiet"], cwd=wt, check=False).returncode == 0:
            log("nothing to commit")
            return 0
        keys = [t[0]["key"] for t in todo]
        label = ", ".join(k.upper() for k in keys)
        if keys == ["robotaxi_miles"]:
            msg = "Tesla Robotaxi miles chart refresh %s" % datetime.date.today().isoformat()
        elif "robotaxi_miles" in keys:
            msg = "Weekly candles and Tesla Robotaxi miles chart refresh %s (%s)" % (
                datetime.date.today().isoformat(), label)
        else:
            msg = "Weekly candles chart refresh %s (%s)" % (datetime.date.today().isoformat(), label)
        run(["git"] + GIT_ID + ["commit", "-q", "-m", msg], cwd=wt)
        push_ff(wt)
        sha = run(["git", "rev-parse", "HEAD"], cwd=wt, capture=True).stdout.strip()
        log("pushed %s" % sha)
        if not a.no_deploy_check:
            run([sys.executable, "scripts/check_deploy.py", "--expect-sha", sha, "--timeout", "1200",
                 "--service-id", SERVICE_ID], cwd=wt)
            verify_live(wt, [(t[0], t[1]) for t in todo])
        for c, _, mtime_ns, digest in todo:
            record(state, c, mtime_ns, digest, sha)
        save_state(state)
        log("done: %s" % sha)
        return 0
    finally:
        if not a.keep_worktree:
            run(["git", "worktree", "remove", "--force", wt], cwd=CLONE, check=False)


def cli(argv=None):
    try:
        sys.exit(main(argv))
    except SystemExit as e:
        if isinstance(e.code, str):
            sys.stderr.write("Weekly candles Chartmaker sync FAILED: %s\n" % e.code)
            sys.exit(1)
        raise
    except subprocess.CalledProcessError as e:
        sys.stderr.write("Weekly candles Chartmaker sync FAILED: command failed: %s\n" % e)
        sys.exit(1)
    except Exception as e:  # noqa: BLE001
        sys.stderr.write("Weekly candles Chartmaker sync FAILED: %s: %s\n" % (type(e).__name__, e))
        sys.exit(1)


if __name__ == "__main__":
    cli()
