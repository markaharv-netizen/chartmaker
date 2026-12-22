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
}
