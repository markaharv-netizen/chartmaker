"""Registry of charts migrated off Google Sheets onto native Python pipelines.

Both scripts/import_full_pngs.py (KEEP_MANUAL_PNGS) and scripts/sheets_data.py
honor NATIVE_CHARTS so Monday Sheets exports never overwrite native PNGs or
native interactive JSON files.
"""

NATIVE_CHARTS = {
    # Pilot (Wave 1)
    ("bot2", 1333746591),  # 67 STRC 30d avg volume (Yahoo Finance STRC)
    # Wave 1 Batch 1 — 3 bot2 weekly Python-PNG detachments
    ("bot2", 8440843),     # 99 TSLA per SPCX ratio (Yahoo Finance TSLA/SPCX)
    ("bot2", 2038679142),  # 98 ETF buyers paper losses (canonical CSV + native JSON)
    ("bot2", 73869283),    # 93 BTC treasury buys vs sales (canonical CSV + native JSON)
    # Wave 1 Batch 1 — 7 bot3 weekly charts (FRED + Yahoo Finance)
    ("bot3", 394809130),   # 30 Fixed Mortgage Rate (FRED MORTGAGE30US)
    ("bot3", 885856590),   # Fed Balance Sheet (FRED WALCL)
    ("bot3", 644674451),   # MSTR priced in BTC (Yahoo Finance MSTR / BTC-USD)
    ("bot3", 1390662132),  # ETH Priced in BTC (Yahoo Finance ETH-USD / BTC-USD)
    ("bot3", 1618426207),  # ASST 30 Day Avg Volume (Yahoo Finance ASST)
    ("bot3", 1738538915),  # A25. S&P 500 (Yahoo Finance ^GSPC + 1008d SMA)
    ("bot3", 1491835473),  # SPCX and TSLA Correlation (Yahoo Finance TSLA/SPCX 30d corr)
    # Wave 1 Batch 2 — 3 bot3 Python-PNG detachments + 9 bot3 live Yahoo/FRED charts
    ("bot3", 197035552),   # Waymo vs Tesla Robotaxi Fleets (canonical CSV + native JSON)
    ("bot3", 922821390),   # Nasdaq-100 Forward PE (canonical CSV + native JSON)
    ("bot3", 1831652715),  # BTC Rating (HTML-rendered table via scripts/sync_btc_rating.py)
    ("bot3", 2017231620),  # BTC and NASDAQ Correlation (Yahoo Finance BTC-USD/^IXIC 30d corr)
    ("bot3", 1835154494),  # BTC and Gold Correlation (Yahoo Finance BTC-USD/GC=F 30d corr)
    ("bot3", 1638568075),  # US Bond Yields (FRED DGS2, DGS10, DGS30)
    ("bot3", 1536200109),  # Gold Priced in BTC (Yahoo Finance BTC-USD / GC=F)
    ("bot3", 1210324154),  # IBIT Volume (Yahoo Finance IBIT 30d avg dollar volume)
    ("bot3", 1187650332),  # MSTR Volume (Yahoo Finance MSTR 30d avg + STRC/MSTR ratio)
    ("bot3", 200127853),   # Preferred volumes comparison (Yahoo Finance SATA/STRC 30d avg)
    ("bot3", 731953139),   # Bitcoin YoY (Yahoo Finance BTC-USD YoY %)
    ("bot3", 401131720),   # STRC price buckets (Yahoo Finance STRC close distribution table)
}
