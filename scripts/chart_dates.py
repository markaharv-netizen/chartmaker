#!/usr/bin/env python3
"""Per-chart "Updated" dates for the Sheets library and Charts of the day.

Writes static/sheets/updated.json. The browser reads it and prints
"Updated Dec 7, 2026" beside each chart. Render does not ship git history
at run time, so the dates are precomputed and committed.

What counts as an update: the image the card shows changed, not the deploy date and
not a commit that rewrote the same bytes. Each chart is dated from one source, the
first that exists:

  p  full PNG   static/sheets/full/<book>/<gid>[_n].png   (sha1 of the bytes)
  j  data       static/sheets/data/<book>/<gid>[_n].json  (sha1 of the JSON without
                its volatile "generated" stamp, which sheets_data.py rewrites on
                every run)
  t  thumbnail  static/sheets/thumbs/<book>/<gid>.jpg     (chart 1 only)

An entry is {"u": date shown, "s": source letter, "h": hash of that source}.
The PNG is the source whenever there is one, because that is the image on the
Charts of the day card and what View PNG and Download PNG hand out. The data
file only dates a chart that has no PNG. (A data file also changes whenever a
format or title tweak lands, so it would make a stale image look fresh.)

Keeping it fresh: `update` re-hashes every file. A source whose hash matches the
recorded one keeps its date. A source whose hash changed gets a new date:
  * today (America/New_York) when the file is new or edited in the working tree
    and not yet committed, which is the normal import-then-commit flow;
  * otherwise the date of the git commit that last changed that content, so a
    PNG committed straight to main by hand is still dated correctly later.
Dates are America/New_York calendar days. A first run with no updated.json is
the backfill from git history.

The import scripts (import_full_pngs.py, sheets_data.py, sheets_thumbs.py,
cotd_build.py) call update() when they finish, and the "Chart dates" GitHub
workflow runs it after every push to main as the safety net.

  python3 scripts/chart_dates.py update      # rewrite updated.json
  python3 scripts/chart_dates.py check       # exit 1 when updated.json is out of date
  python3 scripts/chart_dates.py stalest 10  # oldest charts by date
"""
import datetime, hashlib, json, os, re, subprocess, sys

try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo("America/New_York")
except Exception:  # pragma: no cover - tzdata missing
    ET = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_REL = "static/sheets/updated.json"
NOTE = ("When each chart's image last changed, by America/New_York day. Built by "
        "scripts/chart_dates.py. u is the date shown, s the source (p full PNG, j interactive "
        "data, t thumbnail) and h its content hash.")
FULL_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_-]{0,24})/(\d+)(?:_([2-9]|[1-9]\d))?\.png$")
DATA_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_-]{0,24})/(\d+)(?:_([2-9]|[1-9]\d))?\.json$")
THUMB_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_-]{0,24})/(\d+)\.jpg$")
DIRS = {"p": ("static/sheets/full", FULL_RE), "j": ("static/sheets/data", DATA_RE),
        "t": ("static/sheets/thumbs", THUMB_RE)}
NULL_SHA = "0" * 40


def _today():
    now = datetime.datetime.now(ET) if ET else datetime.datetime.now()
    return now.strftime("%Y-%m-%d")


def _et_day(iso):
    dt = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    if ET:
        dt = dt.astimezone(ET)
    return dt.strftime("%Y-%m-%d")


def hash_bytes(kind, raw):
    if kind == "j":
        try:
            doc = json.loads(raw.decode("utf-8"))
            if isinstance(doc, dict):
                doc.pop("generated", None)
            raw = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        except ValueError:
            pass
    return hashlib.sha1(raw).hexdigest()[:12]


def scan(repo):
    """{key: {kind: relpath}} for every chart file on disk. key is book/gid/n."""
    found = {}
    for kind, (rel, rx) in DIRS.items():
        base = os.path.join(repo, rel)
        for book in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            bdir = os.path.join(base, book)
            if not os.path.isdir(bdir):
                continue
            for name in sorted(os.listdir(bdir)):
                m = rx.match(book + "/" + name)
                if not m:
                    continue
                # This tab's thumbnail now comes from chart 2; chart 1 was removed.
                if kind == "t" and book == "bot3" and name == "729377719.jpg":
                    continue
                n = int(m.group(3) or 1) if kind != "t" else 1
                key = "%s/%d/%d" % (m.group(1), int(m.group(2)), n)
                found.setdefault(key, {})[kind] = rel + "/" + book + "/" + name
    return found


class Git:
    """Lazy git history for the chart folders, newest commit first."""

    def __init__(self, repo):
        self.repo = repo
        self._hist = None
        self._cat = None
        self._head_blob = {}

    def _run(self, *args):
        return subprocess.run(["git", "-C", self.repo] + list(args), capture_output=True, check=True).stdout

    def available(self):
        try:
            return self._run("rev-parse", "--is-inside-work-tree").strip() == b"true"
        except Exception:
            return False

    def history(self):
        if self._hist is not None:
            return self._hist
        hist = {}
        try:
            out = self._run("log", "--no-renames", "--raw", "--no-abbrev", "--format=C %H %cI", "--",
                            *[d for d, _ in DIRS.values()]).decode("utf-8", "replace")
        except Exception:
            out = ""
        day = None
        for line in out.splitlines():
            if line.startswith("C "):
                _, sha, iso = line.split(" ", 2)
                day = (sha, _et_day(iso))
            elif line.startswith(":") and day:
                meta, _, path = line.partition("\t")
                parts = meta.split()
                hist.setdefault(path, []).append((day[0], day[1], parts[2], parts[3]))
        self._hist = hist
        return hist

    def blob(self, sha):
        if self._cat is None:
            self._cat = subprocess.Popen(["git", "-C", self.repo, "cat-file", "--batch"],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self._cat.stdin.write((sha + "\n").encode())
        self._cat.stdin.flush()
        head = self._cat.stdout.readline().split()
        if len(head) < 3:
            return b""
        size = int(head[2])
        data = self._cat.stdout.read(size)
        self._cat.stdout.read(1)
        return data

    def close(self):
        if self._cat:
            self._cat.stdin.close()
            self._cat.wait()
            self._cat = None

    def clean(self, path):
        """True when the working file equals the committed one."""
        if path not in self._head_blob:
            try:
                out = self._run("ls-files", "-s", "--", path).split()
                dirty = self._run("status", "--porcelain", "--", path).strip()
                self._head_blob[path] = bool(out) and not dirty
            except Exception:
                self._head_blob[path] = False
        return self._head_blob[path]

    def change_day(self, kind, path, want_hash):
        """Day the committed content with hash want_hash first appeared (newest run of it)."""
        entries = self.history().get(path) or []
        day = None
        for sha, d, _old, new in entries:
            if new == NULL_SHA:
                break
            if hash_bytes(kind, self.blob(new)) == want_hash:
                day = d
            elif day is not None:
                break
        return day


def load(repo):
    path = os.path.join(repo, OUT_REL)
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        return doc.get("charts") or {}
    except (OSError, ValueError):
        return {}


def build(repo, prior=None, today=None, git=None):
    """Return the new {key: entry} map. prior is the recorded map (None reads updated.json)."""
    prior = load(repo) if prior is None else prior
    today = today or _today()
    git = git or Git(repo)
    use_git = git.available()
    charts = {}
    try:
        for key, files in scan(repo).items():
            old = prior.get(key) or {}
            kind = next(k for k in ("p", "j", "t") if k in files)
            rel = files[kind]
            with open(os.path.join(repo, rel), "rb") as f:
                h = hash_bytes(kind, f.read())
            if old.get("s") == kind and old.get("h") == h and old.get("u"):
                charts[key] = {"u": old["u"], "s": kind, "h": h}
                continue
            day = None
            if use_git and git.clean(rel):
                day = git.change_day(kind, rel, h)
            charts[key] = {"u": day or today, "s": kind, "h": h}
    finally:
        git.close()
    return charts


def dump(charts):
    doc = {"note": NOTE, "charts": {k: charts[k] for k in sorted(charts)}}
    lines = ['{', ' "note": %s,' % json.dumps(doc["note"]), ' "charts": {']
    keys = sorted(charts)
    for i, k in enumerate(keys):
        lines.append('  %s: %s%s' % (json.dumps(k), json.dumps(charts[k], separators=(",", ":")),
                                       "," if i < len(keys) - 1 else ""))
    lines += [" }", "}"]
    return "\n".join(lines) + "\n"


def update(repo=ROOT, today=None, quiet=False):
    """Rewrite static/sheets/updated.json. Returns (changed, count)."""
    charts = build(repo, today=today)
    text = dump(charts)
    path = os.path.join(repo, OUT_REL)
    try:
        with open(path, encoding="utf-8") as f:
            same = f.read() == text
    except OSError:
        same = False
    if not same:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    if not quiet:
        print("chart dates: %d charts, %s" % (len(charts), "unchanged" if same else "updated " + OUT_REL))
    return (not same), len(charts)


def refresh(repo=ROOT):
    """update() for the import scripts: never raises, so a dating problem cannot fail an import."""
    try:
        update(repo)
    except Exception as exc:  # pragma: no cover
        print("warning: chart dates not updated (%s). Run python3 scripts/chart_dates.py update" % exc)


def check(repo=ROOT):
    """Problems (list of str) when a chart on disk has no date or a stale one.

    Entries for charts whose files are gone (retired) are harmless and not flagged;
    update() prunes them."""
    rec = load(repo)
    problems = []
    scanned = scan(repo)
    for key, files in scanned.items():
        entry = rec.get(key)
        if not entry:
            problems.append("%s: no recorded date" % key)
            continue
        kind = next(k for k in ("p", "j", "t") if k in files)
        with open(os.path.join(repo, files[kind]), "rb") as f:
            h = hash_bytes(kind, f.read())
        if entry.get("s") != kind or entry.get("h") != h:
            problems.append("%s: %s changed since it was dated" % (key, files[kind]))
    return problems


def label(day):
    d = datetime.date.fromisoformat(day)
    return "%s %d, %d" % (d.strftime("%b"), d.day, d.year)


def stalest(repo=ROOT, count=10):
    rec = load(repo)
    cat = {}
    try:
        with open(os.path.join(repo, "static/sheets/catalog.json"), encoding="utf-8") as f:
            for t in json.load(f).get("tabs", []):
                cat[(t.get("book"), int(t.get("gid")))] = t
    except (OSError, ValueError):
        pass
    rows = []
    for key, e in rec.items():
        book, gid, n = key.split("/")
        tab = cat.get((book, int(gid)))
        if not tab:
            continue
        rows.append((e["u"], tab.get("tab"), int(n), key))
    rows.sort()
    return rows[:count]


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "update"
    if cmd == "update":
        update()
        return 0
    if cmd == "check":
        problems = check()
        for p in problems[:50]:
            print("error: " + p)
        print("chart dates ok" if not problems else "%d problem(s); run python3 scripts/chart_dates.py update" % len(problems))
        return 1 if problems else 0
    if cmd == "stalest":
        for day, tab, n, key in stalest(ROOT, int(argv[1]) if len(argv) > 1 else 10):
            print("%s  %s (chart %d)  %s" % (day, tab, n, key))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
