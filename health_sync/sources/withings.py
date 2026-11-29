"""Source Withings : API officielle OAuth2.

L'application developpeur gratuite se cree sur https://developer.withings.com
(Developer Dashboard) avec l'URL de retour http://localhost:8765/callback
(adresse locale uniquement). `setup withings` guide la creation et stocke
client_id / client_secret / jetons UNIQUEMENT dans le trousseau systeme.
"""
from __future__ import annotations

import getpass
import json
import threading
import webbrowser
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import requests

from .. import secrets
from .base import BaseSource, TokenRejectedError, daterange, pick

AUTH_URL = "https://account.withings.com/oauth2_user/authorize2"
TOKEN_URL = "https://wbsapi.withings.net/v2/oauth2"
API_BASE = "https://wbsapi.withings.net"
REDIRECT_URI = "http://localhost:8765/callback"
SCOPES = "user.info,user.metrics,user.activity,user.sleepevents"

MEASURE_TYPES = {
    1: "weight_kg", 4: "height_m", 5: None, 6: "fat_percent", 8: "fat_mass_kg",
    9: "diastolic_bp_mmhg", 10: "systolic_bp_mmhg", 11: "heart_rate_bpm",
    12: None, 54: "spo2_percent", 71: None, 73: None, 76: "muscle_mass_kg",
    77: "water_percent", 88: "bone_mass_kg", 91: None,
}


class WithingsSource(BaseSource):
    name = "withings"

    def setup(self) -> None:
        print(
            "1) Va sur https://developer.withings.com -> Developer Dashboard -> cree une app OAuth2 (gratuit).\n"
            f"2) Enregistre cette URL de redirection : {REDIRECT_URI}\n"
            "3) Donne le Client ID et le Client Secret ci-dessous."
        )
        client_id = input("Withings Client ID : ").strip()
        client_secret = getpass.getpass("Withings Client Secret : ")
        secrets.set_secret("withings_client_id", client_id)
        secrets.set_secret("withings_client_secret", client_secret)

        import secrets as pysecrets
        state = pysecrets.token_urlsafe(16)
        params = {
            "response_type": "code",
            "client_id": client_id,
            "scope": SCOPES,
            "redirect_uri": REDIRECT_URI,
            "state": state,
        }
        from urllib.parse import urlencode
        auth_url = f"{AUTH_URL}?{urlencode(params)}"

        code_holder: dict = {}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                q = parse_qs(urlparse(self.path).query)
                if q.get("code") and q.get("state", [None])[0] == state:
                    code_holder["code"] = q["code"][0]
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"Autorisation recue. Tu peux fermer cette fenetre.")
                else:
                    self.send_response(400)
                    self.end_headers()
                    self.wfile.write(b"Etat invalide.")

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 8765), Handler)
        thread = threading.Thread(target=server.handle_request, daemon=True)
        thread.start()
        print("Ouvre ton navigateur pour autoriser l'acces Withings...")
        webbrowser.open(auth_url)
        thread.join(timeout=300)
        server.server_close()
        if "code" not in code_holder:
            raise RuntimeError("pas de code d'autorisation recu (delai depasse ou annulation)")
        tokens = self._exchange_code(client_id, client_secret, code_holder["code"])
        secrets.set_secret("withings_tokens", json.dumps(tokens))
        print("Jetons Withings enregistres dans le trousseau systeme. Connexion initiale OK.")

    def _exchange_code(self, client_id: str, client_secret: str, code: str) -> dict:
        r = requests.post(TOKEN_URL, data={
            "action": "requesttoken",
            "grant_type": "authorization_code",
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "redirect_uri": REDIRECT_URI,
        }, timeout=30)
        r.raise_for_status()
        body = r.json()
        if body.get("status") != 0:
            raise RuntimeError(f"Withings requesttoken: {body}")
        t = body["body"]
        return {
            "access_token": t["access_token"],
            "refresh_token": t["refresh_token"],
            "expires_at": datetime.now().astimezone().timestamp() + int(t.get("expires_in", 10800)),
            "userid": t.get("userid"),
        }

    def _tokens(self) -> dict:
        raw = secrets.get_secret("withings_tokens")
        if not raw:
            raise TokenRejectedError(
                "aucun jeton Withings en cache : lance `python -m health_sync setup withings`")
        tokens = json.loads(raw)
        if tokens.get("expires_at", 0) < datetime.now().astimezone().timestamp() + 60:
            client_id = secrets.get_secret("withings_client_id")
            client_secret = secrets.get_secret("withings_client_secret")
            r = requests.post(TOKEN_URL, data={
                "action": "requesttoken",
                "grant_type": "refresh_token",
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": tokens["refresh_token"],
            }, timeout=30)
            r.raise_for_status()
            body = r.json()
            if body.get("status") != 0:
                raise TokenRejectedError(
                    f"refresh Withings refuse ({body.get('error')}) ; relance `setup withings`")
            t = body["body"]
            tokens = {
                "access_token": t["access_token"],
                "refresh_token": t.get("refresh_token", tokens["refresh_token"]),
                "expires_at": datetime.now().astimezone().timestamp() + int(t.get("expires_in", 10800)),
                "userid": t.get("userid", tokens.get("userid")),
            }
            secrets.set_secret("withings_tokens", json.dumps(tokens))
        return tokens

    def _api(self, path: str, **params) -> dict:
        tokens = self._tokens()
        params["action"] = params.pop("action")
        r = requests.post(f"{API_BASE}{path}", data=params,
                          headers={"Authorization": f"Bearer {tokens['access_token']}"},
                          timeout=60)
        if r.status_code in (401, 403):
            raise TokenRejectedError(
                f"jeton Withings refuse ({r.status_code}) ; relance `python -m health_sync setup withings`")
        r.raise_for_status()
        body = r.json()
        if body.get("status") not in (0, None):
            raise RuntimeError(f"Withings {path} status={body.get('status')} error={body.get('error')}")
        return body.get("body", {})

    def fetch_daily(self, start: date, end: date) -> list[dict]:
        start_epoch = int(datetime.combine(start, datetime.min.time()).astimezone().timestamp())
        end_epoch = int(datetime.combine(end + timedelta(days=1), datetime.min.time()).astimezone().timestamp())
        activities = self._api("/v2/measure", action="getactivity",
                               startdate=start_epoch, enddate=end_epoch) or {}
        act_by_day = {}
        for a in activities.get("activities", []) or []:
            d = str(a.get("date"))[:10]
            if d:
                act_by_day[d] = a
        sleep = self._api("/v2/sleep", action="getsummary",
                          startdate=start_epoch, enddate=end_epoch) or {}
        sleep_by_day = {}
        for s in sleep.get("series", []) or []:
            d = str(s.get("date"))[:10]
            if d:
                sleep_by_day[d] = s

        rows = []
        for d in daterange(start, end):
            cdate = d.isoformat()
            row: dict = {"date": cdate}
            a = act_by_day.get(cdate, {})
            row["steps"] = a.get("steps")
            row["distance_m"] = a.get("distance")
            row["active_calories_kcal"] = a.get("active")
            row["total_calories_kcal"] = a.get("calories")
            row["floors_climbed"] = a.get("elevation")
            im = sum((a.get(k) or 0) for k in ("soft", "moderate", "intense"))) / 60
            if im:
                row["intensity_minutes"] = round(im, 1)
            if a.get("hr_average"):
                row["avg_hr_bpm"] = a.get("hr_average")
            if a.get("hr_max"):
                row["max_hr_bpm"] = a.get("hr_max")
            s = sleep_by_day.get(cdate, {})
            data = s.get("data") or {}
            total = sum((data.get(k) or 0) for k in (
                "light_sleep_duration", "deep_sleep_duration", "rem_sleep_duration"))
            if total:
                row["sleep_duration_min"] = round(total / 60, 1)
            if data.get("deep_sleep_duration"):
                row["deep_sleep_min"] = round(data["deep_sleep_duration"] / 60, 1)
            if data.get("light_sleep_duration"):
                row["light_sleep_min"] = round(data["light_sleep_duration"] / 60, 1)
            if data.get("rem_sleep_duration"):
                row["rem_sleep_min"] = round(data["rem_sleep_duration"] / 60, 1)
            rows.append(row)
        return rows

    def fetch_measurements(self, since: datetime | None) -> list[dict]:
        lastupdate = int(since.astimezone().timestamp()) if since else 0
        body = self._api("/measure", action="getmeas", category=1, lastupdate=lastupdate)
        rows = []
        for grp in body.get("measuregrps", []) or []:
            grpid = grp.get("grpid")
            ts = grp.get("date")
            if grpid is None or ts is None:
                continue
            ts_iso = datetime.fromtimestamp(ts, tz=datetime.now().astimezone().tzinfo).isoformat()
            row: dict = {"id": str(grpid), "timestamp_local": ts_iso,
                         "type": "measurement"}
            for m in grp.get("measures", []) or []:
                col = MEASURE_TYPES.get(m.get("type"))
                if col:
                    row[col] = m.get("value", 0) * (10 ** m.get("unit", 0))
            rows.append(row)
        return rows
