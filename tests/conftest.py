from __future__ import annotations

import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import keyring
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

from health_sync.config import Config
from health_sync.sources.base import BaseSource, TokenRejectedError


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        self.store = {}

    def get_password(self, service, username):
        return self.store.get((service, username))

    def set_password(self, service, username, password):
        self.store[(service, username)] = password

    def delete_password(self, service, username):
        if (service, username) not in self.store:
            raise PasswordDeleteError("not found")
        del self.store[(service, username)]


@pytest.fixture(autouse=True)
def memory_keyring():
    kr = MemoryKeyring()
    keyring.set_keyring(kr)
    return kr


@pytest.fixture
def data_dir(tmp_path):
    d = tmp_path / "health-data"
    d.mkdir()
    return d


@pytest.fixture
def config(tmp_path, data_dir):
    code_dir = Path(__file__).resolve().parent.parent
    return Config(code_dir=code_dir, data_dir=data_dir,
                  retry_attempts=3, retry_delays_seconds=[0, 0, 0],
                  sources={"fake_a": {"enabled": True}, "fake_b": {"enabled": True}})


class FakeSource(BaseSource):
    def __init__(self, config, name, daily_rows=None, meas_rows=None,
                 fail_times=0, token_rejected=False):
        super().__init__(config)
        self.name = name
        self._daily_rows = daily_rows or []
        self._meas_rows = meas_rows or []
        self._fail_times = fail_times
        self._token_rejected = token_rejected
        self.calls = 0

    def fetch_daily(self, start, end):
        self.calls += 1
        if self._token_rejected:
            raise TokenRejectedError("jetons refuses")
        if self._fail_times > 0:
            self._fail_times -= 1
            raise ConnectionError("API indisponible")
        rows = []
        d = start
        while d <= end:
            match = [r for r in self._daily_rows if r["date"] == d.isoformat()]
            rows.append(match[0] if match else {"date": d.isoformat()})
            d += timedelta(days=1)
        return rows

    def fetch_measurements(self, since):
        self.calls += 1
        if self._token_rejected:
            raise TokenRejectedError("jetons refuses")
        if self._fail_times > 0:
            self._fail_times -= 1
            raise ConnectionError("API indisponible")
        return list(self._meas_rows)


def make_daily(n_days=3, base=None):
    base = base or date.today()
    rows = []
    for i in range(n_days):
        d = base - timedelta(days=n_days - 1 - i)
        rows.append({"date": d.isoformat(), "steps": 5000 + i, "resting_hr_bpm": 55})
    return rows


@pytest.fixture
def notifications():
    return []
