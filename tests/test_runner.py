import json
from datetime import date, datetime, timedelta

import pytest

from health_sync.runner import run_daily
from health_sync.status import Status
from health_sync.store import CsvStore
from tests.conftest import FakeSource, make_daily


def _patch_sources(monkeypatch, fakes):
    monkeypatch.setattr("health_sync.runner.make_source",
                        lambda name, config: fakes[name])


def test_daily_success_and_once_per_day(config, monkeypatch, notifications):
    fakes = {
        "fake_a": FakeSource(config, "fake_a", daily_rows=make_daily(3)),
        "fake_b": FakeSource(config, "fake_b", daily_rows=make_daily(3)),
    }
    _patch_sources(monkeypatch, fakes)
    now = datetime.now().astimezone()
    s1 = run_daily(config, send_notification=lambda t, m: notifications.append((t, m)), now=now)
    assert s1["sources"]["fake_a"]["status"] == "ok"
    assert s1["sources"]["fake_b"]["status"] == "ok"
    store = CsvStore(config.data_dir)
    rows = store.read_daily("fake_a")
    assert len(rows) == 3
    status = Status(config.status_path)
    assert status.data["sources"]["fake_a"]["status"] == "ok"
    assert status.data["sources"]["fake_a"]["rows_updated"] == 3
    assert status.has_success_today(now)
    assert not notifications

    s2 = run_daily(config, send_notification=lambda t, m: notifications.append((t, m)), now=now)
    assert s2.get("skipped") == "already_done_today"

    s3 = run_daily(config, force=True, send_notification=lambda t, m: notifications.append((t, m)), now=now)
    assert s3["sources"]["fake_a"]["status"] == "ok"


def test_failing_source_does_not_block_others(config, monkeypatch, notifications):
    fakes = {
        "fake_a": FakeSource(config, "fake_a", fail_times=99),
        "fake_b": FakeSource(config, "fake_b", daily_rows=make_daily(3)),
    }
    _patch_sources(monkeypatch, fakes)
    summary = run_daily(config, send_notification=lambda t, m: notifications.append((t, m)))
    assert summary["sources"]["fake_a"]["status"] == "error"
    assert summary["sources"]["fake_a"]["attempts"] == 3
    assert "ConnectionError" in summary["sources"]["fake_a"]["error"]
    assert summary["sources"]["fake_b"]["status"] == "ok"
    assert len(CsvStore(config.data_dir).read_daily("fake_b")) == 3
    status = json.loads(config.status_path.read_text())
    assert status["sources"]["fake_a"]["status"] == "error"
    assert status["sources"]["fake_a"]["attempts"] == 3
    assert status["sources"]["fake_b"]["status"] == "ok"
    assert status["last_run_status"] == "partial"
    assert any("fake_a" in t for t, _ in notifications)


def test_token_rejected_notifies_and_does_not_retry(config, monkeypatch, notifications):
    fakes = {
        "fake_a": FakeSource(config, "fake_a", token_rejected=True),
        "fake_b": FakeSource(config, "fake_b", daily_rows=make_daily(3)),
    }
    _patch_sources(monkeypatch, fakes)
    summary = run_daily(config, send_notification=lambda t, m: notifications.append((t, m)))
    assert summary["sources"]["fake_a"]["attempts"] == 1  # aucun nouvel essai
    assert summary["sources"]["fake_a"]["status"] == "error"
    assert summary["sources"]["fake_b"]["status"] == "ok"
    assert any("jetons" in m.lower() or "fake_a" in t for t, m in notifications)
    status = json.loads(config.status_path.read_text())
    assert "jetons refuses" in status["sources"]["fake_a"]["last_error"]


def test_retry_then_success(config, monkeypatch, notifications):
    fakes = {
        "fake_a": FakeSource(config, "fake_a", daily_rows=make_daily(3), fail_times=2),
        "fake_b": FakeSource(config, "fake_b", daily_rows=make_daily(3)),
    }
    _patch_sources(monkeypatch, fakes)
    summary = run_daily(config, send_notification=lambda t, m: notifications.append((t, m)))
    assert summary["sources"]["fake_a"]["status"] == "ok"
    assert summary["sources"]["fake_a"]["attempts"] == 3
    assert not notifications


def test_measurements_window_last_minus_7_days(config, monkeypatch, notifications):
    store = CsvStore(config.data_dir)
    store.upsert_measurements("fake_b", [
        {"id": "9", "timestamp_local": (datetime.now().astimezone() - timedelta(days=10)).isoformat(),
         "weight_kg": 80}])
    seen = {}

    class Spy(FakeSource):
        def fetch_measurements(self, since):
            seen["since"] = since
            return super().fetch_measurements(since)

    fakes = {"fake_a": FakeSource(config, "fake_a", daily_rows=make_daily(3)),
             "fake_b": Spy(config, "fake_b", daily_rows=make_daily(3))}
    _patch_sources(monkeypatch, fakes)
    run_daily(config, send_notification=lambda t, m: None)
    assert seen["since"] is not None
    assert (datetime.now().astimezone() - seen["since"]).days >= 16  # ~10 + 7 jours
