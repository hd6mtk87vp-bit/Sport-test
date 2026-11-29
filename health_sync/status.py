"""status.json : premier fichier lu par une IA pour savoir si les donnees sont fraiches."""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

DEFAULT = {
    "last_run_at": None,
    "last_run_status": None,
    "last_success_at": None,
    "sources": {},
    "backfill": {},
}


class Status:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data = self._load()

    def _load(self) -> dict:
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    merged = dict(DEFAULT)
                    merged.update(data)
                    return merged
            except ValueError:
                pass
        return dict(DEFAULT)

    def save(self) -> None:
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, ensure_ascii=False, indent=2, sort_keys=True)
        os.replace(tmp, self.path)

    def has_success_today(self, now: datetime | None = None) -> bool:
        now = now or datetime.now().astimezone()
        last = self.data.get("last_success_at")
        if not last:
            return False
        try:
            dt = datetime.fromisoformat(last)
        except ValueError:
            return False
        if dt.tzinfo is None:
            dt = dt.astimezone()
        return dt.date() == now.date()

    def source_state(self, name: str) -> dict:
        return self.data["sources"].setdefault(name, {})

    def record_source(self, name: str, ok: bool, rows_updated: int = 0,
                      error: str | None = None, attempts: int = 0,
                      now: datetime | None = None) -> None:
        now = now or datetime.now().astimezone()
        st = self.source_state(name)
        st["status"] = "ok" if ok else "error"
        st["last_run_at"] = now.isoformat()
        st["rows_updated"] = rows_updated
        st["attempts"] = attempts
        if ok:
            st["last_success_at"] = now.isoformat()
            st.pop("last_error", None)
            st.pop("last_error_at", None)
        else:
            st["last_error"] = error or "erreur inconnue"
            st["last_error_at"] = now.isoformat()

    def record_run(self, any_success: bool, now: datetime | None = None) -> None:
        now = now or datetime.now().astimezone()
        self.data["last_run_at"] = now.isoformat()
        statuses = [s.get("status") for s in self.data["sources"].values()]
        self.data["last_run_status"] = "ok" if statuses and all(s == "ok" for s in statuses) else (
            "partial" if any(s == "ok" for s in statuses) else "error")
        if any_success:
            self.data["last_success_at"] = now.isoformat()

    def record_backfill(self, source: str, next_date: str, done: bool) -> None:
        self.data["backfill"][source] = {
            "next_date": next_date,
            "done": done,
            "updated_at": datetime.now().astimezone().isoformat(),
        }
