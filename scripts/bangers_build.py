#!/usr/bin/env python3
"""Build a "Bangers" edition for Chartmaker. Runs on the box, not on Render.

Bangers mirrors Charts of the day (scripts/cotd_build.py), but the library is
screenshots of Mark Harvey's popular X posts (@thepowerfulHRV, 20K+ impressions),
listed in static/bangers/manifest.json with one shared image per post in
static/bangers/img/<post id>.webp. Editions reference those shared images; nothing
is copied per day.

Each edition has two sections. "Today's picks" is 5 posts supplied by the curator
in a picks file, each with a description and a reason. "Random from the library"
is a uniform random sample of 20 posts. The 20 never repeat one of the 5 picks.

Usage:
  Morning:  python3 scripts/bangers_build.py --picks picks.json
  1 PM:     python3 scripts/bangers_build.py --picks picks.json --edition 1pm

The edition date defaults to today in America/New_York. The draw is seeded with
that date, so a morning rerun on the same day, with the same manifest, the same
picks, and the same history, writes the same 20 random posts.

Morning run: draws 20 random posts, writes static/bangers/<date>/cards.json and
static/bangers/today.json.
1 PM run (--edition 1pm): keeps the morning cards.json and its 20 random posts
unchanged, swaps in 5 fresh picks, writes static/bangers/<date>/cards-1pm.json,
and rewrites today.json. Without the flag, a build counts as the 1 PM run only
once that day's cards-1pm.json exists, so a morning rerun still rewrites cards.json.

No-repeat window: a post shown in D-1, D-2, or D-3 (morning cards.json or 1 PM
cards-1pm.json, picks or random) is left out. On the 1 PM run, that morning's
cards count too, so the fresh picks repeat neither the morning picks nor the
morning random posts. A missing cards file excludes nothing.

Picks file: a JSON array of exactly 5 objects, or {"picks": [...]}.
  [{"rank": 29, "description": "...", "reason": "..."}, ...]
A post is named by "rank" (its rank in the manifest), "id" (the X post id),
"url" (the post URL), or "filename" (the screenshot file name). "post" is accepted
as an alias and may hold any of those. description and reason are required
non-empty strings.
"""
import argparse, datetime, hashlib, json, os, random, re, shutil, sys

EDITION_SIZE = 20
PICKS_SIZE = 5
KEEP_OLD = 7

def today_et():
    from zoneinfo import ZoneInfo
    return datetime.datetime.now(ZoneInfo("America/New_York")).date().isoformat()

def root_dir(repo):
    return os.path.join(repo, "static", "bangers")

def cards_path(repo, date):
    return os.path.join(root_dir(repo), date, "cards.json")

def cards_1pm_path(repo, date):
    return os.path.join(root_dir(repo), date, "cards-1pm.json")

def afternoon_run(repo, date, edition=None):
    if edition == "1pm":
        return True
    if edition == "morning":
        return False
    return os.path.isfile(cards_1pm_path(repo, date))

def load_manifest(repo):
    path = os.path.join(root_dir(repo), "manifest.json")
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        sys.exit("could not read %s: %s" % (path, e))
    posts = doc.get("posts") if isinstance(doc, dict) else doc
    if not isinstance(posts, list) or not posts:
        sys.exit("static/bangers/manifest.json has no posts")
    out = []
    for p in posts:
        if isinstance(p, dict) and p.get("id"):
            out.append(p)
    return out

def post_id_from_url(url):
    m = re.search(r"/status(?:es)?/(\d+)", str(url or ""))
    return m.group(1) if m else None

class Library:
    def __init__(self, repo, posts):
        self.repo = repo
        self.posts = posts
        self.by_id = {str(p["id"]): p for p in posts}
        self.by_rank = {}
        self.by_file = {}
        for p in posts:
            try:
                self.by_rank[int(p.get("rank"))] = p
            except (TypeError, ValueError):
                pass
            if p.get("filename"):
                self.by_file[str(p["filename"])] = p

    def image_ok(self, p):
        rel = str(p.get("image") or "")
        return bool(rel) and os.path.isfile(os.path.join(self.repo, "static", rel))

def as_int(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and re.fullmatch(r"\s*#?\d+\s*", value):
        return int(value.strip().lstrip("#"))
    return None

def find_post(raw, index, lib):
    """Resolve the post a pick names. Returns the manifest post or exits."""
    keys = [k for k in ("id", "rank", "url", "filename", "post") if raw.get(k) not in (None, "")]
    if not keys:
        sys.exit("pick %d: name the post with rank, id, url, or filename" % index)
    found = []
    for k in keys:
        v = raw.get(k)
        p = None
        if k == "rank":
            n = as_int(v)
            p = lib.by_rank.get(n) if n is not None else None
        elif k == "id":
            p = lib.by_id.get(str(v).strip())
        elif k == "url":
            pid = post_id_from_url(v)
            p = lib.by_id.get(pid) if pid else None
        elif k == "filename":
            p = lib.by_file.get(os.path.basename(str(v).strip()))
        else:  # "post": any identifier
            s = str(v).strip()
            if s in lib.by_id:
                p = lib.by_id[s]
            elif post_id_from_url(s):
                p = lib.by_id.get(post_id_from_url(s))
            elif os.path.basename(s) in lib.by_file:
                p = lib.by_file[os.path.basename(s)]
            elif as_int(s) is not None:
                p = lib.by_rank.get(as_int(s))
        if p is None:
            sys.exit("pick %d: unknown post (%s %s) and cannot be picked" % (index, k, v))
        found.append((k, p))
    ids = {str(p["id"]) for _, p in found}
    if len(ids) != 1:
        sys.exit("pick %d: %s name different posts" % (index, " and ".join(k for k, _ in found)))
    return found[0][1]

def edition_rows(doc):
    if not isinstance(doc, dict):
        return []
    items = doc.get("items")
    if isinstance(items, list):
        return items
    rows = []
    for key in ("picks", "random"):
        if isinstance(doc.get(key), list):
            rows.extend(doc[key])
    return rows

def load_cards(path, date):
    if not os.path.isfile(path):
        return []
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return []
    out = []
    for it in edition_rows(doc):
        if isinstance(it, dict) and it.get("id"):
            out.append({"date": date, "id": str(it["id"])})
        elif isinstance(it, dict) and post_id_from_url(it.get("url")):
            out.append({"date": date, "id": post_id_from_url(it.get("url"))})
    return out

def recent_posts(repo, date, afternoon=False):
    day = datetime.date.fromisoformat(date)
    found = []
    for delta in (1, 2, 3):
        prev = (day - datetime.timedelta(days=delta)).isoformat()
        found.extend(load_cards(cards_path(repo, prev), prev))
        found.extend(load_cards(cards_1pm_path(repo, prev), prev))
    if afternoon:
        found.extend(load_cards(cards_path(repo, date), date))
    return found

def repeated(pid, recent):
    for r in recent:
        if r["id"] == str(pid):
            return r
    return None

def load_picks(path, repo, date, lib, edition=None):
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        sys.exit("could not read picks file %s: %s" % (path, e))
    if isinstance(doc, dict) and isinstance(doc.get("picks"), list):
        rows = doc["picks"]
    elif isinstance(doc, list):
        rows = doc
    else:
        sys.exit("picks file must be a JSON array of {rank, description, reason}")
    if len(rows) != PICKS_SIZE:
        sys.exit("picks file must contain exactly %d picks, got %d" % (PICKS_SIZE, len(rows)))
    afternoon = afternoon_run(repo, date, edition)
    recent = recent_posts(repo, date, afternoon)
    resolved = []
    for i, raw in enumerate(rows, 1):
        if not isinstance(raw, dict):
            sys.exit("pick %d: must be an object with rank (or id/url/filename), description, and reason" % i)
        for field in ("description", "reason"):
            if not isinstance(raw.get(field), str) or not raw[field].strip():
                sys.exit("pick %d: %s must be a non-empty string" % (i, field))
        p = find_post(raw, i, lib)
        if not lib.image_ok(p):
            sys.exit("pick %d: screenshot for rank %s is missing (%s)" % (i, p.get("rank"), p.get("image")))
        prev = repeated(p["id"], recent)
        if prev:
            when = "this morning" if prev["date"] == date else "on %s" % prev["date"]
            sys.exit("pick %d repeats a post shown %s (rank %s, id %s) and cannot be picked"
                     % (i, when, p.get("rank"), p["id"]))
        for j, earlier in enumerate(resolved, 1):
            if str(earlier["id"]) == str(p["id"]):
                sys.exit("pick %d repeats pick %d (rank %s)" % (i, j, p.get("rank")))
        item = dict(p)
        item["description"] = raw["description"].strip()
        item["reason"] = raw["reason"].strip()
        item["section"] = "picks"
        resolved.append(item)
    return resolved

def draw_seed(date, seed=None):
    text = str(date if seed is None else seed)
    return int.from_bytes(hashlib.sha256(("bangers-v1\n" + text).encode("utf-8")).digest()[:16], "big")

def card(p, section):
    row = {
        "rank": p.get("rank"),
        "id": str(p["id"]),
        "date": p.get("date"),
        "impressions": p.get("impressions"),
        "likes": p.get("likes"),
        "text": p.get("text") or "",
        "url": p.get("url"),
        "image": p.get("image"),
        "section": section,
    }
    for k in ("width", "height"):
        if p.get(k):
            row[k] = p[k]
    if section == "picks":
        row["description"] = str(p.get("description") or "").strip()
        row["reason"] = str(p.get("reason") or "").strip()
    return row

def theme_line(n, picks):
    if picks:
        return "%d picks, plus %d posts drawn at random from Mark's popular X posts." % (picks, n)
    return "%d posts drawn at random from Mark's popular X posts." % n

def write_json(path, doc):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)

def morning_random(repo, date):
    """Random cards recorded in the day's morning cards.json, refreshed from the manifest."""
    path = cards_path(repo, date)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None
    return [it for it in edition_rows(doc) if isinstance(it, dict) and it.get("section") != "picks"]

def build(repo, date, picks_path=None, edition=None, seed=None, keep_old=KEEP_OLD):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date or ""):
        sys.exit("date must be YYYY-MM-DD")
    lib = Library(repo, load_manifest(repo))
    afternoon = afternoon_run(repo, date, edition)
    picks = load_picks(picks_path, repo, date, lib, edition) if picks_path else []
    if afternoon:
        if not picks_path:
            sys.exit("the 1 PM run swaps the picks, so it needs --picks")
        kept = morning_random(repo, date)
        if kept is None:
            sys.exit("no morning edition for %s (static/bangers/%s/cards.json); run the morning build first" % (date, date))
        random_items = []
        for it in kept:
            p = lib.by_id.get(str(it.get("id")))
            if p is None:
                sys.exit("morning random post %s is no longer in the manifest" % it.get("id"))
            random_items.append(dict(p))
        pick_ids = {str(p["id"]) for p in picks}
        clash = [p for p in random_items if str(p["id"]) in pick_ids]
        if clash:
            sys.exit("a pick repeats one of this morning's random posts (rank %s)" % clash[0].get("rank"))
    else:
        recent = recent_posts(repo, date, False)
        blocked = {str(p["id"]) for p in picks}
        pool = [p for p in sorted(lib.posts, key=lambda p: int(p.get("rank") or 0))
                if str(p["id"]) not in blocked and not repeated(p["id"], recent) and lib.image_ok(p)]
        k = min(EDITION_SIZE, len(pool))
        random_items = random.Random(draw_seed(date, seed)).sample(pool, k) if k else []
    pick_cards = [card(p, "picks") for p in picks]
    random_cards = [card(p, "random") for p in random_items]
    all_cards = pick_cards + random_cards
    root = root_dir(repo)
    day_dir = os.path.join(root, date)
    os.makedirs(day_dir, exist_ok=True)
    cards_doc = {"date": date, "items": all_cards}
    if pick_cards:
        cards_doc["picks"] = pick_cards
        cards_doc["random"] = random_cards
    if afternoon:
        target = cards_1pm_path(repo, date)
    else:
        target = cards_path(repo, date)
    write_json(target, cards_doc)
    today = {"date": date, "theme": theme_line(len(random_cards), len(pick_cards)),
             "items": random_cards if pick_cards else all_cards, "random": True,
             "edition": "1pm" if afternoon else "morning"}
    if pick_cards:
        today["picks"] = pick_cards
    write_json(os.path.join(root, "today.json"), today)
    if keep_old:
        eds = sorted(x for x in os.listdir(root) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x) and os.path.isdir(os.path.join(root, x)))
        for old in eds[:-keep_old]:
            shutil.rmtree(os.path.join(root, old))
            print("removed old edition", old)
    label = "1 PM" if afternoon else "morning"
    print("wrote", os.path.relpath(target, repo), "and static/bangers/today.json (%s: %d picks, %d random)"
          % (label, len(pick_cards), len(random_cards)))
    for c in all_cards:
        print("%-6s rank %-4s %s impressions  %s" % (c["section"], c["rank"], format(int(c["impressions"] or 0), ","),
                                                    " ".join((c["text"] or "").split())[:70]))
    return today

def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser(description="Build a Bangers edition from static/bangers/manifest.json.")
    ap.add_argument("--repo", default=here)
    ap.add_argument("--date", default=None, help="Edition date YYYY-MM-DD. Default: today in America/New_York.")
    ap.add_argument("--seed", default=None, help="Override the draw seed. Default: the edition date.")
    ap.add_argument("--picks", default=None, metavar="FILE",
                    help="JSON array of exactly 5 picks: [{rank, description, reason}]. Omit for a random-only morning edition.")
    ap.add_argument("--edition", choices=("morning", "1pm"), default=None,
                    help="Pass 1pm on the 1 PM run: keeps the morning cards.json and its 20 random posts, swaps the 5 picks, writes cards-1pm.json. Default: 1pm once the day's cards-1pm.json exists, else morning.")
    ap.add_argument("--keep-old", type=int, default=KEEP_OLD, help="keep this many dated edition folders (0 = keep all)")
    a = ap.parse_args()
    build(a.repo, a.date or today_et(), a.picks, a.edition, a.seed, a.keep_old)

if __name__ == "__main__":
    main()
