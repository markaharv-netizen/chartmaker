#!/usr/bin/env python3
"""Native Tesla Robotaxi miles chart (bot3/9000000010).

Canonical data: data/charts/bot3/9000000010.csv.
Columns: date,miles,source_type,source_url,note,series,plot,precision.
Append a sourced live_counter reading and run:
    python3 -m native_charts.tesla_robotaxi_miles
The prior counter and the live counter after the 2 Dec 2026 re-base are separate.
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
SOURCE = (
    "Source: tesla.com/robotaxi/safety official weekly totals (through 18 Oct); "
    "tesla.com/robotaxi live counter (from 2 Dec re-base); "
    "third-party dated readings of the prior live counter."
)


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
    if len(shown) < 2:
        print("only", len(shown), "plotted reading(s); chart needs 2+")
        raise ValueError("at least two plotted readings are required")

    prior = shown[shown["series"] == "prior_counter"]
    live = shown[shown["series"] == "live_counter"]
    # Any other series name is treated as live_counter so a typo in a weekly
    # append still draws on the post-re-base line.
    if live.empty:
        live = shown[shown["series"] != "prior_counter"]

    fig, ax = plt.subplots(figsize=(14, 8.4), dpi=160)
    fig.patch.set_facecolor("white")
    ax.set_axisbelow(True)
    ax.grid(axis="y", color=GRID, lw=0.9)
    ax.grid(axis="x", visible=False)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("black")

    rebase = pd.Timestamp("2026-12-02")

    if not prior.empty:
        ax.fill_between(prior["date"], prior["miles"], 0, color=PRIOR_FILL, alpha=0.65, lw=0, zorder=2)
        ax.plot(prior["date"], prior["miles"], color=PRIOR, lw=2.4, zorder=3,
                label="Safety report and prior live counter")
        exact = prior[prior["precision"] != "approx"]
        approx = prior[prior["precision"] == "approx"]
        if not exact.empty:
            ax.plot(exact["date"], exact["miles"], "o", color=PRIOR, ms=5.5, zorder=4)
        if not approx.empty:
            ax.plot(approx["date"], approx["miles"], "o", color=PRIOR, ms=7, zorder=5,
                    markerfacecolor="white", markeredgecolor=PRIOR, markeredgewidth=1.6)

    if not live.empty:
        ax.plot(live["date"], live["miles"], color=TEAL, lw=3, zorder=3,
                label="Live counter (from 2 Dec re-base)")
        ax.plot(live["date"], live["miles"], "o", color=TEAL, ms=7, zorder=5)
        last = live.iloc[-1]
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

    if not prior.empty:
        last_p = prior.iloc[-1]
        label = f"{last_p.miles/1e6:.1f}M" if last_p.precision != "approx" else f"~{last_p.miles/1e6:.1f}M"
        ax.annotate(
            label,
            (last_p.date, last_p.miles),
            xytext=(-10, 8),
            textcoords="offset points",
            color=PRIOR,
            fontsize=FONT,
            fontweight="bold",
            va="bottom",
            ha="right",
            clip_on=False,
        )

    ax.axvline(rebase, color=RULE, lw=1.2, ls=(0, (4, 3)), zorder=1)
    ax.annotate(
        "2 Dec: counter re-based",
        xy=(rebase, 8_200_000),
        xytext=(-12, 0),
        textcoords="offset points",
        color=MUTED,
        fontsize=FONT,
        ha="right",
        va="center",
    )

    ax.set_title(
        "Tesla Robotaxi miles driven autonomously",
        loc="left",
        fontsize=TITLE,
        fontweight="bold",
        color=TEXT,
        pad=14,
    )
    ymax = max(13_000_000, int(-(-(shown["miles"].max() * 1.10) // 2_000_000)) * 2_000_000)
    ax.set_ylim(0, ymax)
    ax.set_yticks(range(0, ymax + 1, 2_000_000))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v/1_000_000:.0f}M" if v else "0"))
    last_date = shown["date"].max()
    end_date = max(pd.Timestamp("2026-12-22"), last_date + pd.Timedelta(days=6))
    ax.set_xlim(pd.Timestamp("2026-01-01"), end_date)
    ax.xaxis.set_major_locator(mdates.MonthLocator())

    def month_label(v, _):
        d = mdates.num2date(v)
        if d.month == 1 and d.year > 2026:
            return d.strftime("%b %Y")
        return d.strftime("%b")

    ax.xaxis.set_major_formatter(FuncFormatter(month_label))
    ax.xaxis.set_minor_locator(NullLocator())
    ax.tick_params(axis="both", colors=MUTED, labelsize=FONT, length=0)

    leg = ax.legend(
        loc="upper left",
        frameon=False,
        fontsize=FONT,
        borderpad=0,
        labelspacing=0.4,
        bbox_to_anchor=(0.0, 0.98),
    )
    for t in leg.get_texts():
        t.set_color(TEXT)
        t.set_fontsize(FONT)

    fig.subplots_adjust(left=0.08, right=0.92, top=0.88, bottom=0.14)
    fig.text(
        0.08, 0.035,
        "Source: tesla.com/robotaxi/safety official weekly totals (through 18 Oct);  "
        "tesla.com/robotaxi live counter (from 2 Dec re-base);\n"
        "third-party dated readings of the prior live counter.  "
        "Wayback Machine HTML stores the static 3.1M total, not the JS-updated live figure.",
        color=MUTED,
        fontsize=FONT,
        ha="left",
        va="bottom",
        linespacing=1.35,
    )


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

    # Both series have a reading on 2 Dec 2026; separate series keep them apart.
    categories = sorted({d.strftime("%Y-%m-%d") for d in shown["date"]})
    index = {d: i for i, d in enumerate(categories)}
    series = []
    for key, name, color in (
        ("prior_counter", "Safety report and prior live counter", PRIOR),
        ("live_counter", "Live counter (from 2 Dec re-base)", TEAL),
    ):
        values = [None] * len(categories)
        mask = shown["series"] == "prior_counter"
        if key == "live_counter":
            mask = ~mask
        for row in shown[mask].itertuples():
            values[index[row.date.strftime("%Y-%m-%d")]] = int(row.miles)
        series.append({
            "name": name, "type": "line", "axis": "left", "color": color,
            "data": values, "labels": False, "smooth": False, "step": False,
        })

    json_path = repo / "static" / "sheets" / "data" / BOOK / f"{GID}.json"
    index_path = repo / "static" / "sheets" / "data" / "index.json"
    old_json = json_path.read_bytes() if json_path.is_file() else None
    old_index = index_path.read_bytes() if index_path.is_file() else None
    write_interactive_json(
        repo=str(repo), book=BOOK, gid=GID, n=1, chart_id=GID,
        title=TAB, tab=TAB, workbook="My Bot's Sheets", source=SOURCE,
        categories=categories, y_title="Miles driven autonomously",
        y_format="integer", series_list=series, chart_type="line", y_min=0,
    )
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
