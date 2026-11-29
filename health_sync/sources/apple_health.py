"""Source Apple Watch : aucune API depuis un ordinateur.

L'app iPhone "Health Auto Export - JSON+CSV" exporte automatiquement Apple
Sante vers iCloud Drive -> Auto Export/<nom de l'automatisation> (chemin impose
par l'app ; `apple_raw_dir` dans config.yaml pointe dessus, scan recursif).
Cette source lit ces exports et les met au meme format que les autres sources
(apple_daily.csv / apple_measurements.csv).

Formats supportes (doc officielle healthyapps.dev, export Version 2) :
- JSON : {"data": {"metrics": [{"name","units","data":[{"date","qty",...}]}],
                   "workouts": [{"name","start","end","activeEnergy","totalEnergy","distance","heartRate",...}]}}
  - sommeil resume : data point {"date","totalSleep","asleep","core","deep","rem",...} en heures
- CSV : un fichier par metrique (nom de fichier = nom de la metrique) avec
  colonnes date/start, qty/value, units, source.
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from .base import BaseSource, SourceError, daterange

# nom de metrique (snake_case, normalise) -> (colonne, mode d'agregation, famille d'unites)
# modes : sum, mean, max ; familles : distance, sleep, energy, hrv, mass, none
METRIC_MAP = {
    "step_count": ("steps", "sum", None),
    "steps": ("steps", "sum", None),
    "distance_walking_running": ("distance_m", "sum", "distance"),
    "distance": ("distance_m", "sum", "distance"),
    "active_energy_burned": ("active_calories_kcal", "sum", "energy"),
    "active_energy": ("active_calories_kcal", "sum", "energy"),
    "basal_energy_burned": ("basal_calories_kcal", "sum", "energy"),
    "basal_energy": ("basal_calories_kcal", "sum", "energy"),
    "resting_heart_rate": ("resting_hr_bpm", "mean", None),
    "heart_rate_variability": ("hrv_ms", "mean", "hrv"),
    "heart_rate_variability_sdnn": ("hrv_ms", "mean", "hrv"),
    "hrv": ("hrv_ms", "mean", "hrv"),
    "heart_rate": ("avg_hr_bpm", "mean", None),
    "flights_climbed": ("floors_climbed", "sum", None),
    "dietary_water": ("hydration_ml", "sum", None),
    "water": ("hydration_ml", "sum", None),
    "weight": ("weight_kg", "last", "mass"),
    "sleep_analysis": ("sleep_duration_min", "sleep", "sleep"),
}

DATE_KEYS = ("date", "Date", "startDate", "start_date", "start", "created", "timestamp")
VALUE_KEYS = ("qty", "value", "amount")

# mode d'agregation par COLONNE de sortie (les buckets sont indexes par colonne)
COLUMN_MODE = {
    "steps": "sum", "distance_m": "sum", "active_calories_kcal": "sum",
    "basal_calories_kcal": "sum", "total_calories_kcal": "sum",
    "resting_hr_bpm": "mean", "hrv_ms": "mean", "avg_hr_bpm": "mean", "max_hr_bpm": "max",
    "sleep_duration_min": "sum", "deep_sleep_min": "sum", "light_sleep_min": "sum",
    "rem_sleep_min": "sum", "floors_climbed": "sum", "hydration_ml": "sum",
    "activities_count": "sum", "activities_duration_min": "sum",
    "stress_avg": "mean", "intensity_minutes": "sum", "weight_kg": "last",
}


def _norm(s) -> str:
    return "".join(c if c.isalnum() else "_" for c in str(s).lower()).strip("_")


def _local_date(ts) -> str | None:
    if ts is None:
        return None
    s = str(ts).strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = None
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S %z", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(s, fmt)
                break
            except ValueError:
                continue
    if dt is None:
        return None
    if dt.tzinfo is None:
        # pas de fuseau ecrit : on considere que c'est l'heure locale de la machine
        dt = dt.astimezone()
        return dt.date().isoformat()
    # fuseau ecrit (ex. "+0100" de l'iPhone) : on garde la date telle qu'ecrite,
    # c'est le jour local de l'appareil qui a enregistre la donnee
    return dt.date().isoformat()


def _convert(value: float, family: str | None, units: str | None) -> float:
    u = (units or "").strip().lower()
    if family == "distance":
        if u in ("km", "kilometer", "kilometers"):
            return value * 1000
        if u in ("mi", "mile", "miles"):
            return value * 1609.344
        if u in ("ft", "feet"):
            return value * 0.3048
        return value  # m
    if family == "sleep":
        if u in ("hr", "hour", "hours", "h"):
            return value * 60
        if u in ("s", "sec", "seconds"):
            return value / 60
        return value  # min
    if family == "energy":
        if u in ("kj", "kilojoule", "kilojoules"):
            return value / 4.184
        return value  # kcal
    if family == "hrv":
        if u in ("s", "sec", "seconds"):
            return value * 1000
        return value  # ms
    if family == "mass":
        if u in ("lb", "lbs", "pound", "pounds"):
            return value * 0.453592
        return value  # kg
    return value


class AppleHealthSource(BaseSource):
    name = "apple_health"

    def _raw_files(self) -> list[Path]:
        configured = self.config.apple_raw_path
        # candidats : le chemin configure, puis les variantes connues du dossier de sortie
        # de l'app ("Automations" selon la langue de l'iPhone, "Auto Export" en anglais)
        candidates = [configured]
        parent = configured.parent
        for name in ("Automations", "Auto Export"):
            candidates.append(parent / name)
            candidates.append(parent / "Auto Export" / name)
        seen, roots = set(), []
        for c in candidates:
            if c not in seen:
                seen.add(c)
                roots.append(c)
        files = []
        for root in roots:
            if root.exists():
                files = sorted(p for p in list(root.rglob("*.json")) + list(root.rglob("*.csv"))
                               if not p.name.startswith("."))
                if files:
                    self._raw_root_used = root
                    return files
        self._raw_root_used = None
        raise SourceError(
            "aucun export trouve — cherches dans : " + ", ".join(str(r) for r in roots) +
            ". Verifie que l'app Health Auto Export exporte bien vers iCloud Drive "
            "(dossier Automations ou Auto Export) — faire un Manual Upload dans l'app pour tester.")

    def fetch_daily(self, start: date, end: date) -> list[dict]:
        # buckets[date][col] = liste de valeurs deja converties
        buckets: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
        self._measurements: list[dict] = []
        for f in self._raw_files():
            if f.suffix.lower() == ".json":
                self._parse_json(f, buckets)
            else:
                self._parse_csv(f, buckets)
        rows = []
        for d in daterange(start, end):
            key = d.isoformat()
            row: dict = {"date": key}
            day = buckets.get(key, {})
            for col, values in day.items():
                mode = COLUMN_MODE.get(col, "sum")
                nums = [float(v) for v in values if v not in (None, "")]
                if not nums:
                    continue
                if mode == "sum":
                    row[col] = round(sum(nums), 2)
                elif mode == "mean":
                    row[col] = round(sum(nums) / len(nums), 2)
                elif mode == "max":
                    row[col] = round(max(nums), 2)
                elif mode == "last":
                    row[col] = round(nums[-1], 2)
            if "total_calories_kcal" not in row and "active_calories_kcal" in row and "basal_calories_kcal" in row:
                row["total_calories_kcal"] = round(row["active_calories_kcal"] + row["basal_calories_kcal"], 2)
            rows.append(row)
        return rows

    def fetch_measurements(self, since: datetime | None) -> list[dict]:
        if not hasattr(self, "_measurements"):
            self._measurements = []
            try:
                self.fetch_daily(since.date() if since else date(2015, 1, 1),
                                 datetime.now().astimezone().date())
            except SourceError:
                raise
        out = []
        for m in self._measurements:
            if since is None or m["timestamp_local"] >= since.isoformat():
                out.append(m)
        return out

    # ---------- JSON ----------

    def _parse_json(self, path: Path, buckets) -> None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return
        if not isinstance(data, dict):
            return
        root = data.get("data", data)
        if not isinstance(root, dict):
            return
        metrics = root.get("metrics")
        if isinstance(metrics, list):
            for m in metrics:
                self._add_metric(m, buckets)
        workouts = root.get("workouts")
        if isinstance(workouts, list):
            for w in workouts:
                self._add_workout(w, buckets)

    def _add_metric(self, m: dict, buckets) -> None:
        if not isinstance(m, dict):
            return
        name = m.get("name") or m.get("metric") or m.get("type")
        units = m.get("units") or m.get("unit")
        points = m.get("data") or m.get("dataPoints") or m.get("values") or []
        if not isinstance(points, list):
            return
        mapped = METRIC_MAP.get(_norm(name)) if name else None
        fam = mapped[2] if mapped else None
        for p in points:
            if not isinstance(p, dict):
                continue
            d = _local_date(p.get("date") or p.get("startDate") or p.get("start"))
            if not d:
                continue
            if _norm(name) == "sleep_analysis" and ("asleep" in p or "totalSleep" in p):
                asleep = p.get("asleep", p.get("totalSleep"))
                if asleep is not None:
                    buckets[d]["sleep_duration_min"].append(_convert(float(asleep), "sleep", units))
                for src, dst in (("deep", "deep_sleep_min"), ("rem", "rem_sleep_min"), ("core", "light_sleep_min")):
                    if p.get(src) is not None:
                        buckets[d][dst].append(_convert(float(p[src]), "sleep", units))
                continue
            mode = mapped[1] if mapped else "sum"
            if mode == "sum":
                keys = ("totalSleep", "total", "sum", "qty", "value", "amount")
            elif mode == "max":
                keys = ("max", "qty", "value", "amount")
            else:
                keys = ("avg", "average", "asleep", "qty", "value", "amount")
            v = next((p[k] for k in keys if p.get(k) is not None), None)
            if v is None:
                continue
            try:
                fv = float(v)
            except (TypeError, ValueError):
                continue
            col = mapped[0] if mapped else None
            if col == "weight_kg":
                self._measurements.append({
                    "id": f"apple-{d}-{p.get('date') or p.get('startDate') or ''}",
                    "timestamp_local": f"{d}T12:00:00" + datetime.now().astimezone().strftime("%z"),
                    "type": "weight",
                    "weight_kg": round(_convert(fv, fam, units), 3),
                })
            elif col:
                buckets[d][col].append(_convert(fv, fam, units))

    def _add_workout(self, w: dict, buckets) -> None:
        if not isinstance(w, dict):
            return
        d = _local_date(w.get("start") or w.get("startDate") or w.get("date"))
        if not d:
            return
        dur_min = None
        start_s, end_s = w.get("start") or w.get("startDate"), w.get("end") or w.get("endDate")
        sd, ed = _local_date(start_s), None
        try:
            t0 = datetime.fromisoformat(str(start_s).replace("Z", "+00:00"))
            t1 = datetime.fromisoformat(str(end_s).replace("Z", "+00:00")) if end_s else None
            if t1 and t1 > t0:
                dur_min = (t1 - t0).total_seconds() / 60
        except (ValueError, TypeError):
            dur_min = None
        if dur_min is None and w.get("duration") is not None:
            try:
                dur_min = float(w["duration"]) / 60  # suppose secondes
            except (TypeError, ValueError):
                dur_min = None
        buckets[d].setdefault("activities_count", []).append(1)
        if dur_min:
            buckets[d].setdefault("activities_duration_min", []).append(dur_min)
        ae = w.get("activeEnergy") or {}
        # totalEnergy du workout ignore : le total du jour = basal + actif (evite le double compte)
        if isinstance(ae, dict) and ae.get("qty") is not None:
            buckets[d].setdefault("active_calories_kcal", []).append(_convert(float(ae["qty"]), "energy", ae.get("units")))
        dist = w.get("distance")
        if isinstance(dist, dict) and dist.get("qty") is not None:
            buckets[d].setdefault("distance_m", []).append(_convert(float(dist["qty"]), "distance", dist.get("units")))
        hr = w.get("heartRate") or {}
        if isinstance(hr, dict):
            avg = hr.get("avg") or hr.get("average")
            mx = hr.get("max")
            if isinstance(avg, dict) and avg.get("qty") is not None:
                buckets[d].setdefault("avg_hr_bpm", []).append(float(avg["qty"]))
            elif isinstance(avg, (int, float)):
                buckets[d].setdefault("avg_hr_bpm", []).append(float(avg))
            if isinstance(mx, dict) and mx.get("qty") is not None:
                buckets[d].setdefault("max_hr_bpm", []).append(float(mx["qty"]))
            elif isinstance(mx, (int, float)):
                buckets[d].setdefault("max_hr_bpm", []).append(float(mx))

    # ---------- CSV ----------

    def _parse_csv(self, path: Path, buckets) -> None:
        try:
            with open(path, newline="", encoding="utf-8-sig") as fh:
                reader = csv.DictReader(fh)
                fields = [f for f in (reader.fieldnames or []) if f]
                if not fields:
                    return
                lower = {c.lower(): c for c in fields}
                date_col = next((lower[k] for k in ("date", "startdate", "start_date", "start", "created", "timestamp") if k in lower), None)
                if not date_col:
                    return
                value_cols = [lower[k] for k in ("qty", "value", "amount", "total", "sum", "avg", "average", "max") if k in lower]
                units_col = next((lower[k] for k in ("units", "unit") if k in lower), None)
                metric_col = next((lower[k] for k in ("metric", "name", "type") if k in lower), None)
                file_metric = path.stem
                for row in reader:
                    d = _local_date(row.get(date_col))
                    if not d:
                        continue
                    units = row.get(units_col) if units_col else None
                    metric = row.get(metric_col) if metric_col else None
                    if metric and value_cols:
                        mapped = METRIC_MAP.get(_norm(metric))
                        mode = mapped[1] if mapped else "sum"
                        keys = ("total", "sum", "qty", "value", "amount") if mode == "sum" else (
                            ("max", "qty", "value", "amount") if mode == "max" else ("avg", "average", "qty", "value", "amount"))
                        v = next((row[k] for k in keys if k in lower and row.get(lower[k]) not in (None, "")), None)
                        if v is not None:
                            self._add_point(buckets, d, metric, v, units)
                    elif value_cols:
                        for vc in value_cols:
                            v = row.get(vc)
                            if v not in (None, ""):
                                self._add_point(buckets, d, file_metric, v, units)
                                break
                    else:
                        # CSV large (plusieurs metriques en colonnes)
                        for c in fields:
                            if c in (date_col, units_col, metric_col) or c.lower() in ("source",):
                                continue
                            v = row.get(c)
                            if v not in (None, ""):
                                self._add_point(buckets, d, c, v, row.get(units_col) if units_col else None)
        except (OSError, csv.Error):
            return

    def _add_point(self, buckets, d: str, metric: str, raw_value, units) -> None:
        mapped = METRIC_MAP.get(_norm(metric))
        if not mapped:
            return
        col, _mode, fam = mapped
        try:
            fv = float(raw_value)
        except (TypeError, ValueError):
            return
        if col == "weight_kg":
            self._measurements.append({
                "id": f"apple-{d}-{metric}",
                "timestamp_local": f"{d}T12:00:00" + datetime.now().astimezone().strftime("%z"),
                "type": "weight",
                "weight_kg": round(_convert(fv, fam, units), 3),
            })
        else:
            buckets[d].setdefault(col, []).append(_convert(fv, fam, units))
