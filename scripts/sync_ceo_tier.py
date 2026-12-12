#!/usr/bin/env python3
"""Chartmaker sync for the "Founder-CEO Tier List" card (Steve's tall Python render).

There is no Google Sheet tab behind this card. Chartmaker lists it as a
sheetless, pinned, style-locked bot3 row (gid 9000000004) and serves the tall
card PNG, copied byte-for-byte from the fixed path
/workspace/ceo_tier/ceo_tier_card_tall_2026-12-12.png, which Steve edits when
Mark asks for a change. A monthly check syncs later edits. Use the tall file,
never the wide ceo_tier_card_2026-12-12.png (3200x1998).

The decision is made on bytes only: if the source PNG is byte-identical to
origin/main's library PNG, the script exits 0 silently with no commit.

  python3 sync_ceo_tier.py
  python3 sync_ceo_tier.py --dry-run
  python3 sync_ceo_tier.py --no-deploy-check

Steps:
  1. Read the source PNG.
  2. Refuse a missing, non-PNG, tiny, blank/near-blank, or non-tall image.
  3. git fetch, then compare with origin/main's library PNG. If the bytes are
     identical, exit 0 silently with no commit.
  4. Otherwise make a fresh detached worktree off origin/main, copy the PNG
     byte-for-byte to static/sheets/full/bot3/9000000004.png, rebuild only that
     row's thumbnail, make sure the catalog row is pinned and sheetless with
     its thumb, credits, and notes, run scripts/chart_dates.py update (the
     "Updated" date), run scripts/check_retired.py and
     tests/test_founder_ceo_tier_list.py, commit
     "Founder-CEO Tier List card refresh YYYY-MM-DD", rebase onto origin/main,
     and push fast-forward to main (never force; retries if main moved).
  5. Run scripts/check_deploy.py --expect-sha <sha> and confirm the live PNG is
     byte-identical. Record the source mtime only after that succeeds.

The last successful sync is recorded outside the repo at
/workspace/ceo_tier_chartmaker_sync/state.json (informational only). Never prints secrets and never
touches /workspace/chartmaker's own checkout except for git fetch and
worktree add/remove. Never touches static/sheets/full/bot3/9000000004.SOURCES.md.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

CLONE = "/workspace/chartmaker"  # only for git fetch + worktree add/remove
SOURCE = "/workspace/ceo_tier/ceo_tier_card_tall_2026-12-12.png"
STATE_DIR = "/workspace/ceo_tier_chartmaker_sync"
STATE = os.path.join(STATE_DIR, "state.json")
BOOK = "bot3"
SHEETLESS = True
GID = 9000000004
TAB = "Founder-CEO Tier List"
FULL_REL = "static/sheets/full/%s/%d.png" % (BOOK, GID)
THUMB_REL = "static/sheets/thumbs/%s/%d.jpg" % (BOOK, GID)
CATALOG_REL = "static/sheets/catalog.json"
UPDATED_REL = "static/sheets/updated.json"
LIVE_ORIGIN = "https://chartmaker-8pwa.onrender.com"
LIVE_PATH = "sheets/full/%s/%d.png" % (BOOK, GID)
SERVICE_ID = "srv-db7dsenavr4c73fsb6mg"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MIN_BYTES = 20_000
MIN_SIDE = 600
GIT_ID = ["-c", "user.name=Grok Bot", "-c", "user.email=marksgrokbot@gmail.com"]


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
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(st, mtime_ns, digest, commit):
    os.makedirs(STATE_DIR, exist_ok=True)
    st = dict(st)
    st.update({
        "source": SOURCE,
        "mtime_ns": int(mtime_ns),
        "mtime_et": datetime.datetime.fromtimestamp(mtime_ns / 1e9).isoformat(timespec="seconds"),
        "sha256": digest,
        "commit": commit,
        "synced_at": datetime.datetime.now().isoformat(timespec="seconds"),
    })
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1)
    os.replace(tmp, STATE)


def validate_png(data):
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
            g = im.convert("L")
            stat = ImageStat.Stat(g)
            sd = stat.stddev[0]
            colors = len(im.convert("RGB").getcolors(w * h) or [None] * 999)
    except Exception as e:  # unreadable image
        return "unreadable PNG (%s)" % e
    if w < MIN_SIDE or h < MIN_SIDE:
        return "too small (%dx%d)" % (w, h)
    if h <= w:
        return "not a tall card (%dx%d); expected the tall layout, not the wide one" % (w, h)
    if sd < 5 or colors < 12:
        return "blank or near-blank (stddev %.1f, %d colors)" % (sd, colors)
    return None


def origin_png():
    r = subprocess.run(["git", "show", "origin/main:" + FULL_REL], cwd=CLONE, stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL)
    return r.stdout if r.returncode == 0 else b""


def rebuild_thumb(wt):
    sys.path.insert(0, os.path.join(wt, "scripts"))
    import sheets_thumbs  # noqa: E402
    sheets_thumbs.compress(os.path.join(wt, FULL_REL), os.path.join(wt, THUMB_REL))


def ensure_catalog_row(wt):
    path = os.path.join(wt, CATALOG_REL)
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    cat = json.loads(raw)
    rows = [t for t in cat.get("tabs", []) if t.get("book") == BOOK and int(t.get("gid", -1)) == GID]
    if len(rows) != 1:
        raise SystemExit("catalog has %d rows for %s/%d; fix by hand" % (len(rows), BOOK, GID))
    row = rows[0]
    want_thumb = THUMB_REL[len("static/"):]
    sheetless_ok = bool(row.get("sheetless")) == SHEETLESS
    if row.get("pin") is True and row.get("thumb") == want_thumb and sheetless_ok \
            and not row.get("tableOnly"):
        return
    row["pin"] = True
    row["thumb"] = want_thumb
    if SHEETLESS:
        row["sheetless"] = True
    else:
        row.pop("sheetless", None)
    row.pop("tableOnly", None)
    out = json.dumps(cat, indent=1, ensure_ascii=False)
    if raw.endswith("\n"):
        out += "\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(out)
    log("catalog row for %s re-pinned" % TAB)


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


def verify_live(wt, expect):
    sys.path.insert(0, os.path.join(wt, "scripts"))
    import check_deploy as cd  # noqa: E402
    password = os.environ.get("CHARTMAKER_APP_PASSWORD") or ""
    if not password:
        raise SystemExit("CHARTMAKER_APP_PASSWORD is not set; cannot verify the live PNG")
    cookie = cd.login(LIVE_ORIGIN, password, cd.urllib_request)
    res = cd.urllib_request("GET", LIVE_ORIGIN + "/" + LIVE_PATH, {"Cookie": cookie}, None, 60)
    if res.status != 200 or res.body != expect:
        raise SystemExit("live %s is not byte-identical to the commit (HTTP %s)" % (LIVE_PATH, res.status))
    log("live %s matches the commit (%d bytes)" % (LIVE_PATH, len(expect)))


def main():
    ap = argparse.ArgumentParser(description="Sync the Founder-CEO Tier List tall card PNG into Chartmaker.")
    ap.add_argument("--source", default=SOURCE)
    ap.add_argument("--dry-run", action="store_true", help="report what would change; no commit, no state write")
    ap.add_argument("--no-deploy-check", action="store_true")
    ap.add_argument("--keep-worktree", action="store_true")
    a = ap.parse_args()

    if not os.path.isfile(a.source):
        raise SystemExit("source PNG missing: %s" % a.source)
    st0 = os.stat(a.source)
    mtime_ns = st0.st_mtime_ns
    with open(a.source, "rb") as f:
        new = f.read()
    state = load_state()

    why = validate_png(new)
    if why:
        raise SystemExit("refusing to publish %s: %s" % (a.source, why))

    run(["git", "fetch", "-q", "origin", "main"], cwd=CLONE)
    old = origin_png()
    digest = sha256(new)
    if new == old:
        # Unchanged: exit 0 silently.
        return 0
    log("changed: %s -> %s" % (sha256(old)[:12] if old else "(none)", digest[:12]))
    if a.dry_run:
        log("dry-run: would commit a Founder-CEO Tier List card refresh (no push)")
        return 0

    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    wt = "/workspace/cm_ceo_tier_sync_%s" % stamp
    run(["git", "worktree", "add", "-q", "--detach", wt, "origin/main"], cwd=CLONE)
    try:
        os.makedirs(os.path.dirname(os.path.join(wt, FULL_REL)), exist_ok=True)
        with open(os.path.join(wt, FULL_REL), "wb") as f:
            f.write(new)
        rebuild_thumb(wt)
        ensure_catalog_row(wt)
        run([sys.executable, "scripts/chart_dates.py", "update"], cwd=wt)
        run([sys.executable, "scripts/check_retired.py"], cwd=wt)
        if os.path.isfile(os.path.join(wt, "tests/test_founder_ceo_tier_list.py")):
            run([sys.executable, "-m", "unittest", "tests.test_founder_ceo_tier_list"], cwd=wt)
        run(["git", "add", "--", FULL_REL, THUMB_REL, CATALOG_REL, UPDATED_REL], cwd=wt)
        if run(["git", "diff", "--cached", "--quiet"], cwd=wt, check=False).returncode == 0:
            log("nothing to commit")
            return 0
        msg = "Founder-CEO Tier List card refresh %s" % datetime.date.today().isoformat()
        run(["git"] + GIT_ID + ["commit", "-q", "-m", msg], cwd=wt)
        push_ff(wt)
        sha = run(["git", "rev-parse", "HEAD"], cwd=wt, capture=True).stdout.strip()
        log("pushed %s" % sha)
        if not a.no_deploy_check:
            run([sys.executable, "scripts/check_deploy.py", "--expect-sha", sha, "--timeout", "1200",
                 "--service-id", SERVICE_ID], cwd=wt)
            verify_live(wt, new)
        if os.path.abspath(a.source) == os.path.abspath(SOURCE):
            save_state(state, mtime_ns, digest, sha)
        log("done: %s" % sha)
        return 0
    finally:
        if not a.keep_worktree:
            run(["git", "worktree", "remove", "--force", wt], cwd=CLONE, check=False)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit as e:
        if isinstance(e.code, str):
            sys.stderr.write("Founder-CEO Tier List Chartmaker sync FAILED: %s\n" % e.code)
            sys.exit(1)
        raise
    except subprocess.CalledProcessError as e:
        sys.stderr.write("Founder-CEO Tier List Chartmaker sync FAILED: command failed: %s\n" % e)
        sys.exit(1)
    except Exception as e:  # noqa: BLE001
        sys.stderr.write("Founder-CEO Tier List Chartmaker sync FAILED: %s: %s\n" % (type(e).__name__, e))
        sys.exit(1)
