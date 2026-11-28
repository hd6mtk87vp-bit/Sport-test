"""Source Apple Watch : aucune API depuis un ordinateur.

Une app iPhone exporte automatiquement Apple Sante vers le dossier cloud
(Health Auto Export - JSON+CSV, App Store id 1115567069, exporte en CSV/JSON
vers iCloud Drive / Google Drive / Dropbox, sans compte ni serveur tiers).
Cette source lit les exports poses dans <data_dir>/apple_health_raw/ et les
met au meme format que les autres sources (apple_daily.csv).
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

from .base import BaseSource, daterange

# nom de metrique (normalise) -> (colonne, mode d'agregation par jour)
METRIC_MAP = {
    "step_count": ("steps", "sum"),
    "steps": ("steps", "sum"),
    "distance_walking_running": ("distance_m", "sum"),
    "distance": ("distance_m", "sum"),
    "active_energy_burned": ("active_calories_kcal", "sum"),
    "active_energy": ("active_calories_kcal", "sum"),
    "active_calories": ("active_calories_kcal", "sum"),
    "basal_energy_burned": ("basal_calories_kcal", "sum"),
    "resting_heart_rate": ("resting_hr_bpm", "mean"),
    "heart_rate_variability": ("hrv_ms", "mean"),
    "heart_rate_variability_sdnn": ("hrv_ms", "mean"),
    "hrv": ("hrv_ms", "mean"),
    "heart_rate": ("avg_hr_bpm", "mean"),
    "heart_rate_max": ("max_hr_bpm", "max"),
    "sleep_analysis": ("sleep_duration_min", "sleep_sum"),
    "asleep": ("sleep_duration_min", "sleep_sum"),
    "workout": ("activities_duration_min", "workout"),
    "flights_climbed": ("floors_climbed", "sum"),
    "dietary_water": ("hydration_ml", "sum"),
    "water": ("hydration_ml", "sum"),
}

DATE_KEYS = ("date", "Date", "startDate", "start_date", "created", "timestamp")
VALUE_KEYS = ("value", "qty", "Value", "value_", "amount")
NAME_KEYS = ("name", "metric", "type", "Metric")
DATA_KEYS = ("data", "dataPoints", "values", "points", "samples")


def _norm(s) -> str:
    return "".join(c if c.isalnum() else "_" for c in str(s).lower()).strip("_")


def _local_date(ts) -> str | None:
    if ts is None:
        return None
    s = str(ts).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S %z", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(s, fmt)
                break
            except ValueError:
                continue
        else:
            return None
    if dt.tzinfo is None:
        dt = dt.astimezone()
    else:
        dt = dt.astimezone()
    return dt.date().isoformat()


def _first(d, keys):
    if isinstance(d, dict):
        for k in keys:
            if k in d and d[k] is not None:
                return d[k]
    return None


class AppleHealthSource(BaseSource):
    name = "apple_health"

    def _raw_dir(self) -> Path:
        return self.config.apple_raw_path

    def fetch_daily(self, start: date, end: date) -> list[dict]:
        buckets: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
        raw = self._raw_dir()
        if not raw.exists():
            return []
        # rglob : l'app iPhone peut deposer dans des sous-dossiers (ex. "Health Auto Export/...")
        files = sorted(list(raw.rglob("*.json")) + list(raw.rglob("*.csv")))
        for f in files:
            if f.name.startswith("."):
                continue
            if f.suffix.lower() == ".json":
                self._parse_json(f, buckets)
            else:
                self._parse_csv(f, buckets)
        rows = []
        for d in daterange(start, end):
            key = d.isoformat()
            row: dict = {"date": key}
            day = buckets.get(key, {})
            for metric, values in day.items():
                mapped = METRIC_MAP.get(_norm(metric))
                if not mapped or not values:
                    continue
                col, mode = mapped
                nums = [float(v) for v in values if v not in (None, "")]
                if not nums:
                    continue
                if mode == "sum":
                    row[col] = round(sum(nums), 2)
                elif mode == "mean":
                    row[col] = round(sum(nums) / len(nums), 2)
                elif mode == "max":
                    row[col] = round(max(nums), 2)
                elif mode == "sleep_sum":
                    row[col] = round(sum(nums) / 60, 1)
                elif mode == "workout":
                    row["activities_count"] = row.get("activities_count", 0) + len(nums)
                    row["activities_duration_min"] = round(
                        (row.get("activities_duration_min", 0) or 0) + sum(nums) / 60, 1)
            # total calories = actif + basal quand les deux existent
            if "active_calories_kcal" in row and "basal_calories_kcal" in day:
                basal = [float(v) for v in day["basal_calories_kcal"] if v not in (None, "")]
                if basal:
                    row["total_calories_kcal"] = round(row["active_calories_kcal"] + sum(basal), 2)
            rows.append(row)
        return rows

    def _parse_json(self, path: Path, buckets) -> None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return
        metrics = None
        if isinstance(data, dict):
            metrics = _first(data, ("metrics", "data", "results"))
            if isinstance(metrics, dict):
                metrics = [metrics]
        elif isinstance(data, list):
            metrics = data
        if not isinstance(metrics, list):
            return
        for m in metrics:
            if not isinstance(m, dict):
                continue
            name = _first(m, NAME_KEYS)
            points = _first(m, DATA_KEYS)
            if points is None and all(k in m for k in DATE_KEYS[:1]) :
                points = [m]
            if not isinstance(points, list):
                continue
            for p in points:
                if not isinstance(p, dict):
                    continue
                d = _local_date(_first(p, DATE_KEYS))
                v = _first(p, VALUE_KEYS)
                if d and name and v is not None:
                    buckets[d][str(name)].append(v)

    def _parse_csv(self, path: Path, buckets) -> None:
        try:
            with open(path, newline="", encoding="utf-8") as fh:
                reader = csv.DictReader(fh)
                fields = reader.fieldnames or []
                date_col = next((c for c in fields if c.lower() in ("date", "startdate", "start_date", "created", "timestamp")), None)
                if not date_col:
                    return
                metric_col = next((c for c in fields if c.lower() in ("metric", "type", "name")), None)
                value_col = next((c for c in fields if c.lower() in ("value", "qty", "amount")), None)
                file_metric = path.stem
                for row in reader:
                    d = _local_date(row.get(date_col))
                    if not d:
                        continue
                    if metric_col and value_col and row.get(metric_col) and row.get(value_col) not in (None, ""):
                        buckets[d][row[metric_col]].append(row[value_col])
                    elif value_col and row.get(value_col) not in (None, ""):
                        buckets[d][file_metric].append(row[value_col])
                    else:
                        for c in fields:
                            if c.lower() in ("date", "startdate", "start_date", "created", "timestamp", "source", "unit", "metric", "type", "name"):
                                continue
                            v = row.get(c)
                            if v not in (None, ""):
                                buckets[d][c].append(v)
        except (OSError, csv.Error):
            return
