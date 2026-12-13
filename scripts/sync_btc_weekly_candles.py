#!/usr/bin/env python3
"""Back-compat wrapper: Bitcoin Weekly Candles (bot3 9000000013) only.

The real sync is scripts/sync_weekly_candles.py, which handles all four weekly
candle charts (BTC, MSTR, SPCX, TSLA) in one commit and one deploy check.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sync_weekly_candles  # noqa: E402

if __name__ == "__main__":
    sync_weekly_candles.cli(["--only", "btc"] + sys.argv[1:])
