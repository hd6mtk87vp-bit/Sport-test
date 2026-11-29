"""Import manuel : si une API tombe, on depose l'export du fabricant dans
<data_dir>/manual_import/ et le passage suivant l'integre, puis deplace le
fichier dans manual_import/processed/.
"""
from __future__ import annotations

import csv
import shutil
from datetime import datetime
from pathlib import Path

from ..store import CsvStore
from .apple_health import _local_date

DAILY_ALIASES = {
    "date": "date", "jour": "date", "day": "date",
    "pas": "steps", "steps": "steps",
    "distance": "distance_m", "distance_m": "distance_m",
    "calories_actives": "active_calories_kcal", "active_calories": "active_calories_kcal",
    "active_calories_kcal": "active_calories_kcal",
    "calories": "total_calories_kcal", "total_calories_kcal": "total_calories_kcal",
    "fc_repos": "resting_hr_bpm", "resting_hr": "resting_hr_bpm", "resting_heart_rate": "resting_hr_bpm",
    "vfc": "hrv_ms", "hrv": "hrv_ms", "hrv_ms": "hrv_ms",
    "fc_moy": "avg_hr_bpm", "avg_hr": "avg_hr_bpm",
    "fc_max": "max_hr_bpm", "max_hr": "max_hr_bpm",
    "sommeil": "sleep_duration_min", "sleep": "sleep_duration_min", "sleep_duration_min": "sleep_duration_min",
    "sommeil_profond": "deep_sleep_min", "deep_sleep_min": "deep_sleep_min",
    "sommeil_legere": "light_sleep_min", "light_sleep_min": "light_sleep_min",
    "sommeil_paradoxal": "rem_sleep_min", "rem_sleep_min": "rem_sleep_min",
    "stress": "stress_avg", "stress_avg": "stress_avg",
    "intensite": "intensity_minutes", "intensity_minutes": "intensity_minutes",
    "activites": "activities_count", "activities_count": "activities_count",
    "duree_activites": "activities_duration_min", "activities_duration_min": "activities_duration_min",
    "etages": "floors_climbed", "floors_climbed": "floors_climbed",
    "eau": "hydration_ml", "hydration_ml": "hydration_ml",
}

MEAS_ALIASES = {
    "id": "id", "grpid": "id", "measure_id": "id", "identifiant": "id",
    "date": "timestamp_local", "timestamp": "timestamp_local", "heure": "timestamp_local",
    "poids": "weight_kg", "weight": "weight_kg", "weight_kg": "weight_kg",
    "masse_grasse_pct": "fat_percent", "fat_percent": "fat_percent", "fat_ratio": "fat_percent",
    "masse_grasse": "fat_mass_kg", "fat_mass_kg": "fat_mass_kg",
    "masse_musculaire": "muscle_mass_kg", "muscle_mass_kg": "muscle_mass_kg",
    "masse_osseuse": "bone_mass_kg", "bone_mass_kg": "bone_mass_kg",
    "eau_pct": "water_percent", "water_percent": "water_percent",
    "imc": "bmi", "bmi": "bmi",
    "taille": "height_m", "height_m": "height_m",
    "fc": "heart_rate_bpm", "heart_rate": "heart_rate_bpm", "heart_rate_bpm": "heart_rate_bpm",
    "sys": "systolic_bp_mmhg", "systolic": "systolic_bp_mmhg",
    "dia": "diastolic_bp_mmhg", "diastolic": "diastolic_bp_mmhg",
    "spo2": "spo2_percent", "spo2_percent": "spo2_percent",
}


def _infer_source(filename: str) -> str:
    n = filename.lower()
    for key in ("garmin", "withings", "apple", "oura", "whoop", "fitbit", "polar"):
        if key in n:
            return "apple_health" if key == "apple" else key
    return "manual"


def process_manual_imports(config, store: CsvStore) -> dict:
    manual_dir = config.manual_path
    if not manual_dir.exists():
        return {}
    processed = manual_dir / "processed"
    processed.mkdir(parents=True, exist_ok=True)
    results: dict = {}
    for f in sorted(p for p in manual_dir.iterdir() if p.is_file() and not p.name.startswith(".")):
        if f.suffix.lower() not in (".csv",):
            continue
        source = _infer_source(f.name)
        daily_rows: list[dict] = []
        meas_rows: list[dict] = []
        try:
            with open(f, newline="", encoding="utf-8-sig") as fh:
                reader = csv.DictReader(fh)
                fields = reader.fieldnames or []
                daily_map = {}
                meas_map = {}
                date_col = None
                for c in fields:
                    cl = c.strip().lower()
                    if cl in DAILY_ALIASES:
                        daily_map[c] = DAILY_ALIASES[cl]
                        if cl in ("date", "jour", "day"):
                            date_col = c
                    if cl in MEAS_ALIASES:
                        meas_map[c] = MEAS_ALIASES[cl]
                for i, row in enumerate(reader):
                    d = _local_date(row.get(date_col)) if date_col else None
                    meas = {}
                    for c, col in meas_map.items():
                        v = (row.get(c) or "").strip()
                        if v:
                            meas[col] = v
                    if any(k in meas for k in ("weight_kg", "fat_percent", "heart_rate_bpm", "systolic_bp_mmhg")):
                        meas.setdefault("id", f"manual-{source}-{d or i}-{i}")
                        if d:
                            meas["timestamp_local"] = f"{d}T12:00:00" + datetime.now().astimezone().strftime("%z")
                        meas.setdefault("type", "manual_import")
                        meas_rows.append(meas)
                    elif d:
                        dr = {"date": d}
                        for c, col in daily_map.items():
                            if col == "date":
                                continue
                            v = (row.get(c) or "").strip()
                            if v:
                                try:
                                    dr[col] = float(v)
                                except ValueError:
                                    dr[col] = v
                        daily_rows.append(dr)
        except (OSError, csv.Error) as e:
            results[f.name] = f"erreur lecture: {e}"
            continue
        n = 0
        if daily_rows:
            n += store.upsert_daily(source, daily_rows)
        if meas_rows:
            n += store.upsert_measurements(source, meas_rows)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.move(str(f), str(processed / f"{stamp}_{f.name}"))
        results[f.name] = {"source": source, "rows_updated": n}
    return results
