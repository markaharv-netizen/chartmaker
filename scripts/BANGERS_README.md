# Bangers: daily refresh (for Flash)

The Chartmaker tab **Bangers** (`?tab=bangers`) reads `static/bangers/today.json` (fetched with no-cache). It works like Charts of the day, but the cards are screenshots of Mark's popular X posts (@thepowerfulHRV, past four years, 10K+ impressions).

- Library: `static/bangers/manifest.json` lists all 1,340 posts (rank, id, date, impressions, likes, text, url, image, width, height, filename).
- Images: one shared WebP per post in `static/bangers/img/<post id>.webp`. Editions only reference these paths; no images are copied per day.
- Updating the tab means committing a new edition to `main`. Render redeploys on push.

Each edition has two sections:

1. **Today's picks.** Five posts you choose. Each card shows a short description and the reason it was picked.
2. **Random from the library.** Twenty posts drawn uniformly from the manifest. They do not repeat the five picks.

## Picks file

Write `picks.json` anywhere on the box (an input, not a file to commit). It is a JSON array of exactly 5 objects:

```json
[
  {
    "rank": 29,
    "description": "\"$MSTR is $185.\" A then-versus-now comparison of Strategy's bitcoin holdings.",
    "reason": "The then-versus-now $MSTR holdings format, with 229,275 impressions."
  }
]
```

The snippet shows one object so the fields are visible. The file needs five objects.

- Name the post with `rank` (its rank in the manifest / `index.csv`). `id` (X post id), `url` (post URL), or `filename` (screenshot file name) also work, and `post` accepts any of those.
- `description` is one or two sentences on what the post says. `reason` is why it was picked. Both are required non-empty strings.
- `{"picks": [ ... ]}` is accepted too.

The build rejects a pick that is unknown, has no screenshot, repeats a post shown that morning (1 PM run) or in the previous 3 days, is duplicated inside the file, or lacks a description or reason. The message names the pick number and the reason.

## Daily steps (on the box)

1. **Sync:** `cd /workspace/chartmaker && timeout 30 git fetch origin && git reset --hard origin/main`
2. **Morning edition (about 8 AM ET):**

```
cd /workspace/chartmaker && python3 scripts/bangers_build.py --picks picks.json
```

   Writes `static/bangers/<date>/cards.json` and `static/bangers/today.json`. The edition date is today in America/New_York. The draw is seeded with that date, so a morning rerun with the same picks and history writes the same 20 random posts. With no picks file, the morning edition is the random section only.

   **1 PM run:**

```
cd /workspace/chartmaker && python3 scripts/bangers_build.py --picks picks.json --edition 1pm
```

   Keeps the morning `static/bangers/<date>/cards.json` and its 20 random posts unchanged, swaps in the 5 fresh picks, writes `static/bangers/<date>/cards-1pm.json`, and rewrites `today.json`. It needs the morning edition and a picks file. Without the flag, a build counts as the 1 PM run only once that day's `cards-1pm.json` exists.

   **No-repeat window:** a post shown on D-1, D-2, or D-3 (morning or 1 PM edition, picks or random) is left out of picks and the random draw. On the 1 PM run, that morning's cards count too. Dated edition folders older than the last 7 are removed; the shared images stay.
3. **Check locally** (optional): `VIEWS_STORE=browser python3 server.py 18799`, then open http://localhost:18799/?tab=bangers
4. **Commit and deploy:** `git add static/bangers && git commit -m "Bangers <date>"`, then push to main. Render redeploys in a few minutes.

Tests: `python3 -m pytest -q tests/test_bangers_build.py`.
