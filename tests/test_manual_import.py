from health_sync.sources.manual_import import process_manual_imports
from health_sync.store import CsvStore


def test_manual_import_withings_csv(config):
    manual = config.manual_path
    manual.mkdir(parents=True)
    (manual / "withings_export.csv").write_text(
        "date,poids,masse_grasse_pct,fc\n"
        "2026-01-10 08:00:00,80.2,18.5,62\n"
        "2026-01-12 07:30:00,79.9,18.1,60\n",
        encoding="utf-8")
    (manual / "rapport_jour.csv").write_text(
        "date,pas,calories\n2026-01-10,8123,2450\n", encoding="utf-8")
    store = CsvStore(config.data_dir)
    results = process_manual_imports(config, store)
    assert results["withings_export.csv"]["source"] == "withings"
    assert results["withings_export.csv"]["rows_updated"] == 2
    meas = store.read_measurements("withings")
    assert len(meas) == 2
    weights = sorted(float(r["weight_kg"]) for r in meas.values())
    assert weights == [79.9, 80.2]
    daily = store.read_daily("manual")
    assert daily["2026-01-10"]["steps"] == "8123"
    assert daily["2026-01-10"]["total_calories_kcal"] == "2450"
    # fichiers deplaces dans processed/
    processed = manual / "processed"
    assert len(list(processed.iterdir())) == 2
    assert not list(manual.glob("*.csv"))
