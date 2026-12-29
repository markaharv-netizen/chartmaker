#!/usr/bin/env python3
"""Render Bitcoin's daily close / trailing 1,400-day average in the original orange log style."""
import datetime as dt
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager
from matplotlib.ticker import FixedFormatter, FixedLocator, NullLocator

ORANGE = "#F7931A"
DARK_ORANGE = "#B85F00"
TEXT = "#222222"
MUTED = "#5F5F5F"
GRID = "#E6E6E6"
BG = "#FFFFFF"


def render_btc_200w_ratio(out_png, dates, ratio):
    days = [dt.datetime.strptime(str(d)[:10], "%Y-%m-%d") for d in dates]
    x = np.asarray(mdates.date2num(days), dtype=float)
    y = np.asarray(ratio, dtype=float)
    if not len(x) or len(x) != len(y) or not np.all(np.isfinite(y)) or np.any(y <= 0):
        raise ValueError("Expected matching dates and positive finite ratio values")

    available = {f.name for f in font_manager.fontManager.ttflist}
    family = "Liberation Sans" if "Liberation Sans" in available else "DejaVu Sans"
    with plt.rc_context({"font.family": family, "font.size": 16, "text.color": TEXT}):
        fig, ax = plt.subplots(figsize=(14.5, 8.4), dpi=160)
        try:
            fig.patch.set_facecolor(BG)
            ax.set_facecolor(BG)
            ax.set_axisbelow(True)

            # Leave room below the lowest reading without a large empty band.
            ymin = min(0.56, float(y.min()) * 0.90)
            ymax = max(18.5, float(y.max()) * 1.10)
            left = float(mdates.date2num(dt.datetime(2014, 1, 1)))
            left = min(left, float(x[0]))
            right = float(x[-1] + max(430, (x[-1] - left) * 0.09))

            # Shade down from the 1x line across the whole history, including the right margin.
            ax.axhspan(ymin, 1.0, color=ORANGE, alpha=0.16, lw=0, zorder=0)
            ax.fill_between(x, y, 1.0, where=(y <= 1.0), interpolate=True,
                            color=ORANGE, alpha=0.38, linewidth=0, zorder=1)
            ax.axhline(1.0, color=DARK_ORANGE, linestyle=(0, (5, 4)), linewidth=1.6, zorder=2)
            ax.plot(x, y, color=ORANGE, linewidth=1.5, solid_capstyle="round",
                    solid_joinstyle="round", zorder=3)

            ax.set_yscale("log")
            ax.set_ylim(ymin, ymax)
            ax.set_xlim(left, right)
            candidates = [0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1, 2, 4, 8, 16, 32, 64]
            # Keep tick labels away from the very bottom and top edges.
            span = np.log(ymax / ymin)
            ticks = [t for t in candidates
                     if 0.025 <= np.log(t / ymin) / span <= 0.99]
            ax.yaxis.set_major_locator(FixedLocator(ticks))
            ax.yaxis.set_major_formatter(FixedFormatter([f"{t:g}x" for t in ticks]))
            ax.yaxis.set_minor_locator(NullLocator())
            ax.grid(axis="y", color=GRID, linewidth=0.9, zorder=0)
            ax.grid(axis="x", visible=False)

            last_year = days[-1].year
            step = 1 if last_year - 2014 <= 14 else 2
            years = list(range(days[0].year if days[0].year < 2014 else 2014, last_year + 1, step))
            ax.set_xticks([mdates.date2num(dt.datetime(yr, 1, 1)) for yr in years])
            ax.set_xticklabels([str(yr) for yr in years])
            ax.xaxis.set_minor_locator(NullLocator())

            # Label the reference line at the far left, where the history begins above 1x.
            ax.plot([x[-1]], [y[-1]], marker="o", markersize=8, color=ORANGE,
                    markeredgecolor=BG, markeredgewidth=1.8, zorder=6, clip_on=False)
            ax.annotate(f"{y[-1]:.2f}x", xy=(x[-1], y[-1]), xytext=(12, -18),
                        textcoords="offset points", ha="left", va="center",
                        color=TEXT, fontsize=20, fontweight="bold", zorder=6,
                        annotation_clip=False)

            ax.set_ylabel("Daily close ÷ 200-week average (log scale)",
                          color=TEXT, fontsize=16, labelpad=12)
            fig.text(0.035, 0.945, "Bitcoin vs its 200-week average",
                     color=TEXT, fontsize=26, fontweight="bold", ha="left", va="top")
            for side in ax.spines.values():
                side.set_visible(False)
            ax.tick_params(axis="both", colors=MUTED, labelsize=16, length=0, pad=7)

            fig.text(0.035, 0.025,
                     f"Source: Coin Metrics community data (BTC PriceUSD), daily close ÷ 1,400-day average, through {days[-1]:%Y-%m-%d}",
                     color=MUTED, fontsize=15, ha="left", va="bottom")
            fig.subplots_adjust(left=0.085, right=0.975, top=0.865, bottom=0.115)
            parent = os.path.dirname(os.path.abspath(out_png))
            os.makedirs(parent, exist_ok=True)
            fig.savefig(out_png, facecolor=BG, edgecolor="none")
        finally:
            plt.close(fig)
