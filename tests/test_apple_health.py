import json
from datetime import date

from health_sync.sources.apple_health import AppleHealthSource


def _write_export(config):
    raw = config.apple_raw_path
    raw.mkdir(parents=True, exist_ok=True)
    (raw / "export.json").write_text(json.dumps({
        "metrics": [
            {"name": "step_count", "units": "count", "data": [
                {"date": "2026-01-10 08:00:00 +0100", "value": 3000},
                {"date": "2026-01-10 21:00:00 +0100", "value": 4000},
                {"date": "2026-01-11 09:00:00 +0100", "value": 7000},
            ]},
            {"name": "resting_heart_rate", "units": "count/min", "data": [
                {"date": "2026-01-10 06:00:00 +0100", "value": 58},
                {"date": "2026-01-10 22:00:00 +0100", "value": 62},
            ]},
            {"name": "sleep_analysis", "units": "s", "data": [
                {"date": "2026-01-10 23:00:00 +0100", "value": 28800},
            ]},
        ]
    }), encoding="utf-8")
    (raw / "heart_rate_variability.csv").write_text(
        "date,value\n2026-01-10 07:00:00 +0100,45\n2026-01-10 07:05:00 +0100,55\n",
        encoding="utf-8")


def test_apple_health_parses_json_and_csv(config):
    _write_export(config)
    src = AppleHealthSource(config)
    rows = src.fetch_daily(date(2026, 1, 9), date(2026, 1, 12))
    by_date = {r["date"]: r for r in rows}
    assert by_date["2026-01-10"]["steps"] == 7000          # somme du jour
    assert by_date["2026-01-10"]["resting_hr_bpm"] == 60     # moyenne du jour
    assert by_date["2026-01-10"]["sleep_duration_min"] == 480  # 28800 s -> min
    assert by_date["2026-01-10"]["hrv_ms"] == 50             # CSV, moyenne
    assert by_date["2026-01-11"]["steps"] == 7000
    assert by_date["2026-01-11"].get("resting_hr_bpm") in (None, "")  # absent = inexistant, pas 0
    assert by_date["2026-01-12"].get("steps") in (None, "")


def test_apple_health_missing_dir_returns_empty(config):
    src = AppleHealthSource(config)
    assert src.fetch_daily(date(2026, 1, 1), date(2026, 1, 2)) == []
