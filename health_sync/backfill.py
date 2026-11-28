"""Commande separee : recupere tout l'historique d'une source, par morceaux,
et reprend ou elle s'est arretee si elle est interrompue (checkpoint dans
<data_dir>/_state/backfill_<source>.json + status.json)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from .sources import make_source
from .status import Status
from .store import CsvStore


def run_backfill(config, source_name: str, start: date | None = None,
                 end: date | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.now().astimezone()
    store = CsvStore(config.data_dir)
    status = Status(config.status_path)
    src = make_source(source_name, config)

    end = end or now.date()
    state = store.load_state(source_name)
    if start is None:
        nxt = state.get("next_date")
        start = date.fromisoformat(nxt) if nxt else src.default_backfill_start()

    summary = {"source": source_name, "from": start.isoformat(), "to": end.isoformat(),
               "chunks": 0, "rows_updated": 0}
    try:
        cursor = start
        while cursor <= end:
            chunk_end = min(cursor + timedelta(days=config.backfill_chunk_days - 1), end)
            daily_rows = src.fetch_daily(cursor, chunk_end)
            n = store.upsert_daily(source_name, daily_rows)
            summary["rows_updated"] += n
            summary["chunks"] += 1
            cursor = chunk_end + timedelta(days=1)
            state = {"next_date": cursor.isoformat(), "done": cursor > end,
                     "updated_at": datetime.now().astimezone().isoformat()}
            store.save_state(source_name, state)
            status.record_backfill(source_name, cursor.isoformat(), cursor > end)
            status.save()
        # mesures ponctuelles : tout l'historique d'un coup
        meas_rows = src.fetch_measurements(None)
        summary["rows_updated"] += store.upsert_measurements(source_name, meas_rows)
        summary["done"] = True
    except (KeyboardInterrupt, Exception) as e:
        summary["interrupted"] = f"{type(e).__name__}: {e}"
        summary["resume_from"] = cursor.isoformat()
        status.record_backfill(source_name, cursor.isoformat(), False)
        status.save()
        store.save_state(source_name, {"next_date": cursor.isoformat(), "done": False})
        raise
    status.record_backfill(source_name, end.isoformat(), True)
    status.save()
    store.save_state(source_name, {"next_date": (end + timedelta(days=1)).isoformat(), "done": True})
    return summary
