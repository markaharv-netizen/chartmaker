#!/usr/bin/env python3
"""Sheetless bot3 chart: Global humanoid robot production by manufacturer.

  bot3/9000000026  Global humanoid robot production by manufacturer
                   Stacked bars by manufacturer for 2024, 2025, 2026 YTD
                   through Q3, and 2027E. Canonical CSV:
                   data/charts/bot3/9000000026.csv
                   Columns: period,is_estimate,is_ytd,AGIBOT,Unitree,UBTECH,Leju,Galbot,Others,total

CSV-backed only. A quarterly refresh replaces that CSV and re-runs this
module (or native_charts/run_all.py). Renders the full PNG with Steve's
dark-slate styling, the JPEG thumbnail, and the interactive stacked-column
JSON. Standard library + matplotlib (+ Pillow for thumbnails) only.
No Google Sheet.
"""
from __future__ import annotations

import csv
import json
import os
import sys
from typing import List

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Patch

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from native_charts.pipeline import build_thumbnail, write_interactive_json  # noqa: E402

BOOK = "bot3"
GID = 9000000026
WORKBOOK = "My Bot's Sheets"
TAB = "Global humanoid robot production by manufacturer"
TITLE = "Global humanoid robot production by manufacturer"
SOURCE = (
    "Sources: Omdia vendor shipments, 2024–2025. SAG shipments, H1 + Q3 2026 "
    "(YTD through Q3). 2027E total: SAG, Dec 2026. Vendor split holds SAG 2026 "
    "shares (AGIBOT 31%, Unitree 26%, UBTECH 18%) and 2026 YTD shares for Leju "
    "and Galbot; Others is the rest."
)

BG = "#14181F"
GRID = "#2A313C"
TEXT = "#F3F4F6"
MUTED = "#A7B0BC"
BAND = "#1E2530"

# Bottom-to-top stacking order. "Others" is always drawn last (top).
SERIES = [
    ("AGIBOT", "#F7931A"),
    ("Unitree", "#38BDF8"),
    ("UBTECH", "#10B981"),
    ("Leju", "#F43F5E"),
    ("Galbot", "#A78BFA"),
    ("Others", "#6B7280"),
]


def _paths(repo: str):
    return (
        os.path.join(repo, "data", "charts", BOOK, "%d.csv" % GID),
        os.path.join(repo, "static", "sheets", "full", BOOK, "%d.png" % GID),
        os.path.join(repo, "static", "sheets", "thumbs", BOOK, "%d.jpg" % GID),
    )


def pick_font():
    path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    if os.path.exists(path):
        font_manager.fontManager.addfont(path)
        bold = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if os.path.exists(bold):
            font_manager.fontManager.addfont(bold)
        return font_manager.FontProperties(fname=path).get_name()
    return "DejaVu Sans"


def load_rows(path: str) -> List[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise SystemExit("canonical humanoid CSV is empty: " + path)
    for row in rows:
        for key in [name for name, _ in SERIES] + ["total"]:
            row[key] = int(float(row[key] or 0))
        row["is_estimate"] = str(row["is_estimate"]).strip() in ("1", "true", "True", "yes")
        row["is_ytd"] = str(row["is_ytd"]).strip() in ("1", "true", "True", "yes")
        stacked = sum(row[name] for name, _ in SERIES)
        if stacked != row["total"]:
            raise SystemExit(
                "%s: segments sum to %s but total is %s"
                % (row["period"], format(stacked, ","), format(row["total"], ","))
            )
    return rows


def fmt(n: int) -> str:
    return f"{n:,}"


def render(rows: List[dict], out_png: str) -> None:
    family = pick_font()
    plt.rcParams.update({
        "font.family": family,
        "text.color": TEXT,
        "axes.labelcolor": TEXT,
        "xtick.color": TEXT,
        "ytick.color": MUTED,
    })

    fig = plt.figure(figsize=(11.2, 6.9), dpi=200, facecolor=BG)
    ax = fig.add_axes([0.085, 0.255, 0.885, 0.525], facecolor=BG)

    n = len(rows)
    xs = list(range(n))
    width = 0.62
    ymax_data = max(r["total"] for r in rows)
    ax.set_ylim(0, ymax_data * 1.24)
    ax.set_xlim(-0.6, n - 0.4)

    for i, row in enumerate(rows):
        if row["is_estimate"]:
            ax.axvspan(i - 0.48, i + 0.48, color=BAND, zorder=0)
            ax.text(
                i, ymax_data * 1.175, "Estimate",
                ha="center", va="center", fontsize=15, color=MUTED,
                style="italic", zorder=1,
            )

    bottoms = [0] * n
    for name, color in SERIES:
        vals = [r[name] for r in rows]
        for i, row in enumerate(rows):
            hatch = "///" if row["is_estimate"] else None
            alpha = 0.78 if row["is_estimate"] else 1.0
            ax.bar(
                xs[i], vals[i], width=width, bottom=bottoms[i],
                color=color, alpha=alpha, hatch=hatch,
                edgecolor=BG if not hatch else "#0E1116",
                linewidth=0.6 if not hatch else 0.0,
                zorder=3,
            )
        bottoms = [b + v for b, v in zip(bottoms, vals)]

    for i, row in enumerate(rows):
        ax.text(
            xs[i], row["total"] + ymax_data * 0.025, fmt(row["total"]),
            ha="center", va="bottom", fontsize=18, fontweight="bold",
            color=TEXT, zorder=4,
        )

    ax.set_xticks(xs)
    ax.set_xticklabels([r["period"] for r in rows], fontsize=17)
    ax.tick_params(axis="x", length=0, pad=10)
    ax.tick_params(axis="y", length=0, pad=6, labelsize=15)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{int(v):,}"))
    ax.grid(axis="y", color=GRID, linewidth=1.0, zorder=0)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_visible(False)

    fig.text(
        0.085, 0.935, TITLE,
        ha="left", va="center", fontsize=24, fontweight="bold", color=TEXT,
    )

    handles = [Patch(facecolor=color, edgecolor="none", label=name) for name, color in SERIES]
    leg = fig.legend(
        handles=handles, loc="center left", bbox_to_anchor=(0.082, 0.845),
        ncol=len(SERIES), frameon=False, fontsize=15,
        handlelength=1.1, handleheight=1.1, columnspacing=1.4, handletextpad=0.5,
    )
    for t in leg.get_texts():
        t.set_color(TEXT)

    fig.text(
        0.085, 0.078,
        "Sources: Omdia vendor shipments, 2024–2025. SAG shipments, H1 + Q3 2026 (YTD through Q3).\n"
        "2027E total: SAG, Dec 2026. Vendor split holds SAG 2026 shares (AGIBOT 31%,\n"
        "Unitree 26%, UBTECH 18%) and 2026 YTD shares for Leju and Galbot; Others is the rest.",
        ha="left", va="center", fontsize=15, color=MUTED, linespacing=1.45,
    )

    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    fig.savefig(out_png, dpi=200, facecolor=BG)
    plt.close(fig)


def _patch_json(repo: str, fn) -> None:
    p = os.path.join(repo, "static", "sheets", "data", BOOK, "%d.json" % GID)
    with open(p, encoding="utf-8") as f:
        doc = json.load(f)
    fn(doc)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")


def run(repo: str) -> dict:
    csv_path, png, thumb = _paths(repo)
    rows = load_rows(csv_path)
    render(rows, png)
    build_thumbnail(png, thumb)

    series_list = []
    for name, color in SERIES:
        series_list.append({
            "name": name,
            "type": "column",
            "axis": "left",
            "color": color,
            "data": [row[name] for row in rows],
            "labels": False,
            "smooth": False,
            "step": False,
        })
    write_interactive_json(
        repo=repo, book=BOOK, gid=GID, n=1, chart_id=GID,
        title=TITLE, tab=TAB, workbook=WORKBOOK,
        source=SOURCE,
        categories=[row["period"] for row in rows],
        y_title="Units",
        y_format="number",
        series_list=series_list,
        chart_type="column",
        y_min=0,
    )

    def _stacked(doc):
        doc["stacked"] = "stacked"
        doc["legend"] = True
    _patch_json(repo, _stacked)

    return {
        "key": "%s/%d" % (BOOK, GID),
        "tab": TAB,
        "mode": "canonical CSV",
        "rows": len(rows),
        "totals": {row["period"]: row["total"] for row in rows},
    }


def run_all(repo: str) -> List[dict]:
    try:
        return [run(repo)]
    except Exception as e:  # noqa: BLE001
        return [{"error": "humanoid_robots: %s" % e}]


if __name__ == "__main__":
    print(json.dumps(run_all(sys.argv[1] if len(sys.argv) > 1 else REPO_ROOT), indent=2))
