"""Native Python chart pipeline for Chartmaker (Google Sheets -> GitHub migration)."""

# Mark, 2026-12-30: drop Yahoo Finance from rendered chart source footers.
# Installed on import so every native runner and daily refresh keeps the change.
from native_charts import yahoo_source as _yahoo_source

_yahoo_source.install()

from native_charts import rendered_titles as _rendered_titles

_rendered_titles.install()
