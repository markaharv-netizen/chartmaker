#!/usr/bin/env python3
"""bot3/9000000070: YoY Change in US Public Debt, by calendar year."""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import os
import sys
from decimal import Decimal, ROUND_HALF_UP

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.ticker import FixedLocator, FuncFormatter

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from native_charts.pipeline import build_thumbnail, write_csv, write_interactive_json

GID = 9000000070
BOOK = "bot3"
TITLE = "YoY Change in US Public Debt"
FIRST_YEAR = 2001
SOURCE = "US Treasury (Debt to the Penny)"
API = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/debt_to_penny"
URL = API + "?fields=record_date,tot_pub_debt_out_amt&filter=record_date:gte:2000-12-01&sort=record_date&page[size]=10000"
FIELDS = ["year", "start_date", "end_date", "start_debt_usd", "end_debt_usd", "change_usd", "change_trillions"]
TRILLION = Decimal(10 ** 12)


def _paths(repo):
    return (
        os.path.join(repo, "data", "charts", BOOK, f"{GID}.csv"),
        os.path.join(repo, "static", "sheets", "full", BOOK, f"{GID}.png"),
        os.path.join(repo, "static", "sheets", "thumbs", BOOK, f"{GID}.jpg"),
    )


def fetch_treasury():
    from native_charts.dec30_new_charts import _curl

    first = json.loads(_curl(URL))
    data = list(first["data"])
    pages = int(first.get("meta", {}).get("total-pages") or 1)
    for page in range(2, pages + 1):
        data.extend(json.loads(_curl(URL + f"&page[number]={page}"))["data"])
    if not data:
        raise ValueError("Empty Treasury response")
    expected = first.get("meta", {}).get("total-count")
    if expected is not None and len(data) != int(expected):
        raise ValueError("Incomplete Treasury response")
    return data


def _rows_from_ends(ends):
    if FIRST_YEAR - 1 not in ends:
        raise ValueError("Missing 2000 year-end debt")
    rows = []
    last = max(ends)
    for year in range(FIRST_YEAR, last + 1):
        if year not in ends or year - 1 not in ends:
            raise ValueError(f"Missing debt data for {year} or the prior year")
        sd, start = ends[year - 1]
        ed, end = ends[year]
        for d in ([sd, ed] if year < last else [sd]):
            if int(d[5:7]) != 12 or int(d[8:10]) < 20:
                raise ValueError(f"Year-end debt data ends too early: {d}")
        rows.append({
            "year": year,
            "start_date": sd,
            "end_date": ed,
            "start_debt_usd": start,
            "end_debt_usd": end,
            "change_usd": end - start,
        })
    if not rows:
        raise ValueError("No annual debt changes")
    return rows


def build_rows(data):
    seen = {}
    ends = {}
    for item in sorted(data, key=lambda r: r["record_date"]):
        day = dt.date.fromisoformat(item["record_date"]).isoformat()
        if day < "2000-12-01":
            continue
        value = Decimal(str(item["tot_pub_debt_out_amt"]))
        if not value.is_finite() or value <= 0:
            raise ValueError(f"Invalid debt value for {day}")
        if day in seen and seen[day] != value:
            raise ValueError(f"Conflicting debt values for {day}")
        seen[day] = value
        ends[int(day[:4])] = (day, value)
    return _rows_from_ends(ends)


def save_rows(path, rows):
    write_csv(path, FIELDS, [
        [r["year"], r["start_date"], r["end_date"], str(r["start_debt_usd"]),
         str(r["end_debt_usd"]), str(r["change_usd"]),
         str((r["change_usd"] / TRILLION).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))]
        for r in rows
    ])


def read_rows(path):
    with open(path, encoding="utf-8", newline="") as f:
        saved = list(csv.DictReader(f))
    if not saved:
        raise ValueError("Empty saved debt data")
    first = saved[0]
    ends = {FIRST_YEAR - 1: (first["start_date"], Decimal(first["start_debt_usd"]))}
    for r in saved:
        ends[int(r["year"])] = (r["end_date"], Decimal(r["end_debt_usd"]))
    return _rows_from_ends(ends)


def is_partial(row, rows):
    """Only the latest year can be partial. Earlier years end on their last business day."""
    return row["year"] == rows[-1]["year"] and row["end_date"] != f'{row["year"]}-12-31'


def year_label(row, rows):
    return str(row["year"])


def money(value):
    """Format trillions; avoid negative zero and malformed signs."""
    d = value if isinstance(value, Decimal) else Decimal(str(value))
    if not d.is_finite():
        raise ValueError("Cannot label a non-finite value")
    rounded = d.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    if rounded == 0:
        return "$0.0"
    if rounded < 0:
        return "-$" + f"{abs(rounded):.1f}"
    return "$" + f"{rounded:.1f}"


def check_layout(fig, ax):
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    texts = list(fig.texts) + list(ax.texts) + list(ax.get_xticklabels())
    lo, hi = ax.get_ylim()
    for loc, lab in zip(ax.get_yticks(), ax.get_yticklabels()):
        if lo <= loc <= hi:
            texts.append(lab)
    texts.append(ax.yaxis.label)
    texts = [t for t in texts if t.get_visible() and t.get_text().strip()]
    issues = []
    boxes = []
    for t in texts:
        b = t.get_window_extent(renderer)
        if t.get_fontsize() < 15:
            issues.append(f"Small font: {t.get_text()}")
        if b.x0 < 0 or b.y0 < 0 or b.x1 > fig.bbox.width or b.y1 > fig.bbox.height:
            issues.append(f"Outside image: {t.get_text()}")
        boxes.append((t, b))
    for i, (a, ba) in enumerate(boxes):
        for b, bb in boxes[i + 1:]:
            if ba.overlaps(bb):
                issues.append(f"Overlap: {a.get_text()!r} / {b.get_text()!r}")
    return issues


def render(out_png, rows):
    vals = [float(r["change_usd"] / TRILLION) for r in rows]
    if not vals or not all(math.isfinite(v) for v in vals):
        raise ValueError("No finite values to render")
    available = {f.name for f in font_manager.fontManager.ttflist}
    family = "Arimo" if "Arimo" in available else "DejaVu Sans"

    with plt.rc_context({
        "font.family": family, "font.size": 16, "text.usetex": False,
        "text.parse_math": False, "text.color": "#333333",
    }):
        width = max(20.0, 3.0 + len(rows) * 0.68)
        fig = plt.figure(figsize=(width, 11.25), dpi=120, facecolor="white")
        try:
            ax = fig.add_axes([0.075, 0.13, 0.905, 0.75], facecolor="white")
            fig.text(0.025, 0.945, TITLE, fontsize=34, color="#666666", va="center")
            xs = list(range(len(rows)))
            colors = ["#767676" if is_partial(r, rows) else "#000000" for r in rows]
            ax.bar(xs, vals, width=0.70, color=colors, zorder=3)

            high = max(0.0, max(vals))
            low = min(0.0, min(vals))
            span = max(high - low, 1.0)
            step = max(1, math.ceil(span / 7))
            top = high + span * 0.12
            bottom = low - span * 0.16 if low < 0 else 0.0
            rounded_top = math.ceil(high / step) * step
            if high > 0 and rounded_top >= high + span * 0.06:
                top = rounded_top
            if high == 0 and low == 0:
                top = 1.0
            ax.set_ylim(bottom, top)
            ax.set_xlim(-0.7, len(rows) - 0.3)

            ticks = []
            k = math.ceil(bottom / step)
            while k * step <= top + 1e-9:
                ticks.append(k * step)
                k += 1
            ax.yaxis.set_major_locator(FixedLocator(ticks))
            ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: money(v)))
            ax.set_ylabel("Trillions", fontsize=20, color="#333333", labelpad=14)
            ax.set_xticks(xs)
            ax.set_xticklabels([year_label(r, rows) for r in rows], rotation=45,
                               ha="right", rotation_mode="anchor", fontsize=16)
            ax.tick_params(axis="both", labelsize=16, length=0, pad=10, colors="#555555")
            for side in ax.spines.values():
                side.set_visible(False)
            ax.axhline(0, color="#333333", linewidth=1.2, zorder=4)
            ax.grid(axis="y", color="#D9D9D9", linewidth=1, zorder=0)
            ax.set_axisbelow(True)

            labels = []
            for x, r, v in zip(xs, rows, vals):
                negative = v < 0
                lab = ax.annotate(
                    money(r["change_usd"] / TRILLION), xy=(x, v),
                    xytext=(0, -7 if negative else 7), textcoords="offset points",
                    ha="center", va="top" if negative else "bottom",
                    fontsize=16, color="#555555" if is_partial(r, rows) else "#333333",
                    zorder=5,
                    bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.7},
                )
                labels.append(lab)

            issues = check_layout(fig, ax)
            if issues:
                # Wider future labels (for example negative changes) may need rotation.
                for lab in labels:
                    lab.set_rotation(90)
                issues = check_layout(fig, ax)
            if issues:
                raise ValueError("Chart layout check failed: " + "; ".join(issues))
            os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
            fig.savefig(out_png, dpi=120, facecolor="white")
        finally:
            plt.close(fig)


def run(repo):
    csv_path, png, thumb = _paths(repo)
    saved = read_rows(csv_path) if os.path.exists(csv_path) else None
    mode = "live U.S. Treasury Fiscal Data (debt_to_penny)"
    try:
        rows = build_rows(fetch_treasury())
        if saved and rows[-1]["end_date"] < saved[-1]["end_date"]:
            raise ValueError("live data ends before saved data")
    except Exception as exc:
        if saved is None:
            raise
        rows = saved
        mode = f"canonical CSV ({exc})"
    render(png, rows)
    if mode.startswith("live"):
        save_rows(csv_path, rows)
    build_thumbnail(png, thumb)

    cats = [year_label(r, rows) for r in rows]
    vals = [float(r["change_usd"] / TRILLION) for r in rows]
    series = [{
        "name": "Change in total public debt", "type": "column", "axis": "left",
        "color": "#000000", "data": [round(v, 6) for v in vals],
        "labels": True, "smooth": False, "step": False,
    }]
    out = write_interactive_json(
        repo=repo, book=BOOK, gid=GID, n=1, chart_id=GID, title=TITLE, tab=TITLE,
        workbook="My Bot's Sheets", source=SOURCE, categories=cats,
        y_title="Trillions", y_format="number", series_list=series,
        chart_type="column", y_min=0 if min(vals) >= 0 else None,
    )
    return {
        "key": f"{BOOK}/{GID}", "title": TITLE, "mode": mode,
        "latest": rows[-1]["end_date"],
        "val": money(rows[-1]["change_usd"] / TRILLION) + "T",
        "rows": len(rows),
    }


def run_all(repo):
    try:
        return [run(repo)]
    except Exception as exc:
        return [{"key": f"{BOOK}/{GID}", "error": f"{type(exc).__name__}: {exc}"}]


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1] if len(sys.argv) > 1 else REPO_ROOT), indent=2))
