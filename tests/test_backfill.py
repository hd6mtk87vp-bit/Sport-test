from datetime import date, timedelta

import pytest

from health_sync.backfill import run_backfill
from health_sync.store import CsvStore
from tests.conftest import FakeSource


class FlakySource(FakeSource):
    def __init__(self, config, name, fail_on_call=None):
        super().__init__(config, name)
        self.ranges = []
        self.fail_on_call = fail_on_call

    def fetch_daily(self, start, end):
        self.calls += 1
        self.ranges.append((start, end))
        if self.fail_on_call is not None and self.calls == self.fail_on_call:
            raise KeyboardInterrupt("interruption simulee")
        rows = []
        d = start
        while d <= end:
            rows.append({"date": d.isoformat(), "steps": 1000})
            d += timedelta(days=1)
        return rows

    def fetch_measurements(self, since):
        return [{"id": "m1", "timestamp_local": "2020-01-01T08:00:00+01:00", "weight_kg": 75}]


def test_backfill_resumes_after_interruption(config, monkeypatch):
    src = FlakySource(config, "fake_a", fail_on_call=2)
    monkeypatch.setattr("health_sync.backfill.make_source", lambda name, cfg: src)
    config.backfill_chunk_days = 10
    with pytest.raises(KeyboardInterrupt):
        run_backfill(config, "fake_a", start=date(2026, 1, 1), end=date(2026, 1, 31))
    state = CsvStore(config.data_dir).load_state("fake_a")
    assert state["next_date"] == "2026-01-11"  # 1er chunk fait, 2e interrompu

    src2 = FlakySource(config, "fake_a")
    monkeypatch.setattr("health_sync.backfill.make_source", lambda name, cfg: src2)
    summary = run_backfill(config, "fake_a", end=date(2026, 1, 31))  # reprend depuis le checkpoint
    assert summary.get("done") is True
    rows = CsvStore(config.data_dir).read_daily("fake_a")
    assert len(rows) == 31  # 31 jours, sans doublon
    assert src2.ranges[0][0] == date(2026, 1, 11)  # a repris ou c'etait arrete
    meas = CsvStore(config.data_dir).read_measurements("fake_a")
    assert meas["m1"]["weight_kg"] == "75"
