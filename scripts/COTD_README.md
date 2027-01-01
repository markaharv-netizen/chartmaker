# Charts of the day: daily refresh (for Flash)

The Chartmaker tab **Charts of the day** reads `static/cotd/today.json` (fetched with no-cache) and any previews in `static/cotd/YYYY-MM-DD/`. Updating the tab means committing a new edition to `main`. Render redeploys on push.

Each edition has two sections:

1. **Today's picks.** Five charts or table tabs you choose. Each card shows a short description of what the chart shows and the reason it was picked.
2. **Random from the library.** Twenty charts or chartless table tabs drawn uniformly from `static/sheets/catalog.json`. They do not repeat the five picks.

If you do not pass a picks file, the edition is the random section only and the picks section stays hidden. An older edition that has only an `items` list still renders as that single list.

## Picks file

Write `picks.json` anywhere on the box (it is an input, not a file to commit). It is a JSON array of exactly 5 objects:

```json
[
  {
    "book": "bot1",
    "gid": 1642110491,
    "chart": 1,
    "description": "Calendar-year returns of bitcoin against the S&P 500, with 2026 year to date.",
    "reason": "The spread widened this week and this is the chart that shows it."
  }
]
```

The snippet is one object so the fields are visible. The file needs five objects in that shape.

- `book` is the catalog book id (`bot1`, `bot2`, `bot3`), not the spreadsheet id.
- `gid` is the sheet tab id.
- `chart` is optional. It is the chart's `n` in the catalog `chartList` (1 for the only chart on a tab, or for a table). Omit it when the tab has one chart or is a table. Set it when the tab has several charts.
- `description` is one or two sentences on what the chart shows. `reason` is why it was picked today. Both are required non-empty strings.
- An object shaped `{"picks": [ ... ]}` is accepted too. The array above is the form to write.

The build rejects a pick that is excluded, blank, untitled, unknown, already in the previous 3 editions, or duplicated inside the file. The message names the pick number and the reason.

Suggested `description` for charts whose library PNG is a Python render (the builder has no caption field, so the curator copies this into the pick):

- `bot2` gid `855902063` (94 BTC treasury monthly flows, "Monthly net bitcoin flows of public treasury companies"): Monthly net BTC change per company (Strategy, MARA, Riot, Metaplanet, Strive incl. Semler, Trump Media, Nakamoto, plus other companies) from company filings, with the BTC price line.
- `bot3` gid `1408701012` (Waymo vs Tesla Texas, "Waymo vs Tesla in Texas"): Driverless vehicles registered with the Texas DMV, May 28 to Nov 18, 2026, from the same registry for both companies. Tesla passed Waymo in Texas on Nov 17.
- `bot3` gid `9000000001` (Tesla Robotaxi service area (sq mi), "Tesla Robotaxi service area (sq mi)"): Total Tesla Robotaxi service area across eight cities in Texas and Florida: 1,305 sq mi as of November 19, 2026, up from 18 sq mi at the June 22, 2025 Austin launch. Bay Area supervised ride-hailing is not included.
- `bot3` gid `9000000002` (Strategy's accretive swaps, week by week, "Strategy's accretive swaps, week by week"): +576.6 sats of Net BTC per MSTR share across 12 weekly 8-K updates through November 16, 2026, from selling MSTR above its Net BTC value and buying STRC below $100.
- `bot3` gid `9000000003` (Hyperscaler free cash flow (incl. SpaceX), "Hyperscaler free cash flow (incl. SpaceX)"): Alphabet, Meta, Microsoft, Amazon and SpaceX free cash flow, 2014–2030E. Combined FCF is estimated to trough around –$408bn in 2027 (SpaceX, incl. xAI & X, –$315bn) before rebounding in 2030. Actuals from SEC 10-Ks; estimates from S&P Global consensus, company capex guidance and Steve's DCF (updated Nov 20, 2026).

- `bot3` gid `9000000004` (Founder-CEO Tier List, "Founder-CEO Tier List"): static founder-CEO tier-list card. Portraits from Wikimedia Commons (CC licenses; attribution in `static/sheets/full/bot3/9000000004.SOURCES.md`). Not in Monday data refreshes. Since 2026-12-12 the library PNG is Steve's tall card from `/workspace/ceo_tier/ceo_tier_card_tall_2026-12-12.png`, style-locked and synced monthly by `scripts/sync_ceo_tier.py`.
- `bot3` gid `9000000005` (Bitcoin treasury companies: monthly net BTC flows, "Bitcoin treasury companies: monthly net BTC flows"): Aggregate monthly net BTC bought minus sold by public bitcoin treasury companies, December 2024 through the latest complete month, from CoinGecko's public treasury transaction history. Green bars are net buying, red bars net selling. Distinct from bx2 tab 94 (per-company monthly flows) and tab 93 (weekly net flows).
- `bot3` gid `9000000006` (November Firearm Background Checks (NSSF-Adjusted NICS), "November Firearm Background Checks (NSSF-Adjusted NICS)"): NSSF-adjusted NICS firearm background checks in November of each year, 2015–2026. Steve's Python bar chart; no Google Sheet tab. Monday must not overwrite the library PNG.
- `bot3` gid `9000000007` (Monthly Firearm Background Checks (NSSF-Adjusted NICS), "Monthly Firearm Background Checks (NSSF-Adjusted NICS)"): Monthly NSSF-adjusted NICS, January 2019 through November 2026. Steve's Python line chart; no Google Sheet tab. Monday must not overwrite the library PNG.
- `bot3` gid `19854586` (Options OI % of Market Cap, "Options open interest as a % of market cap"): US-listed stocks with the highest options open interest notional as a % of market cap (Strategy.com definition: total call + put contracts × 100 × share price ÷ market cap), plus MSTR in orange. As of the 4 December 2026 close, IREN leads at 108.8% and MSTR is 6th at 68.5%. CIFR entered the list; SLS dropped off. Re-screened monthly.
- `bot3` gid `1231662205` (Worst Bitcoin Quarters, "Worst Bitcoin Quarters"): the 15 worst calendar-quarter Bitcoin declines since Q4 2014 and forward 1-quarter, 2-quarter, 1-year, 2-year, and 3-year returns, from Yahoo Finance BTC-USD daily closes. Q4 2026 finished at −41%, rank #4 of 23 negative quarters, highlighted. Steve's Python table render, refreshed by native Python; Monday must not overwrite the library PNG.
- `bot3` gid `1642407363` (Tesla Delivery Growth, "Tesla Delivery Growth (YoY %)"): Tesla annual vehicle delivery growth, 2014–2025, from Tesla 10-K filings and Q4 production & deliveries releases. Growth turned negative in 2024 (−1.1%) and 2025 (−8.6%). Static annual Python render; Monday must not overwrite the library PNG.
- `bot3` gid `573914758` (TSLA Quarterly Deliveries, "Tesla Deliveries by Quarter"): Tesla quarterly vehicle deliveries, Q1 2018 through Q3 2026, from Tesla production & deliveries 8-K releases and 10-Ks. Steve's Python render; Monday must not overwrite the library PNG.
- `bot3` gid `573914758` n=2 (TSLA Quarterly Deliveries, "Tesla Deliveries by Year"): Tesla annual vehicle deliveries, 2018 through 2025 plus 2026 YTD (Q1–Q3), from the same Tesla 8-K and 10-K figures. Steve's Python render; Monday must not overwrite the library PNG.
- `bot3` gid `514941984` (TSLA CapEx, "Tesla's CapEx (millions)"): Tesla quarterly capital expenditure, Q1 2018 through Q3 2026, from the cash-flow statement. Steve's Python render; Monday must not overwrite the library PNG.
- `bot3` gid `1284634184` (TSLA Energy Gross Margin, "Tesla Energy Gross Margin"): Tesla Energy generation and storage gross margin, Q1 2018 through Q3 2026, from 10-Q / 10-K MD&A. Steve's Python render; Monday must not overwrite the library PNG.
- `bot3` gid `1898460187` (TSLA Energy Revenue, "Tesla Energy Revenue, millions"): Tesla Energy generation and storage revenue, Q1 2018 through Q3 2026, from 10-Q / 10-K MD&A. Steve's Python render; Monday must not overwrite the library PNG.
## Daily steps (on the box)

1. **Sync:** `cd /workspace/chartmaker && timeout 30 git fetch origin && git reset --hard origin/main`
2. **Write the 5 picks** to `picks.json` using the format above, then build. This is the command to run:

```
cd /workspace/chartmaker && python3 scripts/cotd_build.py --picks picks.json

   **1 PM run:** add `--edition 1pm`:

```
cd /workspace/chartmaker && python3 scripts/cotd_build.py --picks picks.json --edition 1pm
```

   The 1 PM run keeps the morning `static/cotd/<date>/cards.json` unchanged and writes its own edition to `static/cotd/<date>/cards-1pm.json`. `today.json` still gets the 1 PM edition. The 1 PM draw and picks also leave out that morning's cards. Without the flag, a build is treated as the 1 PM run only once that day's `cards-1pm.json` already exists, so a morning rerun still rewrites `cards.json`. For D-1, D-2, and D-3, both `cards.json` and `cards-1pm.json` count toward the 3-day no-repeat rule. A card shown as `Chart N` (untitled, or a duplicate title labeled `Chart N`) is never drawn or picked, even when it has its own PNG, and the `Sources` and `Sheet Calendar` tabs are never drawn or picked.
```

   With no picks that day, omit the flag. That publishes the random section only:

```
cd /workspace/chartmaker && python3 scripts/cotd_build.py
```

   - The edition date is today in America/New_York, which is the date of the 8 AM ET run. The draw is seeded with that date, so running the command again the same day, with the same catalog, the same picks file, and the same three previous editions, writes the same random items.
   - The pool is every chart on a catalog tab, plus every chartless table tab (one item, `chart_n` 1, the same favorite key as the tab). A tab with several charts is one pool entry per chart, each with its own `chart_n`.
   - Tabs in `sheets_catalog.EXCLUDED_TABS` (bot1 `333185169`, `1547332232`, `643299192`, `1791345316`, `1370617918`, `1024131985`, `292208014`, `2119398138`, `1584345646`, `1186940001`, `501919598`, `579853621`, `1308503061`, `748431671`, `254001772`, `1238930141`, `1835714359`, `492285771`, `220064271`, `79264442`, `1755343475`, `1067583608`, `1924976898`, `1978525586`, `1255387315`, `1522766504`, `1163669375`, `1576800449`, `1192979444`, `1912487083`, `664060481`, `1778640335`, `1476428159`, `1459587255`, `687897000`, `546391999`, `195161343`, `321339250`, `2128724732`, `189736118`, `1981719475`, `519508812`, `45161413`, `567489150`, `601460115`, `1024470894`, `1771590089`, `1566394978`, `780786735`, `248629477`, `1965360503`, `583946273`, `327679061`, and bot2 `418894352`, `1794999542`, `971499761`) are not eligible. `cotd_build.COTD_EXCLUDED` (bot2 `645072508`, tab "69 Mark MSTR red dot tracker", BX2-069) is not eligible either. The red-dot tracker stays in the sheet catalog, the full PNG, and the thumbnail. Add a newly retired tab by putting `("book", gid)` in `EXCLUDED_TABS`.
   - A chart with no title, or titled `Chart N` (Google's untitled default, such as `Chart 2`), is not eligible. A chart whose own PNG is blank or near-uniform, including the empty Google chart, is not eligible. A card that would be titled `Chart N` because two charts share a title is left out when that chart has no image of its own. Image import and thumbnail refresh skip the same blank images, and import also skips an untitled chart and a chart number that is no longer in the catalog `chartList`.
   - An item that appears in `static/cotd/<date>/cards.json` for D-1, D-2, or D-3 is left out, including that day's picks. A match is book + gid + `chart_n` when both the new item and the older card record `chart_n`, and book + gid when either side does not. A missing or unreadable `cards.json` excludes nothing for that day. `cards.json` keeps an `items` list of every card (picks first when there are picks). Each pick has `section` `"picks"`, `description`, and `reason`. The file also has `picks` and `random` arrays. An older file with only `items` still counts. When `items` is present it wins, so the arrays are not counted twice.
   - The script draws 20 random items, or fewer when fewer than 20 are eligible. It does not pad and it does not drop extras from a longer list, because it never builds a longer list. The 20 do not include the 5 picks. The picks themselves are not a random draw.
   - A preview is copied from `static/sheets/full/<book>/<gid>.png` when that file exists. Chart 2 and later use `<gid>_2.png` and do not borrow chart 1's file. Chart 1 and a table fall back to `static/sheets/thumbs/<book>/<gid>.jpg`. A blank or unreadable library image is skipped. A table with no preview is still a card, with a link to the tab.
   - It writes `static/cotd/<date>/NN.png` for cards that have a preview, `static/cotd/<date>/cards.json`, and `static/cotd/today.json`. It keeps the last 7 edition folders. Leave that default so the three previous days stay on disk.
3. **Check locally** (optional): `VIEWS_STORE=browser python3 server.py 18799`, then open http://localhost:18799/ and go to Charts of the day.
4. **Commit and deploy:** `git add static/cotd && git commit -m "Charts of the day <date>"`. Push to main through the usual route (format-patch, then a CloudAgent pushes it). Render redeploys in a few minutes.
