"""Passage quotidien : une source en panne ne bloque pas les autres.

- fenetre journaliere : les 3 derniers jours (rattrapage des synchros tardives)
- pesees : depuis la derniere mesure - 7 jours
- 3 essais espaces par source, puis erreur dans status.json + notification
- jetons refuses -> TokenRejectedError : notification, AUCUN nouvel essai,
  on passe a la source suivante (jamais de reconnexion par mot de passe)
- un seul passage reussi par jour (garde dans status.json, --force pour rejouer)
"""
from __future__ import annotations

import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import notify as notify_mod
from .sources import SourceError, TokenRejectedError, make_source
from .sources.manual_import import process_manual_imports
from .status import Status
from .store import CsvStore


def _acquire_run_lock(path: Path):
    if sys.platform == "win32":
        import msvcrt
        fh = open(path, "a+")
        try:
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            fh.close()
            return None, None
        return fh, lambda: (msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1), fh.close())
    import fcntl
    fh = open(path, "a+")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None, None
    return fh, lambda: (fcntl.flock(fh.fileno(), fcntl.LOCK_UN), fh.close())


def run_daily(config, force: bool = False, sleep=time.sleep,
              send_notification=notify_mod.send_notification, now: datetime | None = None) -> dict:
    now = now or datetime.now().astimezone()
    config.data_dir.mkdir(parents=True, exist_ok=True)
    fh, unlock = _acquire_run_lock(config.run_lock_path)
    if fh is None:
        return {"skipped": "locked", "reason": "un autre passage est deja en cours"}
    try:
        status = Status(config.status_path)
        if not force and status.has_success_today(now):
            return {"skipped": "already_done_today",
                    "last_success_at": status.data.get("last_success_at")}
        store = CsvStore(config.data_dir)
        end = now.date()
        start = end - timedelta(days=config.daily_lookback_days - 1)

        summary = {"run_at": now.isoformat(), "window": [start.isoformat(), end.isoformat()],
                   "sources": {}, "manual_import": {}}
        any_success = False
        for name in config.enabled_sources():
            try:
                src = make_source(name, config)
            except SourceError as e:
                status.record_source(name, False, 0, str(e), 1, now)
                summary["sources"][name] = {"status": "error", "error": str(e)}
                send_notification("Health Sync : source inconnue", f"{name}: {e}")
                continue
            last_meas = store.last_measurement_datetime(name)
            since = None
            if last_meas is not None:
                since = last_meas - timedelta(days=config.weighin_lookback_days)
            attempts = 0
            last_err = None
            rows_updated = 0
            ok = False
            for attempt in range(1, config.retry_attempts + 1):
                attempts = attempt
                try:
                    daily_rows = src.fetch_daily(start, end)
                    meas_rows = src.fetch_measurements(since)
                    n = store.upsert_daily(name, daily_rows)
                    n += store.upsert_measurements(name, meas_rows)
                    rows_updated = n
                    ok = True
                    break
                except TokenRejectedError as e:
                    last_err = str(e)
                    break
                except Exception as e:
                    last_err = f"{type(e).__name__}: {e}"
                    if attempt < config.retry_attempts:
                        delay = config.retry_delays_seconds[
                            min(attempt - 1, len(config.retry_delays_seconds) - 1)]
                        sleep(delay)
            if ok:
                status.record_source(name, True, rows_updated, attempts=attempts, now=now)
                summary["sources"][name] = {"status": "ok", "rows_updated": rows_updated,
                                             "attempts": attempts}
                any_success = True
            else:
                status.record_source(name, False, 0, last_err, attempts, now)
                summary["sources"][name] = {"status": "error", "error": last_err,
                                             "attempts": attempts}
                if isinstance(last_err, str) and last_err:
                    pass
                send_notification(
                    f"Health Sync : echec source {name}",
                    f"{attempts} essai(s). {last_err} "
                    f"(reconnexion manuelle peut-etre requise : voir README.md)")

        try:
            summary["manual_import"] = process_manual_imports(config, store)
        except Exception as e:
            summary["manual_import"] = {"error": f"{type(e).__name__}: {e}"}

        status.record_run(any_success, now)
        status.save()
        summary["status_path"] = str(config.status_path)
        return summary
    finally:
        if unlock:
            unlock()
