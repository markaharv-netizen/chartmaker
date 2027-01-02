#!/usr/bin/env python3
"""Build Chartmaker's offline Sheets library catalog. Runs on a box with workbook metadata, not on Render.

The Sheets tab reads static/sheets/catalog.json for the tab list. Full-size PNGs live at
static/sheets/full/<book>/<gid>.png, written by scripts/import_full_pngs.py.

Usage:
  python3 scripts/sheets_catalog.py bot1.json bot2.json bot3.json
  python3 scripts/sheets_catalog.py --repo /workspace/chartmaker dump.json [...]
  python3 scripts/sheets_catalog.py --self-test

Each JSON file is one spreadsheets.get response (the Google Sheets `get_spreadsheet` tool returns this shape):
  spreadsheetId, properties.title, sheets[].properties.{sheetId,title,index,hidden},
  sheets[].charts[].{chartId,spec.title,position}

Monday's part 3 dump has to include chart position. A title-only get cannot number a tab
that has more than one chart. Field mask:

  sheets(properties,charts(chartId,spec.title,position))

chartList n follows position.overlayPosition.anchorCell (rowIndex, then columnIndex,
then the original charts[] index), the same order as the Monday exporter's
pngChartsSorted_. Google's JSON omits a zero index; an anchorCell object still counts,
and the missing index is 0. A tab with one chart does not need position. A multi-chart
tab that lacks an anchor on any chart is not renumbered: this script keeps that tab's
existing catalog entry and prints a warning. A new multi-chart tab with no anchors is
left out until the dump includes position.

The three workbooks, and the names Charts of the day already uses:
  Bot experiments      1m_YlKV3YiOLy4b94xcBu04wkqlc7dBeUhlufw9f6mGY
  bot experiments 2    1wlWT_RRprgy3KrvWuBR49xr_LVxZAZCxSLZ_bBolbdQ
  My Bot's Sheets      1BiV5QZti6uHTK1xBFDrTxcY9pimy0tR9o5YZb2fIqNU

Refresh: save those three responses, re-run this script, commit static/sheets/catalog.json.
For native charts (native_charts/registry.py), scripts/catalog_titles.py keeps the
rendered chart title instead of the older title stored in Google Sheets.
All three known workbooks must be present unless --allow-partial is set.

This script does not copy chart images. An existing tab thumbnail (static/sheets/thumbs/<book>/<gid>.jpg)
is kept when that book and gid are still in the new snapshot and the file is still on disk.
Build or replace thumbnails with scripts/sheets_thumbs.py from a local folder of Drive-exported PNGs.
The app shows a thumbnail only while the Sheets search box has a query. View PNG opens
static/sheets/full/<book>/<gid>.png when that file is committed, and the thumbnail otherwise.
"""
import argparse, json, os, re, sys, datetime

BOOKS = [
    ("bot1", "Bot experiments", "1m_YlKV3YiOLy4b94xcBu04wkqlc7dBeUhlufw9f6mGY"),
    ("bot2", "bot experiments 2", "1wlWT_RRprgy3KrvWuBR49xr_LVxZAZCxSLZ_bBolbdQ"),
    ("bot3", "My Bot's Sheets", "1BiV5QZti6uHTK1xBFDrTxcY9pimy0tR9o5YZb2fIqNU"),
]
BY_ID = {sid: (bid, name) for bid, name, sid in BOOKS}
# Permanently retired and excluded tabs live in config/retired_charts.json.
# EXCLUDED_TABS is the library-scope view (reason "retired" or "excluded").
# A Charts-of-the-day-only row (scope "cotd") stays in the library and is not
# in this set. Add a retirement with scripts/retire_chart.py.
import retired_charts
import cadence
EXCLUDED_TABS = retired_charts.library_pairs()
# Tabs that must stay in the library even when a workbook dump omits them
# (a truncated spreadsheets.get, or a rebuild that never listed them).
# ("bot3", 874288811) is "Central Bank Ranking" in My Bot's Sheets: no native
# chart, PNG from Steve's twice-monthly render. Monday's exporter skips it.
# ("bot3", 797114604) is "NASDAQ Returns by Year" in My Bot's Sheets: no native
# chart, PNG from Steve's Python render of the C7:F25 table (navy header,
# alternating rows, green/red % change, @thepowerfulHRV). Monday's exporter
# skips it because the tab is chartless. Script: /workspace/nasdaq_returns/render.py.
# ("bot3", 819961031) is "BTC Returns by Year" in My Bot's Sheets: no native
# chart, PNG from the same C7:F25 sheet-style renderer as NASDAQ Returns
# (navy header, alternating rows, displayed $ closes and % change,
# @thepowerfulHRV). Monday's exporter skips it because the tab is chartless.
# Script: /workspace/returns_tables/render.py.
# ("bot3", 197035552) is "Waymo vs Tesla Robotaxi Fleets": it has a native
# Sheets chart, but the library PNG is Steve's weekly Python render.
# import_full_pngs.KEEP_MANUAL_PNGS blocks Monday from overwriting that PNG
# with the native-chart export.
# ("bot2", 855902063) is "94 BTC treasury monthly flows" in bot experiments 2:
# native chart "Monthly net bitcoin flows of public treasury companies" is
# unstyled, so the library PNG is Steve's Python render (re-rendered on the
# 3rd of each month). KEEP_MANUAL_PNGS blocks the native export here too.
# ("bot3", 1408701012) is "Waymo vs Tesla Texas" in My Bot's Sheets: native
# chart "Waymo vs Tesla in Texas" is plain, so the library PNG is Steve's
# Python render (Texas DMV driverless registrations). KEEP_MANUAL_PNGS blocks
# the native export here too.
# ("bot3", 9000000001) is "Tesla Robotaxi service area (sq mi)": Steve's weekly
# Python render of Tesla Robotaxi geofence size. There is no Google Sheet tab.
# The gid is reserved above Google's int32 sheetId max (SYNTHETIC_GID_MIN), so
# it cannot collide with a real tab. KEEP_MANUAL_PNGS blocks any import from
# overwriting the PNG. The catalog row is sheetless so Open in Sheets is hidden.
# ("bot3", 9000000008) is "Tesla Robotaxi service area vs the 50 states":
# Steve's weekly Python ranked table of Tesla Robotaxi geofence size vs the
# official total area of each of the 50 U.S. states (Census Bureau 2010
# measurements). There is no Google Sheet tab. The gid is reserved above
# Google's int32 sheetId max (SYNTHETIC_GID_MIN), so it cannot collide with
# a real tab. KEEP_MANUAL_PNGS blocks any import from overwriting the PNG.
# The catalog row is sheetless so Open in Sheets is hidden. Steve refreshes
# /workspace/robotaxi_area/robotaxi_vs_states.png in place every Saturday
# around 10:17 AM ET. Chartmaker never runs or edits
# /workspace/robotaxi_area/render_states.py. This is not bot3 gid
# 9000000001 ("Tesla Robotaxi service area (sq mi)"), which is the time
# series of the same geofence.
# ("bot3", 9000000009) is "Tesla Robotaxi service area vs countries":
# Steve's weekly Python ranked table of Tesla Robotaxi geofence size vs the
# surface area of the 193 UN member states (World Bank AG.SRF.TOTL.K2,
# converted to square miles). The chart shows the 12 countries just above
# and the 12 just below Robotaxi. There is no Google Sheet tab. The gid is
# reserved above Google's int32 sheetId max (SYNTHETIC_GID_MIN), so it
# cannot collide with a real tab. KEEP_MANUAL_PNGS blocks any import from
# overwriting the PNG. The catalog row is sheetless so Open in Sheets is
# hidden. Steve refreshes /workspace/robotaxi_area/robotaxi_vs_countries.png
# in place every Saturday around 10:17 AM ET. Chartmaker never runs or
# edits /workspace/robotaxi_area/render_countries.py. This is not bot3 gid
# 9000000001 (the service-area time series) or 9000000008 (vs the 50
# states).
# ("bot3", 9000000010) is "Tesla Robotaxi miles driven autonomously":
# Steve's weekly Python line chart of Tesla's live tesla.com/robotaxi
# "Miles Driven Autonomously" counter, re-based 2 Dec 2026 at 10,175,060.
# There is no Google Sheet tab. The gid is reserved above Google's int32
# sheetId max (SYNTHETIC_GID_MIN), so it cannot collide with a real tab.
# KEEP_MANUAL_PNGS blocks any import from overwriting the PNG. The catalog
# row is sheetless so Open in Sheets is hidden. Steve refreshes
# /workspace/robotaxi_miles/robotaxi_miles.png in place in his Sunday
# combined update (~2:17 PM ET). Chartmaker never runs or edits
# /workspace/robotaxi_miles/plot.py. This is not bot3 gid 197035552
# (Waymo vs Tesla Robotaxi Fleets), 9000000001 (service area in sq mi),
# 9000000008 (service area vs the 50 states), or 9000000009 (service
# area vs countries).
# ("bot3", 9000000002) is "Strategy's accretive swaps, week by week": Steve's
# weekly Python render of Strategy's Net BTC per Share accretion from 8-K-
# reported swaps. There is no Google Sheet tab. The gid is reserved above
# Google's int32 sheetId max (SYNTHETIC_GID_MIN), so it cannot collide with a
# real tab. KEEP_MANUAL_PNGS blocks any import from overwriting the PNG. The
# catalog row is sheetless so Open in Sheets is hidden.
# ("bot3", 9000000003) is "Hyperscaler free cash flow (incl. SpaceX)": Steve's
# quarterly Python render of Alphabet, Meta, Microsoft, Amazon and SpaceX
# free cash flow, 2014–2030E. There is no Google Sheet tab. The gid is
# reserved above Google's int32 sheetId max (SYNTHETIC_GID_MIN), so it cannot
# collide with a real tab. KEEP_MANUAL_PNGS blocks any import from
# overwriting the PNG. The catalog row is sheetless so Open in Sheets is hidden.
# ("bot3", 9000000004) is "Founder-CEO Tier List": a static Python-rendered
# card (no Google Sheet tab, not in Monday data refreshes). The gid is reserved
# above Google's int32 sheetId max (SYNTHETIC_GID_MIN), so it cannot collide
# with a real tab. KEEP_MANUAL_PNGS blocks any import from overwriting the PNG.
# The catalog row is sheetless so Open in Sheets is hidden. Photo credits sit
# beside the PNG at static/sheets/full/bot3/9000000004.SOURCES.md and on the
# catalog row (notes + Photo credits link). Script: /workspace/ceo_tier/make_ceo_tier_card.py.
# Since 2026-12-12 the library PNG is Steve's tall card (2252x3571: Matthew
# Prince added in C with a red outline, bigger name labels, no Dario arrow),
# copied byte-for-byte from /workspace/ceo_tier/ceo_tier_card_tall_2026-12-12.png.
# Mark asked on 2026-12-12 (via Steve) to replace the Dec 7 card. Never replace
# it with the wide card, a native export, or a table render. STYLE_LOCKED_PNGS
# and KEEP_MANUAL_PNGS block the importer, thumbs, and Charts of the day from
# swapping in another image. Later edits are synced monthly by
# scripts/sync_ceo_tier.py.
# ("bot3", 318084443) is "SpaceX Free Cash Flow" in My Bot's Sheets: it has a
# native column chart, but the library PNG is Steve's quarterly Python render
# (cream background, purple bars, shaded estimates band). KEEP_MANUAL_PNGS
# blocks Monday's native export from overwriting that PNG. The tab is real, so
# the catalog row is not sheetless and Open in Sheets stays on.
# Script: /workspace/fcf/plot_spcx_only.py.
# ("bot3", 1027111563) is "SpaceX Capex" in My Bot's Sheets: it has a native
# column chart, but the library PNG is Steve's quarterly Python render (cream
# background, purple bars, shaded estimates band, no subtitle). KEEP_MANUAL_PNGS
# blocks Monday's native export from overwriting that PNG. The tab is real, so
# the catalog row is not sheetless and Open in Sheets stays on.
# Script: /workspace/fcf/plot_spcx_capex.py.
# ("bot3", 1921102868) is "Share Count Change" in My Bot's Sheets: it has two
# native line charts, but the library PNG is Steve's Python render of the full
# comparison (title only, no subtitle). KEEP_MANUAL_PNGS blocks Monday's native
# export from overwriting that PNG. The tab is real, so the catalog row is not
# sheetless and Open in Sheets stays on. Script: /workspace/buybacks/plot_shares.py.
# ("bot3", 970035917) is "Buybacks TTM" in My Bot's Sheets: it has a native
# column chart, but the library PNG is Steve's Python render (title only, no
# subtitle). KEEP_MANUAL_PNGS blocks Monday's native export from overwriting
# that PNG. The tab is real, so the catalog row is not sheetless and Open in
# Sheets stays on. Script: /workspace/buybacks/plot_buybacks.py.
# ("bot2", 978808662) is "84 STRC buybacks share of volume" in bot
# experiments 2: it has a native column chart, but the library PNG is Steve's
# Python render (orange bars, 0-100% axis, end labels, @thepowerfulHRV).
# KEEP_MANUAL_PNGS blocks Monday's native export from overwriting that PNG.
# The tab is real, so the catalog row is not sheetless and Open in Sheets
# stays on. Script: /workspace/strc_buyback_share/plot_strc_buyback_share.py.
# ("bot3", 922821390) is "Nasdaq-100 Forward PE" in My Bot's Sheets: it has a
# native line chart, but the library PNG is Steve's Python render (black
# background, right-hand axis with x suffixes, current-level dashed line).
# KEEP_MANUAL_PNGS blocks Monday's native export from overwriting that PNG.
# The tab is real, so the catalog row is not sheetless and Open in Sheets
# stays on. Script: /workspace/ndx_fwd_pe/render.py.
# ("bot2", 73869283) is "93 BTC treasury buys vs sales" in bot experiments 2:
# it has two native charts (bought vs sold, 4-wk rolling ratio), but the
# library PNG is Steve's Python render of weekly net BTC flows over the last
# 3 months (green/red bars, title only, no watermark). KEEP_MANUAL_PNGS
# blocks Monday's native export from overwriting that PNG. The tab is real,
# so the catalog row is not sheetless and Open in Sheets stays on.
# Script: /workspace/btc_treasury_buys_sales_2026-11-11/plot_net_3m.py.
# ("bot2", 572335799) is "95 Tesla revenue by year" in bot experiments 2:
# it has a native column chart, but the library PNG is Steve's Python render
# (red bars, cream background, shaded estimates band, no watermark).
# KEEP_MANUAL_PNGS blocks Monday's native export from overwriting that PNG.
# The tab is real, so the catalog row is not sheetless and Open in Sheets
# stays on. Script: /workspace/tsla_revenue/plot_tsla_revenue.py.
# ("bot3", 19854586) is "Options OI % of Market Cap" in My Bot's Sheets: it has a
# native column chart, but the library PNG is Steve's monthly Python render
# (black / X-dark background, grey bars, MSTR in orange). KEEP_MANUAL_PNGS
# blocks Monday's native export from overwriting that PNG. The tab is real, so
# the catalog row is not sheetless and Open in Sheets stays on.
# Script: /workspace/options_oi/make_png.py. Steve re-screens on the 5th of
# each month and sends a new PNG; swap steps are in README.md.
# ("bot3", 1642407363) is "Tesla Delivery Growth" in My Bot's Sheets: it has a
# native column chart, but the library PNG is Steve's static annual Python
# render (cream background, teal positive bars, terracotta negative bars for
# 2024 and 2025). The native chart cannot color negative bars red.
# KEEP_MANUAL_PNGS blocks Monday's native export from overwriting that PNG.
# The tab is real, so the catalog row is not sheetless and Open in Sheets
# stays on. There is no refresh routine. Script:
# /workspace/tesla_deliveries/tesla_delivery_growth.py.
# ("bot3", 573914758) is "TSLA Quarterly Deliveries" in My Bot's Sheets: it
# has two native column charts ("Tesla Deliveries by Quarter", n=1, chart
# 1968962205, and "Tesla Deliveries by Year", n=2, chart 316680809), but
# the library PNGs are Steve's Python renders (red bars, Q1 2018–Q3 2026
# quarterly and 2018–2025 plus 2026 YTD annual) from Tesla P&D 8-Ks and
# 10-Ks. KEEP_MANUAL_PNGS blocks Monday's native export from overwriting
# those PNGs. The tab is real, so the catalog row is not sheetless and
# Open in Sheets stays on. Steve re-renders both PNGs after each Tesla
# delivery release. Script: /workspace/tsla_qdeliv/plot.py (reads data.py
# in the same folder). Chartmaker never runs or edits that script.
# ("bot3", 514941984) is "TSLA CapEx" in My Bot's Sheets: it has a native
# column chart, but the library PNG is Steve's Python render of Tesla
# quarterly capex in $ millions, Q1 2018–Q3 2026, from the cash-flow
# statement (purchases of property and equipment). KEEP_MANUAL_PNGS blocks
# Monday's native export from overwriting that PNG. The tab is real, so the
# catalog row is not sheetless and Open in Sheets stays on. Script:
# /workspace/tsla_earn/plot.py (reads data.py). Chartmaker never runs or
# edits that script.
# ("bot3", 1284634184) is "TSLA Energy Gross Margin" in My Bot's Sheets: it
# has a native column chart, but the library PNG is Steve's Python render
# of Tesla Energy generation and storage gross margin, Q1 2018–Q3 2026,
# from 10-Q / 10-K MD&A. KEEP_MANUAL_PNGS blocks Monday's native export
# from overwriting that PNG. The tab is real, so the catalog row is not
# sheetless and Open in Sheets stays on. Same script as TSLA CapEx.
# ("bot3", 1898460187) is "TSLA Energy Revenue" in My Bot's Sheets: it has
# a native column chart, but the library PNG is Steve's Python render of
# Tesla Energy generation and storage revenue in $ millions, Q1 2018–Q3
# 2026, from 10-Q / 10-K MD&A. KEEP_MANUAL_PNGS blocks Monday's native
# export from overwriting that PNG. The tab is real, so the catalog row is
# not sheetless and Open in Sheets stays on. Same script as TSLA CapEx.
# ("bot3", 1146551181) is "Bitcoin Monthly returns" in My Bot's Sheets: no
# native chart. A heatmap table (years 2013-current newest-first by month,
# static green #51CC8B / red #FB7171 fills, gray Average and Median rows,
# @thepowerfulHRV). Steve owns the cells and refreshes them on the 1st of each
# month (routine bitcoin-monthly-returns-monthly-update). The library PNG is a
# Python render of the sheet's displayed values; Monday's exporter skips the
# tab because it is chartless. Script: /workspace/btc_monthly_returns_table/render.py.
# ("bot3", 1231662205) is "Worst Bitcoin Quarters", from the My Bot's Sheets
# tab "BTC Quarterly Declines": a dark table of the worst calendar-quarter
# Bitcoin declines since Q4 2014 and their forward returns. The library name
# stays "Worst Bitcoin Quarters" across catalog rebuilds. The native Python
# refresh is native_charts/btc_worst_quarters.py; KEEP_MANUAL_PNGS blocks
# Monday's importer from overwriting the PNG.
# ("bot3", 1088933824) is "SPCX Largest Shareholders" in My Bot's Sheets: no
# native chart. A top-10 13F institutional holders table (Q3 2026 vs Q2 2026,
# valued at the latest close). The sheet is refreshed on the same quarterly
# cadence as MSTR Largest Shareholders (the 17th of February, May, August and
# November, a couple of days after the 13F deadline). Notes:
# /workspace/spcx_holders/REFRESH.md. The library PNG is Steve's dark
# "Who Owns SpaceX (SPCX)?" card from /workspace/spcx_holders/png_x.py.
# Never replace it with a plain sheet-table render. STYLE_LOCKED_PNGS and
# KEEP_MANUAL_PNGS block the importer, thumbs, and Charts of the day from
# swapping in another image. Monday's exporter already skips the tab because
# it is chartless. The tab is real, so the catalog row is not sheetless and
# Open in Sheets stays on.
# ("bot3", 55678636) is "TSLA Largest Shareholders" in My Bot's Sheets: no
# native chart. A top-10 13F institutional holders table (Q3 2026 vs Q2
# 2026, valued at the latest close). Same quarterly cadence as MSTR /
# SPCX Largest Shareholders (the 17th of February, May, August and
# November). Notes: /workspace/tsla_holders/REFRESH.md. The library PNG
# is Steve's dark "Who Owns Tesla (TSLA)?" card from
# /workspace/tsla_holders/png_x.py. Never replace it with a plain
# sheet-table render. STYLE_LOCKED_PNGS and KEEP_MANUAL_PNGS block the
# importer, thumbs, and Charts of the day from swapping in another
# image. Monday's exporter already skips the tab because it is
# chartless. The tab is real, so the catalog row is not sheetless and
# Open in Sheets stays on.
# ("bot3", 723768963) is "BTC ETF Largest Holders" in My Bot's Sheets:
# no native chart. A top-10 13F table of US spot bitcoin ETF holdings
# converted to BTC (Q3 2026 vs Q2 2026, valued at the latest BTC close).
# Same quarterly cadence. Notes: /workspace/btc_etf_holders/REFRESH.md.
# The library PNG is Steve's dark "Who Owns Bitcoin on Wall Street?"
# card from /workspace/btc_etf_holders/png_x.py. Never replace it with
# a plain sheet-table render. STYLE_LOCKED_PNGS and KEEP_MANUAL_PNGS
# block the importer, thumbs, and Charts of the day from swapping in
# another image. Monday's exporter already skips the tab because it is
# chartless. The tab is real, so the catalog row is not sheetless and
# Open in Sheets stays on.
# ("bot3", 1496030446) is "MSTR Largest Shareholders" in My Bot's Sheets: no
# native chart. A top-10 13F institutional holders table (Q3 2026 vs Q2
# 2026, valued at the latest close). Refreshed on the 17th of February,
# May, August and November, a couple of days after the 13F deadline.
# Notes: /workspace/mstr_holders/REFRESH.md. The library PNG is Steve's
# dark "Who Owns Strategy (MSTR)?" card from
# /workspace/mstr_holders/png_x_v3.py. Never replace it with a plain
# sheet-table render (including render.py, png.py, or png_q3.py).
# STYLE_LOCKED_PNGS and KEEP_MANUAL_PNGS block the importer, thumbs, and
# Charts of the day from swapping in another image. Monday's exporter
# already skips the tab because it is chartless. The tab is real, so the
# catalog row is not sheetless and Open in Sheets stays on.
# ("bot3", 9000000005) is "Bitcoin treasury companies: monthly net BTC flows":
# Steve's monthly Python render of aggregate net BTC bought minus sold, Dec
# 2024 through the latest complete month, from CoinGecko's public treasury
# transaction history (green net-buying / red net-selling bars, no source
# footnote, no watermark). There is no Google Sheet tab. The gid is reserved
# above Google's int32 sheetId max (SYNTHETIC_GID_MIN), so it cannot collide
# with a real tab. KEEP_MANUAL_PNGS blocks any import from overwriting the
# PNG. The catalog row is sheetless so Open in Sheets is hidden. This is
# not bx2 tab 94 (per-company monthly flows, gid 855902063) and not tab 93
# (weekly net flows, gid 73869283). Steve's routine "Treasury monthly net
# BTC flows chart" refreshes the CSV/PNG on the 5th of each month at about
# 11:30 AM ET. Script: /workspace/treasury_flows/plot_monthly.py.
# ("bot3", 9000000006) is "November Firearm Background Checks (NSSF-Adjusted
# NICS)": Steve's Python bar chart of NSSF-adjusted NICS checks in November
# of each year, 2015–2026 (latest bar highlighted). There is no Google Sheet
# tab. The gid is reserved above Google's int32 sheetId max
# (SYNTHETIC_GID_MIN), so it cannot collide with a real tab.
# KEEP_MANUAL_PNGS blocks any import from overwriting the PNG. The catalog
# row is sheetless so Open in Sheets is hidden. Chartmaker does not add a
# footnote or watermark. Steve refreshes the PNG on the 3rd of each month
# (from January the bar file is named for the month just ended) and pings
# after each re-render; Chartmaker is not wired into a routine. Script:
# /workspace/nics/plot.py. Chartmaker never runs or edits that script.
# ("bot3", 9000000007) is "Monthly Firearm Background Checks (NSSF-Adjusted
# NICS)": Steve's Python line chart of monthly NSSF-adjusted NICS, January
# 2019 through November 2026 (latest month highlighted). There is no Google
# Sheet tab. The gid is reserved above Google's int32 sheetId max
# (SYNTHETIC_GID_MIN), so it cannot collide with a real tab.
# KEEP_MANUAL_PNGS blocks any import from overwriting the PNG. The catalog
# row is sheetless so Open in Sheets is hidden. Chartmaker does not add a
# footnote or watermark. Steve refreshes /workspace/nics/nics_monthly.png
# on the 3rd of each month and pings after each re-render; Chartmaker is
# not wired into a routine. Same script as 9000000006.
# Library PNGs that must stay in a specific rendered style. Chartmaker must
# never replace these with a native Sheets table export or a generic table
# render: the Monday importer (KEEP_MANUAL_PNGS also lists them), the thumbs
# script, and Charts of the day all honor this set.
# ("bot3", 9000000011) is "Cost to insure AI borrowers' debt: 5-year CDS
# (bps)": Steve's static matplotlib line chart of 5-year CDS spreads, Apr to
# Dec 2026, for Oracle, SpaceX, Broadcom, Nvidia, Meta, Alphabet, Amazon,
# the US IG CDS index and Microsoft. There is no Google Sheet tab in any of
# the three workbooks, so the catalog row is sheetless and Open in Sheets is
# hidden. The gid is the next reserved sheetless gid after 9000000010. The
# library PNG is copied byte-for-byte from the fixed path
# /workspace/ai_cds/ai_cds_line_chart.png, which Steve re-renders monthly on
# the 12th around 10:47 AM ET. Mark asked on 2026-12-11 (via Steve) to put
# it in Chartmaker. Never replace it with a native export or a table render.
# STYLE_LOCKED_PNGS and KEEP_MANUAL_PNGS block the importer, thumbs, and
# Charts of the day from swapping in another image. The monthly refresh is
# scripts/sync_ai_cds.py.
# ("bot3", 9000000012) is "US interest expense on federal debt ($B, fiscal
# year)": Steve's static matplotlib column chart of US gross interest expense,
# FY18-FY26 actuals (U.S. Treasury Fiscal Data) plus OMB FY2027 budget
# estimates for FY27-FY31. There is no Google Sheet tab in any of the three
# workbooks, so the catalog row is sheetless and Open in Sheets is hidden.
# The gid is the next reserved sheetless gid after 9000000011. The library
# PNG is copied byte-for-byte from the fixed path
# /workspace/us_interest/steve/us_interest_latest.png, which Steve overwrites
# rarely (next, when OMB's FY2028 budget comes out in early 2027). Mark asked
# on 2026-12-11 (via Steve) to put it in Chartmaker. The older bot experiments
# 2 tab "89 US interest expense" (gid 1135406116) has the same title but shows
# actuals only, FY2018-FY2026; it stays as it is. Never replace this PNG with
# a native export or a table render. STYLE_LOCKED_PNGS and KEEP_MANUAL_PNGS
# block the importer, thumbs, and Charts of the day from swapping in another
# image. The refresh is scripts/sync_us_interest.py.
# ("bot3", 1831652715) is "BTC Rating" in My Bot's Sheets: no native chart.
# The library PNG is Steve's static HTML-rendered table "Bitcoin-Backed
# Preferreds: BTC Rating" (cream background, one row per preferred, BTC
# Rating column highlighted), copied from the fixed path
# /workspace/btc_rating_x/btc_rating_latest.png, which Steve re-renders and
# overwrites every Monday around 2 PM ET. Mark asked on 2026-12-11 (via
# Steve) to put it in Chartmaker. Never replace it with a native Sheets
# export or a plain sheet-table render. STYLE_LOCKED_PNGS and
# KEEP_MANUAL_PNGS block the importer, thumbs, and Charts of the day from
# swapping in another image. The weekly refresh is
# scripts/sync_btc_rating.py. The tab is real, so the catalog row is not
# sheetless and Open in Sheets stays on.
# ("bot3", 1088933824) is Steve's dark "Who Owns SpaceX (SPCX)?" card
# (/workspace/spcx_holders/png_x.py). Mark asked that Chartmaker keep this
# format when the chart or the site is updated.
# ("bot3", 55678636) is Steve's dark "Who Owns Tesla (TSLA)?" card
# (/workspace/tsla_holders/png_x.py). Same rule.
# ("bot3", 723768963) is Steve's dark "Who Owns Bitcoin on Wall Street?"
# card (/workspace/btc_etf_holders/png_x.py). Same rule.
# ("bot3", 9000000014/15/16) are "MSTR/SPCX/TSLA Weekly Candles": the same
# style of chart for MSTR, SPCX and TSLA (Yahoo Finance weekly OHLC), from
# /workspace/btc_weekly_candles/{mstr,spcx,tsla}_weekly_candles.png, added
# 2026-12-13 (Mark via Steve). All four are synced together by
# scripts/sync_weekly_candles.py.
# ("bot3", 9000000013) is "Bitcoin Weekly Candles": Steve's static Python
# candlestick chart of the last 12 completed weekly BTC-USD candles from
# Coinbase (black background, native 16:9 landscape, 2400x1350). There is no
# Google Sheet tab in any of the three workbooks, so the catalog row is
# sheetless and Open in Sheets is hidden. The gid is the next reserved
# sheetless gid after 9000000012. The library PNG is copied byte-for-byte
# from the fixed path /workspace/btc_weekly_candles/btc_weekly_candles.png,
# which Steve's routine "BTC weekly candlestick chart" overwrites in place
# every Sunday around 8:15-8:35 PM ET. Mark asked on 2026-12-13 (via Steve)
# to put it in Chartmaker. Never replace this PNG with a native export or a
# table render. STYLE_LOCKED_PNGS and KEEP_MANUAL_PNGS block the importer,
# thumbs, and Charts of the day from swapping in another image. The weekly
# refresh is scripts/sync_btc_weekly_candles.py.
# ("bot3", 9000000017) is "Share count change since Q1 2021 (%) — MSTR & ASST":
# Steve's static matplotlib two-panel chart of MSTR and ASST (Strive, formerly
# Asset Entities) share count change, Q1 2021 to Q3 2026, from SEC 10-Q/10-K
# cover pages (ASST bottom panel on a symlog scale). There is no Google Sheet
# tab in any of the three workbooks, so the catalog row is sheetless and Open
# in Sheets is hidden. The gid is the next reserved sheetless gid after
# 9000000016. The library PNG is copied byte-for-byte from
# /workspace/share_count_mstr_asst/share_count_change_MSTR_ASST.png (script
# /workspace/share_count_mstr_asst/plot_share_count_mstr_asst.py). The data
# changes quarterly after 10-Q/10-K filings; no recurring sync is set up.
# Mark asked on 2026-12-17 (via Steve) to put it in Chartmaker. Distinct from
# bot3 1921102868 "Share Count Change" (hyperscalers, NVDA/AAPL/SPCX). Never
# replace this PNG with a native export or a table render. STYLE_LOCKED_PNGS
# and KEEP_MANUAL_PNGS block the importer, thumbs, and Charts of the day from
# swapping in another image.
# ("bot3", 9000000018) is "Used Tesla average price (1Y) — CarGurus": Steve's static
# matplotlib chart of the CarGurus Used Car Price Index daily Tesla series,
# Dec 15, 2025 to Dec 16, 2026 (latest $33,316, +22.5% YoY vs $27,193 on
# Dec 16, 2025). There is no Google Sheet tab in any of the three workbooks,
# so the catalog row is sheetless and Open in Sheets is hidden. The gid is
# the next reserved sheetless gid after 9000000017. The library PNG
# (2240x1344) is copied byte-for-byte from
# /workspace/used_tesla_cargurus/used_tesla_cargurus_yoy.png (script
# /workspace/used_tesla_cargurus/plot_used_tesla_cargurus.py). No recurring
# sync is set up. Mark asked on 2026-12-18 (via Steve) to put it in
# Chartmaker. Never replace this PNG with a native export or a table render.
# STYLE_LOCKED_PNGS and KEEP_MANUAL_PNGS block the importer, thumbs, and
# Charts of the day from swapping in another image.
# ("bot3", 1496030446) is Steve's dark "Who Owns Strategy (MSTR)?" card
# (/workspace/mstr_holders/png_x_v3.py). Same rule.
STYLE_LOCKED_PNGS = {
    ("bot3", 1088933824),  # SPCX Largest Shareholders (Steve's Who Owns SpaceX card)
    ("bot3", 55678636),  # TSLA Largest Shareholders (Steve's Who Owns Tesla card)
    ("bot3", 723768963),  # BTC ETF Largest Holders (Steve's Who Owns Bitcoin card)
    ("bot3", 1496030446),  # MSTR Largest Shareholders (Steve's Who Owns Strategy card)
    ("bot3", 1831652715),  # BTC Rating (Steve's HTML-rendered "Bitcoin-Backed Preferreds: BTC Rating" table)
    ("bot3", 9000000011),  # Cost to insure AI borrowers' debt: 5-year CDS (bps) (Steve's matplotlib render; style-locked)
    ("bot3", 9000000012),  # US interest expense on federal debt ($B, fiscal year) (Steve's matplotlib render; style-locked)
    ("bot3", 9000000004),  # Founder-CEO Tier List (Steve's tall Python card; style-locked since 2026-12-12)
    ("bot3", 9000000013),  # Bitcoin Weekly Candles (Steve's Python render; sheetless, style-locked)
    ("bot3", 9000000014),  # MSTR Weekly Candles (Steve's Python render; sheetless, style-locked)
    ("bot3", 9000000015),  # SPCX Weekly Candles (Steve's Python render; sheetless, style-locked)
    ("bot3", 9000000016),  # TSLA Weekly Candles (Steve's Python render; sheetless, style-locked)
    ("bot3", 9000000017),  # Share count change since Q1 2021 (%) — MSTR & ASST (Steve's matplotlib render; sheetless, style-locked)
    ("bot3", 9000000018),  # Used Tesla average price (1Y) — CarGurus (Steve's matplotlib render; sheetless, style-locked)
    ("bot3", 9000000019),  # Strategy (MSTR) mNAV daily close (Strategy MCP; native Python, sheetless)
    ("bot3", 9000000020),  # Strategy (MSTR) short interest % (FINRA via Strategy MCP; native Python, sheetless)
    ("bot3", 9000000021),  # Strategy (MSTR) Amplification (Strategy MCP; native Python, sheetless)
    ("bot3", 9000000022),  # Strategy (MSTR) BTC Yield & BTC Gain (Year to Date) (Strategy MCP; native Python, sheetless)
    ("bot3", 9000000023),  # Strategy (MSTR) BTC Hurdle, Breakeven & Floor ARR (Strategy MCP; native Python, sheetless)
    ("bot3", 9000000024),  # Bitcoin's realized volatility vs. Semiconductors, Nasdaq-100 & Gold (Coinbase/Yahoo; native Python, sheetless)
    ("bot3", 9000000025),  # US spot Bitcoin ETFs: weekly & cumulative net flows (Farside; native Python, sheetless)
    ("bot3", 9000000026),  # Global humanoid robot production by manufacturer (Omdia/SAG CSV; native Python, sheetless)
    ("bot3", 9000000027),  # Bitcoin vs. Nasdaq-100: 90-day correlation of daily returns (Yahoo; native Python, sheetless)
    ("bot3", 9000000028),  # Foreign Holdings of U.S. Treasuries ($B) (Treasury TIC; native Python, sheetless)
    ("bot3", 9000000029),  # S&P 500 Forward P/E (History of Market; native Python, sheetless)
    ("bot3", 9000000030),  # S&P 500 Returns By Year (native Python, sheetless)
    ("bot3", 9000000032),  # Gold Returns By Year
    ("bot3", 9000000033),  # Days to Add Each $1 Trillion of U.S. National Debt
    ("bot3", 9000000039),  # U.S. Treasury General Account (TGA) Cash Balance
    ("bot3", 9000000040),  # Tesla ($TSLA) Returns By Year
    ("bot3", 9000000041),  # Bitcoin's Returns After a Down Year
    ("bot3", 9000000042),  # Bitcoin's 10 Worst Days Since 2014
    ("bot3", 9000000043),  # Bitcoin 14-Day RSI
    ("bot3", 9000000044),  # Bitcoin's 2026 Return by Currency
    ("bot3", 9000000045),  # Bitcoin Mining Pool Concentration
    ("bot3", 9000000046),  # Bitcoin Difficulty Adjustments
    ("bot3", 9000000047),  # Crypto Fear & Greed Index
    ("bot3", 9000000048),  # CME Bitcoin Futures Open Interest
    ("bot3", 9000000049),  # Strategy (MSTR) Returns By Year
    ("bot3", 9000000050),  # Corporate Bitcoin Holdings by Country
    ("bot3", 9000000051),  # Tesla vs. SpaceX Bitcoin Holdings
    ("bot3", 9000000052),  # Strategy Insider Open-Market Trades
    ("bot3", 9000000053),  # Strategy Software Revenue by Year
    ("bot3", 9000000054),  # Coinbase Annual Revenue
    ("bot3", 9000000055),  # Autonomous Vehicle Crash Reports by Company
    ("bot3", 9000000056),  # Uber ($UBER) Returns By Year
    ("bot3", 9000000057),  # SpaceX Launches by Launch Site
    ("bot3", 9000000058),  # SpaceX Cash vs. Long-Term Debt
    ("bot3", 9000000059),  # Big Tech Quarterly Interest Expense
    ("bot3", 9000000060),  # Big Tech Investments in Private Companies
    ("bot3", 9000000061),  # Debt Ceiling Headroom
    ("bot3", 9000000062),  # U.S. Treasury Debt Maturing by Year
    ("bot3", 9000000063),  # Federal Debt per US Resident
    ("bot3", 9000000064),  # US Customs Duty Collections
    ("bot3", 9000000065),  # Federal Funds Target Rate (Upper Bound)
    ("bot3", 9000000066),  # S&P 500 Maximum Drawdown Each Year
    ("bot3", 9000000067),  # SpaceX revenue vs. capex ($bn)
    ("bot3", 9000000068),  # Tesla revenue vs. capex ($bn)
    ("bot3", 9000000069),  # Bitcoin Yearly Candles
    ("bot3", 9000000070),  # YoY Change in US Public Debt
    ("bot3", 9000000081),  # Sector Performance, Last 12 Months
    ("bot3", 9000000082),  # US dollar strength
    ("bot3", 9000000083),  # US Dollar Index (DXY)
}

def style_locked(book, gid):
    """True when the library PNG for this tab must keep its locked style."""
    try:
        return (str(book), int(gid)) in STYLE_LOCKED_PNGS
    except (TypeError, ValueError):
        return False

# Real Sheet tabs that are plain tables with no embedded chart and no
# Chartmaker PNG. The catalog row stays (Open in Sheets stays on) and is
# marked tableOnly. import_full_pngs, sheets_thumbs, and cotd_build must
# not add or keep a library image for these gids.
# ("bot3", 996995418) is "STRC ATM" in My Bot's Sheets. Mark asked on
# 2026-12-03 that Chartmaker show it table-only, no image; the old library
# PNG was a one-off week-of-10/26-10/30 snapshot.
TABLE_ONLY_TABS = {
    ("bot3", 996995418),  # STRC ATM
}
TABLE_ONLY_NOTES = {
    ("bot3", 996995418): "Table only — no Chartmaker image. Open this tab in Sheets.",
}

def table_only(book, gid):
    """True when this tab must stay in the library with no PNG or thumbnail."""
    try:
        return (str(book), int(gid)) in TABLE_ONLY_TABS
    except (TypeError, ValueError):
        return False

# A later catalog rebuild must not drop these.
PINNED_TABS = {
    ("bot3", 874288811): "Central Bank Ranking",
    ("bot3", 797114604): "NASDAQ Returns by Year",
    ("bot3", 819961031): "BTC Returns by Year",
    ("bot3", 197035552): "Waymo vs Tesla Robotaxi Fleets",
    ("bot2", 855902063): "94 BTC treasury monthly flows",
    ("bot3", 1408701012): "Waymo vs Tesla Texas",
    ("bot3", 9000000001): "Tesla Robotaxi service area (sq mi)",
    ("bot3", 9000000008): "Tesla Robotaxi service area vs the 50 states",
    ("bot3", 9000000009): "Tesla Robotaxi service area vs countries",
    ("bot3", 9000000010): "Tesla Robotaxi miles driven autonomously",
    ("bot3", 9000000002): "Strategy's accretive swaps, week by week",
    ("bot3", 9000000003): "Hyperscaler free cash flow (incl. SpaceX)",
    ("bot3", 9000000004): "Founder-CEO Tier List",
    ("bot3", 318084443): "SpaceX Free Cash Flow",
    ("bot3", 1027111563): "SpaceX Capex",
    ("bot3", 1921102868): "Share Count Change",
    ("bot3", 970035917): "Buybacks TTM",
    ("bot2", 978808662): "84 STRC buybacks share of volume",
    ("bot3", 922821390): "Nasdaq-100 Forward PE",
    ("bot2", 73869283): "93 BTC treasury buys vs sales",
    ("bot2", 572335799): "95 Tesla revenue by year",
    ("bot2", 2038679142): "98 ETF buyers paper losses",
    ("bot2", 8440843): "99 TSLA per SPCX ratio",
    ("bot3", 19854586): "Options OI % of Market Cap",
    ("bot3", 1642407363): "Tesla Delivery Growth",
    ("bot3", 573914758): "TSLA Quarterly Deliveries",
    ("bot3", 514941984): "TSLA CapEx",
    ("bot3", 1284634184): "TSLA Energy Gross Margin",
    ("bot3", 1898460187): "TSLA Energy Revenue",
    ("bot3", 1146551181): "Bitcoin Monthly returns",
    ("bot3", 1231662205): "Worst Bitcoin Quarters",
    ("bot3", 1831652715): "BTC Rating",
    ("bot3", 1088933824): "SPCX Largest Shareholders",
    ("bot3", 9000000005): "Bitcoin treasury companies: monthly net BTC flows",
    ("bot3", 9000000006): "November Firearm Background Checks (NSSF-Adjusted NICS)",
    ("bot3", 9000000007): "Monthly Firearm Background Checks (NSSF-Adjusted NICS)",
    ("bot3", 9000000011): "Cost to insure AI borrowers' debt: 5-year CDS (bps)",
    ("bot3", 9000000012): "US interest expense on federal debt ($B, fiscal year)",
    ("bot3", 9000000013): "Bitcoin Weekly Candles",
    ("bot3", 9000000014): "MSTR Weekly Candles",
    ("bot3", 9000000015): "SPCX Weekly Candles",
    ("bot3", 9000000016): "TSLA Weekly Candles",
    ("bot3", 9000000017): "Share count change since Q1 2021 (%) — MSTR & ASST",
    ("bot3", 9000000018): "Used Tesla average price (1Y) — CarGurus",
    ("bot3", 9000000019): "Strategy (MSTR) mNAV — Daily Close (4:00 PM ET)",
    ("bot3", 9000000020): "Strategy (MSTR) Short Interest (% of Shares Outstanding)",
    ("bot3", 9000000021): "Strategy (MSTR) Amplification",
    ("bot3", 9000000022): "Strategy (MSTR) BTC Yield & BTC Gain (Year to Date)",
    ("bot3", 9000000023): "Strategy (MSTR) BTC Hurdle, Breakeven & Floor ARR",
    ("bot3", 9000000024): "Bitcoin's realized volatility vs. Semiconductors, Nasdaq-100 & Gold",
    ("bot3", 9000000025): "US spot Bitcoin ETFs: weekly & cumulative net flows",
    ("bot3", 9000000026): "Global humanoid robot production by manufacturer",
    ("bot3", 9000000027): "Bitcoin vs. Nasdaq-100: 90-day correlation of daily returns",
    ("bot3", 9000000028): "Foreign Holdings of U.S. Treasuries ($B)",
    ("bot3", 9000000029): "S&P 500 Forward P/E",
    ("bot3", 9000000030): "S&P 500 Returns By Year",
    ("bot3", 9000000032): "Gold Returns By Year",
    ("bot3", 9000000033): "Days to Add Each $1 Trillion of U.S. National Debt",
    ("bot3", 9000000039): "U.S. Treasury General Account (TGA) Cash Balance",
    ("bot3", 9000000040): "Tesla ($TSLA) Returns By Year",
    ("bot3", 9000000041): "Bitcoin's Returns After a Down Year",
    ("bot3", 9000000042): "Bitcoin's 10 Worst Days Since 2014",
    ("bot3", 9000000043): "Bitcoin 14-Day RSI",
    ("bot3", 9000000044): "Bitcoin's 2026 Return by Currency",
    ("bot3", 9000000045): "Bitcoin Mining Pool Concentration",
    ("bot3", 9000000046): "Bitcoin Difficulty Adjustments",
    ("bot3", 9000000047): "Crypto Fear & Greed Index",
    ("bot3", 9000000048): "CME Bitcoin Futures Open Interest",
    ("bot3", 9000000049): "Strategy (MSTR) Returns By Year",
    ("bot3", 9000000050): "Corporate Bitcoin Holdings by Country",
    ("bot3", 9000000051): "Tesla vs. SpaceX Bitcoin Holdings",
    ("bot3", 9000000052): "Strategy Insider Open-Market Trades",
    ("bot3", 9000000053): "Strategy Software Revenue by Year",
    ("bot3", 9000000054): "Coinbase Annual Revenue",
    ("bot3", 9000000055): "Autonomous Vehicle Crash Reports by Company",
    ("bot3", 9000000056): "Uber ($UBER) Returns By Year",
    ("bot3", 9000000057): "SpaceX Launches by Launch Site",
    ("bot3", 9000000058): "SpaceX Cash vs. Long-Term Debt",
    ("bot3", 9000000059): "Big Tech Quarterly Interest Expense",
    ("bot3", 9000000060): "Big Tech Investments in Private Companies",
    ("bot3", 9000000061): "Debt Ceiling Headroom",
    ("bot3", 9000000062): "U.S. Treasury Debt Maturing by Year",
    ("bot3", 9000000063): "Federal Debt per US Resident",
    ("bot3", 9000000064): "US Customs Duty Collections",
    ("bot3", 9000000065): "Federal Funds Target Rate (Upper Bound)",
    ("bot3", 9000000066): "S&P 500 Maximum Drawdown Each Year",
    ("bot3", 9000000067): "SpaceX revenue vs. capex ($bn)",
    ("bot3", 9000000068): "Tesla revenue vs. capex ($bn)",
    ("bot3", 9000000069): "Bitcoin Yearly Candles",
    ("bot3", 9000000070): "YoY Change in US Public Debt",
    ("bot3", 9000000081): "Sector Performance, Last 12 Months",
    ("bot3", 9000000082): "US dollar strength",
    ("bot3", 9000000083): "US Dollar Index (DXY)",
}
# Google Sheets sheetId is a non-negative int32 (max 2,147,483,647). A library
# gid at or above this value is synthetic and can never collide with a real tab.
SYNTHETIC_GID_MIN = 2147483648
# PNG-only pins with no Sheet tab. restore_pinned_tabs and apply_pinned_flags
# attach a chartList (so Charts of the day treats the row as a chart) and a
# sheetless flag (so Open in Sheets is hidden). The value is the chart title.
SHEETLESS_TABS = {
    ("bot3", 9000000001): "Tesla Robotaxi service area (sq mi)",
    ("bot3", 9000000008): "Tesla Robotaxi service area vs the 50 states",
    ("bot3", 9000000009): "Tesla Robotaxi service area vs countries",
    ("bot3", 9000000010): "Tesla Robotaxi miles driven autonomously",
    ("bot3", 9000000002): "Strategy's accretive swaps, week by week",
    ("bot3", 9000000003): "Hyperscaler free cash flow (incl. SpaceX)",
    ("bot3", 9000000004): "Founder-CEO Tier List",
    ("bot3", 9000000005): "Bitcoin treasury companies: monthly net BTC flows",
    ("bot3", 9000000006): "November Firearm Background Checks (NSSF-Adjusted NICS)",
    ("bot3", 9000000007): "Monthly Firearm Background Checks (NSSF-Adjusted NICS)",
    ("bot3", 9000000011): "Cost to insure AI borrowers' debt: 5-year CDS (bps)",
    ("bot3", 9000000012): "US interest expense on federal debt ($B, fiscal year)",
    ("bot3", 9000000013): "Bitcoin Weekly Candles",
    ("bot3", 9000000014): "MSTR Weekly Candles",
    ("bot3", 9000000015): "SPCX Weekly Candles",
    ("bot3", 9000000016): "TSLA Weekly Candles",
    ("bot3", 9000000017): "Share count change since Q1 2021 (%) — MSTR & ASST",
    ("bot3", 9000000018): "Used Tesla average price (1Y) — CarGurus",
    ("bot3", 9000000019): "Strategy (MSTR) mNAV — Daily Close (4:00 PM ET)",
    ("bot3", 9000000020): "Strategy (MSTR) Short Interest (% of Shares Outstanding)",
    ("bot3", 9000000021): "Strategy (MSTR) Amplification",
    ("bot3", 9000000022): "Strategy (MSTR) BTC Yield & BTC Gain (Year to Date)",
    ("bot3", 9000000023): "Strategy (MSTR) BTC Hurdle, Breakeven & Floor ARR",
    ("bot3", 9000000024): "Bitcoin's realized volatility vs. Semiconductors, Nasdaq-100 & Gold",
    ("bot3", 9000000025): "US spot Bitcoin ETFs: weekly & cumulative net flows",
    ("bot3", 9000000026): "Global humanoid robot production by manufacturer",
    ("bot3", 9000000027): "Bitcoin vs. Nasdaq-100: 90-day correlation of daily returns",
    ("bot3", 9000000028): "Foreign Holdings of U.S. Treasuries ($B)",
    ("bot3", 9000000029): "S&P 500 Forward P/E",
    ("bot3", 9000000030): "S&P 500 Returns By Year",
    ("bot3", 9000000032): "Gold Returns By Year",
    ("bot3", 9000000033): "Days to Add Each $1 Trillion of U.S. National Debt",
    ("bot3", 9000000039): "U.S. Treasury General Account (TGA) Cash Balance",
    ("bot3", 9000000040): "Tesla ($TSLA) Returns By Year",
    ("bot3", 9000000041): "Bitcoin's Returns After a Down Year",
    ("bot3", 9000000042): "Bitcoin's 10 Worst Days Since 2014",
    ("bot3", 9000000043): "Bitcoin 14-Day RSI",
    ("bot3", 9000000044): "Bitcoin's 2026 Return by Currency",
    ("bot3", 9000000045): "Bitcoin Mining Pool Concentration",
    ("bot3", 9000000046): "Bitcoin Difficulty Adjustments",
    ("bot3", 9000000047): "Crypto Fear & Greed Index",
    ("bot3", 9000000048): "CME Bitcoin Futures Open Interest",
    ("bot3", 9000000049): "Strategy (MSTR) Returns By Year",
    ("bot3", 9000000050): "Corporate Bitcoin Holdings by Country",
    ("bot3", 9000000051): "Tesla vs. SpaceX Bitcoin Holdings",
    ("bot3", 9000000052): "Strategy Insider Open-Market Trades",
    ("bot3", 9000000053): "Strategy Software Revenue by Year",
    ("bot3", 9000000054): "Coinbase Annual Revenue",
    ("bot3", 9000000055): "Autonomous Vehicle Crash Reports by Company",
    ("bot3", 9000000056): "Uber ($UBER) Returns By Year",
    ("bot3", 9000000057): "SpaceX Launches by Launch Site",
    ("bot3", 9000000058): "SpaceX Cash vs. Long-Term Debt",
    ("bot3", 9000000059): "Big Tech Quarterly Interest Expense",
    ("bot3", 9000000060): "Big Tech Investments in Private Companies",
    ("bot3", 9000000061): "Debt Ceiling Headroom",
    ("bot3", 9000000062): "U.S. Treasury Debt Maturing by Year",
    ("bot3", 9000000063): "Federal Debt per US Resident",
    ("bot3", 9000000064): "US Customs Duty Collections",
    ("bot3", 9000000065): "Federal Funds Target Rate (Upper Bound)",
    ("bot3", 9000000066): "S&P 500 Maximum Drawdown Each Year",
    ("bot3", 9000000067): "SpaceX revenue vs. capex ($bn)",
    ("bot3", 9000000068): "Tesla revenue vs. capex ($bn)",
    ("bot3", 9000000069): "Bitcoin Yearly Candles",
    ("bot3", 9000000070): "YoY Change in US Public Debt",
    ("bot3", 9000000081): "Sector Performance, Last 12 Months",
    ("bot3", 9000000082): "US dollar strength",
    ("bot3", 9000000083): "US Dollar Index (DXY)",
}
# Optional library notes / credit file for sheetless rows. apply_pinned_flags
# writes these onto the catalog row so a rebuild cannot drop the attribution.
SHEETLESS_NOTES = {
    ("bot3", 9000000004): (
        "Portraits from Wikimedia Commons (CC BY, CC BY-SA, and CC0; "
        "attribution requested). Abel Avellan is a silhouette placeholder "
        "because no freely licensed portrait was found."
    ),
}
SHEETLESS_CREDITS = {
    ("bot3", 9000000004): "sheets/full/bot3/9000000004.SOURCES.md",
}
# Python-rendered tables that sit on a tab next to its native charts. Monday's
# native export only sees embedded charts, so a cell-range table on such a tab
# never reaches the library by itself. Each entry here is appended to that
# tab's chartList on every catalog rebuild, as its own item with its own
# static/sheets/full/<book>/<gid>_<n>.png. n is fixed and kept high so a
# native chart added later (exported as "(4).png", "(5).png", ...) never
# lands on the same file; import_full_pngs skips these (book, gid, n) keys.
# ("bot3", 1099402183) is "Power Law" in My Bot's Sheets: three native charts
# plus the "Bitcoin Return to Power-Law Estimate" table at P86:T98 (live
# TODAY()/GOOGLEFINANCE formulas). PNG is the Python render from
# /workspace/power_law_table/render.py, refreshed by sync.py (requested by
# Mark 2026-11-24).
TAB_EXTRA_ITEMS = {
    ("bot3", 1099402183): [{"n": 9, "title": "Bitcoin Return to Power-Law Estimate"}],
}

# Google's default name for a chart with no real title: "Chart 1", "Chart 2", ...
# "Chart 01" is a real title some tests use and is not this placeholder.
UNTITLED_CHART = re.compile(r"^Chart\s+[1-9]\d?$")

def untitled_chart_title(title):
    """True when a chart has no real title. Empty, or Google's "Chart N" default."""
    text = " ".join(str(title or "").split())
    return (not text) or bool(UNTITLED_CHART.fullmatch(text))

def tab_excluded(book, gid):
    """True when a catalog or image refresh must not keep this workbook tab."""
    try:
        return (str(book), int(gid)) in EXCLUDED_TABS
    except (TypeError, ValueError):
        return False
NOTE = (
    "Offline tab list. Regenerate tabs with scripts/sheets_catalog.py. "
    "Search previews are compressed thumbnails under static/sheets/thumbs/, built by scripts/sheets_thumbs.py. "
    "The Sheets tab shows a thumbnail only while the search box has a query. "
    "View PNG and Download PNG open static/sheets/full/<book>/<gid>.png when that file is committed, "
    "and the thumbnail otherwise. Import full PNGs with scripts/import_full_pngs.py."
)
# book id + gid, relative to static/. Rejects anything that could escape the thumbs directory.
THUMB_REL = re.compile(r"^sheets/thumbs/([A-Za-z0-9][A-Za-z0-9_-]{0,24})/(\d+)\.jpg$")

def thumb_ok(book, gid, thumb, repo):
    """Return thumb if it names this tab and the JPEG is a real file inside static/sheets/thumbs."""
    m = THUMB_REL.fullmatch(str(thumb or ""))
    if not m or m.group(1) != book or int(m.group(2)) != int(gid): return None
    root = os.path.realpath(os.path.join(repo, "static", "sheets", "thumbs"))
    path = os.path.realpath(os.path.join(repo, "static", thumb))
    if os.path.commonpath([root, path]) != root: return None
    if not os.path.isfile(path) or os.path.getsize(path) <= 0: return None
    return thumb

def load_thumb_index(repo):
    """(book, gid) -> thumb path, plus the previous thumbsGenerated stamp. Missing catalog is empty."""
    dest = os.path.join(repo, "static", "sheets", "catalog.json")
    try: old = json.load(open(dest, encoding="utf-8"))
    except (OSError, ValueError): return {}, None
    keep = {}
    for t in old.get("tabs") or []:
        book, gid = t.get("book"), t.get("gid")
        if book is None or gid is None: continue
        ok = thumb_ok(str(book), gid, t.get("thumb"), repo)
        if ok: keep[(str(book), int(gid))] = ok
    stamp = old.get("thumbsGenerated")
    return keep, stamp if isinstance(stamp, str) and keep else None

def write_catalog(dest, doc):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest + ".tmp", "w", encoding="utf-8") as f: json.dump(doc, f, indent=1, ensure_ascii=False)
    os.replace(dest + ".tmp", dest)

def prune_thumbs(repo, tabs):
    """Delete JPEGs under static/sheets/thumbs that the catalog no longer references."""
    root = os.path.join(repo, "static", "sheets", "thumbs")
    if not os.path.isdir(root): return 0
    keep = {t.get("thumb") for t in tabs if t.get("thumb")}
    removed = 0
    for dirpath, dirnames, files in os.walk(root, topdown=False):
        for fn in files:
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, os.path.join(repo, "static")).replace(os.sep, "/")
            if rel not in keep and fn.lower().endswith(".jpg"):
                os.remove(full); removed += 1
        if dirpath != root and not os.listdir(dirpath):
            try: os.rmdir(dirpath)
            except OSError: pass
    return removed

def prune_excluded_assets(repo):
    """Delete thumb, full, and per-chart PNGs for tabs that must stay out of the library."""
    removed = []
    sheets = os.path.realpath(os.path.join(repo, "static", "sheets"))
    if not os.path.isdir(sheets):
        return removed
    for book, gid in sorted(EXCLUDED_TABS):
        gid = int(gid)
        rels = [
            "sheets/thumbs/%s/%d.jpg" % (book, gid),
            "sheets/full/%s/%d.png" % (book, gid),
        ]
        full_dir = os.path.join(repo, "static", "sheets", "full", str(book))
        if os.path.isdir(full_dir):
            prefix = "%d_" % gid
            for fn in os.listdir(full_dir):
                stem = fn[len(prefix):-4] if fn.startswith(prefix) and fn.lower().endswith(".png") else ""
                if stem.isdigit():
                    rels.append("sheets/full/%s/%s" % (book, fn))
        for rel in rels:
            path = os.path.realpath(os.path.join(repo, "static", rel))
            if os.path.commonpath([sheets, path]) != sheets:
                continue
            if os.path.isfile(path):
                os.remove(path)
                removed.append(rel)
    return removed

def _anchor_index(anchor, key):
    """Integer anchor index. A missing key is 0 (protobuf JSON drops zeros). None if the value is unusable."""
    if key not in anchor:
        return 0
    value = anchor[key]
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value

def chart_anchor(chart):
    """(rowIndex, columnIndex) from overlayPosition.anchorCell, or None when this chart has no anchor."""
    if not isinstance(chart, dict):
        return None
    pos = chart.get("position")
    if not isinstance(pos, dict):
        return None
    overlay = pos.get("overlayPosition")
    if not isinstance(overlay, dict):
        return None
    anchor = overlay.get("anchorCell")
    if not isinstance(anchor, dict):
        return None
    row = _anchor_index(anchor, "rowIndex")
    col = _anchor_index(anchor, "columnIndex")
    if row is None or col is None:
        return None
    return (row, col)

# Charts still on their tab but superseded by a newer chart (never exported, never built).
# bot1 148 BTC-Nasdaq correlation: old blank chart 1553413518 -> new chart 1980260704 (2026-12-08).
SUPERSEDED_CHART_IDS = {("bot1", 1553413518)}


def _superseded_chart(ch):
    try:
        return ("bot1", int(ch.get("chartId"))) in SUPERSEDED_CHART_IDS
    except (TypeError, ValueError, AttributeError):
        return False


def charts_sorted(sheet):
    """Charts in pngChartsSorted_ order, or None when a multi-chart tab lacks an anchor.

    Sort key is overlayPosition.anchorCell rowIndex, then columnIndex, then the
    original index in sheets[].charts[]. A tab with one chart, or none, does not
    need position and is returned as given.
    """
    charts = [c for c in (sheet.get("charts") or []) if not _superseded_chart(c)]
    if len(charts) <= 1:
        return charts
    keyed = []
    for i, ch in enumerate(charts):
        anchor = chart_anchor(ch)
        if anchor is None:
            return None
        keyed.append((anchor[0], anchor[1], i, ch))
    keyed.sort()
    return [row[3] for row in keyed]

def chart_text(ch):
    spec = ch.get("spec") or {} if isinstance(ch, dict) else {}
    title = spec.get("title") if isinstance(spec, dict) else ""
    if isinstance(title, dict):
        title = title.get("text") or ""
    return " ".join(str(title or "").split())

def chart_titles(sheet):
    """Unique titles in the same order as chart_list, capped at 6. None when chart_list is None."""
    charts = charts_sorted(sheet)
    if charts is None:
        return None
    out = []
    for ch in charts:
        title = chart_text(ch)
        if title and title not in out:
            out.append(title)
        if len(out) >= 6:
            break
    return out

def chart_list(sheet):
    """Every chart in on-sheet position order: [{"n": 1, "title": ...}].

    n matches the PNG export's (n) suffix (pngChartsSorted_: anchor row, then
    column, then the original charts[] index). None when a multi-chart tab has
    no anchor on every chart, so the caller must not invent numbers from API order.
    A single chart does not need a position.
    """
    charts = charts_sorted(sheet)
    if charts is None:
        return None
    return [{"n": i, "title": chart_text(ch)} for i, ch in enumerate(charts, 1)]

def one(doc):
    sid = str(doc.get("spreadsheetId") or "").strip()
    if not sid: sys.exit("dump is missing spreadsheetId")
    if sid in BY_ID: bid, name = BY_ID[sid]
    else:
        name = ((doc.get("properties") or {}).get("title") or sid).strip()
        bid = "x" + sid[:8]
    sheets = doc.get("sheets") or []
    sheets = sorted(sheets, key=lambda s: (s.get("properties") or {}).get("index") or 0)
    tabs, hidden, excluded = [], 0, 0
    for s in sheets:
        p = s.get("properties") or {}
        if p.get("hidden"): hidden += 1; continue
        title = str(p.get("title") or "").strip()
        gid = p.get("sheetId")
        if not title or gid is None: continue
        if tab_excluded(bid, gid):
            excluded += 1
            continue
        listed = chart_list(s)
        if listed is None:
            # Multi-chart tab with no anchors. Do not number it from API order.
            tabs.append({
                "book": bid, "tab": title, "gid": int(gid),
                "_unpositioned": True, "_ncharts": len(s.get("charts") or []),
            })
            continue
        row = {"book": bid, "tab": title, "gid": int(gid), "charts": chart_titles(s), "chartList": listed}
        tabs.append(row)
    return {"id": bid, "name": name, "spreadsheetId": sid,
            "url": f"https://docs.google.com/spreadsheets/d/{sid}/edit"}, tabs, hidden, excluded

def load_previous_tabs(repo):
    """(book, gid) -> catalog tab from the last catalog.json. Missing file is empty."""
    dest = os.path.join(repo, "static", "sheets", "catalog.json")
    try:
        old = json.load(open(dest, encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for t in old.get("tabs") or []:
        if not isinstance(t, dict):
            continue
        book, gid = t.get("book"), t.get("gid")
        if book is None or gid is None:
            continue
        try:
            out[(str(book), int(gid))] = t
        except (TypeError, ValueError):
            continue
    return out

def resolve_unpositioned(tabs, previous):
    """Keep the prior catalog row when a multi-chart tab has no anchors.

    A row marked _unpositioned is not given API-order numbers. When (book, gid)
    is already in the catalog, that entry is kept (thumbnail is reattached later).
    When it is not, the tab is left out. Returns (tabs, warnings).
    """
    out, warnings = [], []
    for t in tabs:
        if not t.get("_unpositioned"):
            out.append(t)
            continue
        try:
            key = (str(t.get("book")), int(t.get("gid")))
        except (TypeError, ValueError):
            warnings.append("multi-chart tab has no position data and no gid; left out")
            continue
        label = "%s gid %s (%s)" % (key[0], key[1], t.get("tab") or "")
        ncharts = t.get("_ncharts")
        prev = previous.get(key)
        if prev:
            row = dict(prev)
            row.pop("thumb", None)
            out.append(row)
            warnings.append(
                "%s: %s charts and no position data; kept the existing catalog entry" % (label, ncharts)
            )
        else:
            warnings.append(
                "%s: %s charts and no position data; no existing catalog entry, tab left out" % (label, ncharts)
            )
    return out, warnings

def restore_pinned_tabs(tabs, previous):
    """Reattach pinned table tabs omitted from a workbook dump.

    Returns (tabs, warnings). A pinned gid already in tabs is left alone.
    An excluded gid is never restored. When the previous catalog has the
    row, that entry is kept (thumbnail is reattached later). Otherwise a
    bare chartless catalog row is added so the tab is not left out.
    """
    have = set()
    for t in tabs or []:
        try:
            have.add((str(t.get("book")), int(t.get("gid"))))
        except (TypeError, ValueError):
            continue
    out = list(tabs or [])
    warnings = []
    for (book, gid), title in sorted(PINNED_TABS.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        key = (str(book), int(gid))
        if key in have or tab_excluded(book, gid):
            continue
        prev = previous.get(key) if isinstance(previous, dict) else None
        if prev:
            row = dict(prev)
            row.pop("thumb", None)
            if key in SHEETLESS_TABS and not tab_excluded(*key):
                chart_title = SHEETLESS_TABS[key]
                row["sheetless"] = True
                if not row.get("tab"):
                    row["tab"] = title
                if not row.get("charts"):
                    row["charts"] = [chart_title]
                if not row.get("chartList"):
                    row["chartList"] = [{"n": 1, "title": chart_title}]
            out.append(row)
            warnings.append(
                "%s gid %s (%s): missing from dump; kept the existing catalog entry"
                % (key[0], key[1], row.get("tab") or title)
            )
        else:
            row = {"book": key[0], "tab": title, "gid": key[1], "charts": [], "chartList": []}
            if key in SHEETLESS_TABS:
                chart_title = SHEETLESS_TABS[key]
                row["charts"] = [chart_title]
                row["chartList"] = [{"n": 1, "title": chart_title}]
                row["sheetless"] = True
            out.append(row)
            warnings.append(
                "%s gid %s (%s): missing from dump and no existing catalog entry; added the pinned table tab"
                % (key[0], key[1], title)
            )
    return out, warnings

def apply_pinned_flags(tabs):
    """Mark pinned table tabs so the Sheets 'Has a chart' filter still lists them."""
    for t in tabs or []:
        try:
            key = (str(t.get("book")), int(t.get("gid")))
        except (TypeError, ValueError):
            continue
        if key in PINNED_TABS and not tab_excluded(*key):
            t["pin"] = True
        if key == ("bot3", 1231662205) and not tab_excluded(*key):
            # Catalog-only rename; the Google Sheets tab keeps its original name.
            t["tab"] = "Worst Bitcoin Quarters"
        if key in SHEETLESS_TABS and not tab_excluded(*key):
            t["sheetless"] = True
            chart_title = SHEETLESS_TABS[key]
            if not t.get("charts"):
                t["charts"] = [chart_title]
            if not t.get("chartList"):
                t["chartList"] = [{"n": 1, "title": chart_title}]
            if key in SHEETLESS_NOTES:
                t["notes"] = SHEETLESS_NOTES[key]
            if key in SHEETLESS_CREDITS:
                t["credits"] = SHEETLESS_CREDITS[key]
        if key in TABLE_ONLY_TABS and not tab_excluded(*key):
            t["tableOnly"] = True
            t.pop("thumb", None)
            if key in TABLE_ONLY_NOTES:
                t["notes"] = TABLE_ONLY_NOTES[key]
    return tabs

def apply_tab_extra_items(tabs):
    """Append TAB_EXTRA_ITEMS (Python-rendered tables) to their tab's chartList.

    Idempotent: an item whose n is already listed with the same title is left
    alone. A native chart already holding that n is never replaced; the extra
    item is skipped with a warning so the clash gets fixed by hand. Returns
    (tabs, warnings).
    """
    warnings = []
    for t in tabs or []:
        try:
            key = (str(t.get("book")), int(t.get("gid")))
        except (TypeError, ValueError):
            continue
        extras = TAB_EXTRA_ITEMS.get(key)
        if not extras or tab_excluded(*key) or t.get("_unpositioned"):
            continue
        listed = t.get("chartList") if isinstance(t.get("chartList"), list) else []
        charts = t.get("charts") if isinstance(t.get("charts"), list) else []
        if not listed and charts:
            listed = [{"n": i, "title": c} for i, c in enumerate(charts, 1)]
        listed, charts = [dict(c) for c in listed], list(charts)
        for item in extras:
            n, title = int(item["n"]), str(item["title"])
            have = next((c for c in listed if isinstance(c, dict) and c.get("n") == n), None)
            if have is not None:
                if " ".join(str(have.get("title") or "").split()) != title:
                    warnings.append(
                        "%s gid %s (%s): chart %d already exists (%r); extra item %r not added"
                        % (key[0], key[1], t.get("tab") or "", n, have.get("title"), title)
                    )
                continue
            listed.append({"n": n, "title": title})
            charts.append(title)
        t["chartList"], t["charts"] = listed, charts
    return tabs, warnings

def build_catalog(dumps, repo, allow_partial):
    """Rewrite catalog.json from spreadsheet dumps. Returns (doc, warnings)."""
    books, tabs = [], []
    seen = set()
    for path in dumps:
        doc = json.load(open(path, encoding="utf-8"))
        book, rows, hidden, excluded = one(doc)
        if book["spreadsheetId"] in seen:
            sys.exit("duplicate spreadsheet " + book["spreadsheetId"])
        seen.add(book["spreadsheetId"])
        books.append(book)
        tabs.extend(rows)
        extra = f", {excluded} excluded" if excluded else ""
        n_hold = sum(1 for t in rows if t.get("_unpositioned"))
        hold_s = f", {n_hold} multi-chart without position" if n_hold else ""
        print(f"{book['name']}: {len(rows)} tabs ({hidden} hidden skipped{extra}{hold_s})")
    missing = [name for bid, name, sid in BOOKS if sid not in seen]
    if missing and not allow_partial:
        sys.exit("missing workbook dumps: " + ", ".join(missing))
    order = {bid: i for i, (bid, _, _) in enumerate(BOOKS)}
    books.sort(key=lambda b: (order.get(b["id"], 99), b["name"]))
    # Within each dump, tabs are already in sheet-index order. Regroup into book order.
    grouped = []
    for b in books:
        grouped.extend(t for t in tabs if t["book"] == b["id"])
    previous = load_previous_tabs(repo)
    grouped, warnings = resolve_unpositioned(grouped, previous)
    grouped, pin_warns = restore_pinned_tabs(grouped, previous)
    warnings.extend(pin_warns)
    grouped = apply_pinned_flags(grouped)
    grouped, extra_warns = apply_tab_extra_items(grouped)
    warnings.extend(extra_warns)
    # The Google Sheets tab stays, but its first chart was removed from Chartmaker.
    # Keep the original numbers of the remaining charts.
    for t in grouped:
        if t.get("book") == "bot3" and t.get("gid") == 729377719:
            t["chartList"] = [c for c in (t.get("chartList") or [])
                              if c.get("n") != 1 and c.get("title") != "MSTR Amplification"]
            t["charts"] = [c["title"] for c in t["chartList"] if c.get("title")][:6]
    if os.path.isdir(os.path.join(repo, "static", "sheets")):
        for rel in ("static/sheets/full/bot3/729377719.png", "static/sheets/data/bot3/729377719.json"):
            path = os.path.join(repo, rel)
            if os.path.isfile(path):
                os.remove(path)
    # Native charts keep their rendered titles; Google Sheets names are only a fallback.
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import catalog_titles
    catalog_titles.apply_native_titles(grouped, repo)
    for w in warnings:
        print("warning: " + w)
    kept, stamp = load_thumb_index(repo)
    n_thumb = 0
    for t in grouped:
        prev = kept.get((t["book"], t["gid"]))
        if prev:
            t["thumb"] = prev
            n_thumb += 1
    generated = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    doc = {"generated": generated, "note": NOTE}
    if stamp and n_thumb:
        doc["thumbsGenerated"] = stamp
    doc["books"] = books
    doc["tabs"] = grouped
    dest = os.path.join(repo, "static", "sheets", "catalog.json")
    write_catalog(dest, doc)
    dropped = prune_thumbs(repo, grouped)
    dropped_ex = prune_excluded_assets(repo)
    extra = f", {len(dropped_ex)} excluded assets removed" if dropped_ex else ""
    print(f"wrote {dest} ({len(grouped)} tabs, {n_thumb} thumbs kept, {dropped} orphan thumbs removed{extra})")
    return doc, warnings

def self_test():
    import shutil, tempfile
    sid = "1m_YlKV3YiOLy4b94xcBu04wkqlc7dBeUhlufw9f6mGY"
    def sheet(title, gid, chart=None, hidden=False):
        props = {"title": title, "sheetId": gid, "index": 0}
        if hidden:
            props["hidden"] = True
        charts = [{"spec": {"title": chart}}] if chart else []
        return {"properties": props, "charts": charts}
    doc = {
        "spreadsheetId": sid,
        "properties": {"title": "Bot experiments"},
        "sheets": [
            sheet("87 TSLA beta to Nasdaq", 333185169, "Tesla beta"),
            sheet("161 Nvidia P-S and P-E", 1547332232,
                  "Nvidia valuation: price-to-sales and trailing P/E (month-end)"),
            sheet("202 Nvidia revenue by geography", 643299192,
                  "Where Nvidia bills its sales: revenue share by customer billing location (quarterly)"),
            sheet("201 Nvidia data center revenue", 1476428159,
                  "Nvidia became a data-center company: quarterly revenue, data center vs everything else"),
            sheet("194 Nvidia vs Cisco 2000", 999, "Is Nvidia the new Cisco?"),
            sheet("158 Korea & Taiwan vs S&P", 1791345316,
                  "Asia's AI chip exporters: Korea (EWY) and Taiwan (EWT) vs the S&P 500"),
            sheet("163 Supercore vs core CPI", 1370617918,
                  "The Fed's 'supercore': services ex-shelter inflation vs core and headline CPI"),
            sheet("99 MSTR BTC per share", 1024131985,
                  "Strategy: bitcoin per diluted share vs share count (at each 8-K)"),
            sheet("160 China vs Mexico vs Taiwan", 171599627,
                  "Where US imports come from: China, Mexico and Taiwan (AI servers) shares, rolling 12 months"),
            sheet("98 MSTR vs BTC drawdowns", 292208014,
                  "Strategy vs bitcoin: drawdown from record close"),
            sheet("151 Big Tech capex vs Nvidia", 2119398138,
                  "AI spending loop: Microsoft+Alphabet+Amazon+Meta capex vs Nvidia revenue (trailing 4 quarters)"),
            sheet("223 Micron revenue & margin", 1584345646,
                  "The AI memory boom (HBM): Micron quarterly revenue and gross margin"),
            sheet("226 OpenAI vs Anthropic revenue", 1186940001,
                  "Reported revenue run-rates: OpenAI vs Anthropic (company statements & media; log scale)"),
            sheet("263 Tariff pass-through", 501919598,
                  "Are tariffs showing up in prices? Import-heavy goods CPI vs core CPI (Jan 2025 = 100)"),
            sheet("12 Breakeven vs CPI", 579853621,
                  "Inflation 3.35% vs market's 10-year expectation 2.29%"),
            sheet("122 Bond vol vs stock vol", 1308503061,
                  "Bond market fear vs stock market fear: MOVE ÷ VIX"),
            sheet("232 Quits vs wage growth", 748431671,
                  "Job-hopping predicts pay raises: quits rate vs wage growth (Atlanta Fed tracker)"),
            sheet("162 Factory construction boom", 254001772,
                  "Chips Act & AI fabs: real US manufacturing construction spending"),
            sheet("153 Big Tech capex intensity", 1238930141,
                  "Capex intensity: Big Tech capital spending as % of revenue (trailing 4Q)"),
            sheet("43 Nasdaq vs S&P ratio", 1835714359,
                  "Tech leadership: Nasdaq Composite ÷ S&P 500"),
            sheet("109 Equal vs cap-weight S&P", 492285771,
                  "Equal-weight vs cap-weight S&P 500: relative total return (RSP ÷ SPY)"),
            sheet("135 Real coffee & cocoa", 220064271,
                  "Coffee and cocoa prices adjusted for inflation (Aug 2026 dollars)"),
            sheet("173 Continuing/initial claims", 79264442,
                  "Hard to find a new job: continuing claims per initial claim (4-week averages)"),
            sheet("239 Foreign vs native-born jobs", 1755343475,
                  "Immigration and jobs: employment of foreign-born vs native-born workers (12-month average, Jan 2020 = 100)"),
            sheet("233 Older workers participation", 1067583608,
                  "Retirement wave: labor force participation of Americans 55+ vs prime-age (25–54)"),
            sheet("97 MSTR vol vs BTC vol", 1027143376,
                  "Strategy vs bitcoin: 30-day realized volatility"),
            sheet("54 Trimmed vs core PCE", 1718545259,
                  "Underlying inflation: Dallas Fed trimmed-mean PCE vs core PCE"),
            sheet("68 Trade balance % GDP", 1892662496,
                  "US trade balance as % of GDP (goods & services)"),
            sheet("227 Private AI lab valuations", 1459587255,
                  "Private AI lab valuations from funding rounds: OpenAI, Anthropic and xAI (post-money, as reported; log scale)"),
            sheet("119 Emerging markets vs US", 687897000,
                  "Emerging markets vs US stocks (EEM ÷ SPY, total return)"),
            sheet("86 TSLA vs Toyota+GM+Ford", 546391999,
                  "Tesla market cap vs Toyota, GM and Ford combined"),
            sheet("22 LTC & BCH in BTC", 195161343,
                  "Old altcoins priced in Bitcoin: LTC/BTC and BCH/BTC"),
            sheet("56 Food home vs away", 321339250,
                  "Groceries vs restaurants: food inflation YoY"),
            sheet("111 Value vs growth", 2128724732,
                  "Value vs growth: Russell 1000 Value ÷ Russell 1000 Growth (total return)"),
            sheet("191 Real gold price", 189736118,
                  "Gold in today's dollars: inflation-adjusted price vs the 1980 peak (Aug 2026 USD)"),
            sheet("295 Tesla vs GM vs Ford margins", 1981719475,
                  "Tesla's margin edge is gone: operating margin vs GM and Ford (trailing 4 quarters)"),
            sheet("159 Uranium & nuclear vs S&P", 519508812,
                  "Nuclear for AI power: uranium stocks vs the S&P 500 (Jan 2020 = 100)"),
            sheet("45 Euro spreads vs Bunds", 45161413,
                  "Euro-area 10-year spreads over Germany: Italy, Spain, France"),
            sheet("126 CCC vs BB spread", 567489150,
                  "Junk-bond quality gap: CCC spread minus BB spread"),
            sheet("204 Cloud operating margins", 601460115,
                  "Cloud profitability: operating margin of AWS vs Google Cloud (trailing 4 quarters)"),
            sheet("hidden junk", 5, "nope", hidden=True),
        ],
    }
    _book, tabs, hidden, excluded = one(doc)
    gids = [t["gid"] for t in tabs]
    assert gids == [999, 171599627, 1892662496], gids
    assert hidden == 1 and excluded == 37, (hidden, excluded)
    assert ("bot1", 333185169) in EXCLUDED_TABS
    assert tab_excluded("bot1", 1547332232) and tab_excluded("bot1", 643299192)
    assert tab_excluded("bot1", 1791345316) and tab_excluded("bot1", 1370617918)
    assert tab_excluded("bot1", 1024131985)
    for gid in (292208014, 2119398138, 1584345646, 1186940001, 501919598, 579853621,
                1308503061, 748431671, 254001772,
                1238930141, 1835714359, 492285771, 220064271, 79264442, 1755343475, 1067583608,
                1924976898, 1978525586, 1255387315, 1522766504, 1163669375, 1576800449,
                1192979444, 1912487083, 664060481, 1778640335,
                1476428159, 1459587255, 687897000, 546391999, 195161343, 321339250, 2128724732, 189736118, 1981719475, 519508812, 45161413, 567489150, 601460115, 1024470894, 1771590089, 1566394978, 780786735, 248629477, 1965360503, 583946273, 327679061, 909478550, 1828414017, 902803117, 949971563, 1234832613, 727565635, 626951791, 673256883, 711603553, 254194955, 1328859831, 125248111, 208477863, 1834386145, 1635736949, 747711957, 378380409, 847095656, 1694432360, 1421725187, 1607076800, 1924940296, 1966044875, 1161030254):
        assert tab_excluded("bot1", gid), gid
    assert tab_excluded("bot2", 418894352)
    assert tab_excluded("bot2", 1794999542)
    assert tab_excluded("bot2", 971499761)
    assert tab_excluded("bot2", 1149583871)
    assert tab_excluded("bot2", 2047295555)
    assert tab_excluded("bot2", 84709656)
    assert untitled_chart_title("") and untitled_chart_title("Chart 2") and untitled_chart_title("Chart 14")
    assert not untitled_chart_title("Chart 01")
    assert not untitled_chart_title("Bitcoin denominated in Gold (BTC/Gold price per oz)")
    assert tab_excluded("bot1", 1476428159)  # 201 Nvidia data center revenue
    assert tab_excluded("bot1", 189736118)  # 191 Real gold price
    assert tab_excluded("bot1", 1981719475)  # 295 Tesla vs GM vs Ford margins
    assert tab_excluded("bot1", 519508812)  # 159 Uranium & nuclear vs S&P
    assert tab_excluded("bot1", 45161413)  # 45 Euro spreads vs Bunds
    assert tab_excluded("bot2", 1794999542)  # 56 ROIC Tesla vs legacy and EV
    assert tab_excluded("bot1", 567489150)  # 126 CCC vs BB spread
    assert tab_excluded("bot1", 601460115)  # 204 Cloud operating margins
    assert tab_excluded("bot1", 1024470894)  # 206 Data center chip revenue
    assert tab_excluded("bot1", 1771590089)  # 198 Musk Inc vs mega caps
    assert tab_excluded("bot1", 1566394978)  # 256 Uncle Sam's borrowing cost
    assert tab_excluded("bot1", 780786735)  # 35 S&P 500 in gold
    assert tab_excluded("bot1", 248629477)  # 73 Bank loan-to-deposit
    assert tab_excluded("bot2", 971499761)  # 74 Neocloud quarterly revenue
    assert tab_excluded("bot1", 1965360503)  # 337 US power sales by sector
    assert tab_excluded("bot1", 583946273)  # 184 Buffett indicator
    assert tab_excluded("bot1", 327679061)  # 131 Refining crack spread
    assert tab_excluded("bot1", 909478550)  # 215 Most profitable companies
    assert tab_excluded("bot1", 1828414017)  # 185 r minus g
    assert tab_excluded("bot1", 902803117)  # 182 Real fed funds rate
    assert tab_excluded("bot1", 949971563)  # 209 Oracle cash burn
    assert tab_excluded("bot1", 1234832613)  # 113 Discretionary vs Staples
    assert tab_excluded("bot1", 727565635)  # 125 Junk vs IG spread ratio
    assert tab_excluded("bot1", 626951791)  # 199 Margin debt vs S&P
    assert tab_excluded("bot1", 673256883)  # 38 Copper-gold vs 10Y
    assert tab_excluded("bot1", 711603553)  # 323 Alphabet quarterly FCF
    assert tab_excluded("bot1", 254194955)  # 177 Real GDP US vs EU vs Japan
    assert tab_excluded("bot2", 1149583871)  # 53 Dividends and buybacks vs legacy
    assert tab_excluded("bot2", 2047295555)  # 23 Nvidia commitments table
    assert tab_excluded("bot2", 84709656)  # 50 BEV share H1 2026
    assert tab_excluded("bot1", 1328859831)  # 213 Chip gross margins
    assert tab_excluded("bot1", 125248111)  # 326 Big Tech capex vs FCF
    assert tab_excluded("bot1", 208477863)  # 258 Trade policy uncertainty
    assert tab_excluded("bot1", 1834386145)  # 293 Home equity share
    assert tab_excluded("bot1", 1635736949)  # 311 Tesla cash vs debt
    assert tab_excluded("bot1", 747711957)  # 16 USDJPY vs US-JP spread
    assert tab_excluded("bot1", 378380409)  # 74 Real GDP vs GDI
    assert tab_excluded("bot2", 4940912)  # 79 Neocloud valuation table
    assert tab_excluded("bot2", 1188646727)  # 45 EV free cash flow Q2 2026
    assert tab_excluded("bot1", 847095656)  # 42 VIX vs realized vol
    assert tab_excluded("bot1", 1694432360)  # 275 Tech vs financials
    assert tab_excluded("bot1", 1421725187)  # 100 SPCX vs TSLA & Nasdaq (retired 2026-11-20)
    assert tab_excluded("bot1", 1607076800)  # 194 Nvidia vs Cisco 2000 (retired 2026-11-20)
    assert tab_excluded("bot1", 1924940296)  # 222 TSMC monthly revenue (retired 2026-11-20)
    assert tab_excluded("bot1", 1966044875)  # 179 Productivity vs pay gap (retired 2026-11-20)
    assert tab_excluded("bot1", 1161030254)  # 304 Tesla quarterly capex (retired 2026-11-20)
    assert tab_excluded("bot2", 841222865)  # 18 Big Tech unbooked DC leases (retired 2026-11-20)
    assert tab_excluded("bot1", 1540677114)  # 09 Real S&P 500 (retired 2026-11-21)
    assert tab_excluded("bot1", 100750083)  # 41 VIX term structure (retired 2026-11-21)
    assert tab_excluded("bot1", 1266156625)  # 46 UK-US spread vs GBP (retired 2026-11-21)
    assert tab_excluded("bot1", 2132226252)  # 63 Auto loans vs sales (retired 2026-11-21)
    assert tab_excluded("bot1", 722028700)  # 84 TSLA volatility vs peers (retired 2026-11-21)
    assert tab_excluded("bot1", 1483938898)  # 112 Transports vs Industrials (retired 2026-11-21)
    assert tab_excluded("bot1", 965739722)  # 205 Meta Reality Labs losses (retired 2026-11-21)
    assert tab_excluded("bot1", 1708270675)  # 218 AI stocks price-to-sales (retired 2026-11-21)
    assert tab_excluded("bot1", 995219650)  # 248 Low-hire, low-fire (retired 2026-11-21)
    assert tab_excluded("bot1", 1173797512)  # 333 Big Tech net PP&E (retired 2026-11-21)
    assert tab_excluded("bot1", 2026015579)  # 214 Big Tech operating margins (retired 2026-11-22)
    assert tab_excluded("bot1", 1254747964)  # 152 Capex as % of cash flow (retired 2026-11-22)
    assert tab_excluded("bot2", 1714490525)  # 9 MSTR preferreds table (retired 2026-11-22)
    assert tab_excluded("bot1", 440691485)  # 327 Cloud revenue vs capex (retired 2026-11-22)
    assert tab_excluded("bot1", 200447618)  # 52 Core goods vs services (retired 2026-11-22)
    assert tab_excluded("bot1", 895253454)  # 61 Real income vs saving (retired 2026-11-22)
    assert tab_excluded("bot1", 441584127)  # 305 Tesla free cash flow (retired 2026-11-22)
    assert tab_excluded("bot1", 1770579175)  # 217 Stock comp % of revenue (retired 2026-11-22)
    assert tab_excluded("bot1", 117148574)  # 53 Sticky vs flexible CPI (retired 2026-11-22)
    assert tab_excluded("bot2", 1152913412)  # 48 EV Q2 2026 scoreboard (retired 2026-11-22)
    assert tab_excluded("bot1", 730955080)  # 51 ECB real rate (retired 2026-11-22)
    assert tab_excluded("bot1", 700703307)  # 44 Baa-Aaa quality spread (retired 2026-11-22)
    assert tab_excluded("bot1", 992343092)  # 330 D&A vs revenue growth (retired 2026-11-23)
    assert tab_excluded("bot1", 609140004)  # 110 Small caps vs S&P 500 (retired 2026-11-23)
    assert tab_excluded("bot1", 1809420114)  # 11 HY spread vs VIX (retired 2026-11-23)
    assert tab_excluded("bot1", 829703707)  # 18 Electricity vs CPI (retired 2026-11-23)
    assert tab_excluded("bot2", 474108036)  # 20 Microsoft lease liabilities (retired 2026-11-23)
    assert tab_excluded("bot2", 1901004927)  # 58 Profitable quarters since 2021 (retired 2026-11-23)
    assert tab_excluded("bot1", 557813776)  # 129 60-40 rolling returns (retired 2026-11-23)
    assert tab_excluded("bot1", 1444647589)  # 289 Dogecoin vs Tesla (retired 2026-11-23)
    assert tab_excluded("bot1", 1754119588)  # 271 US oil output vs price (retired 2026-11-23)
    assert tab_excluded("bot1", 1554167260)  # 335 Price-to-sales vs Cisco (retired 2026-11-24)
    assert tab_excluded("bot1", 978859168)  # 329 Cloud profit vs capex (retired 2026-11-24)
    assert tab_excluded("bot1", 1085148301)  # 328 Cloud revenue per capex $ (retired 2026-11-24)
    assert tab_excluded("bot1", 1112919588)  # 339 Utility capex % cash flow (retired 2026-11-24)
    assert tab_excluded("bot1", 100580780)  # 334 Nvidia top-customer share (retired 2026-11-24)
    assert tab_excluded("bot1", 300777512)  # 219 Big Tech FCF yield vs 10Y (retired 2026-11-24)
    assert tab_excluded("bot1", 550839420)  # 164 Car insurance vs CPI (retired 2026-11-24)
    assert tab_excluded("bot1", 102043516)  # 27 BTC vs real yield corr (retired 2026-11-24)
    assert tab_excluded("bot2", 1942752546)  # 17 Treasury stocks 2026 YTD (retired 2026-11-24)
    assert tab_excluded("bot1", 1718545259)  # 54 Trimmed vs core PCE (retired 2026-11-28)
    assert tab_excluded("bot1", 1363241271)  # 321 Capex % of cash flow, qtrly (retired 2026-11-27)
    assert not tab_excluded("bot1", 577053605)  # 207 Hyperscaler free cash flow (kept)
    assert not tab_excluded("bot2", 1172553519)  # 4 MSTR preferred stack (kept)
    assert not tab_excluded("bot2", 1268488619)  # 7 MSTR preferred yields (kept)
    assert not tab_excluded("bot2", 1132545646)  # 10 MSTR convertibles table (kept)
    assert tab_excluded("bot1", 733691549)  # 80 Productivity vs labor costs (retired 2026-12-23)
    assert tab_excluded("bot1", 594760140)  # 262 China tech vs Nasdaq (retired 2026-12-25)
    assert tab_excluded("bot1", 1414734123)  # 144 BTC miners AI pivot (retired 2026-12-26)
    assert tab_excluded("bot1", 426431229)  # 308 Tesla revenue per car (retired 2026-12-28)
    assert tab_excluded("bot1", 1226066028)  # 169 Non-mortgage interest (retired 2026-12-29)
    assert tab_excluded("bot1", 1925440514)  # 278 Defense stocks vs S&P (retired 2026-12-30)
    assert tab_excluded("bot2", 1938278543)  # 42 NASA lunar lander contracts (retired 2026-12-30)
    assert tab_excluded("bot3", 1863510679)  # S&P 500 Market Caps (retired 2026-12-31)
    assert tab_excluded("bot1", 1121141532)  # 273 S&P 500 by calendar month (retired 2026-12-31)
    assert tab_excluded("bot1", 1836327978)  # 85 TSLA deliveries vs price (retired 2026-12-31)
    assert tab_excluded("bot1", 1286532189)  # 143 Coinbase vs BTC (retired 2027-01-01)
    assert tab_excluded("bot2", 818663135)  # 96 SpaceX revenue by year (retired 2026-12-31)
    assert tab_excluded("bot2", 749256220)  # 47 EV market cap per car (retired 2026-12-25)
    assert not tab_excluded("bot1", 1798867607)  # 08 Real home prices (kept)
    assert not tab_excluded("bot1", 639374194)  # 13 Real oil price (kept)
    assert not tab_excluded("bot1", 1220281045)  # 192 S&P 10-yr real returns (kept)
    assert not tab_excluded("bot1", 450495048)  # 83 TSLA drawdown (kept)
    assert not tab_excluded("bot1", 477052168)  # 195 BTC vs NVDA vs TSLA vol (kept)
    assert not tab_excluded("bot1", 62435828)  # 310 Tesla price-to-sales (kept)
    assert tab_excluded("bot1", 1554167260)  # 335 Price-to-sales vs Cisco (retired 2026-11-24)
    assert tab_excluded("bot1", 1692929819)  # 325 Meta quarterly FCF (retired 2026-11-25)
    assert tab_excluded("bot1", 924884708)  # 88 TSLA vs BYD (retired 2026-11-25)
    assert tab_excluded("bot1", 2000805977)  # 288 Robinhood vs Coinbase (retired 2026-11-25)
    assert tab_excluded("bot1", 1652000524)  # 290 Circle since its IPO (retired 2026-11-25)
    assert tab_excluded("bot1", 477622448)  # 240 Real federal minimum wage (retired 2026-11-26)
    assert tab_excluded("bot1", 1856724711)  # 17 EURUSD vs US-DE spread (retired 2026-11-26)
    assert tab_excluded("bot1", 281767151)  # 136 Fertilizer vs corn (retired 2026-11-26)
    assert tab_excluded("bot1", 1720888818)  # 147 DeFi TVL in ETH terms (retired 2026-11-26)
    assert tab_excluded("bot1", 1747865584)  # 309 Tesla value per car sold (retired 2026-11-26)
    assert tab_excluded("bot2", 270617286)  # 78 Neocloud big AI contracts (retired 2026-11-26)
    assert tab_excluded("bot1", 1425972109)  # 276 Berkshire vs S&P 500 (retired 2026-11-26)
    assert tab_excluded("bot1", 1846413225)  # 149 BTC vs S&P vs gold Sharpe (retired 2026-11-26)
    assert tab_excluded("bot1", 1363241271)  # 321 Capex % of cash flow, qtrly (retired 2026-11-27)
    assert tab_excluded("bot1", 928247042)  # 251 Fed deferred asset (retired 2026-11-27)
    assert tab_excluded("bot1", 1718545259)  # 54 Trimmed vs core PCE (retired 2026-11-28)
    assert tab_excluded("bot1", 2061031585)  # 154 Semis vs S&P 500 (retired 2026-11-28)
    assert tab_excluded("bot1", 261268035)  # 133 Gold miners vs gold (retired 2026-11-28)
    assert tab_excluded("bot1", 499197860)  # 245 Household debt vs income (retired 2026-11-28)
    assert tab_excluded("bot1", 794507932)  # 06 Mortgage-10Y spread (retired 2026-11-28)
    assert tab_excluded("bot3", 1064087884)  # NASDAQ price data (excluded 2026-11-28; tab kept)
    assert tab_excluded("bot3", 1643569414)  # Reference Stock Prices (excluded 2026-11-28; tab kept)
    assert tab_excluded("bot2", 98936326)  # 28 Robotaxi promises vs reality (retired 2026-11-29)
    assert tab_excluded("bot3", 1020524065)  # Cloud Backlog RPO (retired 2026-11-29)
    assert tab_excluded("bot1", 14803985)  # 187 Young grads jobless rate (retired 2026-11-29)
    assert tab_excluded("bot1", 1538787023)  # 238 Health care job gains (retired 2026-11-30)
    assert tab_excluded("bot1", 1358538622)  # 208 Depreciation vs revenue (retired 2026-11-30)
    assert tab_excluded("bot2", 640768342)  # 54 Tesla vs legacy stocks 2026 YTD (retired 2026-11-30)
    assert tab_excluded("bot1", 875924121)  # 58 Import prices vs dollar (retired 2026-11-30)
    assert tab_excluded("bot1", 345236488)  # 197 BTC 4-year rolling return (retired 2026-11-30)
    assert tab_excluded("bot1", 1690203185)  # 40 Europe vs US natgas (retired 2026-12-01)
    assert tab_excluded("bot1", 1136586665)  # 78 Software & IP investment (retired 2026-12-01)
    assert tab_excluded("bot1", 595180551)  # 183 Fed net liquidity vs S&P (retired 2026-12-01)
    assert tab_excluded("bot1", 1114766401)  # 20 AI equipment capex (retired 2026-12-02)
    assert tab_excluded("bot1", 1931780454)  # 114 High beta vs low vol (retired 2026-12-02)
    assert tab_excluded("bot1", 1303544197)  # 168 Debt service split (retired 2026-12-02)
    assert tab_excluded("bot1", 1167074374)  # 299 Real yield vs breakeven (retired 2026-12-03)
    assert tab_excluded("bot1", 2014366922)  # 39 Oil-to-gas ratio (retired 2026-12-03)
    assert tab_excluded("bot1", 852521452)  # 170 Real credit card debt (retired 2026-12-03)
    assert tab_excluded("bot1", 962992394)  # 89 TSLA P-E vs Mag 7 (retired 2026-12-03)
    assert tab_excluded("bot1", 1030630302)  # 48 AUD vs copper (retired 2026-12-03)
    assert tab_excluded("bot1", 1048508082)  # 175 Apartment share of starts (retired 2026-12-03)
    assert tab_excluded("bot1", 2032880030)  # 10 Stock-bond corr (retired 2026-12-03)
    assert tab_excluded("bot3", 1487555736)  # A22. Gold Price Data (retired 2026-12-03)
    assert tab_excluded("bot1", 856959974)  # 280 Quantum computing stocks (retired 2026-12-04)
    assert tab_excluded("bot1", 788240941)  # 166 Tuition & childcare vs CPI (retired 2026-12-04)
    assert tab_excluded("bot1", 1450839973)  # 65 Price-to-income (retired 2026-12-04)
    assert tab_excluded("bot1", 1324255202)  # 242 Goods vs services spending (retired 2026-12-04)
    assert tab_excluded("bot1", 520996938)  # 64 Price-to-rent (retired 2026-12-04)
    assert tab_excluded("bot1", 1081306527)  # 116 REITs vs S&P vs 10Y (retired 2026-12-04)
    assert tab_excluded("bot1", 1864361152)  # 200 Stablecoins vs T-bills (retired 2026-12-04)
    assert tab_excluded("bot1", 364521704)  # 72 Corporate debt % GDP (retired 2026-12-04)
    assert tab_excluded("bot1", 762190162)  # 82 TSLA vs Mag 7 (retired 2026-12-07)
    assert tab_excluded("bot1", 854627153)  # 102 SpaceX valuation path (retired 2026-12-07)
    assert tab_excluded("bot1", 1927664203)  # 59 Inflation expectations (retired 2026-12-07)
    assert tab_excluded("bot3", 978356289)  # Anthropic Revenue vs Compute (retired 2026-12-07)
    assert tab_excluded("bot1", 1659539939)  # 134 Platinum vs gold (retired 2026-12-07)
    assert tab_excluded("bot1", 1983689450)  # 230 Hyperscaler capex by co (retired 2026-12-07)
    assert tab_excluded("bot1", 1224590616)  # 47 USDCAD vs oil (retired 2026-12-07)
    assert tab_excluded("bot1", 1943923593)  # 81 TSLA vs Nasdaq (retired 2026-12-08)
    assert tab_excluded("bot1", 1144375750)  # 146 USDT vs USDC share (retired 2026-12-08)
    assert tab_excluded("bot1", 2007650510)  # 241 Real income ex transfers (retired 2026-12-08)
    assert tab_excluded("bot1", 505091898)  # 297 Stock-bond correlation (retired 2026-12-08)
    assert tab_excluded("bot1", 1284986570)  # 95 MSTR beta to BTC (retired 2026-12-08)
    assert tab_excluded("bot1", 1628691761)  # 108 SPCX vs space stocks (retired 2026-12-10)
    assert tab_excluded("bot2", 2055282175)  # 22 Big Tech unbooked leases by co (retired 2026-12-10)
    assert tab_excluded("bot1", 1636664411)  # 272 Midterm-year S&P path (retired 2026-12-10)
    assert tab_excluded("bot1", 509379210)  # 90 TSLA gross margin vs price (retired 2026-12-10)
    assert tab_excluded("bot1", 1617027486)  # 189 Real wage growth (retired 2026-12-10)
    assert tab_excluded("bot1", 1701983428)  # 93 MSTR mNAV premium (retired 2026-12-11)
    assert tab_excluded("bot1", 78031299)  # 05 BTC vs dollar corr (retired 2026-12-11)
    assert tab_excluded("bot1", 391793469)  # 117 Homebuilders vs S&P (retired 2026-12-11)
    assert tab_excluded("bot1", 187474099)  # 92 MSTR priced in BTC (retired 2026-12-11)
    assert tab_excluded("bot1", 2017265191)  # 75 Freight vs industry (retired 2026-12-11)
    assert tab_excluded("bot1", 123795134)  # 50 Nikkei in USD (retired 2026-12-11)
    assert tab_excluded("bot1", 2092406374)  # 231 Prime-age employment rate (retired 2026-12-11)
    assert tab_excluded("bot1", 1011438506)  # 302 Tesla profit ex credits (retired 2026-12-11)
    assert tab_excluded("bot1", 735148827)  # 19 Semis vs industry (retired 2026-12-11)
    assert tab_excluded("bot1", 1424667465)  # 268 Gas storage vs 5-yr avg (retired 2026-12-13)
    assert tab_excluded("bot1", 1435363732)  # 250 Homeownership vs vacancy (retired 2026-12-13)
    assert tab_excluded("bot1", 448314317)  # 71 Net worth to income (retired 2026-12-13)
    assert tab_excluded("bot1", 727384462)  # 176 Misery index vs sentiment (retired 2026-12-14)
    assert tab_excluded("bot2", 552939387)  # 80 Neocloud stocks 2026 YTD (retired 2026-12-14)
    assert tab_excluded("bot2", 2073270825)  # 44 EV deliveries Q3 2026 (retired 2026-12-14)
    assert tab_excluded("bot1", 619315429)  # 210 AI backlog RPO (retired 2026-12-14)
    assert tab_excluded("bot1", 1164178367)  # 132 Energy stocks vs oil (retired 2026-12-14)
    assert tab_excluded("bot2", 503606624)  # 21 Oracle share count (retired 2026-12-15)
    assert tab_excluded("bot1", 1019005330)  # 246 Households all-in on stocks (retired 2026-12-15)
    assert tab_excluded("bot1", 97827248)  # 79 Chip capacity utilization (retired 2026-12-15)
    assert tab_excluded("bot1", 1340091746)  # 157 Real chip prices (retired 2026-12-15)
    assert tab_excluded("bot2", 1652743943)  # 11 MSTR since Jun 29 table (retired 2026-12-15)
    assert tab_excluded("bot1", 525849373)  # 174 Home listings vs pre-COVID (retired 2026-12-15)
    assert tab_excluded("bot1", 358971003)  # 155 Software vs semis (retired 2026-12-17)
    assert tab_excluded("bot2", 1713824403)  # 55 Capex intensity vs legacy (retired 2026-12-17)
    assert tab_excluded("bot1", 558277085)  # 332 Capex to depreciation (retired 2026-12-17)
    assert tab_excluded("bot1", 792488210)  # 165 Used vs new car prices (retired 2026-12-17)
    assert tab_excluded("bot2", 1452925484)  # 46 EV revenue mix Q2 2026 (retired 2026-12-17)
    assert tab_excluded("bot1", 1039927709)  # 188 Tech jobs since ChatGPT (retired 2026-12-17)
    assert tab_excluded("bot1", 131301263)  # 212 Big Tech capex vs buybacks (retired 2026-12-18)
    assert tab_excluded("bot1", 1697134713)  # 60 Real retail sales (retired 2026-12-23)
    assert tab_excluded("bot1", 792345439)  # 267 LNG export boom (retired 2026-12-23)
    assert tab_excluded("bot1", 868237201)  # 49 CRE loans vs office build (retired 2026-12-23)
    assert tab_excluded("bot1", 733691549)  # 80 Productivity vs labor costs (retired 2026-12-23)
    assert tab_excluded("bot1", 594760140)  # 262 China tech vs Nasdaq (retired 2026-12-25)
    assert tab_excluded("bot1", 1414734123)  # 144 BTC miners AI pivot (retired 2026-12-26)
    assert tab_excluded("bot1", 426431229)  # 308 Tesla revenue per car (retired 2026-12-28)
    assert tab_excluded("bot1", 1226066028)  # 169 Non-mortgage interest (retired 2026-12-29)
    assert tab_excluded("bot1", 1925440514)  # 278 Defense stocks vs S&P (retired 2026-12-30)
    assert tab_excluded("bot2", 1938278543)  # 42 NASA lunar lander contracts (retired 2026-12-30)
    assert tab_excluded("bot3", 1863510679)  # S&P 500 Market Caps (retired 2026-12-31)
    assert tab_excluded("bot1", 1121141532)  # 273 S&P 500 by calendar month (retired 2026-12-31)
    assert tab_excluded("bot1", 1836327978)  # 85 TSLA deliveries vs price (retired 2026-12-31)
    assert tab_excluded("bot1", 1286532189)  # 143 Coinbase vs BTC (retired 2027-01-01)
    assert tab_excluded("bot2", 818663135)  # 96 SpaceX revenue by year (retired 2026-12-31)
    assert tab_excluded("bot2", 749256220)  # 47 EV market cap per car (retired 2026-12-25)
    assert not tab_excluded("bot3", 1828716508)  # Meta Active Users (kept)
    assert not tab_excluded("bot1", 868062827)  # 172 Job openings per jobless (kept)
    assert not tab_excluded("bot1", 1597166284)  # 249 Youth unemployment (kept)
    assert not tab_excluded("bot1", 171599627)
    assert tab_excluded("bot1", 1027143376)  # 97 MSTR vol vs BTC vol (retired 2026-11-25)
    assert tab_excluded("bot1", 1718545259)  # 54 Trimmed vs core PCE (retired 2026-11-28)
    assert not tab_excluded("bot1", 1892662496)
    assert tab_excluded("bot1", 1167074374)  # 299 Real yield vs breakeven (retired 2026-12-03)
    assert tab_excluded("bot1", 1363241271)  # 321 Capex % of cash flow, qtrly (retired 2026-11-27)
    assert tab_excluded("bot1", 1328859831)  # 213 Chip gross margins (retired 2026-11-18)
    assert tab_excluded("bot1", 1459587255)  # 227 Private AI lab valuations
    assert tab_excluded("bot1", 727565635)  # 125 Junk vs IG spread ratio
    assert not tab_excluded("bot1", 134436208)   # 203 Cloud growth race
    assert tab_excluded("bot1", 965739722)  # 205 Meta Reality Labs losses (retired 2026-11-21)
    assert not tab_excluded("bot3", 1536200109)  # Gold Priced in BTC (blank chart removed, tab stays)
    assert not tab_excluded("bot2", 645072508)
    assert not tab_excluded("bot2", 530554790)   # 75 CoreWeave backlog vs revenue
    assert not tab_excluded("bot2", 817552047)   # 73 US ETF BTC holdings
    assert not tab_excluded("bot2", 1793142140)  # 76 Neocloud capex vs revenue
    assert not tab_excluded("bot1", 1672892616)  # 34 BTC supply inflation
    assert not tab_excluded("bot1", 1415455632)  # 36 Gold vs real yield
    assert tab_excluded("bot1", 364521704)  # 72 Corporate debt % GDP (retired 2026-12-04)
    assert tab_excluded("bot1", 378380409)  # 74 Real GDP vs GDI (retired 2026-11-18)
    assert not tab_excluded("bot1", 2090456245)  # 130 Brent-WTI spread
    assert not tab_excluded("bot1", 595180551)   # 183 Fed net liquidity vs S&P
    assert tab_excluded("bot1", 1828414017)  # 185 r minus g
    assert tab_excluded("bot1", 345236488)   # 197 BTC 4-year rolling return (retired 2026-11-30)
    assert tab_excluded("bot1", 1690203185)  # 40 Europe vs US natgas (retired 2026-12-01)
    assert tab_excluded("bot1", 1136586665)  # 78 Software & IP investment (retired 2026-12-01)
    assert tab_excluded("bot1", 595180551)  # 183 Fed net liquidity vs S&P (retired 2026-12-01)
    assert tab_excluded("bot1", 1114766401)  # 20 AI equipment capex (retired 2026-12-02)
    assert tab_excluded("bot1", 1931780454)  # 114 High beta vs low vol (retired 2026-12-02)
    assert tab_excluded("bot1", 1303544197)  # 168 Debt service split (retired 2026-12-02)
    assert tab_excluded("bot1", 1167074374)  # 299 Real yield vs breakeven (retired 2026-12-03)
    assert tab_excluded("bot1", 2014366922)  # 39 Oil-to-gas ratio (retired 2026-12-03)
    assert tab_excluded("bot1", 852521452)  # 170 Real credit card debt (retired 2026-12-03)
    assert tab_excluded("bot1", 962992394)  # 89 TSLA P-E vs Mag 7 (retired 2026-12-03)
    assert tab_excluded("bot1", 1030630302)  # 48 AUD vs copper (retired 2026-12-03)
    assert tab_excluded("bot1", 1048508082)  # 175 Apartment share of starts (retired 2026-12-03)
    assert tab_excluded("bot1", 2032880030)  # 10 Stock-bond corr (retired 2026-12-03)
    assert tab_excluded("bot3", 1487555736)  # A22. Gold Price Data (retired 2026-12-03)
    assert tab_excluded("bot1", 856959974)  # 280 Quantum computing stocks (retired 2026-12-04)
    assert tab_excluded("bot1", 788240941)  # 166 Tuition & childcare vs CPI (retired 2026-12-04)
    assert tab_excluded("bot1", 1450839973)  # 65 Price-to-income (retired 2026-12-04)
    assert tab_excluded("bot1", 1324255202)  # 242 Goods vs services spending (retired 2026-12-04)
    assert tab_excluded("bot1", 520996938)  # 64 Price-to-rent (retired 2026-12-04)
    assert tab_excluded("bot1", 1081306527)  # 116 REITs vs S&P vs 10Y (retired 2026-12-04)
    assert tab_excluded("bot1", 1864361152)  # 200 Stablecoins vs T-bills (retired 2026-12-04)
    assert tab_excluded("bot1", 364521704)  # 72 Corporate debt % GDP (retired 2026-12-04)
    assert tab_excluded("bot1", 762190162)  # 82 TSLA vs Mag 7 (retired 2026-12-07)
    assert tab_excluded("bot1", 854627153)  # 102 SpaceX valuation path (retired 2026-12-07)
    assert tab_excluded("bot1", 1927664203)  # 59 Inflation expectations (retired 2026-12-07)
    assert tab_excluded("bot3", 978356289)  # Anthropic Revenue vs Compute (retired 2026-12-07)
    assert tab_excluded("bot1", 1659539939)  # 134 Platinum vs gold (retired 2026-12-07)
    assert tab_excluded("bot1", 1983689450)  # 230 Hyperscaler capex by co (retired 2026-12-07)
    assert tab_excluded("bot1", 1224590616)  # 47 USDCAD vs oil (retired 2026-12-07)
    assert tab_excluded("bot1", 1943923593)  # 81 TSLA vs Nasdaq (retired 2026-12-08)
    assert tab_excluded("bot1", 1144375750)  # 146 USDT vs USDC share (retired 2026-12-08)
    assert tab_excluded("bot1", 2007650510)  # 241 Real income ex transfers (retired 2026-12-08)
    assert tab_excluded("bot1", 505091898)  # 297 Stock-bond correlation (retired 2026-12-08)
    assert tab_excluded("bot1", 1284986570)  # 95 MSTR beta to BTC (retired 2026-12-08)
    assert tab_excluded("bot1", 1628691761)  # 108 SPCX vs space stocks (retired 2026-12-10)
    assert tab_excluded("bot2", 2055282175)  # 22 Big Tech unbooked leases by co (retired 2026-12-10)
    assert tab_excluded("bot1", 1636664411)  # 272 Midterm-year S&P path (retired 2026-12-10)
    assert tab_excluded("bot1", 509379210)  # 90 TSLA gross margin vs price (retired 2026-12-10)
    assert tab_excluded("bot1", 1617027486)  # 189 Real wage growth (retired 2026-12-10)
    assert tab_excluded("bot1", 1701983428)  # 93 MSTR mNAV premium (retired 2026-12-11)
    assert tab_excluded("bot1", 78031299)  # 05 BTC vs dollar corr (retired 2026-12-11)
    assert tab_excluded("bot1", 391793469)  # 117 Homebuilders vs S&P (retired 2026-12-11)
    assert tab_excluded("bot1", 187474099)  # 92 MSTR priced in BTC (retired 2026-12-11)
    assert tab_excluded("bot1", 2017265191)  # 75 Freight vs industry (retired 2026-12-11)
    assert tab_excluded("bot1", 123795134)  # 50 Nikkei in USD (retired 2026-12-11)
    assert tab_excluded("bot1", 2092406374)  # 231 Prime-age employment rate (retired 2026-12-11)
    assert tab_excluded("bot1", 1011438506)  # 302 Tesla profit ex credits (retired 2026-12-11)
    assert tab_excluded("bot1", 735148827)  # 19 Semis vs industry (retired 2026-12-11)
    assert tab_excluded("bot1", 1424667465)  # 268 Gas storage vs 5-yr avg (retired 2026-12-13)
    assert tab_excluded("bot1", 1435363732)  # 250 Homeownership vs vacancy (retired 2026-12-13)
    assert tab_excluded("bot1", 448314317)  # 71 Net worth to income (retired 2026-12-13)
    assert tab_excluded("bot1", 727384462)  # 176 Misery index vs sentiment (retired 2026-12-14)
    assert tab_excluded("bot2", 552939387)  # 80 Neocloud stocks 2026 YTD (retired 2026-12-14)
    assert tab_excluded("bot2", 2073270825)  # 44 EV deliveries Q3 2026 (retired 2026-12-14)
    assert tab_excluded("bot1", 619315429)  # 210 AI backlog RPO (retired 2026-12-14)
    assert tab_excluded("bot1", 1164178367)  # 132 Energy stocks vs oil (retired 2026-12-14)
    assert tab_excluded("bot2", 503606624)  # 21 Oracle share count (retired 2026-12-15)
    assert tab_excluded("bot1", 1019005330)  # 246 Households all-in on stocks (retired 2026-12-15)
    assert tab_excluded("bot1", 97827248)  # 79 Chip capacity utilization (retired 2026-12-15)
    assert tab_excluded("bot1", 1340091746)  # 157 Real chip prices (retired 2026-12-15)
    assert tab_excluded("bot2", 1652743943)  # 11 MSTR since Jun 29 table (retired 2026-12-15)
    assert tab_excluded("bot1", 525849373)  # 174 Home listings vs pre-COVID (retired 2026-12-15)
    assert tab_excluded("bot1", 358971003)  # 155 Software vs semis (retired 2026-12-17)
    assert tab_excluded("bot2", 1713824403)  # 55 Capex intensity vs legacy (retired 2026-12-17)
    assert tab_excluded("bot1", 558277085)  # 332 Capex to depreciation (retired 2026-12-17)
    assert tab_excluded("bot1", 792488210)  # 165 Used vs new car prices (retired 2026-12-17)
    assert tab_excluded("bot2", 1452925484)  # 46 EV revenue mix Q2 2026 (retired 2026-12-17)
    assert tab_excluded("bot1", 1039927709)  # 188 Tech jobs since ChatGPT (retired 2026-12-17)
    assert tab_excluded("bot1", 131301263)  # 212 Big Tech capex vs buybacks (retired 2026-12-18)
    assert tab_excluded("bot1", 1697134713)  # 60 Real retail sales (retired 2026-12-23)
    assert tab_excluded("bot1", 792345439)  # 267 LNG export boom (retired 2026-12-23)
    assert tab_excluded("bot1", 868237201)  # 49 CRE loans vs office build (retired 2026-12-23)
    assert tab_excluded("bot1", 733691549)  # 80 Productivity vs labor costs (retired 2026-12-23)
    assert tab_excluded("bot1", 594760140)  # 262 China tech vs Nasdaq (retired 2026-12-25)
    assert tab_excluded("bot1", 1414734123)  # 144 BTC miners AI pivot (retired 2026-12-26)
    assert tab_excluded("bot1", 426431229)  # 308 Tesla revenue per car (retired 2026-12-28)
    assert tab_excluded("bot1", 1226066028)  # 169 Non-mortgage interest (retired 2026-12-29)
    assert tab_excluded("bot1", 1925440514)  # 278 Defense stocks vs S&P (retired 2026-12-30)
    assert tab_excluded("bot2", 1938278543)  # 42 NASA lunar lander contracts (retired 2026-12-30)
    assert tab_excluded("bot3", 1863510679)  # S&P 500 Market Caps (retired 2026-12-31)
    assert tab_excluded("bot1", 1121141532)  # 273 S&P 500 by calendar month (retired 2026-12-31)
    assert tab_excluded("bot1", 1836327978)  # 85 TSLA deliveries vs price (retired 2026-12-31)
    assert tab_excluded("bot1", 1286532189)  # 143 Coinbase vs BTC (retired 2027-01-01)
    assert tab_excluded("bot2", 818663135)  # 96 SpaceX revenue by year (retired 2026-12-31)
    assert tab_excluded("bot2", 749256220)  # 47 EV market cap per car (retired 2026-12-25)
    assert tab_excluded("bot1", 1538787023)  # 238 Health care job gains (retired 2026-11-30)
    assert tab_excluded("bot1", 1358538622)  # 208 Depreciation vs revenue (retired 2026-11-30)
    assert tab_excluded("bot2", 640768342)   # 54 Tesla vs legacy stocks 2026 YTD (retired 2026-11-30)
    assert tab_excluded("bot1", 875924121)   # 58 Import prices vs dollar (retired 2026-11-30)
    assert tab_excluded("bot1", 626951791)  # 199 Margin debt vs S&P
    assert not tab_excluded("bot1", 577053605)   # 207 Hyperscaler free cash flow
    assert not tab_excluded("bot1", 1934181206)  # 255 2Y yield minus fed funds
    assert not tab_excluded("bot1", 900897940)   # 257 Federal debt % of GDP
    assert tab_excluded("bot1", 1554167260)  # 335 Price-to-sales vs Cisco (retired 2026-11-24)
    assert not tab_excluded("bot1", 310431964)   # 338 Utility capex boom
    assert not tab_excluded("bot2", 1690294676)  # 6 MSTR vs ASST leverage (kept; CotD card refreshed)
    assert not tab_excluded("bot2", 82966268)    # 57 EBITDA margin Tesla vs peers
    titles = [c for t in tabs for c in t["charts"]]
    assert not any("trailing P/E" in c or "billing location" in c for c in titles)
    assert not any("data-center company" in c for c in titles)
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cat = json.load(open(os.path.join(repo, "static", "sheets", "catalog.json"), encoding="utf-8"))
    live = {(t["book"], t["gid"]) for t in cat["tabs"]}
    for book, gid in EXCLUDED_TABS:
        assert (book, gid) not in live, (book, gid)
    for gid in (171599627, 397488583, 1892662496):
        assert ("bot1", gid) in live, gid
    assert ("bot2", 645072508) in live
    assert ("bot2", 530554790) in live
    assert ("bot2", 817552047) in live  # 73 US ETF BTC holdings
    assert ("bot2", 1793142140) in live  # 76 Neocloud capex vs revenue
    assert ("bot2", 1690294676) in live  # 6 MSTR vs ASST leverage
    assert ("bot3", 1618426207) in live  # ASST 30 Day Avg Volume
    assert ("bot3", 197035552) in live  # Waymo vs Tesla Robotaxi Fleets
    assert ("bot2", 855902063) in live  # 94 BTC treasury monthly flows
    assert ("bot3", 1408701012) in live  # Waymo vs Tesla Texas
    assert ("bot3", 9000000001) in live  # Tesla Robotaxi service area (sq mi)
    assert ("bot3", 9000000008) in live  # Tesla Robotaxi service area vs the 50 states
    assert ("bot3", 9000000009) in live  # Tesla Robotaxi service area vs countries
    assert ("bot3", 9000000010) in live  # Tesla Robotaxi miles driven autonomously
    assert ("bot3", 9000000002) in live  # Strategy's accretive swaps, week by week
    assert ("bot3", 9000000003) in live  # Hyperscaler free cash flow (incl. SpaceX)
    assert ("bot3", 9000000004) in live  # Founder-CEO Tier List
    assert ("bot3", 9000000005) in live  # Bitcoin treasury companies: monthly net BTC flows
    assert ("bot3", 9000000006) in live  # November Firearm Background Checks (NSSF-Adjusted NICS)
    assert ("bot3", 9000000007) in live  # Monthly Firearm Background Checks (NSSF-Adjusted NICS)
    assert ("bot3", 797114604) in live  # NASDAQ Returns by Year
    assert ("bot3", 819961031) in live  # BTC Returns by Year
    assert ("bot3", 1146551181) in live  # Bitcoin Monthly returns
    assert ("bot3", 1231662205) in live  # BTC Quarterly Declines
    assert ("bot3", 1831652715) in live  # BTC Rating (Steve's HTML table render)
    assert ("bot3", 9000000011) in live  # AI borrower 5-year CDS (sheetless matplotlib render)
    assert ("bot3", 9000000012) in live  # US interest expense with OMB estimates (sheetless matplotlib render)
    assert ("bot3", 9000000013) in live  # Bitcoin Weekly Candles (sheetless Python render)
    assert ("bot3", 9000000014) in live  # MSTR Weekly Candles (sheetless Python render)
    assert ("bot3", 9000000015) in live  # SPCX Weekly Candles (sheetless Python render)
    assert ("bot3", 9000000016) in live  # TSLA Weekly Candles (sheetless Python render)
    assert ("bot3", 9000000017) in live  # MSTR & ASST share count change (sheetless matplotlib render)
    assert ("bot3", 9000000018) in live  # Used Tesla average price (1Y) CarGurus (sheetless matplotlib render)
    assert ("bot3", 9000000019) in live  # Strategy mNAV daily close (Strategy MCP)
    assert ("bot3", 9000000020) in live  # Strategy MSTR short interest (Strategy MCP)
    assert ("bot3", 9000000021) in live  # Strategy (MSTR) Amplification (Strategy MCP)
    assert ("bot3", 9000000022) in live  # Strategy (MSTR) BTC Yield & BTC Gain (Year to Date) (Strategy MCP)
    assert ("bot3", 9000000023) in live  # Strategy (MSTR) BTC Hurdle, Breakeven & Floor ARR (Strategy MCP)
    assert ("bot3", 9000000024) in live  # Bitcoin's realized volatility vs. Semiconductors, Nasdaq-100 & Gold
    assert ("bot3", 9000000025) in live  # US spot Bitcoin ETFs: weekly & cumulative net flows
    assert ("bot3", 9000000026) in live  # Global humanoid robot production by manufacturer
    assert ("bot3", 9000000027) in live  # Bitcoin vs. Nasdaq-100: 90-day correlation of daily returns
    assert ("bot3", 9000000028) in live  # Foreign Holdings of U.S. Treasuries ($B)
    assert ("bot3", 9000000029) in live  # S&P 500 Forward P/E
    assert ("bot3", 9000000030) in live  # S&P 500 Returns By Year
    assert ("bot3", 9000000032) in live  # Gold Returns By Year
    assert ("bot3", 9000000033) in live  # Days to Add Each $1 Trillion of U.S. National Debt
    assert ("bot3", 9000000039) in live  # U.S. Treasury General Account (TGA) Cash Balance
    assert ("bot3", 9000000040) in live  # Tesla ($TSLA) Returns By Year
    assert ("bot3", 9000000041) in live  # Bitcoin's Returns After a Down Year
    assert ("bot3", 9000000042) in live  # Bitcoin's 10 Worst Days Since 2014
    assert ("bot3", 9000000043) in live  # Bitcoin 14-Day RSI
    assert ("bot3", 9000000044) in live  # Bitcoin's 2026 Return by Currency
    assert ("bot3", 9000000045) in live  # Bitcoin Mining Pool Concentration
    assert ("bot3", 9000000046) in live  # Bitcoin Difficulty Adjustments
    assert ("bot3", 9000000047) in live  # Crypto Fear & Greed Index
    assert ("bot3", 9000000048) in live  # CME Bitcoin Futures Open Interest
    assert ("bot3", 9000000049) in live  # Strategy (MSTR) Returns By Year
    assert ("bot3", 9000000050) in live  # Corporate Bitcoin Holdings by Country
    assert ("bot3", 9000000051) in live  # Tesla vs. SpaceX Bitcoin Holdings
    assert ("bot3", 9000000052) in live  # Strategy Insider Open-Market Trades
    assert ("bot3", 9000000053) in live  # Strategy Software Revenue by Year
    assert ("bot3", 9000000054) in live  # Coinbase Annual Revenue
    assert ("bot3", 9000000055) in live  # Autonomous Vehicle Crash Reports by Company
    assert ("bot3", 9000000056) in live  # Uber ($UBER) Returns By Year
    assert ("bot3", 9000000057) in live  # SpaceX Launches by Launch Site
    assert ("bot3", 9000000058) in live  # SpaceX Cash vs. Long-Term Debt
    assert ("bot3", 9000000059) in live  # Big Tech Quarterly Interest Expense
    assert ("bot3", 9000000060) in live  # Big Tech Investments in Private Companies
    assert ("bot3", 9000000061) in live  # Debt Ceiling Headroom
    assert ("bot3", 9000000062) in live  # U.S. Treasury Debt Maturing by Year
    assert ("bot3", 9000000063) in live  # Federal Debt per US Resident
    assert ("bot3", 9000000064) in live  # US Customs Duty Collections
    assert ("bot3", 9000000065) in live  # Federal Funds Target Rate (Upper Bound)
    assert ("bot3", 9000000066) in live  # S&P 500 Maximum Drawdown Each Year
    assert ("bot3", 9000000067) in live  # SpaceX revenue vs. capex ($bn)
    assert ("bot3", 9000000068) in live  # Tesla revenue vs. capex ($bn)
    assert ("bot3", 9000000069) in live  # Bitcoin Yearly Candles
    assert ("bot3", 9000000070) in live  # YoY Change in US Public Debt
    assert ("bot3", 9000000081) in live  # Sector Performance, Last 12 Months
    assert ("bot3", 9000000082) in live  # US dollar strength
    assert ("bot3", 9000000083) in live  # US Dollar Index (DXY)
    assert ("bot3", 1088933824) in live  # SPCX Largest Shareholders
    assert ("bot3", 573914758) in live  # TSLA Quarterly Deliveries
    assert ("bot3", 514941984) in live  # TSLA CapEx
    assert ("bot3", 1284634184) in live  # TSLA Energy Gross Margin
    assert ("bot3", 1898460187) in live  # TSLA Energy Revenue
    assert ("bot3", 318084443) in live  # SpaceX Free Cash Flow
    assert ("bot3", 1027111563) in live  # SpaceX Capex
    assert ("bot3", 1921102868) in live  # Share Count Change
    assert ("bot3", 970035917) in live  # Buybacks TTM
    assert ("bot3", 922821390) in live  # Nasdaq-100 Forward PE
    assert ("bot2", 73869283) in live  # 93 BTC treasury buys vs sales
    assert ("bot3", 1608741572) in live  # Bitcoin ETFs Weekly Flows (Python render, published)
    assert len(cat["tabs"]) == 342, len(cat["tabs"])
    assert sum(1 for t in cat["tabs"] if t.get("book") == "bot1") == 143
    assert sum(1 for t in cat["tabs"] if t.get("book") == "bot2") == 81
    assert sum(1 for t in cat["tabs"] if t.get("book") == "bot3") == 118
    assert ("bot1", 1538787023) not in live  # 238 Health care job gains (retired 2026-11-30)
    assert ("bot1", 1358538622) not in live  # 208 Depreciation vs revenue (retired 2026-11-30)
    assert ("bot2", 640768342) not in live  # 54 Tesla vs legacy stocks 2026 YTD (retired 2026-11-30)
    assert ("bot1", 875924121) not in live  # 58 Import prices vs dollar (retired 2026-11-30)
    assert ("bot1", 345236488) not in live  # 197 BTC 4-year rolling return (retired 2026-11-30)
    assert ("bot1", 1690203185) not in live  # 40 Europe vs US natgas (retired 2026-12-01)
    assert ("bot1", 1136586665) not in live  # 78 Software & IP investment (retired 2026-12-01)
    assert ("bot1", 595180551) not in live  # 183 Fed net liquidity vs S&P (retired 2026-12-01)
    assert ("bot1", 1114766401) not in live  # 20 AI equipment capex (retired 2026-12-02)
    assert ("bot1", 1931780454) not in live  # 114 High beta vs low vol (retired 2026-12-02)
    assert ("bot1", 1303544197) not in live  # 168 Debt service split (retired 2026-12-02)
    assert ("bot1", 1167074374) not in live  # 299 Real yield vs breakeven (retired 2026-12-03)
    assert ("bot1", 2014366922) not in live  # 39 Oil-to-gas ratio (retired 2026-12-03)
    assert ("bot1", 852521452) not in live  # 170 Real credit card debt (retired 2026-12-03)
    assert ("bot1", 962992394) not in live  # 89 TSLA P-E vs Mag 7 (retired 2026-12-03)
    assert ("bot1", 1030630302) not in live  # 48 AUD vs copper (retired 2026-12-03)
    assert ("bot1", 1048508082) not in live  # 175 Apartment share of starts (retired 2026-12-03)
    assert ("bot1", 2032880030) not in live  # 10 Stock-bond corr (retired 2026-12-03)
    assert ("bot3", 1487555736) not in live  # A22. Gold Price Data (retired 2026-12-03)
    assert ("bot1", 856959974) not in live  # 280 Quantum computing stocks (retired 2026-12-04)
    assert ("bot1", 788240941) not in live  # 166 Tuition & childcare vs CPI (retired 2026-12-04)
    assert ("bot1", 1450839973) not in live  # 65 Price-to-income (retired 2026-12-04)
    assert ("bot1", 1324255202) not in live  # 242 Goods vs services spending (retired 2026-12-04)
    assert ("bot1", 520996938) not in live  # 64 Price-to-rent (retired 2026-12-04)
    assert ("bot1", 1081306527) not in live  # 116 REITs vs S&P vs 10Y (retired 2026-12-04)
    assert ("bot1", 1864361152) not in live  # 200 Stablecoins vs T-bills (retired 2026-12-04)
    assert ("bot1", 364521704) not in live  # 72 Corporate debt % GDP (retired 2026-12-04)
    assert ("bot1", 762190162) not in live  # 82 TSLA vs Mag 7 (retired 2026-12-07)
    assert ("bot1", 854627153) not in live  # 102 SpaceX valuation path (retired 2026-12-07)
    assert ("bot1", 1927664203) not in live  # 59 Inflation expectations (retired 2026-12-07)
    assert ("bot3", 978356289) not in live  # Anthropic Revenue vs Compute (retired 2026-12-07)
    assert ("bot1", 1659539939) not in live  # 134 Platinum vs gold (retired 2026-12-07)
    assert ("bot1", 1983689450) not in live  # 230 Hyperscaler capex by co (retired 2026-12-07)
    assert ("bot1", 1224590616) not in live  # 47 USDCAD vs oil (retired 2026-12-07)
    assert ("bot1", 1943923593) not in live  # 81 TSLA vs Nasdaq (retired 2026-12-08)
    assert ("bot1", 1144375750) not in live  # 146 USDT vs USDC share (retired 2026-12-08)
    assert ("bot1", 2007650510) not in live  # 241 Real income ex transfers (retired 2026-12-08)
    assert ("bot1", 505091898) not in live  # 297 Stock-bond correlation (retired 2026-12-08)
    assert ("bot1", 1284986570) not in live  # 95 MSTR beta to BTC (retired 2026-12-08)
    assert ("bot1", 1628691761) not in live  # 108 SPCX vs space stocks (retired 2026-12-10)
    assert ("bot2", 2055282175) not in live  # 22 Big Tech unbooked leases by co (retired 2026-12-10)
    assert ("bot1", 1636664411) not in live  # 272 Midterm-year S&P path (retired 2026-12-10)
    assert ("bot1", 509379210) not in live  # 90 TSLA gross margin vs price (retired 2026-12-10)
    assert ("bot1", 1617027486) not in live  # 189 Real wage growth (retired 2026-12-10)
    assert ("bot1", 1701983428) not in live  # 93 MSTR mNAV premium (retired 2026-12-11)
    assert ("bot1", 78031299) not in live  # 05 BTC vs dollar corr (retired 2026-12-11)
    assert ("bot1", 391793469) not in live  # 117 Homebuilders vs S&P (retired 2026-12-11)
    assert ("bot1", 187474099) not in live  # 92 MSTR priced in BTC (retired 2026-12-11)
    assert ("bot1", 2017265191) not in live  # 75 Freight vs industry (retired 2026-12-11)
    assert ("bot1", 123795134) not in live  # 50 Nikkei in USD (retired 2026-12-11)
    assert ("bot1", 2092406374) not in live  # 231 Prime-age employment rate (retired 2026-12-11)
    assert ("bot1", 1011438506) not in live  # 302 Tesla profit ex credits (retired 2026-12-11)
    assert ("bot1", 735148827) not in live  # 19 Semis vs industry (retired 2026-12-11)
    assert ("bot1", 1424667465) not in live  # 268 Gas storage vs 5-yr avg (retired 2026-12-13)
    assert ("bot1", 1435363732) not in live  # 250 Homeownership vs vacancy (retired 2026-12-13)
    assert ("bot1", 448314317) not in live  # 71 Net worth to income (retired 2026-12-13)
    assert ("bot1", 727384462) not in live  # 176 Misery index vs sentiment (retired 2026-12-14)
    assert ("bot2", 552939387) not in live  # 80 Neocloud stocks 2026 YTD (retired 2026-12-14)
    assert ("bot2", 2073270825) not in live  # 44 EV deliveries Q3 2026 (retired 2026-12-14)
    assert ("bot1", 619315429) not in live  # 210 AI backlog RPO (retired 2026-12-14)
    assert ("bot1", 1164178367) not in live  # 132 Energy stocks vs oil (retired 2026-12-14)
    assert ("bot2", 503606624) not in live  # 21 Oracle share count (retired 2026-12-15)
    assert ("bot1", 1019005330) not in live  # 246 Households all-in on stocks (retired 2026-12-15)
    assert ("bot1", 97827248) not in live  # 79 Chip capacity utilization (retired 2026-12-15)
    assert ("bot1", 1340091746) not in live  # 157 Real chip prices (retired 2026-12-15)
    assert ("bot2", 1652743943) not in live  # 11 MSTR since Jun 29 table (retired 2026-12-15)
    assert ("bot1", 525849373) not in live  # 174 Home listings vs pre-COVID (retired 2026-12-15)
    assert ("bot1", 358971003) not in live  # 155 Software vs semis (retired 2026-12-17)
    assert ("bot2", 1713824403) not in live  # 55 Capex intensity vs legacy (retired 2026-12-17)
    assert ("bot1", 558277085) not in live  # 332 Capex to depreciation (retired 2026-12-17)
    assert ("bot1", 792488210) not in live  # 165 Used vs new car prices (retired 2026-12-17)
    assert ("bot2", 1452925484) not in live  # 46 EV revenue mix Q2 2026 (retired 2026-12-17)
    assert ("bot1", 1039927709) not in live  # 188 Tech jobs since ChatGPT (retired 2026-12-17)
    assert ("bot1", 131301263) not in live  # 212 Big Tech capex vs buybacks (retired 2026-12-18)
    assert ("bot1", 1697134713) not in live  # 60 Real retail sales (retired 2026-12-23)
    assert ("bot1", 792345439) not in live  # 267 LNG export boom (retired 2026-12-23)
    assert ("bot1", 868237201) not in live  # 49 CRE loans vs office build (retired 2026-12-23)
    assert ("bot1", 733691549) not in live  # 80 Productivity vs labor costs (retired 2026-12-23)
    assert ("bot1", 594760140) not in live  # 262 China tech vs Nasdaq (retired 2026-12-25)
    assert ("bot1", 1414734123) not in live  # 144 BTC miners AI pivot (retired 2026-12-26)
    assert ("bot1", 426431229) not in live  # 308 Tesla revenue per car (retired 2026-12-28)
    assert ("bot1", 1226066028) not in live  # 169 Non-mortgage interest (retired 2026-12-29)
    assert ("bot1", 1925440514) not in live  # 278 Defense stocks vs S&P (retired 2026-12-30)
    assert ("bot2", 1938278543) not in live  # 42 NASA lunar lander contracts (retired 2026-12-30)
    assert ("bot3", 1863510679) not in live  # S&P 500 Market Caps (retired 2026-12-31)
    assert ("bot1", 1121141532) not in live  # 273 S&P 500 by calendar month (retired 2026-12-31)
    assert ("bot1", 1836327978) not in live  # 85 TSLA deliveries vs price (retired 2026-12-31)
    assert ("bot1", 1286532189) not in live  # 143 Coinbase vs BTC (retired 2027-01-01)
    assert ("bot2", 818663135) not in live  # 96 SpaceX revenue by year (retired 2026-12-31)
    assert ("bot2", 749256220) not in live  # 47 EV market cap per car (retired 2026-12-25)
    blob = json.dumps(cat)
    assert "09 Real S&P 500" not in blob
    assert "41 VIX term structure" not in blob
    assert "46 UK-US spread vs GBP" not in blob
    assert "63 Auto loans vs sales" not in blob
    assert "84 TSLA volatility vs peers" not in blob
    assert "112 Transports vs Industrials" not in blob
    assert "205 Meta Reality Labs losses" not in blob
    assert "218 AI stocks price-to-sales" not in blob
    assert "248 Low-hire, low-fire" not in blob
    assert "333 Big Tech net PP&E" not in blob
    assert "201 Nvidia data center revenue" not in blob
    assert "Nvidia became a data-center company" not in blob
    assert "227 Private AI lab valuations" not in blob
    assert "Private AI lab valuations from funding rounds" not in blob
    assert "119 Emerging markets vs US" not in blob
    assert "Emerging markets vs US stocks" not in blob
    assert "86 TSLA vs Toyota+GM+Ford" not in blob
    assert "Tesla market cap vs Toyota, GM and Ford combined" not in blob
    assert "22 LTC & BCH in BTC" not in blob
    assert "Old altcoins priced in Bitcoin" not in blob
    assert "56 Food home vs away" not in blob
    assert "Groceries vs restaurants" not in blob
    assert "111 Value vs growth" not in blob
    assert "Russell 1000 Value" not in blob
    assert "191 Real gold price" not in blob
    assert "inflation-adjusted price vs the 1980 peak" not in blob
    assert "295 Tesla vs GM vs Ford margins" not in blob
    assert "Tesla's margin edge is gone" not in blob
    assert "159 Uranium & nuclear vs S&P" not in blob
    assert "Nuclear for AI power: uranium stocks vs the S&P 500" not in blob
    assert "45 Euro spreads vs Bunds" not in blob
    assert "Euro-area 10-year spreads over Germany" not in blob
    assert "56 ROIC Tesla vs legacy and EV" not in blob
    assert "Return on invested capital: BYD 12.4%" not in blob
    assert "126 CCC vs BB spread" not in blob
    assert "Junk-bond quality gap: CCC spread minus BB spread" not in blob
    assert "204 Cloud operating margins" not in blob
    assert "Cloud profitability: operating margin of AWS vs Google Cloud" not in blob
    assert "206 Data center chip revenue" not in blob
    assert "The AI chip scoreboard: quarterly data-center revenue" not in blob
    assert "198 Musk Inc vs mega caps" not in blob
    assert "market value since the SpaceX IPO" not in blob
    assert "256 Uncle Sam's borrowing cost" not in blob
    assert "average interest rate paid on federal debt vs the 10-year yield" not in blob
    assert "35 S&P 500 in gold" not in blob
    assert "The S&P 500 priced in gold (ounces per index unit)" not in blob
    assert "73 Bank loan-to-deposit" not in blob
    assert "US banks: loan-to-deposit ratio and loan growth" not in blob
    assert "74 Neocloud quarterly revenue" not in blob
    assert "Neocloud quarterly revenue ($M)" not in blob
    assert "337 US power sales by sector" not in blob
    assert "US electricity sales growth by sector: commercial leads" not in blob
    assert "184 Buffett indicator" not in blob
    assert "US stock market value ÷ GDP" not in blob
    assert "131 Refining crack spread" not in blob
    assert "3-2-1 crack spread" not in blob
    assert "Nvidia valuation: price-to-sales and trailing P/E (month-end)" not in blob
    assert "Where Nvidia bills its sales: revenue share by customer billing location (quarterly)" not in blob
    assert "161 Nvidia P-S and P-E" not in blob
    assert "202 Nvidia revenue by geography" not in blob
    assert "Asia's AI chip exporters: Korea (EWY) and Taiwan (EWT) vs the S&P 500" not in blob
    assert "The Fed's 'supercore': services ex-shelter inflation vs core and headline CPI" not in blob
    assert "158 Korea & Taiwan vs S&P" not in blob
    assert "163 Supercore vs core CPI" not in blob
    assert "99 MSTR BTC per share" not in blob
    assert "Strategy: bitcoin per diluted share vs share count (at each 8-K)" not in blob
    assert "81 CoreWeave margins" not in blob
    assert "CoreWeave margins (%)" not in blob
    assert "98 MSTR vs BTC drawdowns" not in blob
    assert "Strategy vs bitcoin: drawdown from record close" not in blob
    assert "151 Big Tech capex vs Nvidia" not in blob
    assert "223 Micron revenue & margin" not in blob
    assert "226 OpenAI vs Anthropic revenue" not in blob
    assert "263 Tariff pass-through" not in blob
    assert "Are tariffs showing up in prices? Import-heavy goods CPI vs core CPI (Jan 2025 = 100)" not in blob
    assert "213 Chip gross margins" not in blob
    assert "Who captures AI chip profits?" not in blob
    assert "326 Big Tech capex vs FCF" not in blob
    assert "Big Tech 4: quarterly capex has overtaken free cash flow" not in blob
    assert "258 Trade policy uncertainty" not in blob
    assert "Tariff shock in the news" not in blob
    assert "293 Home equity share" not in blob
    assert "Homeowners' equity as % of household real estate value" not in blob
    assert "311 Tesla cash vs debt" not in blob
    assert "Tesla cash & short-term investments vs debt, quarter ends" not in blob
    assert "16 USDJPY vs US-JP spread" not in blob
    assert "The yen has stopped following rate spreads" not in blob
    assert "74 Real GDP vs GDI" not in blob
    assert "Two measures of growth: real GDP vs real GDI" not in blob
    assert "79 Neocloud valuation table" not in blob
    assert "Neocloud valuation vs revenue run-rate" not in blob
    assert "45 EV free cash flow Q2 2026" not in blob
    assert "Q2 2026 free cash flow: Lucid" not in blob
    assert "42 VIX vs realized vol" not in blob
    assert "Fear premium: VIX vs actual S&P 500 volatility" not in blob
    assert "275 Tech vs financials" not in blob
    assert "Tech vs banks: Technology Select Sector" not in blob
    assert "12 Breakeven vs CPI" not in blob
    assert "122 Bond vol vs stock vol" not in blob
    assert "Bond market fear vs stock market fear: MOVE ÷ VIX" not in blob
    assert "232 Quits vs wage growth" not in blob
    assert "Job-hopping predicts pay raises: quits rate vs wage growth (Atlanta Fed tracker)" not in blob
    assert "162 Factory construction boom" not in blob
    assert "Chips Act & AI fabs: real US manufacturing construction spending" not in blob
    assert "153 Big Tech capex intensity" not in blob
    assert "Capex intensity: Big Tech capital spending as % of revenue (trailing 4Q)" not in blob
    assert "43 Nasdaq vs S&P ratio" not in blob
    assert "Tech leadership: Nasdaq Composite ÷ S&P 500" not in blob
    assert "109 Equal vs cap-weight S&P" not in blob
    assert "Equal-weight vs cap-weight S&P 500: relative total return (RSP ÷ SPY)" not in blob
    assert "135 Real coffee & cocoa" not in blob
    assert "Coffee and cocoa prices adjusted for inflation (Aug 2026 dollars)" not in blob
    assert "173 Continuing/initial claims" not in blob
    assert "Hard to find a new job: continuing claims per initial claim (4-week averages)" not in blob
    assert "239 Foreign vs native-born jobs" not in blob
    assert "employment of foreign-born vs native-born workers" not in blob
    assert "233 Older workers participation" not in blob
    assert "labor force participation of Americans 55+" not in blob
    assert "57 PPI vs CPI" not in blob
    assert "Pipeline inflation: producer prices vs consumer prices (YoY)" not in blob
    assert "55 Shelter vs home prices" not in blob
    assert "Home prices lead shelter inflation by ~1 year" not in blob
    assert "115 Regional banks vs S&P" not in blob
    assert "Regional banks vs the S&P 500 (KRE ÷ SPY, total return)" not in blob
    assert "128 Long bonds vs stocks DD" not in blob
    assert "The long-bond bear market: TLT vs SPY drawdowns" not in blob
    assert "186 Sahm rule recession gauge" not in blob
    assert "Sahm rule recession indicator" not in blob
    assert "225 Nvidia inventory & DSO" not in blob
    assert "Is Nvidia stuffing the channel?" not in blob
    assert "259 Financial conditions" not in blob
    assert "Financial conditions are loose:" not in blob
    assert "285 Ethereum L2s: Base leads" not in blob
    assert "Ethereum layer-2 race:" not in blob
    assert "322 Microsoft quarterly FCF" not in blob
    assert "Microsoft: operating cash flow, capex and free cash flow per quarter (USD bn)" not in blob
    assert "324 Amazon quarterly FCF" not in blob
    assert "Amazon: operating cash flow, capex and free cash flow per quarter (USD bn)" not in blob
    assert "Bitcoin correlation with gold" not in blob
    gold = next(t for t in cat["tabs"] if t["book"] == "bot3" and t["gid"] == 1536200109)
    assert [c["n"] for c in gold["chartList"]] == [1, 2]
    assert [c["title"] for c in gold["chartList"]] == [
        "Bitcoin denominated in Gold (BTC/Gold price per oz)",
        "Bitcoin denominated in Gold (BTC/Gold price per oz)",
    ]
    assert gold["charts"] == ["Bitcoin denominated in Gold (BTC/Gold price per oz)"]
    assert gold.get("thumb") == "sheets/thumbs/bot3/1536200109.jpg"
    names = {t["tab"] for t in cat["tabs"]}
    for keep in (
        "156 Nasdaq dot-com vs AI era",
        "229 Nvidia vs country GDPs",
        "75 CoreWeave backlog vs revenue",
        "92 MSTR priced in BTC",
        "68 Trade balance % GDP",
        "190 Work minutes gas & eggs",
        "192 S&P 10-yr real returns",
        "294 Median home in BTC & gold",
        "296 Stocks vs bonds, 10-yr",
        "160 China vs Mexico vs Taiwan",
        "57 EBITDA margin Tesla vs peers",
        "203 Cloud growth race",
        "34 BTC supply inflation",
        "36 Gold vs real yield",
        "130 Brent-WTI spread",
        "183 Fed net liquidity vs S&P",
        "207 Hyperscaler free cash flow",
        "255 2Y yield minus fed funds",
        "257 Federal debt % of GDP",
        "338 Utility capex boom",
        "73 US ETF BTC holdings",
        "76 Neocloud capex vs revenue",
        "6 MSTR vs ASST leverage",
    ):
        assert keep in names, keep
    assert tab_excluded("bot2", 841222865)  # 18 Big Tech unbooked DC leases (retired 2026-11-20)
    today = json.load(open(os.path.join(repo, "static", "cotd", "today.json"), encoding="utf-8"))
    today_blob = json.dumps(today)
    # today.json is whatever edition is committed, not a frozen calendar date.
    edition = str(today.get("date") or "")
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", edition), edition
    assert isinstance(today.get("picks"), list) and isinstance(today.get("items"), list)
    import cotd_build
    assert today.get("theme") == cotd_build.theme_line(len(today["items"]), len(today["picks"])), today.get("theme")
    assert "1547332232" not in today_blob and "643299192" not in today_blob
    assert "1791345316" not in today_blob and "1370617918" not in today_blob
    for gid in (292208014, 418894352, 2119398138, 1584345646, 1186940001, 501919598, 579853621,
                1308503061, 748431671, 254001772, 1536200109,
                1238930141, 1835714359, 492285771, 220064271, 79264442, 1755343475, 1067583608,
                1924976898, 1978525586, 1255387315, 1522766504, 1163669375, 1576800449,
                1192979444, 1912487083, 664060481, 1778640335,
                1476428159, 1459587255, 687897000, 546391999, 195161343, 321339250, 2128724732, 189736118, 1981719475, 519508812, 45161413, 567489150, 601460115, 1024470894, 1771590089, 1566394978, 780786735, 248629477, 1965360503, 583946273, 327679061, 971499761, 909478550, 1828414017, 902803117, 949971563, 1234832613, 727565635, 626951791, 673256883, 711603553, 254194955, 1149583871, 2047295555, 84709656, 1328859831, 125248111, 208477863, 1834386145, 1635736949, 747711957, 378380409, 4940912, 1188646727, 847095656, 1694432360, 1421725187, 1607076800, 1924940296, 1966044875, 1161030254, 841222865, 1554167260, 978859168, 1085148301, 1112919588, 100580780, 300777512, 550839420, 102043516, 1942752546, 924884708, 2000805977, 1652000524, 1692929819, 1027143376):
        assert str(gid) not in today_blob, gid
    assert "161 Nvidia P-S and P-E" not in today_blob
    assert "202 Nvidia revenue by geography" not in today_blob
    assert "158 Korea & Taiwan vs S&P" not in today_blob
    assert "163 Supercore vs core CPI" not in today_blob
    assert "81 CoreWeave margins" not in today_blob
    assert "98 MSTR vs BTC drawdowns" not in today_blob
    assert "151 Big Tech capex vs Nvidia" not in today_blob
    assert "223 Micron revenue & margin" not in today_blob
    assert "226 OpenAI vs Anthropic revenue" not in today_blob
    assert "263 Tariff pass-through" not in today_blob
    assert "12 Breakeven vs CPI" not in today_blob
    assert "122 Bond vol vs stock vol" not in today_blob
    assert "232 Quits vs wage growth" not in today_blob
    assert "162 Factory construction boom" not in today_blob
    assert "153 Big Tech capex intensity" not in today_blob
    assert "43 Nasdaq vs S&P ratio" not in today_blob
    assert "109 Equal vs cap-weight S&P" not in today_blob
    assert "135 Real coffee & cocoa" not in today_blob
    assert "173 Continuing/initial claims" not in today_blob
    assert "239 Foreign vs native-born jobs" not in today_blob
    assert "233 Older workers participation" not in today_blob
    assert "57 PPI vs CPI" not in today_blob
    assert "Pipeline inflation: producer prices vs consumer prices" not in today_blob
    assert "55 Shelter vs home prices" not in today_blob
    assert "Home prices lead shelter inflation" not in today_blob
    assert "115 Regional banks vs S&P" not in today_blob
    assert "128 Long bonds vs stocks DD" not in today_blob
    assert "186 Sahm rule recession gauge" not in today_blob
    assert "225 Nvidia inventory & DSO" not in today_blob
    assert "Is Nvidia stuffing the channel?" not in today_blob
    assert "259 Financial conditions" not in today_blob
    assert "285 Ethereum L2s: Base leads" not in today_blob
    assert "322 Microsoft quarterly FCF" not in today_blob
    assert "324 Amazon quarterly FCF" not in today_blob
    assert "201 Nvidia data center revenue" not in today_blob
    assert "Nvidia became a data-center company" not in today_blob
    assert "227 Private AI lab valuations" not in today_blob
    assert "Private AI lab valuations from funding rounds" not in today_blob
    assert "119 Emerging markets vs US" not in today_blob
    assert "86 TSLA vs Toyota+GM+Ford" not in today_blob
    assert "22 LTC & BCH in BTC" not in today_blob
    assert "56 Food home vs away" not in today_blob
    assert "Groceries vs restaurants" not in today_blob
    assert "111 Value vs growth" not in today_blob
    assert "191 Real gold price" not in today_blob
    assert "295 Tesla vs GM vs Ford margins" not in today_blob
    assert "159 Uranium & nuclear vs S&P" not in today_blob
    assert "45 Euro spreads vs Bunds" not in today_blob
    assert "56 ROIC Tesla vs legacy and EV" not in today_blob
    assert "126 CCC vs BB spread" not in today_blob
    assert "204 Cloud operating margins" not in today_blob
    assert "206 Data center chip revenue" not in today_blob
    assert "The AI chip scoreboard" not in today_blob
    assert "198 Musk Inc vs mega caps" not in today_blob
    assert "256 Uncle Sam's borrowing cost" not in today_blob
    assert "35 S&P 500 in gold" not in today_blob
    assert "The S&P 500 priced in gold" not in today_blob
    assert "73 Bank loan-to-deposit" not in today_blob
    assert "74 Neocloud quarterly revenue" not in today_blob
    assert "337 US power sales by sector" not in today_blob
    assert "184 Buffett indicator" not in today_blob
    assert "131 Refining crack spread" not in today_blob
    assert "215 Most profitable companies" not in today_blob
    assert "185 r minus g" not in today_blob
    assert "182 Real fed funds rate" not in today_blob
    assert "209 Oracle cash burn" not in today_blob
    assert "113 Discretionary vs Staples" not in today_blob
    assert "125 Junk vs IG spread ratio" not in today_blob
    assert "199 Margin debt vs S&P" not in today_blob
    assert "38 Copper-gold vs 10Y" not in today_blob
    assert "323 Alphabet quarterly FCF" not in today_blob
    assert "177 Real GDP US vs EU vs Japan" not in today_blob
    assert "53 Dividends and buybacks vs legacy" not in today_blob
    assert "23 Nvidia commitments table" not in today_blob
    assert "50 BEV share H1 2026" not in today_blob
    assert "6 MSTR leverage" not in today_blob
    assert "Strategy's leverage, Jan 2025" not in today_blob
    assert not any(it.get("tab") == "6 MSTR vs ASST leverage" for it in today["items"])
    assert not any(it.get("title") == "Strategy vs Strive leverage: Strategy 31% of its bitcoin, Strive 65%" for it in today["items"])
    assert "Bitcoin correlation with gold" not in today_blob
    assert "Taiwan's chip stocks surge" not in today["theme"]
    assert "October CPI is due Tuesday" not in today["theme"]
    assert "Anthropic's IPO roadshow" not in today["theme"]
    assert "Nvidia and Micron drop off BofA" not in today["theme"]
    images = [it["image"] for it in today["items"] if it.get("image")]
    pick_images = [it["image"] for it in today["picks"] if it.get("image")]
    prefix = "cotd/%s/" % edition
    for name in images + pick_images:
        assert str(name).startswith(prefix), name
        assert os.path.isfile(os.path.join(repo, "static", name)), name
    for rel in (
        "static/sheets/full/bot1/1547332232.png",
        "static/sheets/full/bot1/643299192.png",
        "static/sheets/thumbs/bot1/1547332232.jpg",
        "static/sheets/thumbs/bot1/643299192.jpg",
        "static/cotd/2026-11-07/05.png",
        "static/cotd/2026-11-07/06.png",
        "static/sheets/full/bot1/1791345316.png",
        "static/sheets/full/bot1/1370617918.png",
        "static/sheets/thumbs/bot1/1791345316.jpg",
        "static/sheets/thumbs/bot1/1370617918.jpg",
        "static/cotd/2026-11-09/18.png",
        "static/cotd/2026-11-09/20.png",
    ):
        assert not os.path.isfile(os.path.join(repo, rel)), rel
    def edition_pngs(date, absent, present):
        # Older editions are deleted as new days are published. Check a day only while its folder is still committed.
        folder = os.path.join(repo, "static", "cotd", date)
        if not os.path.isdir(folder):
            return
        for name in absent:
            assert not os.path.isfile(os.path.join(folder, name)), (date, name)
        for name in present:
            assert os.path.isfile(os.path.join(folder, name)), (date, name)
    edition_pngs("2026-11-10",
                 ("02.png", "03.png", "10.png", "12.png", "16.png", "17.png", "18.png"),
                 ("01.png", "04.png", "11.png", "13.png", "15.png", "19.png", "20.png"))
    edition_pngs("2026-11-11",
                 ("01.png", "07.png", "14.png", "15.png"),
                 ("02.png", "04.png", "08.png", "13.png", "16.png", "18.png", "20.png"))
    edition_pngs("2026-11-12",
                 ("06.png", "08.png", "10.png", "11.png", "12.png", "13.png", "18.png"),
                 ("01.png", "05.png", "07.png", "09.png", "14.png", "16.png", "19.png", "22.png", "25.png"))
    edition_pngs("2026-11-13",
                 ("01.png", "07.png", "08.png", "10.png", "13.png", "14.png", "16.png", "18.png", "21.png", "22.png"),
                 ("02.png", "03.png", "04.png", "05.png", "06.png", "09.png", "11.png", "12.png", "15.png", "17.png", "19.png", "20.png", "23.png", "24.png", "25.png"))
    edition_pngs("2026-11-14",
                 ("04.png", "05.png", "10.png", "15.png", "20.png", "21.png", "22.png"),
                 ("01.png", "02.png", "03.png", "06.png", "07.png", "08.png", "11.png", "12.png", "13.png", "14.png", "16.png", "17.png", "18.png", "19.png", "23.png", "24.png", "25.png"))
    edition_pngs("2026-11-15",
                 ("06.png", "07.png", "12.png", "14.png", "18.png", "19.png", "25.png"),
                 ("01.png", "02.png", "03.png", "04.png", "05.png", "08.png", "09.png", "10.png", "11.png", "13.png", "15.png", "16.png", "17.png", "20.png", "21.png", "22.png", "23.png", "24.png"))
    edition_pngs("2026-11-16",
                 ("02.png", "03.png", "04.png", "07.png", "09.png", "12.png", "17.png", "18.png", "19.png"),
                 ("01.png", "05.png", "06.png", "08.png", "10.png", "11.png", "13.png", "14.png", "15.png", "16.png", "20.png", "21.png", "22.png", "23.png", "24.png", "25.png"))
    edition_pngs("2026-11-17",
                 ("02.png", "06.png", "07.png", "09.png", "10.png", "12.png", "14.png", "16.png", "18.png", "20.png", "22.png", "23.png", "24.png"),
                 ("01.png", "03.png", "04.png", "05.png", "08.png", "11.png", "13.png", "15.png", "17.png", "19.png", "21.png", "25.png"))
    for rel in (
        "static/sheets/full/bot3/1536200109_2.png",
        "static/sheets/full/bot3/1536200109_3.png",
    ):
        assert not os.path.isfile(os.path.join(repo, rel)), rel
    for rel in (
        "static/sheets/full/bot3/1536200109.png",
        "static/sheets/thumbs/bot3/1536200109.jpg",
    ):
        assert os.path.isfile(os.path.join(repo, rel)), rel
    import sheets_thumbs
    from PIL import Image
    with Image.open(os.path.join(repo, "static/sheets/full/bot3/1536200109.png")) as gold_im:
        assert not sheets_thumbs.blank(gold_im)
    with Image.open(os.path.join(repo, "static/sheets/thumbs/bot3/1536200109.jpg")) as gold_thumb:
        assert not sheets_thumbs.blank(gold_thumb)
    for book, gid in EXCLUDED_TABS:
        for rel in (
            "static/sheets/full/%s/%d.png" % (book, gid),
            "static/sheets/thumbs/%s/%d.jpg" % (book, gid),
        ):
            assert not os.path.isfile(os.path.join(repo, rel)), rel
        full_dir = os.path.join(repo, "static", "sheets", "full", book)
        if os.path.isdir(full_dir):
            prefix = "%d" % gid
            for fn in os.listdir(full_dir):
                stem = fn[:-4] if fn.lower().endswith(".png") else ""
                assert stem != prefix and not stem.startswith(prefix + "_"), (book, fn)
    for rel in (
        "static/sheets/full/bot2/645072508.png",
        "static/sheets/thumbs/bot2/645072508.jpg",
        "static/sheets/full/bot2/530554790.png",
        "static/sheets/thumbs/bot2/530554790.jpg",
        "static/sheets/full/bot1/171599627.png",
        "static/sheets/full/bot1/397488583.png",
        "static/sheets/full/bot1/1892662496.png",
        "static/sheets/full/bot3/1027111563.png",
    ):
        assert os.path.isfile(os.path.join(repo, rel)), rel
    scratch = tempfile.mkdtemp(prefix="excluded-assets-")
    try:
        keep_rels = [
            "static/sheets/full/bot1/1796631140.png",
            "static/sheets/full/bot1/171599627.png",
            "static/sheets/full/bot1/1892662496.png",
            "static/sheets/full/bot2/645072508.png",
            "static/sheets/full/bot2/530554790.png",
        ]
        drop_rels = []
        for book, gid in sorted(EXCLUDED_TABS):
            drop_rels.append("static/sheets/full/%s/%d.png" % (book, gid))
            drop_rels.append("static/sheets/full/%s/%d_2.png" % (book, gid))
            drop_rels.append("static/sheets/thumbs/%s/%d.jpg" % (book, gid))
        for rel in keep_rels + drop_rels:
            path = os.path.join(scratch, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(b"x")
        gone = prune_excluded_assets(scratch)
        for rel in keep_rels:
            assert os.path.isfile(os.path.join(scratch, rel)), rel
        for rel in drop_rels:
            assert not os.path.exists(os.path.join(scratch, rel)), rel
        for book, gid in EXCLUDED_TABS:
            assert any(str(gid) in r for r in gone), gid
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    debt = next(t for t in cat["tabs"] if t["book"] == "bot3" and t["gid"] == 1145735379)
    assert [c["n"] for c in debt["chartList"]] == [1, 2, 3, 4, 5]
    assert [c["title"] for c in debt["chartList"]] == [
        "Strategy bitcoin on balance sheet",
        "Strategy BTC Holdings Q/Q Change",
        "Strategy BTC/Share (in Sats)",
        "MSTR mNAV",
        "MSTR Market Cap vs. BTC Reserve Value",
    ]
    assert debt["charts"] == [c["title"] for c in debt["chartList"]]
    rec = next(t for t in cat["tabs"] if t["book"] == "bot3" and t["gid"] == 729377719)
    assert [c["title"] for c in rec["chartList"]] == [
        "MSTR Net BTC per share (sats)",
        "mNAV = MSTR market price / Net BTC per share ($)",
    ]
    assert [c["n"] for c in rec["chartList"]] == [2, 3]
    assert rec["charts"] == [c["title"] for c in rec["chartList"]]
    # That Q/Q chart was in the 2026-11-12 edition. Skip once that edition has been pruned.
    cards_path = os.path.join(repo, "static", "cotd", "2026-11-12", "cards.json")
    if os.path.isfile(cards_path):
        cards = json.load(open(cards_path, encoding="utf-8"))
        qq = [it for it in (cards.get("items") or []) if it.get("title") == "Strategy BTC Holdings Q/Q Change"]
        assert [it.get("chart_n") for it in qq] == [2], qq
        card_ns = []
        for key in ("items", "random", "picks"):
            for it in cards.get(key) or []:
                if isinstance(it, dict) and it.get("gid") == 1145735379 and it.get("title") == "Strategy BTC Holdings Q/Q Change":
                    card_ns.append((key, it.get("chart_n")))
        assert card_ns == [("items", 2), ("random", 2)], card_ns
    # Position order, not spreadsheets.get charts[] order. pngChartsSorted_ is
    # anchor row, then column, then the original index.
    def placed(title, row, col):
        anchor = {}
        if row:
            anchor["rowIndex"] = row
        if col:
            anchor["columnIndex"] = col
        return {"spec": {"title": title}, "position": {"overlayPosition": {"anchorCell": anchor}}}
    cab = {"charts": [placed("C", 10, 0), placed("A", 1, 0), placed("B", 2, 0)]}
    assert [c["title"] for c in chart_list(cab)] == ["A", "B", "C"]
    assert [c["n"] for c in chart_list(cab)] == [1, 2, 3]
    assert chart_titles(cab) == ["A", "B", "C"]
    # Same row: column order, and a same-cell tie keeps the original index.
    tied = {"charts": [placed("Right", 5, 4), placed("Left", 5, 0), placed("RightLater", 5, 4)]}
    assert [c["title"] for c in chart_list(tied)] == ["Left", "Right", "RightLater"]
    # MSTR Debt shape: the first inserted chart sits last on the sheet.
    mstr = {"charts": [
        placed("MSTR mNAV", 60, 0),
        placed("Strategy bitcoin on balance sheet", 0, 0),
        placed("Strategy BTC Holdings Q/Q Change", 20, 0),
        placed("Strategy BTC/Share (in Sats)", 40, 0),
    ]}
    assert [c["title"] for c in chart_list(mstr)] == [
        "Strategy bitcoin on balance sheet",
        "Strategy BTC Holdings Q/Q Change",
        "Strategy BTC/Share (in Sats)",
        "MSTR mNAV",
    ]
    assert chart_titles(mstr) == [c["title"] for c in chart_list(mstr)]
    assert chart_list({"charts": [{"spec": {"title": "Only"}}]}) == [{"n": 1, "title": "Only"}]
    assert chart_list({"charts": []}) == []
    missing = {"charts": [{"spec": {"title": "First"}}, {"spec": {"title": "Second"}}]}
    assert chart_list(missing) is None and chart_titles(missing) is None
    partial = {"charts": [placed("Has", 1, 0), {"spec": {"title": "Missing"}}]}
    assert chart_list(partial) is None
    # An excluded multi-chart tab is still excluded when it has no position.
    _b, rows, _hidden, excluded_n = one({
        "spreadsheetId": sid,
        "properties": {"title": "Bot experiments"},
        "sheets": [
            {"properties": {"title": "87 TSLA beta to Nasdaq", "sheetId": 333185169, "index": 0},
             "charts": [{"spec": {"title": "A"}}, {"spec": {"title": "B"}}]},
            {"properties": {"title": "kept", "sheetId": 999, "index": 1},
             "charts": [{"spec": {"title": "Only"}}]},
        ],
    })
    assert excluded_n == 1 and [t["gid"] for t in rows] == [999], rows
    assert rows[0]["chartList"] == [{"n": 1, "title": "Only"}]
    assert not any(t.get("_unpositioned") for t in rows)
    # Importer still skips by catalog n, which is the PNG (n) suffix. No importer change.
    import import_full_pngs
    listed = chart_list(mstr)
    skip_tabs = [{"book": "bot3", "gid": 1145735379, "chartList": listed}]
    for n in (1, 2, 3, 4):
        assert not import_full_pngs.skip_chart_image(skip_tabs, "bot3", 1145735379, n), n
    assert import_full_pngs.skip_chart_image(skip_tabs, "bot3", 1145735379, 5)
    untitled = {"charts": [placed("Chart 2", 1, 0), placed("Kept", 3, 0)]}
    utabs = [{"book": "bot3", "gid": 9, "chartList": chart_list(untitled)}]
    assert import_full_pngs.skip_chart_image(utabs, "bot3", 9, 1)
    assert not import_full_pngs.skip_chart_image(utabs, "bot3", 9, 2)
    # A title-only dump must not undo a position-order catalog. A dump that
    # carries anchors must number a wrong catalog into position order.
    bot3 = "1BiV5QZti6uHTK1xBFDrTxcY9pimy0tR9o5YZb2fIqNU"
    debt_titles = [c["title"] for c in listed]
    debt_list = [{"n": i, "title": title} for i, title in enumerate(debt_titles, 1)]
    api_titles = [
        "MSTR mNAV",
        "Strategy bitcoin on balance sheet",
        "Strategy BTC Holdings Q/Q Change",
        "Strategy BTC/Share (in Sats)",
    ]
    api_list = [{"n": i, "title": title} for i, title in enumerate(api_titles, 1)]
    rec_titles = [
        "MSTR Amplification",
        "MSTR Net BTC per share (sats)",
        "mNAV = MSTR market price / Net BTC per share ($)",
    ]
    rec_list = [{"n": i, "title": title} for i, title in enumerate(rec_titles, 1)]
    rec_api = [
        "mNAV = MSTR market price / Net BTC per share ($)",
        "MSTR Net BTC per share (sats)",
        "MSTR Amplification",
    ]
    def sheet_row(title, gid, charts):
        return {"properties": {"title": title, "sheetId": gid, "index": gid}, "charts": charts}
    bare = [
        sheet_row("MSTR Debt", 1145735379, [{"spec": {"title": t}} for t in api_titles]),
        sheet_row("MSTR Debt recording", 729377719, [{"spec": {"title": t}} for t in rec_api]),
        sheet_row("Solo", 42, [{"spec": {"title": "Only chart"}}]),
        sheet_row("New Pair", 77, [{"spec": {"title": "Right"}}, {"spec": {"title": "Left"}}]),
    ]
    positioned = [
        sheet_row("MSTR Debt", 1145735379, mstr["charts"]),
        sheet_row("MSTR Debt recording", 729377719, [
            placed(rec_api[0], 40, 0),
            placed(rec_api[1], 20, 0),
            placed(rec_api[2], 0, 0),
        ]),
        sheet_row("Solo", 42, [{"spec": {"title": "Only chart"}}]),
        sheet_row("New Pair", 77, [placed("Right", 1, 5), placed("Left", 1, 0)]),
    ]
    order_repo = tempfile.mkdtemp(prefix="chart-order-")
    try:
        cat_dir = os.path.join(order_repo, "static", "sheets")
        os.makedirs(cat_dir)
        thumb_rel = "sheets/thumbs/bot3/1145735379.jpg"
        thumb_path = os.path.join(order_repo, "static", thumb_rel)
        os.makedirs(os.path.dirname(thumb_path), exist_ok=True)
        with open(thumb_path, "wb") as f:
            f.write(b"x")
        def write_prev(debt_rows, debt_charts, rec_rows=None, rec_charts=None):
            prev = {
                "books": [{"id": "bot3", "name": "My Bot's Sheets", "spreadsheetId": bot3}],
                "tabs": [
                    {"book": "bot3", "tab": "MSTR Debt", "gid": 1145735379,
                     "charts": debt_charts, "chartList": debt_rows, "thumb": thumb_rel},
                    {"book": "bot3", "tab": "MSTR Debt recording", "gid": 729377719,
                     "charts": rec_titles if rec_charts is None else rec_charts,
                     "chartList": rec_list if rec_rows is None else rec_rows},
                    {"book": "bot3", "tab": "Solo", "gid": 42,
                     "charts": ["Old"], "chartList": [{"n": 1, "title": "Old"}]},
                ],
            }
            with open(os.path.join(cat_dir, "catalog.json"), "w", encoding="utf-8") as f:
                json.dump(prev, f)
        def write_dump(name, sheets):
            path = os.path.join(order_repo, name)
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"spreadsheetId": bot3, "properties": {"title": "My Bot's Sheets"}, "sheets": sheets}, f)
            return path
        write_prev(debt_list, debt_titles)
        bare_path = write_dump("bare.json", bare)
        built, warns = build_catalog([bare_path], order_repo, allow_partial=True)
        by_gid = {t["gid"]: t for t in built["tabs"]}
        assert [c["title"] for c in by_gid[1145735379]["chartList"]] == debt_titles
        assert by_gid[729377719]["chartList"] == rec_list[1:]
        assert by_gid[1145735379].get("thumb") == thumb_rel
        assert by_gid[42]["tab"] == "Solo"
        assert by_gid[42]["chartList"] == [{"n": 1, "title": "Only chart"}]
        assert 77 not in by_gid
        assert not any("_unpositioned" in t for t in built["tabs"])
        assert any("1145735379" in w and "kept the existing catalog entry" in w for w in warns), warns
        assert any("729377719" in w and "kept the existing catalog entry" in w for w in warns), warns
        assert any("77" in w and "left out" in w for w in warns), warns
        rec_api_list = [{"n": i, "title": title} for i, title in enumerate(rec_api, 1)]
        write_prev(api_list, api_titles, rec_api_list, rec_api)
        pos_path = write_dump("positioned.json", positioned)
        built2, warns2 = build_catalog([pos_path], order_repo, allow_partial=True)
        by_gid2 = {t["gid"]: t for t in built2["tabs"]}
        assert [c["title"] for c in by_gid2[1145735379]["chartList"]] == debt_titles
        assert [c["n"] for c in by_gid2[1145735379]["chartList"]] == [1, 2, 3, 4]
        assert by_gid2[1145735379]["charts"] == debt_titles
        assert by_gid2[729377719]["chartList"] == rec_list[1:]
        assert [c["title"] for c in by_gid2[77]["chartList"]] == ["Left", "Right"]
        # The fixture dump is bot3-only and does not include the pinned tabs.
        # Restoring them warns; that is the pinned-tab behavior, not a bad rebuild.
        pinned_warns = {
            "%s gid %s (%s): missing from dump and no existing catalog entry; added the pinned table tab"
            % (book, gid, title)
            for (book, gid), title in PINNED_TABS.items()
        }
        assert set(warns2) == pinned_warns, warns2
        assert by_gid2[1145735379].get("thumb") == thumb_rel
    finally:
        shutil.rmtree(order_repo, ignore_errors=True)
    assert table_only("bot3", 996995418)
    assert ("bot3", 1863510679) not in {(t.get("book"), int(t.get("gid"))) for t in cat["tabs"]}
    assert not table_only("bot3", 1096550447)
    by_gid = {(t.get("book"), int(t.get("gid"))): t for t in cat["tabs"]}
    for gid in (996995418,):
        row = by_gid[("bot3", gid)]
        assert row.get("tableOnly") is True, gid
        assert not row.get("thumb"), gid
        assert not row.get("sheetless"), gid
    print("self-test ok")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dumps", nargs="*")
    ap.add_argument("--repo", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--allow-partial", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        self_test()
        return
    if not a.dumps:
        ap.error("pass one or more spreadsheet dumps")
    build_catalog(a.dumps, a.repo, a.allow_partial)
    cadence.refresh(a.repo)  # a new tab gets a "not on a schedule" entry until a rule claims it

if __name__ == "__main__": main()
