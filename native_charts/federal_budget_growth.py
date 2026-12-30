"""Federal receipts and major spending categories: growth since FY1971 from OMB historical tables."""
from __future__ import annotations

import csv
import datetime as dt
import html
import io
import math
import os
import re
import subprocess
import sys
from typing import Dict, List, Tuple
from urllib.parse import urljoin

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from native_charts.pipeline import build_thumbnail, write_csv

OMB_INDEX = "https://www.whitehouse.gov/omb/information-resources/budget/historical-tables/"
GID = 1936154568
BASE_YEAR = 1971
COLUMNS = ["federal_tax_receipts", "defense", "social_security", "medicare", "health_programs"]
NAMES = ["Tax receipts", "Defense", "Social Security", "Medicare", "Health programs"]
COLORS = ["#111827", "#DC2626", "#C26900", "#15803D", "#2563EB"]
OUTLAY_ROWS = {
    "defense": "Total, National Defense",
    "social_security": "651 Social security",
    "medicare": "571 Medicare",
    "health_programs": "Total, Health",
}


def _download(url: str) -> bytes:
    result = subprocess.run(
        ["curl", "-4", "-fsSL", "--retry", "2", "--max-time", "40",
         "-A", "Mozilla/5.0 (Chartmaker)", url],
        capture_output=True, check=True,
    )
    return result.stdout


def _sheet(content: bytes) -> List[Tuple]:
    import openpyxl
    import warnings
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Workbook contains no default style.*", category=UserWarning)
        # Some OMB workbooks declare incorrect dimensions, which truncates read-only reads.
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
        try:
            return list(wb.worksheets[0].iter_rows(values_only=True))
        finally:
            wb.close()


def _year(value) -> int | None:
    """Only exact fiscal years are actuals; skip estimates and the 1976 transition quarter."""
    s = str(value).strip() if value is not None else ""
    return int(s) if re.fullmatch(r"\d{4}", s) else None


def _norm(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def _number(value) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        out = float(value)
    else:
        out = float(str(value).strip().replace(",", ""))
    if not math.isfinite(out) or out <= 0:
        raise ValueError(f"Invalid OMB budget value: {value!r}")
    return out


def _vertical_table(rows: List[Tuple], header: str) -> Dict[int, float]:
    found = []
    for i, row in enumerate(rows[:8]):
        for j, value in enumerate(row):
            if header == "Total Receipts" and _norm(value) == "total receipts":
                found.append(j)
            elif header == "Receipts" and _norm(value) == "total" and i + 1 < len(rows):
                if j < len(rows[i + 1]) and _norm(rows[i + 1][j]) == "receipts":
                    found.append(j)
    if len(found) != 1:
        raise ValueError(f"Expected one OMB column {header!r}, found {len(found)}")
    out = {}
    for row in rows:
        year = _year(row[0]) if row else None
        if year is not None and year >= BASE_YEAR:
            if year in out:
                raise ValueError(f"Duplicate OMB fiscal year {year}")
            out[year] = _number(row[found[0]])
    return out


def parse_omb(table1: List[Tuple], table2: List[Tuple], table3: List[Tuple]) -> Dict[int, List[float]]:
    for table in (table1, table2, table3):
        if not any("(in millions of dollars)" in _norm(v) for row in table[:4] for v in row):
            raise ValueError("OMB table is not in millions of dollars")
    first = {"receipts": _vertical_table(table1, "Receipts")}
    second = {"receipts": _vertical_table(table2, "Total Receipts")}
    header_index = next((i for i, row in enumerate(table3[:8])
                         if row and _norm(row[0]) == "function and subfunction"), None)
    if header_index is None:
        raise ValueError("OMB Table 3.2 year header not found")
    years = {j: _year(v) for j, v in enumerate(table3[header_index]) if j > 0 and _year(v) is not None}

    values = {"federal_tax_receipts": first["receipts"]}
    for key, label in OUTLAY_ROWS.items():
        found = [row for row in table3 if row and _norm(row[0]) == _norm(label)]
        if len(found) != 1:
            raise ValueError(f"Expected one OMB row {label!r}, found {len(found)}")
        values[key] = {year: _number(found[0][j]) for j, year in years.items() if year >= BASE_YEAR}

    for year, value in first["receipts"].items():
        other = second["receipts"].get(year)
        if other is None or abs(value - other) > max(2.0, value * 0.001):
            raise ValueError(f"OMB receipts disagree between Tables 1.1 and 2.1 for FY{year}")

    common = set.intersection(*(set(values[key]) for key in COLUMNS))
    if BASE_YEAR not in common:
        raise ValueError("OMB data has no FY1971 baseline")
    last = max(common)
    expected = list(range(BASE_YEAR, last + 1))
    if sorted(common) != expected:
        raise ValueError("OMB data is missing fiscal years")
    data = {year: [values[key][year] for key in COLUMNS] for year in expected}
    _validate(data)
    return data


def _fiscal_date(year: int) -> str:
    return f"{year}-06-30" if year <= 1976 else f"{year}-09-30"


def _growth(data: Dict[int, List[float]]) -> Dict[int, List[float]]:
    baseline = data[BASE_YEAR]
    return {year: [v / baseline[i] - 1.0 for i, v in enumerate(vals)] for year, vals in data.items()}


def _validate(data: Dict[int, List[float]]) -> None:
    years = sorted(data)
    if not years or years != list(range(BASE_YEAR, years[-1] + 1)):
        raise ValueError("Federal budget data must contain every fiscal year from 1971")
    today = dt.date.today()
    for year in years:
        if len(data[year]) != len(COLUMNS):
            raise ValueError(f"Incomplete federal budget data for FY{year}")
        if dt.date.fromisoformat(_fiscal_date(year)) > today:
            raise ValueError(f"FY{year} has not ended")
        for value in data[year]:
            _number(value)
    for prev, year in zip(years, years[1:]):
        for i, key in enumerate(COLUMNS):
            ratio = data[year][i] / data[prev][i]
            if ratio < 0.5 or ratio > 2.0:
                raise ValueError(f"Implausible annual change in {key}: FY{prev} to FY{year} ({ratio:.2f}x)")


def fetch_omb() -> Dict[int, List[float]]:
    page = _download(OMB_INDEX).decode("utf-8", errors="replace")
    links = [urljoin(OMB_INDEX, html.unescape(m)) for m in re.findall(r"""href\s*=\s*["']([^"']+)["']""", page, re.I)]
    tables = []
    for code in ("01z1", "02z1", "03z2"):
        matches = [link for link in links
                   if re.search(rf"/hist{code}_fy\d{{4}}\.xlsx(?:\?.*)?$", link, re.I)]
        if not matches:
            raise ValueError(f"OMB historical table hist{code} not found")
        latest = max(matches, key=lambda link: int(re.search(r"_fy(\d{4})", link).group(1)))
        tables.append(_sheet(_download(latest)))
    return parse_omb(*tables)


def _render(path: str, data: Dict[int, List[float]], growth: Dict[int, List[float]]) -> None:
    years = list(sorted(data))
    with plt.rc_context({"font.family": "DejaVu Sans", "font.size": 15, "text.color": "#222222"}):
        fig, ax = plt.subplots(figsize=(16.0, 8.4), dpi=150, facecolor="white")
        try:
            fig.subplots_adjust(left=0.115, right=0.735, top=0.875, bottom=0.13)
            ax.set_facecolor("white")
            ax.set_axisbelow(True)
            for i, (name, color) in enumerate(zip(NAMES, COLORS)):
                ys = [growth[y][i] * 100.0 for y in years]
                ax.plot(years, ys, color=color, linewidth=3.2 if i == 0 else 2.5,
                        zorder=4 if i == 0 else 3, solid_capstyle="round")
                ax.scatter([years[-1]], [ys[-1]], color=color, s=48, zorder=5)

            top = max(v * 100.0 for row in growth.values() for v in row)
            bottom = min(v * 100.0 for row in growth.values() for v in row)
            ax.set_ylim(min(-top * 0.025, bottom - top * 0.01), top * 1.08)
            ax.set_xlim(BASE_YEAR, years[-1] + 0.5)
            decades = list(range(1980, years[-1] + 1, 10))
            ax.set_xticks(decades)
            ax.set_xticklabels([str(y) for y in decades])
            ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}%"))
            ax.set_ylabel("% growth since FY1971", fontsize=16, color="#374151", labelpad=12)
            ax.tick_params(axis="both", labelsize=15, colors="#374151", length=0, pad=8)
            ax.grid(axis="y", color="#E5E7EB", linewidth=1.0)
            for side in ("top", "right", "left"):
                ax.spines[side].set_visible(False)
            ax.spines["bottom"].set_color("#D1D5DB")
            fig.text(0.035, 0.95, "Federal tax receipts vs. spending growth since 1971",
                     fontsize=24, fontweight="bold", ha="left", va="top", color="#111827")
            fig.text(0.035, 0.025, f"Source: OMB Historical Tables 1.1 and 3.2 · FY1971–FY{years[-1]}",
                     fontsize=15, ha="left", va="bottom", color="#6B7280")

            fig.canvas.draw()
            last = years[-1]
            ends = [growth[last][i] * 100.0 for i in range(len(COLUMNS))]
            order = sorted(range(len(COLUMNS)), key=lambda i: ends[i])
            lo, hi = ax.get_ylim()
            axes_height_px = ax.get_window_extent().height
            gap = (hi - lo) * (32.0 * fig.dpi / 72.0) / axes_height_px
            positions = [max(ends[i], lo + gap * 0.55) for i in order]
            for j in range(1, len(positions)):
                positions[j] = max(positions[j], positions[j - 1] + gap)
            positions[-1] = min(positions[-1], hi - gap * 0.4)
            for j in range(len(positions) - 2, -1, -1):
                positions[j] = min(positions[j], positions[j + 1] - gap)

            from matplotlib.transforms import blended_transform_factory
            transform = blended_transform_factory(ax.transAxes, ax.transData)
            for j, i in enumerate(order):
                value = ends[i]
                label = f"{NAMES[i]} {value:+,.0f}%"
                ax.annotate(
                    label, xy=(last, value), xycoords="data",
                    xytext=(1.025, positions[j]), textcoords=transform,
                    ha="left", va="center", fontsize=15.5, fontweight="bold",
                    color=COLORS[i], annotation_clip=False,
                    arrowprops=dict(arrowstyle="-", color=COLORS[i], linewidth=1.0,
                                    shrinkA=4, shrinkB=5),
                )
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            fig.savefig(path, dpi=150, facecolor="white")
        finally:
            plt.close(fig)


def build(repo: str) -> dict:
    data_dir = os.path.join(repo, "data", "charts", "bot3")
    levels_path = os.path.join(data_dir, f"{GID}_omb_millions.csv")
    csv_path = os.path.join(data_dir, f"{GID}.csv")
    png = os.path.join(repo, "static", "sheets", "full", "bot3", f"{GID}.png")
    thumb = os.path.join(repo, "static", "sheets", "thumbs", "bot3", f"{GID}.jpg")
    json_path = os.path.join(repo, "static", "sheets", "data", "bot3", f"{GID}.json")

    saved = None
    if os.path.isfile(levels_path):
        with open(levels_path, encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != ["fiscal_year"] + COLUMNS:
                raise ValueError("Unexpected OMB budget cache columns")
            saved = {int(r["fiscal_year"]): [_number(r[c]) for c in COLUMNS] for r in reader}
        _validate(saved)

    mode = "live OMB Historical Tables"
    try:
        data = fetch_omb()
        _validate(data)
        if saved and max(data) < max(saved):
            raise ValueError("Downloaded OMB data ends before the saved data")
    except Exception as exc:
        if saved is None:
            raise RuntimeError("Could not download OMB budget data and no verified cache exists") from exc
        print(f"Federal budget chart: using saved OMB data ({exc})", file=sys.stderr)
        data = saved
        mode = "saved OMB Historical Tables"

    years = sorted(data)
    growth = _growth(data)
    write_csv(levels_path, ["fiscal_year"] + COLUMNS,
              [[y] + [int(v) if float(v).is_integer() else v for v in data[y]] for y in years])
    write_csv(csv_path, ["date"] + COLUMNS,
              [[_fiscal_date(y)] + [round(v, 6) for v in growth[y]] for y in years])
    _render(png, data, growth)
    build_thumbnail(png, thumb)

    source = f"Source: OMB Historical Tables 1.1 and 3.2 · FY1971–FY{years[-1]}"
    if os.path.isfile(json_path):
        import json
        with open(json_path, encoding="utf-8") as f:
            doc = json.load(f)
        doc["categories"] = [_fiscal_date(y) for y in years]
        if len(doc["series"]) != len(COLUMNS):
            raise ValueError("Unexpected interactive federal budget series")
        for i, series in enumerate(doc["series"]):
            series["name"] = NAMES[i]
            series["color"] = COLORS[i]
            # The interactive viewer displays these values directly as percentages.
            series["data"] = [round(growth[y][i] * 100.0, 4) for y in years]
        doc["y"][0]["title"] = "% growth since FY1971"
        doc["y"][0].pop("min", None)
        doc["x"] = {"title": ""}
        doc["subtitle"] = ""
        from scripts.interactive_sources import clean_interactive_source
        doc["source"] = clean_interactive_source(source)
        doc["generated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2)
            f.write("\n")

    secondary_path = os.path.join(repo, "static", "sheets", "data", "bot3", f"{GID}_2.json")
    if os.path.isfile(secondary_path):
        import json
        with open(secondary_path, encoding="utf-8") as f:
            secondary = json.load(f)
        names = [series.get("name") for series in secondary.get("series", [])]
        if names != ["Federal Tax Receipts", "Defense"]:
            raise ValueError("Unexpected secondary interactive federal budget series")
        secondary["categories"] = [_fiscal_date(y) for y in years]
        for i, series in enumerate(secondary["series"]):
            series["data"] = [round(growth[y][i] * 100.0, 4) for y in years]
        secondary["generated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(secondary_path, "w", encoding="utf-8") as f:
            json.dump(secondary, f, indent=2)
            f.write("\n")

    return {"key": f"bot3/{GID}", "tab": "US Income vs Outlays", "latest": _fiscal_date(years[-1]),
            "rows": len(years), "mode": mode}
