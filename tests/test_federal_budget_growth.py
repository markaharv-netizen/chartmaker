import csv
import io
import json
import math
import shutil
from pathlib import Path

import pytest

from native_charts import federal_budget_growth as f

ROOT = Path(__file__).resolve().parents[1]


def tables(unit="(in millions of dollars)"):
    t1 = [
        ("Table 1.1",), (unit,),
        ("Year", "On-Budget", None, "Total"),
        (None, "Receipts", None, "Receipts"),
        ("1971", 1, None, "1,000"),
        ("1972", 1, None, "1,200"),
        ("TQ", None, None, None),
        ("1973", 1, None, 1500),
        ("1974 estimate", 1, None, 1700),
    ]
    t2 = [
        ("Table 2.1",), (unit,),
        ("Fiscal Year", "Total Receipts"),
        ("1971", 1000), ("1972", 1200), ("1973", 1500),
        ("1974 estimate", 1700),
    ]
    t3 = [
        ("Table 3.2",), (unit,),
        ("Function and Subfunction", "1973", "1971", "TQ", "1972", "1974 estimate"),
        ("Total, National Defense", 400, 200, None, 300, 500),
        ("651 Social security", 500, 300, None, 400, 600),
        ("571 Medicare", 50, 30, None, 40, 60),
        ("Total, Health", 80, 60, None, 70, 90),
    ]
    return t1, t2, t3


def test_parser_matches_headers_and_excludes_estimates():
    data = f.parse_omb(*tables())
    assert list(data) == [1971, 1972, 1973]
    assert data[1971] == [1000, 200, 300, 30, 60]
    assert data[1973] == [1500, 400, 500, 50, 80]
    growth = f._growth(data)
    assert growth[1971] == [0] * 5
    assert growth[1973] == pytest.approx([0.5, 1, 2 / 3, 2 / 3, 1 / 3])


def test_parser_rejects_unit_changes_and_inconsistent_sources():
    with pytest.raises(ValueError, match="millions"):
        f.parse_omb(*tables("(in billions of dollars)"))
    t1, t2, t3 = tables()
    t2[4] = ("1972", 12)
    with pytest.raises(ValueError, match="disagree"):
        f.parse_omb(t1, t2, t3)
    data = f.parse_omb(*tables())
    data[1972][0] *= 100
    with pytest.raises(ValueError, match="Implausible"):
        f._validate(data)
    data = f.parse_omb(*tables())
    del data[1972]
    with pytest.raises(ValueError, match="every fiscal year"):
        f._validate(data)


def read_csv(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def test_committed_data_starts_at_zero_and_matches_dollars():
    levels = read_csv(ROOT / f"data/charts/bot3/{f.GID}_omb_millions.csv")
    growth = read_csv(ROOT / f"data/charts/bot3/{f.GID}.csv")
    doc = json.loads((ROOT / f"static/sheets/data/bot3/{f.GID}.json").read_text())
    assert levels[0]["fiscal_year"] == "1971"
    assert len(levels) == len(growth)
    assert float(levels[0]["federal_tax_receipts"]) == 187139
    for i, key in enumerate(f.COLUMNS):
        assert doc["series"][i]["name"] == f.NAMES[i]
        for n, (level, row) in enumerate(zip(levels, growth)):
            expected = float(level[key]) / float(levels[0][key]) - 1
            assert row["date"][:4] == level["fiscal_year"]
            assert float(row[key]) == pytest.approx(expected, abs=0.000001)
            # Interactive charts display percentage points without converting them.
            assert doc["series"][i]["data"][n] == pytest.approx(expected * 100, abs=0.0001)
        assert float(growth[0][key]) == 0


def test_repeated_refresh_and_offline_fallback(tmp_path, monkeypatch):
    levels = read_csv(ROOT / f"data/charts/bot3/{f.GID}_omb_millions.csv")
    data = {int(r["fiscal_year"]): [float(r[k]) for k in f.COLUMNS] for r in levels}
    for folder in ("data/charts/bot3", "static/sheets/data/bot3"):
        (tmp_path / folder).mkdir(parents=True)
    shutil.copy(ROOT / f"static/sheets/data/bot3/{f.GID}.json",
                tmp_path / f"static/sheets/data/bot3/{f.GID}.json")
    csv_path = tmp_path / f"data/charts/bot3/{f.GID}.csv"
    # An old mixed-unit CSV must never influence a rebuilt chart.
    csv_path.write_text("date,federal_tax_receipts,defense,social_security,medicare,health_programs\n1972-06-30,10.7781,0.3797,12.2507,12,26.7573\n")

    monkeypatch.setattr(f, "fetch_omb", lambda: data)
    monkeypatch.setattr(f, "build_thumbnail", lambda *args: None)
    rendered = []
    original = f._render

    def render(path, values, growth):
        rendered.append(growth)

    monkeypatch.setattr(f, "_render", render)
    assert f.build(str(tmp_path))["mode"] == "live OMB Historical Tables"
    first = csv_path.read_bytes()
    f.build(str(tmp_path))
    assert csv_path.read_bytes() == first

    def fail():
        raise OSError("offline")

    monkeypatch.setattr(f, "fetch_omb", fail)
    assert f.build(str(tmp_path))["mode"] == "saved OMB Historical Tables"
    assert csv_path.read_bytes() == first
    assert first == (ROOT / f"data/charts/bot3/{f.GID}.csv").read_bytes()

    # The 1000% crossing that previously broke the chart remains continuous.
    receipts = [float(r["federal_tax_receipts"]) * 100 for r in read_csv(csv_path)]
    years = [int(r["date"][:4]) for r in read_csv(csv_path)]
    assert 900 < receipts[years.index(2004)] < 910
    assert 1050 < receipts[years.index(2005)] < 1052


def test_both_interactive_views_use_percentage_points_after_refresh(tmp_path, monkeypatch):
    levels = read_csv(ROOT / f"data/charts/bot3/{f.GID}_omb_millions.csv")
    data = {int(r["fiscal_year"]): [float(r[c]) for c in f.COLUMNS] for r in levels}
    for folder in ("data/charts/bot3", "static/sheets/data/bot3"):
        (tmp_path / folder).mkdir(parents=True)
    paths = [f"static/sheets/data/bot3/{f.GID}{suffix}.json" for suffix in ("", "_2")]
    for path in paths:
        shutil.copy(ROOT / path, tmp_path / path)

    def check(root):
        for path in paths:
            doc = json.loads((root / path).read_text())
            assert doc["categories"] == [f._fiscal_date(int(r["fiscal_year"])) for r in levels]
            for i, series in enumerate(doc["series"]):
                key = f.COLUMNS[i]
                expected = [(float(r[key]) / float(levels[0][key]) - 1) * 100 for r in levels]
                assert series["data"] == pytest.approx(expected, abs=0.0001)
                assert series["data"][-1] == pytest.approx(
                    [2698.1452, 1061.5529, 4306.4256, 14951.6158, 14199.4447][i], abs=0.01)

    check(ROOT)
    monkeypatch.setattr(f, "fetch_omb", lambda: data)
    monkeypatch.setattr(f, "build_thumbnail", lambda *args: None)
    monkeypatch.setattr(f, "_render", lambda *args: None)
    f.build(str(tmp_path))
    check(tmp_path)
    f.build(str(tmp_path))
    check(tmp_path)
