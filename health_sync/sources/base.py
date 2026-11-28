from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date, datetime


class TokenRejectedError(Exception):
    """Jetons refuses par le service : JAMAIS de reconnexion par mot de passe.

    Le passage automatique le signale (notification + status.json), ne retente
    pas et passe a la source suivante. Insister ferait bloquer le compte.
    """


class SourceError(Exception):
    pass


def pick(d: dict | None, *keys: str, default=None):
    if not isinstance(d, dict):
        return default
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return default


class BaseSource(ABC):
    name: str = "base"

    def __init__(self, config):
        self.config = config

    @abstractmethod
    def fetch_daily(self, start: date, end: date) -> list[dict]:
        """Une ligne par jour (index 'date' = YYYY-MM-DD, heure locale)."""

    def fetch_measurements(self, since: datetime | None) -> list[dict]:
        """Mesures ponctuelles (index 'id' = identifiant du service).

        since=None -> tout l'historique (backfill).
        """
        return []

    def setup(self) -> None:
        raise NotImplementedError(f"pas de procedure interactive pour {self.name}")

    def default_backfill_start(self) -> date:
        return date(2015, 1, 1)


def daterange(start: date, end: date):
    from datetime import timedelta
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)
