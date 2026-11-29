from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

DEFAULT_CONFIG_NAME = "config.yaml"


@dataclass
class Config:
    code_dir: Path
    data_dir: Path
    run_hour: int = 8
    run_minute: int = 0
    retry_attempts: int = 3
    retry_delays_seconds: list = field(default_factory=lambda: [60, 300])
    daily_lookback_days: int = 3
    weighin_lookback_days: int = 7
    backfill_chunk_days: int = 30
    sources: dict = field(default_factory=dict)
    apple_raw_dir: str = "apple_health_raw"
    manual_dir: str = "manual_import"
    google_sheet: dict | None = None
    profile: str = ""
    goals: str = ""

    @property
    def status_path(self) -> Path:
        return self.data_dir / "status.json"

    @property
    def run_lock_path(self) -> Path:
        return self.data_dir / ".run.lock"

    @property
    def apple_raw_path(self) -> Path:
        p = Path(self.apple_raw_dir).expanduser()
        return p if p.is_absolute() else self.data_dir / p

    @property
    def manual_path(self) -> Path:
        return self.data_dir / self.manual_dir

    def daily_csv(self, source: str) -> Path:
        return self.data_dir / f"{source}_daily.csv"

    def measurements_csv(self, source: str) -> Path:
        return self.data_dir / f"{source}_measurements.csv"

    def enabled_sources(self) -> list[str]:
        return [
            name
            for name, sc in self.sources.items()
            if isinstance(sc, dict) and sc.get("enabled", False)
        ]


def default_config_path() -> Path:
    env = os.environ.get("HEALTH_SYNC_CONFIG")
    if env:
        return Path(env).expanduser()
    return Path(__file__).resolve().parent.parent / DEFAULT_CONFIG_NAME


def load_config(path: str | os.PathLike | None = None) -> Config:
    path = Path(path) if path else default_config_path()
    raw = {}
    if path.exists():
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    code_dir = Path(raw.get("code_dir", Path(__file__).resolve().parent.parent)).expanduser()
    if not raw.get("data_dir"):
        raise ValueError(f"config {path}: 'data_dir' est obligatoire (dossier synchronise des donnees)")
    data_dir = Path(raw["data_dir"]).expanduser()
    cfg = Config(code_dir=code_dir, data_dir=data_dir)
    for key in ("run_hour", "run_minute", "retry_attempts", "daily_lookback_days",
                "weighin_lookback_days", "backfill_chunk_days"):
        if key in raw:
            setattr(cfg, key, int(raw[key]))
    if "retry_delays_seconds" in raw:
        cfg.retry_delays_seconds = [float(x) for x in raw["retry_delays_seconds"]]
    cfg.sources = dict(raw.get("sources") or {})
    if "apple_raw_dir" in raw:
        cfg.apple_raw_dir = str(Path(raw["apple_raw_dir"]).expanduser())
    if "manual_dir" in raw:
        cfg.manual_dir = str(Path(raw["manual_dir"]).expanduser())
    cfg.google_sheet = raw.get("google_sheet")
    cfg.profile = str(raw.get("profile", ""))
    cfg.goals = str(raw.get("goals", ""))
    return cfg
