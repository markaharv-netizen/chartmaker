"""Registry of charts migrated off Google Sheets onto native Python pipelines.

Both scripts/import_full_pngs.py (KEEP_MANUAL_PNGS) and scripts/sheets_data.py
honor NATIVE_CHARTS so Monday Sheets exports never overwrite native PNGs or
native interactive JSON files.
"""

NATIVE_CHARTS = {
    ("bot2", 1333746591),  # 67 STRC 30d avg volume (Yahoo Finance STRC)
}
