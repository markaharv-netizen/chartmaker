import copy
import json
import shutil
from decimal import Decimal
from pathlib import Path

import pytest
from PIL import Image

from native_charts import registry, us_debt_yoy as c

ROOT = Path(__file__).resolve().parents[1]


def daily():
    data = [{"record_date": f"{y}-12-31", "tot_pub_debt_out_amt": str(6_000_000_000_000 + (y - 2000) * 500_000_000_000)}
            for y in range(2000, 2026)]
    data[22]["record_date"] = "2022-12-30"
    data.append({"record_date": "2026-12-30", "tot_pub_debt_out_amt": "21000000000000"})
    return data


def test_calendar_year_calculation_and_ordering():
    data = daily()
    data.append({"record_date": "2026-01-02", "tot_pub_debt_out_amt": "19000000000000"})
    rows = c.build_rows(list(reversed(data)))
    assert [r["year"] for r in rows] == list(range(2001, 2027))
    assert rows[0]["start_date"] == "2000-12-31"
    assert rows[0]["change_usd"] == Decimal("500000000000")
    assert rows[-1]["start_date"] == "2025-12-31"
    assert rows[-1]["end_date"] == "2026-12-30"
    assert rows[-1]["change_usd"] == Decimal("2500000000000")
    assert c.year_label(rows[21], rows) == "2022"
    assert c.year_label(rows[-1], rows) == "2026"


def test_final_day_and_new_year_rollover():
    data = daily()
    data.append({"record_date": "2026-12-31", "tot_pub_debt_out_amt": "21100000000000"})
    rows = c.build_rows(data)
    assert c.year_label(rows[-1], rows) == "2026"
    assert not c.is_partial(rows[-1], rows)

    data = daily()  # 2026 ends on Dec 30 when Dec 31 is not a reporting day.
    data.append({"record_date": "2027-01-04", "tot_pub_debt_out_amt": "21100000000000"})
    rows = c.build_rows(data)
    assert not c.is_partial(rows[-2], rows)
    assert c.year_label(rows[-2], rows) == "2026"
    assert c.year_label(rows[-1], rows) == "2027"


def test_rejects_missing_or_invalid_data():
    with pytest.raises(ValueError):
        c.build_rows([r for r in daily() if not r["record_date"].startswith("2010")])
    data = daily()
    data[-1]["tot_pub_debt_out_amt"] = "null"
    with pytest.raises(Exception):
        c.build_rows(data)


def test_money_labels():
    assert c.money(Decimal("2.388")) == "$2.4"
    assert c.money(0) == "$0.0"
    assert c.money(-0.001) == "$0.0"
    assert c.money(-1.25) == "-$1.3"


def synthetic(changes):
    data = [{"record_date": "2000-12-31", "tot_pub_debt_out_amt": "100000000000000"}]
    level = Decimal(data[0]["tot_pub_debt_out_amt"])
    for year in range(2001, 2027):
        level += Decimal(str(changes.get(year, 1))) * c.TRILLION
        day = "2026-12-30" if year == 2026 else f"{year}-12-31"
        data.append({"record_date": day, "tot_pub_debt_out_amt": str(level)})
    return c.build_rows(data)


@pytest.mark.parametrize("changes", [
    {2001: -0.5, 2002: 0, 2026: 8.7},
    {y: 0 for y in range(2001, 2027)},
    {y: -0.2 for y in range(2001, 2027)},
])
def test_render_negative_zero_and_new_high(tmp_path, changes):
    out = tmp_path / "chart.png"
    c.render(str(out), synthetic(changes))
    with Image.open(out) as im:
        assert im.width >= 2000


def test_refresh_and_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "fetch_treasury", daily)
    result = c.run(str(tmp_path))
    assert result["mode"].startswith("live")
    csv_path, png, thumb = c._paths(str(tmp_path))
    saved = Path(csv_path).read_bytes()
    assert Path(png).is_file() and Path(thumb).is_file()

    def offline():
        raise OSError("offline")

    monkeypatch.setattr(c, "fetch_treasury", offline)
    assert c.run(str(tmp_path))["mode"].startswith("canonical CSV")
    assert Path(csv_path).read_bytes() == saved

    monkeypatch.setattr(c, "fetch_treasury", lambda: daily()[:-1])
    assert c.run(str(tmp_path))["mode"].startswith("canonical CSV")
    assert Path(csv_path).read_bytes() == saved


def test_committed_chart_is_registered():
    key = f"{c.BOOK}/{c.GID}"
    assert (c.BOOK, c.GID) in registry.NATIVE_CHARTS
    cat = json.loads((ROOT / "static/sheets/catalog.json").read_text())
    entry = [t for t in cat["tabs"] if t["book"] == c.BOOK and t["gid"] == c.GID]
    assert len(entry) == 1 and entry[0]["sheetless"] and entry[0]["pin"]
    cadence = json.loads((ROOT / "static/sheets/cadence.json").read_text())
    assert cadence["tabs"][key]["c"] == "updates daily"
    csv_path, png, thumb = c._paths(str(ROOT))
    rows = c.read_rows(csv_path)
    doc = json.loads((ROOT / f"static/sheets/data/bot3/{c.GID}.json").read_text())
    assert doc["categories"] == [c.year_label(r, rows) for r in rows]
    assert doc["series"][0]["data"] == pytest.approx([float(r["change_usd"] / c.TRILLION) for r in rows], abs=0.000001)
    for a, b in zip(rows, rows[1:]):
        assert a["end_debt_usd"] == b["start_debt_usd"]
        assert a["end_date"] == b["start_date"]
    assert Path(png).is_file() and Path(thumb).is_file()
