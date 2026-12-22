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
    # Wave 1 Batch 3 — 11 live Yahoo/Farside pipelines + 3 canonical CSV-in-git charts
    ("bot3", 819961031),   # BTC Returns by Year (Yahoo Finance BTC-USD table PNG)
    ("bot3", 797114604),   # NASDAQ Returns by Year (Yahoo Finance ^IXIC table PNG)
    ("bot3", 133433935),   # 10 Year comparisons (Yahoo Finance 18-asset CAGR table PNG)
    ("bot3", 161117315),   # BTC Market Cap (BTC-USD * circulating supply)
    ("bot3", 2017072406),  # Major Bitcoin Cycles (4 historical cycles + live Current Cycle)
    ("bot3", 222613956),   # A3. Bitcoin Return Data (4 charts: buckets, 200W MA, 4Y/5Y CAGR)
    ("bot3", 1099402183),  # Power Law (3 charts + 10Y return table PNG)
    ("bot3", 247561209),   # SATA Volume Over 100 (Yahoo Finance SATA daily OHLCV)
    ("bot3", 37354382),    # YTD Performance of Bitcoin treasury companies (14 Yahoo tickers)
    ("bot3", 1898876351),  # Bitcoin ETF Inflows and Outflows (Farside daily net flows)
    ("bot3", 1608741572),  # Bitcoin ETFs Weekly Flows (Farside weekly + BTC-USD 2-panel)
    ("bot3", 1913107481),  # ASST BTC per share (canonical CSV + 2 charts)
    ("bot3", 1396309136),  # MSTR vs IBIT (canonical CSV + native JSON)
    ("bot3", 564681563),   # GPU Rental Prices (canonical CSV + native JSON)
    # Wave 1 Batch 4 — final 15 bot3 tabs (6 live/hybrid + 7 canonical CSV/JSON + 2 table-only)
    ("bot3", 1770358701),  # STRC Volume (Yahoo Finance STRC 4 charts)
    ("bot3", 1608508815),  # SATA Volume (Yahoo Finance SATA 5 charts)
    ("bot3", 349949205),   # Cash on Balance Sheets (canonical CSV + live BTC-USD)
    ("bot3", 1310881550),  # BTC Company Flipping (live Yahoo + SpaceX)
    ("bot3", 1757954198),  # Mag7 Plus (live Yahoo + SpaceX)
    ("bot3", 1832638460),  # Global 10-Year Bonds (canonical CSV + FRED DGS10, 2 charts)
    ("bot3", 73825060),    # BTCTC Top 100 (canonical btctop100.json -> table PNG)
    ("bot3", 1469908655),  # M0 by country and Bitcoin (canonical CSV -> table PNG)
    ("bot3", 564771202),   # mNAV Comparisons (canonical CSV -> table PNG)
    ("bot3", 1145735379),  # MSTR Debt (canonical CSV -> 5 charts + 5 JSONs)
    ("bot3", 729377719),   # MSTR Debt recording (canonical CSV -> 3 charts + 3 JSONs)
    ("bot3", 1358850029),  # SATA ATM (canonical CSV -> table PNG)
    ("bot3", 771002940),   # SATA BTC Purchase Estimates (canonical CSV -> table PNG)
    ("bot3", 996995418),   # STRC ATM (table-only: canonical CSV, no PNG)
    ("bot3", 1863510679),  # S&P 500 Market Caps (table-only: canonical CSV, no PNG)
}

