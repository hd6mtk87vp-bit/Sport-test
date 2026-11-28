from datetime import datetime

from health_sync.store import CsvStore


def test_upsert_daily_no_duplicates_and_empty_preserved(data_dir):
    store = CsvStore(data_dir)
    n1 = store.upsert_daily("fake", [
        {"date": "2026-01-01", "steps": 100, "resting_hr_bpm": 60},
        {"date": "2026-01-02", "steps": 200},
    ])
    assert n1 == 2
    n2 = store.upsert_daily("fake", [
        {"date": "2026-01-01", "steps": 150, "resting_hr_bpm": ""},
        {"date": "2026-01-03", "steps": 300},
    ])
    assert n2 == 2
    rows = store.read_daily("fake")
    assert set(rows) == {"2026-01-01", "2026-01-02", "2026-01-03"}
    assert rows["2026-01-01"]["steps"] == "150"
    assert rows["2026-01-01"]["resting_hr_bpm"] == "60"  # vide entrant n'ecrase pas
    assert rows["2026-01-02"]["resting_hr_bpm"] == ""     # vide = inexistant, pas 0
    lines = (data_dir / "fake_daily.csv").read_text().strip().splitlines()
    assert lines[0].startswith("date,")
    assert [l.split(",")[0] for l in lines[1:]] == ["2026-01-01", "2026-01-02", "2026-01-03"]


def test_upsert_measurements_keyed_by_id(data_dir):
    store = CsvStore(data_dir)
    store.upsert_measurements("withings", [
        {"id": "42", "timestamp_local": "2026-01-01T08:00:00+01:00",
         "type": "measurement", "weight_kg": 80.5},
        {"id": "43", "timestamp_local": "2026-01-02T08:00:00+01:00",
         "type": "measurement", "weight_kg": 80.1},
    ])
    store.upsert_measurements("withings", [
        {"id": "42", "timestamp_local": "2026-01-01T08:00:00+01:00",
         "type": "measurement", "weight_kg": 80.4},
    ])
    rows = store.read_measurements("withings")
    assert len(rows) == 2
    assert rows["42"]["weight_kg"] == "80.4"


def test_last_measurement_datetime(data_dir):
    store = CsvStore(data_dir)
    assert store.last_measurement_datetime("withings") is None
    store.upsert_measurements("withings", [
        {"id": "1", "timestamp_local": "2026-01-01T08:00:00+01:00", "weight_kg": 80},
        {"id": "2", "timestamp_local": "2026-01-05T09:30:00+01:00", "weight_kg": 79.5},
    ])
    dt = store.last_measurement_datetime("withings")
    assert dt is not None and dt.date().isoformat() == "2026-01-05"
