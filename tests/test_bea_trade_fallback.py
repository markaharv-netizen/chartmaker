import csv
from pathlib import Path

from native_charts import wave2_batch4 as w


def test_bea_failure_preserves_latest_saved_data(tmp_path, monkeypatch):
    repo = str(tmp_path)
    gid = 1802341250
    data = Path(repo) / "data" / "charts" / "bot3"
    data.mkdir(parents=True)
    image = Path(repo) / "static" / "sheets" / "full" / "bot3" / f"{gid}.png"
    image.parent.mkdir(parents=True)
    (data / f"{gid}_history.csv").write_text(
        "year,balance_musd,balance_busd\n2022,-944762,-944.762\n2023,-784890,-784.89\n"
    )
    expected = {2022: -902886.0, 2023: -749593.0, 2024: -885471.0}
    (data / f"{gid}.csv").write_text(
        "year,balance_musd,balance_busd\n2022,-902886,-902.886\n"
        "2023,-749593,-749.593\n2024,-885471,-885.471\n"
    )

    def fail(cache):
        raise RuntimeError("unavailable")

    monkeypatch.setattr(w, "_bea_annual_balance", fail)
    monkeypatch.setattr(w, "_thumb", lambda *args: None)
    monkeypatch.setattr(w, "_update_json", lambda *args, **kwargs: None)

    result = w.run_bot3_1802341250(repo, {})
    with open(data / f"{gid}.csv", newline="") as f:
        actual = {int(r["year"]): float(r["balance_musd"]) for r in csv.DictReader(f)}
    assert actual == expected
    assert result["mode"] == "saved CSV fallback (BEA unavailable)"

    monkeypatch.setattr(w, "_bea_annual_balance", lambda cache: ({2024: -880000.0}, "live.xlsx"))
    result = w.run_bot3_1802341250(repo, {})
    with open(data / f"{gid}.csv", newline="") as f:
        actual = {int(r["year"]): float(r["balance_musd"]) for r in csv.DictReader(f)}
    assert actual[2024] == -880000.0
    assert result["mode"].endswith("live BEA FT-900 time series (live.xlsx)")
