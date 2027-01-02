#!/usr/bin/env python3
"""Daily tracking charts for the US dollar.

bot3/9000000082: Federal Reserve Nominal Broad U.S. Dollar Index (FRED DTWEXBGS).
bot3/9000000083: ICE US Dollar Index (DXY).
Both charts show daily values since January 2020.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import math
import sys
import time
import urllib.request
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from native_charts.pipeline import build_thumbnail, fetch_fred_csv, write_interactive_json

BOOK = "bot3"
CHARTS = {
    9000000082: {
        "title": "US dollar strength",
        "column": "DTWEXBGS",
        "series": "Federal Reserve broad dollar index",
        "y_title": "Dollar index (Jan 2006 = 100)",
        "source": "Federal Reserve",
    },
    9000000083: {
        "title": "US Dollar Index (DXY)",
        "column": "DXY",
        "series": "US Dollar Index (DXY)",
        "y_title": "DXY",
        "source": "",
    },
}
TEAL = "#0F766E"
TEXT, MUTED, GRID = "#1F2937", "#374151", "#E5E7EB"


def fetch_dxy():
    errors = []
    for symbol in ("DX-Y.NYB", "%5EDX-Y.NYB"):
        url = (
            f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
            f"?period1=1546300800&period2={int(time.time())}&interval=1d"
        )
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                result = json.load(resp)["chart"]["result"][0]
            if result["meta"].get("symbol") not in ("DX-Y.NYB", "^DX-Y.NYB"):
                raise ValueError("Unexpected DXY symbol")
            closes = result["indicators"]["quote"][0]["close"]
            out = {}
            for stamp, close in zip(result["timestamp"], closes):
                if close is None:
                    continue
                day = dt.datetime.fromtimestamp(stamp, tz=dt.timezone.utc).strftime("%Y-%m-%d")
                out[day] = float(close)
            if out:
                return out
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")
    raise ValueError("DXY download failed: " + "; ".join(errors))


def clean(data):
    s = pd.Series(data, dtype=float)
    s.index = pd.to_datetime(s.index)
    s = s.sort_index()
    if len(s) < 2 or not all(math.isfinite(v) and v > 0 for v in s):
        raise ValueError("Invalid or insufficient dollar index data")
    if s.index[0] > pd.Timestamp("2019-12-31"):
        raise ValueError("Dollar index history does not reach the start of 2020")
    s.index.name = "date"
    return s


def read_saved(path, column):
    df = pd.read_csv(path)
    return clean(dict(zip(df["date"], df[column])))


def stats(s):
    day, latest = s.index[-1], float(s.iloc[-1])
    previous = float(s.loc[:day - pd.DateOffset(years=1)].iloc[-1])
    return day, latest, (latest / previous - 1) * 100


def fmt_pct(v):
    return f"{v:+.1f}%".replace("-", "−")


def render(gid, s, out_png):
    with plt.rc_context():
        return _render(gid, s, Path(out_png))


def _render(gid, s, out_png):
    cfg = CHARTS[gid]
    day, latest, yoy = stats(s)
    shown = s.loc["2020-01-01":]
    plt.rcParams.update({"font.family": ["Liberation Sans", "DejaVu Sans"], "font.size": 18})
    fig, ax = plt.subplots(figsize=(12, 6.75), dpi=160)
    try:
        fig.patch.set_facecolor("white")
        ax.set_facecolor("white")
        ax.set_axisbelow(True)
        ax.grid(axis="y", color=GRID, lw=1)
        ax.grid(axis="x", visible=False)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color("#9CA3AF")
        ax.plot(shown.index, shown.values, color=TEAL, lw=2.3, solid_capstyle="round")
        ax.scatter([day], [latest], s=55, color=TEAL, zorder=5, clip_on=False)

        span = float(shown.max() - shown.min())
        lo = np.floor(shown.min() - max(1.5, span * 0.08))
        hi = np.ceil(shown.max() + max(4.5, span * 0.20))
        ax.set_ylim(lo, hi)
        step = 5 if hi - lo <= 40 else 10
        ax.set_yticks(np.arange(np.ceil(lo / step) * step, hi + 0.1, step))
        ax.set_ylabel(cfg["y_title"], fontsize=18, color=MUTED, labelpad=10)

        ax.set_xlim(pd.Timestamp("2020-01-01"), day + pd.Timedelta(days=30))
        years = list(range(2020, day.year + 1))
        every = max(1, math.ceil(len(years) / 7))
        years = [y for y in years if (y - 2020) % every == 0]
        ax.set_xticks([pd.Timestamp(f"{y}-01-01") for y in years])
        ax.set_xticklabels([str(y) for y in years], fontsize=18)
        ax.tick_params(axis="both", colors=MUTED, labelsize=18, length=0, pad=8)
        ax.minorticks_off()

        peak_date = shown.idxmax()
        if (day - peak_date).days > 60:
            ax.scatter([peak_date], [shown.max()], s=32, color=TEAL, zorder=5)
            fraction = (peak_date - shown.index[0]).days / max(1, (day - shown.index[0]).days)
            align = "left" if fraction < 0.2 else "right" if fraction > 0.8 else "center"
            ax.annotate(
                f"{shown.max():.1f} peak ({peak_date.strftime('%b %Y')})",
                (peak_date, shown.max()), xytext=(0, 11), textcoords="offset points",
                ha=align, va="bottom", fontsize=18, color=MUTED,
            )

        relative = (latest - lo) / (hi - lo)
        labels = [
            (f"{latest:.1f}", 4, 28, TEAL, "bold"),
            (f"{fmt_pct(yoy)} YoY", -29, 18, TEAL, "bold"),
            (f"{day.strftime('%b')} {day.day}, {day.year}", -56, 17, MUTED, "normal"),
        ]
        shift = 60 if relative < 0.2 else 0
        for label, offset, size, color, weight in labels:
            ax.annotate(
                label, xy=(day, latest), xytext=(12, offset + shift),
                textcoords="offset points", fontsize=size, fontweight=weight,
                color=color, ha="left", va="center", annotation_clip=False,
            )

        fig.text(0.035, 0.932, cfg["title"], fontsize=30, fontweight="bold",
                 color=TEXT, ha="left", va="center")
        if cfg["source"]:
            fig.text(0.035, 0.035, f"Source: {cfg['source']}", fontsize=16,
                     color=MUTED, ha="left", va="center")
        fig.subplots_adjust(left=0.095, right=0.79, top=0.87,
                            bottom=0.155 if cfg["source"] else 0.09)

        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        w, h = fig.canvas.get_width_height()
        for t in fig.findobj(matplotlib.text.Text):
            if not t.get_visible() or not t.get_text():
                continue
            bb = t.get_window_extent(renderer)
            if bb.x0 < -0.5 or bb.y0 < -0.5 or bb.x1 > w + 0.5 or bb.y1 > h + 0.5:
                raise ValueError(f"Text outside image: {t.get_text()!r}")
            if t.get_fontsize() < 15:
                raise ValueError(f"Font below 15: {t.get_text()!r}")

        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=160, facecolor="white",
                    metadata={"Software": None})
        from PIL import Image, ImageChops
        raw = buf.getvalue()
        same = False
        if out_png.is_file():
            with Image.open(out_png) as old, Image.open(io.BytesIO(raw)) as new:
                same = (old.size == new.size and
                        ImageChops.difference(old.convert("RGB"), new.convert("RGB")).getbbox() is None)
        if not same:
            out_png.parent.mkdir(parents=True, exist_ok=True)
            out_png.write_bytes(raw)
        return lo
    finally:
        plt.close(fig)


def run(repo=REPO_ROOT, gid=9000000082):
    repo = Path(repo)
    cfg = CHARTS[gid]
    csv_path = repo / "data" / "charts" / BOOK / f"{gid}.csv"
    png = repo / "static" / "sheets" / "full" / BOOK / f"{gid}.png"
    thumb = repo / "static" / "sheets" / "thumbs" / BOOK / f"{gid}.jpg"
    saved = read_saved(csv_path, cfg["column"]) if csv_path.exists() else None
    mode = "live"
    try:
        values = fetch_fred_csv("DTWEXBGS") if gid == 9000000082 else fetch_dxy()
        s = clean(values)
        if saved is not None:
            if s.index[-1] < saved.index[-1]:
                raise ValueError("live data ends before saved data")
            s = s.combine_first(saved).sort_index()
    except Exception as exc:
        if saved is None:
            raise
        s = saved
        mode = f"canonical CSV ({type(exc).__name__}: {exc})"

    s = s.round(4)
    lo = render(gid, s, png)
    if mode == "live":
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        frame = pd.DataFrame({"date": s.index.strftime("%Y-%m-%d"), cfg["column"]: s.values})
        frame.to_csv(csv_path, index=False, float_format="%.4f", lineterminator="\n")
    build_thumbnail(str(png), str(thumb))

    shown = s.loc["2020-01-01":]
    json_path = repo / "static" / "sheets" / "data" / BOOK / f"{gid}.json"
    old = json.loads(json_path.read_text()) if json_path.exists() else None
    series = [{
        "name": cfg["series"], "type": "line", "axis": "left", "color": TEAL,
        "data": [round(float(v), 4) for v in shown.values],
        "labels": False, "smooth": False, "step": False,
    }]
    write_interactive_json(
        repo=str(repo), book=BOOK, gid=gid, n=1, chart_id=gid,
        title=cfg["title"], tab=cfg["title"], workbook="My Bot's Sheets",
        source=cfg["source"], categories=list(shown.index.strftime("%Y-%m-%d")),
        y_title=cfg["y_title"], y_format="number", series_list=series,
        chart_type="line", y_min=float(lo),
    )
    doc = json.loads(json_path.read_text())
    doc["legend"] = False
    if old is not None:
        a, b = dict(old), dict(doc)
        a.pop("generated", None)
        b.pop("generated", None)
        if a == b:
            doc["generated"] = old.get("generated", doc["generated"])
    json_path.write_text(json.dumps(doc, indent=2) + "\n")

    day, latest, yoy = stats(s)
    return {
        "key": f"{BOOK}/{gid}", "title": cfg["title"], "mode": mode,
        "latest": day.strftime("%Y-%m-%d"), "val": latest,
        "yoy_pct": round(yoy, 3), "rows": len(s),
    }


def run_all(repo=REPO_ROOT):
    results = []
    for gid in CHARTS:
        try:
            results.append(run(repo, gid))
        except Exception as exc:
            results.append({"key": f"{BOOK}/{gid}", "error": f"{type(exc).__name__}: {exc}"})
    return results


if __name__ == "__main__":
    result = run_all(sys.argv[1] if len(sys.argv) > 1 else REPO_ROOT)
    print(json.dumps(result, indent=2))
    sys.exit(1 if any("error" in r for r in result) else 0)
