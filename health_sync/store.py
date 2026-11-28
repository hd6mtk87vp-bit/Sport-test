"""Stockage CSV dans le dossier de donnees synchronise.

Un CSV par source pour les donnees quotidiennes (une ligne par date) et un
CSV par source pour les mesures ponctuelles (une ligne par mesure, cle =
identifiant du service). Mise a jour sans doublon. Champ vide = la donnee
n'existe pas a la source : on ne met jamais zero a la place.
"""
from __future__ import annotations

import csv
import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

DAILY_COLUMNS = [
    "date", "steps", "distance_m", "active_calories_kcal", "total_calories_kcal",
    "resting_hr_bpm", "hrv_ms", "avg_hr_bpm", "max_hr_bpm",
    "sleep_duration_min", "deep_sleep_min", "light_sleep_min", "rem_sleep_min",
    "stress_avg", "intensity_minutes", "activities_count", "activities_duration_min",
    "floors_climbed", "hydration_ml",
]

MEASUREMENT_COLUMNS = [
    "id", "timestamp_local", "type", "weight_kg", "fat_percent", "fat_mass_kg",
    "muscle_mass_kg", "bone_mass_kg", "water_percent", "bmi", "height_m",
    "heart_rate_bpm", "systolic_bp_mmhg", "diastolic_bp_mmhg", "spo2_percent",
]


def _lock(path: Path):
    if sys.platform == "win32":
        import msvcrt
        fh = open(path, "a+")
        msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
        return fh, lambda: (msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1), fh.close())
    import fcntl
    fh = open(path, "a+")
    fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
    return fh, lambda: (fcntl.flock(fh.fileno(), fcntl.LOCK_UN), fh.close())


def _is_empty(v) -> bool:
    return v is None or (isinstance(v, str) and v.strip() == "")


def _fmt(v) -> str:
    if _is_empty(v):
        return ""
    if isinstance(v, float):
        if v == int(v):
            return str(int(v))
        return f"{v:g}"
    return str(v)


class CsvStore:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def _read(self, path: Path, columns: list[str], key_col: str) -> dict:
        rows: dict[str, dict] = {}
        if not path.exists():
            return rows
        with open(path, newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                key = (row.get(key_col) or "").strip()
                if key:
                    rows[key] = {c: (row.get(c) or "") for c in columns}
        return rows

    def _write(self, path: Path, columns: list[str], rows: dict, key_col: str) -> None:
        lock_path = path.with_suffix(path.suffix + ".lock")
        fh, unlock = _lock(lock_path)
        try:
            fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
            with os.fdopen(fd, "w", newline="", encoding="utf-8") as out:
                w = csv.DictWriter(out, fieldnames=columns)
                w.writeheader()
                for key in sorted(rows.keys()):
                    w.writerow({c: rows[key].get(c, "") for c in columns})
            os.replace(tmp, path)
        finally:
            unlock()

    def _upsert(self, path: Path, columns: list[str], key_col: str, incoming: list[dict]) -> int:
        existing = self._read(path, columns, key_col)
        changed = 0
        for row in incoming:
            key = _fmt(row.get(key_col))
            if not key:
                continue
            current = existing.get(key, {c: "" for c in columns})
            before = dict(current)
            for col in columns:
                if col == key_col:
                    current[col] = key
                else:
                    v = row.get(col)
                    if not _is_empty(v):
                        current[col] = _fmt(v)
            if current != before:
                changed += 1
            existing[key] = current
        self._write(path, columns, existing, key_col)
        return changed

    def upsert_daily(self, source: str, rows: list[dict]) -> int:
        return self._upsert(self.data_dir / f"{source}_daily.csv", DAILY_COLUMNS, "date", rows)

    def upsert_measurements(self, source: str, rows: list[dict]) -> int:
        return self._upsert(self.data_dir / f"{source}_measurements.csv", MEASUREMENT_COLUMNS, "id", rows)

    def read_daily(self, source: str) -> dict:
        return self._read(self.data_dir / f"{source}_daily.csv", DAILY_COLUMNS, "date")

    def read_measurements(self, source: str) -> dict:
        return self._read(self.data_dir / f"{source}_measurements.csv", MEASUREMENT_COLUMNS, "id")

    def last_measurement_datetime(self, source: str) -> datetime | None:
        rows = self.read_measurements(source)
        best = None
        for r in rows.values():
            ts = (r.get("timestamp_local") or "").strip()
            if not ts:
                continue
            try:
                dt = datetime.fromisoformat(ts)
            except ValueError:
                continue
            if dt.tzinfo is None:
                dt = dt.astimezone()
            if best is None or dt > best:
                best = dt
        return best

    def state_path(self, source: str) -> Path:
        return self.data_dir / "_state" / f"backfill_{source}.json"

    def load_state(self, source: str) -> dict:
        p = self.state_path(source)
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except ValueError:
                return {}
        return {}

    def save_state(self, source: str, state: dict) -> None:
        p = self.state_path(source)
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(p.parent), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
