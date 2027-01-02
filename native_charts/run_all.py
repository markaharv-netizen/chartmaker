#!/usr/bin/env python3
"""Unified runner for all migrated native Python charts in Chartmaker."""
from __future__ import annotations

import json
import os
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(SCRIPT_DIR)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from native_charts import strc_30d_avg_volume, wave1_batch1, wave1_batch2, wave1_batch3, wave1_batch4, wave2_batch1, wave2_batch2, wave2_batch3, wave2_batch4, wave3_batch1, wave3_batch2, wave3_batch3, wave3_batch4, wave3_batch5, wave4_batch1, wave4_batch2, wave4_batch3, wave4_batch4, wave4_batch5, strategy_mcp_charts, btc_market_charts, humanoid_robots, btc_corr_90d, foreign_treasury_holdings, sp500_forward_pe, sp500_returns_by_year, dec30_new_charts, dec30_approved_charts, us_debt_yoy, sector_ttm, dollar_strength


def main() -> None:
    results = []
    strc_info = strc_30d_avg_volume.run(REPO)
    results.append({"key": "bot2/1333746591", "latest": strc_info["latest_date"], "val": strc_info["latest_avg_30d"], "rows": strc_info["rows"]})
    results.extend(wave1_batch1.run_all(REPO))
    results.extend(wave1_batch2.run_all(REPO))
    results.extend(wave1_batch3.run_all(REPO))
    results.extend(wave1_batch4.run_all(REPO))
    results.extend(wave2_batch1.run_all(REPO))
    results.extend(wave2_batch2.run_all(REPO))
    results.extend(wave2_batch3.run_all(REPO))
    results.extend(wave2_batch4.run_all(REPO))
    results.extend(wave3_batch1.run_all(REPO))
    results.extend(wave3_batch2.run_all(REPO))
    results.extend(wave3_batch3.run_all(REPO))
    results.extend(wave3_batch4.run_all(REPO))
    results.extend(wave3_batch5.run_all(REPO))
    results.extend(wave4_batch1.run_all(REPO))
    results.extend(wave4_batch2.run_all(REPO))
    results.extend(wave4_batch3.run_all(REPO))
    results.extend(wave4_batch4.run_all(REPO))
    results.extend(wave4_batch5.run_all(REPO))
    results.extend(strategy_mcp_charts.run_all(REPO))
    results.extend(btc_market_charts.run_all(REPO))
    results.extend(humanoid_robots.run_all(REPO))
    results.append(btc_corr_90d.run_ndx(REPO))  # gold chart bot1/497665546 runs inside wave2_batch1
    results.extend(foreign_treasury_holdings.run_all(REPO))
    results.extend(sp500_forward_pe.run_all(REPO))
    results.extend(sp500_returns_by_year.run_all(REPO))
    results.extend(dec30_new_charts.run_all(REPO))
    results.extend(dec30_approved_charts.run_all(REPO))
    results.extend(us_debt_yoy.run_all(REPO))
    results.extend(sector_ttm.run_all(REPO))
    results.extend(dollar_strength.run_all(REPO))
    from native_charts import tesla_robotaxi_miles
    results.extend(tesla_robotaxi_miles.run_all(REPO))
    from native_charts import rendered_titles
    rendered_titles.flush()
    subprocess.run([sys.executable, os.path.join(REPO, "scripts", "catalog_titles.py"), "--repo", REPO], cwd=REPO, check=True,
                   stdout=sys.stderr)
    subprocess.run([sys.executable, os.path.join(REPO, "scripts", "chart_dates.py"), "update"], cwd=REPO, check=True)
    subprocess.run([sys.executable, os.path.join(REPO, "scripts", "cadence.py"), "sync", "--repo", REPO], cwd=REPO, check=True,
                   stdout=sys.stderr)
    subprocess.run([sys.executable, os.path.join(REPO, "scripts", "sheets_data.py"), "--repo", REPO, "--check"], cwd=REPO, check=True)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
