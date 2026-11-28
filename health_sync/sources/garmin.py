"""Source Garmin Connect via la bibliotheque communautaire `garminconnect`.

Pas d'API officielle ouverte aux particuliers. La premiere connexion se fait
en interactif (avec MFA) via `setup garmin` ; seuls les jetons mis en cache
dans le trousseau servent ensuite. Le passage automatique ne tente JAMAIS une
connexion par mot de passe : jetons refuses -> TokenRejectedError.
"""
from __future__ import annotations

import getpass
from datetime import date, datetime, timedelta

from .. import secrets
from .base import BaseSource, TokenRejectedError, daterange, pick


class GarminSource(BaseSource):
    name = "garmin"

    def setup(self) -> None:
        from garminconnect import Garmin

        email = input("Email du compte Garmin Connect : ").strip()
        password = getpass.getpass("Mot de passe Garmin Connect : ")
        client = Garmin(email, password, return_on_mfa=True,
                        prompt_mfa=lambda: input("Code de double authentification : "))
        status, state = client.login()
        if status == "needs_mfa":
            code = input("Code de double authentification (MFA) : ").strip()
            client.resume_login(state, code)
        secrets.set_secret("garmin_email", email)
        secrets.set_secret("garmin_tokens", client.client.dumps())
        print("Jetons Garmin enregistres dans le trousseau systeme. Connexion initiale OK.")

    def _connect(self):
        from garminconnect import Garmin

        email = secrets.get_secret("garmin_email")
        tokens = secrets.get_secret("garmin_tokens")
        if not email or not tokens:
            raise TokenRejectedError(
                "aucun jeton Garmin en cache : lance `python -m health_sync setup garmin`")
        # Aucun mot de passe fourni : si les jetons sont refuses, login() leve
        # une erreur au lieu de retenter un login par mot de passe.
        client = Garmin(email)
        try:
            client.login(tokenstore=tokens)
        except Exception as e:
            raise TokenRejectedError(
                f"jetons Garmin refuses par le serveur ({type(e).__name__}) ; "
                "relance `python -m health_sync setup garmin`") from e
        try:
            secrets.set_secret("garmin_tokens", client.client.dumps())
        except Exception:
            pass
        return client

    def fetch_daily(self, start: date, end: date) -> list[dict]:
        client = self._connect()
        steps_by_day = {}
        for item in client.get_daily_steps(start.isoformat(), end.isoformat()) or []:
            d = pick(item, "calendarDate", "date")
            if d:
                steps_by_day[str(d)[:10]] = pick(item, "steps", "stepCount", default=0)
        cal_by_day = {}
        for item in client.get_calories_daily(start.isoformat(), end.isoformat()) or []:
            d = pick(item, "calendarDate", "date")
            if d:
                cal_by_day[str(d)[:10]] = item
        hr_by_day = {}
        for item in client.get_daily_heart_rate_stats(start.isoformat(), end.isoformat()) or []:
            d = pick(item, "calendarDate", "date")
            if d:
                hr_by_day[str(d)[:10]] = item
        hyd_by_day = {}
        for item in client.get_daily_hydration_stats(start.isoformat(), end.isoformat()) or []:
            d = pick(item, "calendarDate", "date")
            if d:
                hyd_by_day[str(d)[:10]] = pick(item, "value", "hydration", default=0)
        acts = client.get_activities_by_date(start.isoformat(), end.isoformat()) or []

        rows = []
        for d in daterange(start, end):
            cdate = d.isoformat()
            row: dict = {"date": cdate}
            try:
                summary = client.get_user_summary(cdate) or {}
            except Exception:
                summary = {}
            row["steps"] = steps_by_day.get(cdate, pick(summary, "totalSteps", "steps"))
            row["distance_m"] = pick(summary, "totalDistanceMeters", "distance")
            row["active_calories_kcal"] = pick(summary, "activeKilocalories", "activeCalories")
            row["total_calories_kcal"] = pick(summary, "totalKilocalories", "totalCalories")
            cal = cal_by_day.get(cdate, {})
            if not row["active_calories_kcal"]:
                row["active_calories_kcal"] = pick(cal, "activeKilocalories", "activeCalories")
            if not row["total_calories_kcal"]:
                row["total_calories_kcal"] = pick(cal, "totalKilocalories", "calories", "totalCalories")
            row["resting_hr_bpm"] = pick(summary, "restingHeartRate", "lowestRestingHeartRate")
            row["floors_climbed"] = pick(summary, "floorsClimbed", "totalFloorsClimbed")
            row["intensity_minutes"] = pick(summary, "moderateIntensityMinutes", default=0)
            im = pick(summary, "vigorousIntensityMinutes", default=0) or 0
            if row["intensity_minutes"]:
                row["intensity_minutes"] = (row["intensity_minutes"] or 0) + im
            hr = hr_by_day.get(cdate, {})
            if not row["resting_hr_bpm"]:
                row["resting_hr_bpm"] = pick(hr, "restingHeartRate")
            row["max_hr_bpm"] = pick(hr, "maxHeartRate", "maxHeartRateBpm")
            row["avg_hr_bpm"] = pick(hr, "averageHeartRate", "averageHeartRateBpm")
            row["hydration_ml"] = hyd_by_day.get(cdate)
            try:
                sleep = client.get_daily_sleep(cdate) or {}
            except Exception:
                sleep = {}
            secs = pick(sleep, "sleepTimeSeconds", "durationInSeconds")
            if secs:
                row["sleep_duration_min"] = round(secs / 60, 1)
            try:
                sleep_data = client.get_sleep_data(cdate) or {}
            except Exception:
                sleep_data = {}
            levels = pick(sleep_data, "sleepLevels") or {}
            deep = light = rem = 0
            for phase in (levels.values() if isinstance(levels, dict) else []):
                pass
            if isinstance(levels, dict):
                deep = sum(v for k, v in levels.items() if "deep" in str(k).lower())
                light = sum(v for k, v in levels.items() if "light" in str(k).lower() or "core" in str(k).lower())
                rem = sum(v for k, v in levels.items() if "rem" in str(k).lower())
            if deep:
                row["deep_sleep_min"] = round(deep / 60, 1)
            if light:
                row["light_sleep_min"] = round(light / 60, 1)
            if rem:
                row["rem_sleep_min"] = round(rem / 60, 1)
            try:
                hrv = client.get_hrv_data(cdate) or {}
            except Exception:
                hrv = {}
            hrv_summary = pick(hrv, "hrvSummary", "summary") or {}
            row["hrv_ms"] = pick(hrv_summary, "lastNightAvg", "avgHrv", "rmssd", "sdnn")
            try:
                stress = client.get_stress_data(cdate) or {}
            except Exception:
                stress = {}
            row["stress_avg"] = pick(stress, "averageStressLevel", "avgStressLevel")
            day_acts = [a for a in acts if str(pick(a, "startTimeLocal", "startGMT", "beginTimestamp"))[:10] == cdate]
            if day_acts:
                row["activities_count"] = len(day_acts)
                row["activities_duration_min"] = round(
                    sum(pick(a, "duration", "elapsedDuration", default=0) or 0 for a in day_acts) / 60, 1)
            rows.append(row)
        return rows

    def fetch_measurements(self, since: datetime | None) -> list[dict]:
        client = self._connect()
        start = (since.date() - timedelta(days=1)).isoformat() if since else "2000-01-01"
        end = datetime.now().astimezone().date().isoformat()
        rows = []
        try:
            weigh = client.get_weigh_ins(start, end) or {}
        except Exception:
            weigh = {}
        groups = pick(weigh, "weighIns", "measuregrps", "measureGrps", default=[])
        if isinstance(groups, dict):
            groups = groups.get("weighIns", [])
        for g in groups or []:
            ts = pick(g, "date", "timestamp", "samplePK", "calendarDate")
            if ts is None:
                continue
            if isinstance(ts, (int, float)):
                ts_iso = datetime.fromtimestamp(ts, tz=datetime.now().astimezone().tzinfo).isoformat()
            else:
                ts_iso = str(ts)
            rows.append({
                "id": str(pick(g, "samplePK", "id", default=ts)),
                "timestamp_local": ts_iso,
                "type": "weigh_in",
                "weight_kg": pick(g, "weight"),
            })
        try:
            body = client.get_body_composition(start, end) or {}
        except Exception:
            body = {}
        bgroups = pick(body, "measuregrps", "measureGrps", default=[])
        for g in bgroups or []:
            ts = pick(g, "date", "timestamp")
            if ts is None:
                continue
            ts_iso = (datetime.fromtimestamp(ts, tz=datetime.now().astimezone().tzinfo).isoformat()
                      if isinstance(ts, (int, float)) else str(ts))
            rows.append({
                "id": str(pick(g, "samplePK", "id", default=f"body-{ts}")),
                "timestamp_local": ts_iso,
                "type": "body_composition",
                "weight_kg": pick(g, "weight"),
                "fat_percent": pick(g, "fatPercent", "fatRatio"),
                "fat_mass_kg": pick(g, "fatMass"),
                "muscle_mass_kg": pick(g, "muscleMass"),
                "bone_mass_kg": pick(g, "boneMass"),
                "water_percent": pick(g, "waterPercent", "hydration"),
                "bmi": pick(g, "bmi"),
            })
        return rows
