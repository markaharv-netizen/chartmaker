#!/usr/bin/env python3
"""Native Tesla Robotaxi miles chart (bot3/9000000010).

Canonical data: data/charts/bot3/9000000010.csv.
Columns: date,miles,source_type,source_url,note,series,plot,precision.
Append a sourced live_counter reading and run:
    python3 -m native_charts.tesla_robotaxi_miles
The CSV retains the two historical series; the chart draws one line
which starts at the 2 Dec 2026 counter re-base.
"""
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import pandas as pd
from matplotlib.ticker import FuncFormatter, NullLocator
from pandas.api.types import is_datetime64_any_dtype

import csv
import io
import json
import os
from PIL import Image, ImageChops

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from native_charts.pipeline import build_thumbnail, write_interactive_json

BOOK = "bot3"
GID = 9000000010
TAB = "Tesla Robotaxi miles driven autonomously"
TEAL = "#0F766E"
PRIOR, PRIOR_FILL = "#334155", "#CBD5E1"
SOURCE = ""  # Source text removed at Mark's request (2027-01-01).


def _render(csv_path, out_png):
    FONT = 15
    TITLE = 24

    plt.rcParams.update({"font.family": ["Liberation Sans", "DejaVu Sans"], "font.size": FONT})

    TEAL = "#0F766E"
    PRIOR, PRIOR_FILL = "#334155", "#CBD5E1"
    TEXT, MUTED, GRID, RULE = "#1F2937", "#4B5563", "#E5E7EB", "#9CA3AF"

    df = pd.read_csv(csv_path)
    if "date" not in df.columns or "miles" not in df.columns:
        raise ValueError("data.csv needs date and miles columns")
    if not is_datetime64_any_dtype(df["date"]):
        df["date"] = pd.to_datetime(df["date"])
    if "series" not in df.columns:
        df["series"] = "live_counter"
    else:
        df["series"] = df["series"].fillna("live_counter")
    if "plot" not in df.columns:
        df["plot"] = "y"
    else:
        df["plot"] = df["plot"].fillna("y").astype(str).str.lower()
    if "precision" not in df.columns:
        df["precision"] = "exact"
    else:
        df["precision"] = df["precision"].fillna("exact").astype(str).str.lower()

    shown = df[df["plot"].isin(("y", "yes", "1", "true"))].sort_values(["date", "miles"])
    # Retain earlier readings in the CSV, but plot only the re-based live counter.
    shown = shown[
        (shown["series"] != "prior_counter")
        & (shown["date"] >= pd.Timestamp("2026-12-02"))
    ]
    if len(shown) < 2:
        print("only", len(shown), "plotted reading(s); chart needs 2+")
        raise ValueError("at least two plotted readings are required")

    fig, ax = plt.subplots(figsize=(14, 8.4), dpi=160)
    fig.patch.set_facecolor("white")
    ax.set_axisbelow(True)
    ax.grid(axis="y", color=GRID, lw=0.9)
    ax.grid(axis="x", visible=False)
    for spine in ("top", "right", "left"):
        ax.spines[spine].set_visible(False)
    ax.spines["bottom"].set_color("black")

    # One continuous line through every plotted reading, in chronological order.
    ax.fill_between(shown["date"], shown["miles"], 0, color=TEAL, alpha=0.12, lw=0, zorder=2)
    ax.plot(shown["date"], shown["miles"], color=TEAL, lw=3, marker="o", ms=7,
            markerfacecolor=TEAL, markeredgecolor=TEAL, zorder=3)
    last = shown.iloc[-1]
    ax.annotate(
        f"{last.miles/1e6:.2f}M",
        (last.date, last.miles),
        xytext=(8, 8),
        textcoords="offset points",
        color=TEAL,
        fontsize=18,
        fontweight="bold",
        va="bottom",
        ha="left",
        clip_on=False,
    )

    ax.set_title(
        "Tesla Robotaxi miles driven autonomously",
        loc="left",
        fontsize=TITLE,
        fontweight="bold",
        color=TEXT,
        pad=14,
    )
    max_miles = float(shown["miles"].max())
    step = 4_000_000
    while max_miles * 1.10 / step > 7:
        step *= 2
    ymax = int(-(-(max_miles * 1.10) // step)) * step
    # Zero baseline preserves the actual scale of the change.
    ax.set_ylim(0, ymax)
    ax.set_yticks(range(0, ymax + 1, step))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v/1_000_000:.0f}M" if v else "0"))

    first_date = shown["date"].min()
    last_date = shown["date"].max()
    span = max(1, (last_date - first_date).days)
    pad = pd.Timedelta(days=max(0.4, span * 0.015))
    ax.set_xlim(first_date - pad, last_date + pad)

    interval = next((n for n in (7, 14, 28, 56, 84, 168, 336) if span / n <= 6), 336)
    if span / interval > 6:
        interval = 7 * int(-(-(span / 7) // 6))
    ticks = list(pd.date_range(first_date, last_date, freq=pd.Timedelta(days=interval)))
    if ticks[-1] != last_date:
        if (last_date - ticks[-1]).days < interval * 0.6 and len(ticks) > 1:
            ticks[-1] = last_date
        else:
            ticks.append(last_date)
    ax.set_xticks(ticks)
    ax.xaxis.set_major_formatter(FuncFormatter(
        lambda v, _: (lambda d: f"{d.strftime('%b')} {d.day}")(mdates.num2date(v))
    ))
    ax.xaxis.set_minor_locator(NullLocator())
    ax.tick_params(axis="both", colors=MUTED, labelsize=FONT, length=0)

    fig.subplots_adjust(left=0.08, right=0.92, top=0.88, bottom=0.065)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor="white")
    plt.close(fig)
    raw = buf.getvalue()
    out = Path(out_png)
    unchanged = False
    if out.is_file():
        with Image.open(out) as old, Image.open(io.BytesIO(raw)) as new:
            if old.size == new.size:
                diff = ImageChops.difference(old.convert("RGBA"), new.convert("RGBA"))
                unchanged = all(channel.getbbox() is None for channel in diff.split())
    if not unchanged:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(raw)
    return df, shown


def render(csv_path, out_png):
    with plt.rc_context():
        return _render(csv_path, out_png)


def run(repo=REPO_ROOT):
    repo = Path(repo)
    csv_path = repo / "data" / "charts" / BOOK / f"{GID}.csv"
    png = repo / "static" / "sheets" / "full" / BOOK / f"{GID}.png"
    thumb = repo / "static" / "sheets" / "thumbs" / BOOK / f"{GID}.jpg"
    before = png.read_bytes() if png.is_file() else None
    df, shown = render(csv_path, png)
    if not thumb.is_file() or before != png.read_bytes():
        build_thumbnail(str(png), str(thumb))

    # One category per reading preserves both readings on the 2 Dec re-base day.
    categories = [d.strftime("%Y-%m-%d") for d in shown["date"]]
    series = [{
        "name": "Miles driven autonomously", "type": "area", "axis": "left",
        "color": TEAL, "data": [int(v) for v in shown["miles"]],
        "labels": False, "smooth": False, "step": False,
    }]

    json_path = repo / "static" / "sheets" / "data" / BOOK / f"{GID}.json"
    index_path = repo / "static" / "sheets" / "data" / "index.json"
    old_json = json_path.read_bytes() if json_path.is_file() else None
    old_index = index_path.read_bytes() if index_path.is_file() else None
    write_interactive_json(
        repo=str(repo), book=BOOK, gid=GID, n=1, chart_id=GID,
        title=TAB, tab=TAB, workbook="My Bot's Sheets", source=SOURCE,
        categories=categories, y_title="Miles driven autonomously",
        y_format="integer", series_list=series, chart_type="area", y_min=0,
    )
    doc = json.loads(json_path.read_text())
    doc["legend"] = False
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    if old_json is not None:
        old_doc = json.loads(old_json)
        new_doc = json.loads(json_path.read_text())
        old_doc.pop("generated", None)
        new_doc.pop("generated", None)
        if old_doc == new_doc:
            json_path.write_bytes(old_json)
    if old_index is not None and json.loads(old_index) == json.loads(index_path.read_bytes()):
        index_path.write_bytes(old_index)

    last = shown.sort_values(["date", "miles"]).iloc[-1]
    return {
        "key": f"{BOOK}/{GID}", "tab": TAB, "mode": "canonical CSV",
        "rows": len(df), "latest": last["date"].strftime("%Y-%m-%d"),
        "val": int(last["miles"]),
    }


def run_all(repo=REPO_ROOT):
    try:
        return [run(repo)]
    except Exception as e:  # noqa: BLE001
        return [{"error": "tesla_robotaxi_miles: %s" % e}]


def merge_external(repo, external_csv):
    """Merge compatible legacy workspace readings without dropping repo history."""
    target = Path(repo) / "data" / "charts" / BOOK / f"{GID}.csv"

    def read(path):
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            fields = reader.fieldnames
            rows = list(reader)
        for row in rows:
            for key, default in (("series", "live_counter"), ("plot", "y"), ("precision", "exact")):
                if not row.get(key):
                    row[key] = default
        return fields, rows

    fields, current = read(target)
    _, external = read(external_csv)

    def ident(row):
        return row["date"], str(int(row["miles"])), row["series"]

    seen = {ident(row) for row in current}
    additions = []
    for row in external:
        key = ident(row)
        if key not in seen:
            seen.add(key)
            additions.append({k: row.get(k, "") for k in fields})
    return fields, additions


def append_external(repo, external_csv):
    fields, additions = merge_external(repo, external_csv)
    if not additions:
        return []
    target = Path(repo) / "data" / "charts" / BOOK / f"{GID}.csv"
    raw = target.read_bytes()
    with open(target, "a", newline="", encoding="utf-8") as f:
        if raw and not raw.endswith(b"\n"):
            f.write("\n")
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writerows(additions)
    return additions


if __name__ == "__main__":
    result = run_all(sys.argv[1] if len(sys.argv) > 1 else REPO_ROOT)
    print(json.dumps(result, indent=2))
    sys.exit(1 if any("error" in r for r in result) else 0)
