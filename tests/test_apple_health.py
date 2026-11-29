import json
from datetime import date

import pytest

from health_sync.sources.apple_health import AppleHealthSource
from health_sync.sources.base import SourceError


def _write_json_export(config):
    raw = config.apple_raw_path
    raw.mkdir(parents=True, exist_ok=True)
    (raw / "quotidien-metriques" / "export.json").parent.mkdir(parents=True, exist_ok=True)
    (raw / "quotidien-metriques" / "export.json").write_text(json.dumps({
        "data": {
            "metrics": [
                {"name": "step_count", "units": "count", "data": [
                    {"date": "2026-01-10 08:00:00 +0100", "qty": 3000},
                    {"date": "2026-01-10 21:00:00 +0100", "qty": 4000},
                    {"date": "2026-01-11 09:00:00 +0100", "qty": 7000},
                ]},
                {"name": "resting_heart_rate", "units": "bpm", "data": [
                    {"date": "2026-01-10 06:00:00 +0100", "qty": 58},
                    {"date": "2026-01-10 22:00:00 +0100", "qty": 62},
                ]},
                {"name": "heart_rate_variability", "units": "ms", "data": [
                    {"date": "2026-01-10 07:00:00 +0100", "qty": 45},
                    {"date": "2026-01-10 07:05:00 +0100", "qty": 55},
                ]},
                {"name": "active_energy", "units": "kcal", "data": [
                    {"date": "2026-01-10 12:00:00 +0100", "qty": 300},
                    {"date": "2026-01-10 18:00:00 +0100", "qty": 320},
                ]},
                {"name": "basal_energy", "units": "kcal", "data": [
                    {"date": "2026-01-10 00:00:00 +0100", "qty": 1800},
                ]},
                {"name": "distance", "units": "km", "data": [
                    {"date": "2026-01-10 10:00:00 +0100", "qty": 5.2},
                ]},
                {"name": "sleep_analysis", "units": "hr", "data": [
                    {"date": "2026-01-10", "totalSleep": 8.0, "asleep": 7.5, "core": 3.5,
                     "deep": 1.5, "rem": 2.5, "inBed": 8.2},
                ]},
                {"name": "weight", "units": "kg", "data": [
                    {"date": "2026-01-10 07:30:00 +0100", "qty": 79.4},
                ]},
            ],
            "workouts": [
                {"name": "Rowing", "start": "2026-01-10 18:00:00 +0100", "end": "2026-01-10 18:07:00 +0100",
                 "activeEnergy": {"qty": 95, "units": "kcal"}, "totalEnergy": {"qty": 120, "units": "kcal"},
                 "distance": {"qty": 2.0, "units": "km"},
                 "heartRate": {"avg": {"qty": 150, "units": "bpm"}, "max": {"qty": 172, "units": "bpm"}}},
            ],
        }
    }), encoding="utf-8")


def _write_csv_export(config):
    raw = config.apple_raw_path
    d = raw / "quotidien-workouts"
    d.mkdir(parents=True, exist_ok=True)
    (d / "flights_climbed.csv").write_text(
        "date,qty,units,source\n2026-01-10 09:00:00 +0100,12,count,Apple Watch\n",
        encoding="utf-8")


def test_apple_health_parses_official_json_v2(config):
    _write_json_export(config)
    src = AppleHealthSource(config)
    rows = src.fetch_daily(date(2026, 1, 9), date(2026, 1, 12))
    by_date = {r["date"]: r for r in rows}
    day = by_date["2026-01-10"]
    assert day["steps"] == 7000                      # somme du jour
    assert day["resting_hr_bpm"] == 60               # moyenne
    assert day["hrv_ms"] == 50                       # moyenne
    assert day["active_calories_kcal"] == 715        # 300 + 320 (metriques) + 95 (workout)
    assert day["total_calories_kcal"] == 1800 + 715  # total = basal + actif
    assert day["distance_m"] == round(5200 + 2000, 2)      # km -> m, metrics + workout
    assert day["sleep_duration_min"] == 450          # 7.5 hr -> min
    assert day["deep_sleep_min"] == 90
    assert day["rem_sleep_min"] == 150
    assert day["light_sleep_min"] == 210             # core
    assert day["activities_count"] == 1
    assert day["activities_duration_min"] == 7      # 18:00 -> 18:07
    assert day["avg_hr_bpm"] == 150                  # seule source de FC moyenne: le workout
    assert day["max_hr_bpm"] == 172
    # jour sans donnees : champs absents (vide = inexistant, jamais 0)
    assert by_date["2026-01-12"].get("steps") in (None, "")
    # pesee routee vers measurements
    meas = src.fetch_measurements(None)
    assert any(m["weight_kg"] == 79.4 for m in meas)


def test_apple_health_parses_csv(config):
    _write_csv_export(config)
    src = AppleHealthSource(config)
    rows = src.fetch_daily(date(2026, 1, 10), date(2026, 1, 10))
    assert rows[0]["floors_climbed"] == 12


def test_apple_health_raises_when_no_exports(config):
    config.apple_raw_path.mkdir(parents=True, exist_ok=True)  # dossier vide
    src = AppleHealthSource(config)
    with pytest.raises(SourceError):
        src.fetch_daily(date(2026, 1, 1), date(2026, 1, 2))


def test_apple_health_missing_dir_raises(config):
    src = AppleHealthSource(config)
    with pytest.raises(SourceError):
        src.fetch_daily(date(2026, 1, 1), date(2026, 1, 2))


def test_apple_health_fallback_automations_folder(config, monkeypatch):
    # config pointe sur "Auto Export" (inexistant) mais les fichiers sont dans "Automations"
    import dataclasses
    cfg = dataclasses.replace(config, apple_raw_dir=str(config.data_dir.parent / "Automations"))
    # en pratique apple_raw_dir absolu ecrase data_dir ; on simule via data_dir parent
    raw = config.data_dir.parent / "Automations" / "quotidien-metriques"
    raw.mkdir(parents=True, exist_ok=True)
    (raw / "step_count.csv").write_text(
        "date,qty,units\n2026-01-10 08:00:00 +0100,5000,count\n", encoding="utf-8")
    src = AppleHealthSource(cfg)
    rows = src.fetch_daily(date(2026, 1, 10), date(2026, 1, 10))
    assert rows[0]["steps"] == 5000
    assert src._raw_root_used == config.data_dir.parent / "Automations"


def test_config_expands_tilde_in_apple_raw_dir(tmp_path, monkeypatch):
    import yaml as _yaml
    from health_sync.config import load_config
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(_yaml.safe_dump({
        "data_dir": str(tmp_path / "health-data"),
        "apple_raw_dir": "~/Library/Mobile Documents/com~apple~CloudDocs/Automations",
    }))
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg = load_config(cfg_file)
    assert str(cfg.apple_raw_path) == str(tmp_path / "Library/Mobile Documents/com~apple~CloudDocs/Automations")
    assert "/~/" not in str(cfg.apple_raw_path)  # le ~ initial est developpe (com~apple~CloudDocs contient des ~ legitimes)
