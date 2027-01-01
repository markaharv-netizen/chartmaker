import copy
import hashlib
import datetime as dt
import json
from pathlib import Path

import pytest
from PIL import Image

from native_charts import registry, sector_ttm as c

ROOT = Path(__file__).resolve().parents[1]
NOW = dt.datetime(2027, 1, 1, 12, 0, tzinfo=c.ET)
CUTOFF = dt.date(2026, 12, 31)


def days(end=CUTOFF):
    d = end - dt.timedelta(days=390)
    out = []
    while d <= end:
        if c.is_trading_day(d):
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def synthetic(changes=None, start="2025-12-31", end="2026-12-31", source=c.YAHOO):
    changes = changes or {}
    a = {"date": start, "source": source}
    b = {"date": end, "source": source}
    for t in c.TICKERS:
        a[t] = 100.0
        b[t] = 100.0 + changes.get(t, 5.0)
    return [a, b]


def series(end=CUTOFF):
    ds = days(end)
    return {t: {d: 100.0 + i * (k + 1) / 1000 for i, d in enumerate(ds)}
            for k, t in enumerate(c.TICKERS)}


def test_percent_labels():
    assert c.pct(12.34) == "+12.3%"
    assert c.pct(-1.25) == "-1.3%"
    assert c.pct(0) == "0.0%"
    assert c.pct(-0.001) == "0.0%"
    assert c.pct(0.001) == "0.0%"
    with pytest.raises(ValueError):
        c.pct(float("nan"))


def test_window_and_completed_sessions():
    assert c.latest_completed(NOW) == CUTOFF
    before = dt.datetime(2026, 12, 31, 15, 59, tzinfo=c.ET)
    after = dt.datetime(2026, 12, 31, 16, 30, tzinfo=c.ET)
    assert c.latest_completed(before) == dt.date(2026, 12, 30)
    assert c.latest_completed(after) == CUTOFF
    assert dt.date(2026, 4, 3) in c.holidays(2026)  # Good Friday
    assert c.is_trading_day(dt.date(2021, 12, 31))

    data = series()
    rows = c.build_data(data, c.YAHOO, CUTOFF)
    assert rows[0]["date"] == "2025-12-31"
    assert rows[-1]["date"] == "2026-12-31"

    # Monday Jan 4, 2027 looks back to Friday Jan 2, 2026.
    end = dt.date(2027, 1, 4)
    rows = c.build_data(series(end), c.YAHOO, end)
    assert rows[0]["date"] == "2026-01-02"
    assert c.one_year_before(dt.date(2028, 2, 29)) == dt.date(2027, 2, 28)


def test_intraday_and_future_rows_are_excluded():
    data = series()
    for t in c.TICKERS:
        data[t][dt.date(2027, 1, 4)] = 999.0
    rows = c.build_data(data, c.YAHOO, CUTOFF)
    assert rows[-1]["date"] == "2026-12-31"


def test_dividends_are_reinvested_on_ex_date():
    d = [dt.date(2026, 1, x) for x in (5, 6, 7)]
    prices = {d[0]: 100.0, d[1]: 98.0, d[2]: 99.0}
    out = c.reinvest(prices, {d[0]: 5.0, d[1]: 2.0})
    assert out[d[1]] == pytest.approx(100.0)
    assert out[d[2]] == pytest.approx(99.0 / 98.0 * 100.0)

    split = c.reinvest({d[0]: 100.0, d[1]: 50.0}, {}, {d[1]: 2.0})
    assert split[d[1]] == pytest.approx(100.0)
    with pytest.raises(ValueError):
        c.reinvest({d[0]: 100.0, d[1]: 50.0}, {})


def test_yahoo_requires_adjusted_closes():
    ts = int(dt.datetime(2026, 12, 31, 9, 30, tzinfo=c.ET).timestamp())
    payload = {"chart": {"result": [{
        "meta": {"symbol": "XLK"}, "timestamp": [ts],
        "indicators": {"quote": [{"close": [120.0]}], "adjclose": [{"adjclose": [110.0]}]},
    }]}}
    assert c.parse_yahoo(payload, "XLK") == {CUTOFF: 110.0}
    del payload["chart"]["result"][0]["indicators"]["adjclose"]
    with pytest.raises(KeyError):
        c.parse_yahoo(payload, "XLK")


def test_rejects_missing_or_invalid_data():
    data = series()
    del data["XLE"][dt.date(2026, 6, 1)]
    with pytest.raises(ValueError):
        c.build_data(data, c.YAHOO, CUTOFF)
    data = series()
    data["XLK"][CUTOFF] = None
    with pytest.raises(ValueError):
        c.build_data(data, c.YAHOO, CUTOFF)
    data = series()
    for t in c.TICKERS:
        data[t] = {d: v for d, v in data[t].items() if d >= dt.date(2026, 1, 1)}
    with pytest.raises(ValueError):
        c.build_data(data, c.YAHOO, CUTOFF)


@pytest.mark.parametrize("changes", [
    {"XLK": 250.0, "XLE": -45.0, "XLF": 0.0, "XLV": -0.001, "SPY": -5.0},
    {t: 0.0 for t in c.TICKERS},
    {t: -10.0 - i for i, t in enumerate(c.TICKERS)},
    {t: 1000.0 + i for i, t in enumerate(c.TICKERS)},
])
def test_render_negative_zero_and_new_high(tmp_path, changes):
    rows = synthetic(changes)
    fig = c.build_figure(rows)
    try:
        ax = fig.axes[0]
        ranked = c.returns(rows)
        assert len(ax.patches) == 12
        assert [v for _, v in ranked] == sorted([v for _, v in ranked], reverse=True)
        for patch, (ticker, value) in zip(ax.patches, ranked):
            assert patch.get_width() == pytest.approx(value)
        labels = [t.get_text() for t in ax.texts]
        for ticker, value in ranked:
            assert c.label(ticker) in labels
            assert c.pct(value) in labels
        assert c.check_layout(fig, ax) == []
    finally:
        c.plt.close(fig)
    out = tmp_path / "chart.png"
    c.render(str(out), rows)
    with Image.open(out) as im:
        assert im.width >= 1600


def offline(*args, **kwargs):
    raise OSError("offline")


def test_source_priority_and_stale_source(monkeypatch):
    calls = []

    def source(name, end=CUTOFF):
        def fetch(begin, cutoff):
            calls.append(name)
            return series(end)
        return fetch

    monkeypatch.setattr(c, "fetch_nasdaq", source(c.NASDAQ))
    monkeypatch.setattr(c, "fetch_ssga", source(c.SSGA))
    monkeypatch.setattr(c, "fetch_yahoo", source(c.YAHOO))
    rows, _ = c.fetch_live(NOW)
    assert rows[-1]["source"] == c.NASDAQ and calls == [c.NASDAQ]

    calls.clear()
    monkeypatch.setattr(c, "fetch_nasdaq", offline)
    rows, _ = c.fetch_live(NOW)
    assert rows[-1]["source"] == c.SSGA and calls == [c.SSGA]

    monkeypatch.setattr(c, "fetch_ssga", source(c.SSGA, dt.date(2026, 12, 30)))
    rows, errors = c.fetch_live(NOW)
    assert rows[-1]["source"] == c.YAHOO
    assert rows[-1]["date"] == "2026-12-31"
    assert any("State Street" in e for e in errors)

    monkeypatch.setattr(c, "fetch_yahoo", offline)
    rows, _ = c.fetch_live(NOW)
    assert rows[-1]["source"] == c.SSGA
    monkeypatch.setattr(c, "fetch_ssga", offline)
    with pytest.raises(ValueError):
        c.fetch_live(NOW)


def test_refresh_and_saved_fallback(tmp_path, monkeypatch):
    live = c.build_data(series(), c.YAHOO, CUTOFF)
    monkeypatch.setattr(c, "fetch_live", lambda now=None: (copy.deepcopy(live), []))
    result = c.run(str(tmp_path), now=NOW)
    assert result["mode"].startswith("live Yahoo Finance")
    csv_path, png, thumb = c._paths(str(tmp_path))
    saved = Path(csv_path).read_bytes()
    assert Path(png).is_file() and Path(thumb).is_file()

    monkeypatch.setattr(c, "fetch_live", offline)
    assert c.run(str(tmp_path), now=NOW)["mode"].startswith("canonical CSV")
    assert Path(csv_path).read_bytes() == saved

    older = copy.deepcopy(live[:-1])
    monkeypatch.setattr(c, "fetch_live", lambda now=None: (older, []))
    assert c.run(str(tmp_path), now=NOW)["mode"].startswith("canonical CSV")
    assert Path(csv_path).read_bytes() == saved


def test_committed_chart_is_registered():
    key = f"{c.BOOK}/{c.GID}"
    assert (c.BOOK, c.GID) in registry.NATIVE_CHARTS
    cat = json.loads((ROOT / "static/sheets/catalog.json").read_text())
    entry = [t for t in cat["tabs"] if t["book"] == c.BOOK and t["gid"] == c.GID]
    assert len(entry) == 1 and entry[0]["sheetless"] and entry[0]["pin"]
    cadence = json.loads((ROOT / "static/sheets/cadence.json").read_text())
    assert cadence["tabs"][key]["c"] == "updates daily"
    updated = json.loads((ROOT / "static/sheets/updated.json").read_text())
    assert updated["charts"][f"{key}/1"]["h"] == hashlib.sha1(Path(c._paths(str(ROOT))[1]).read_bytes()).hexdigest()[:12]
    runner = (ROOT / "native_charts/run_all.py").read_text()
    assert "sector_ttm.run_all(REPO)" in runner

    csv_path, png, thumb = c._paths(str(ROOT))
    rows = c.read_rows(csv_path)
    doc = json.loads((ROOT / f"static/sheets/data/bot3/{c.GID}.json").read_text())
    ranked = c.returns(rows)
    assert doc["categories"] == [c.label(t) for t, _ in ranked]
    assert doc["series"][0]["data"] == pytest.approx([v for _, v in ranked], abs=0.000001)
    assert Path(png).is_file() and Path(thumb).is_file()
