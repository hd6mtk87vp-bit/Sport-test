from __future__ import annotations

from .base import BaseSource, SourceError, TokenRejectedError

_REGISTRY = {
    "garmin": "health_sync.sources.garmin:GarminSource",
    "withings": "health_sync.sources.withings:WithingsSource",
    "apple_health": "health_sync.sources.apple_health:AppleHealthSource",
}


def make_source(name: str, config) -> BaseSource:
    import importlib
    if name not in _REGISTRY:
        raise SourceError(f"source inconnue: {name}")
    mod_name, cls_name = _REGISTRY[name].split(":")
    cls = getattr(importlib.import_module(mod_name), cls_name)
    return cls(config)


__all__ = ["BaseSource", "SourceError", "TokenRejectedError", "make_source"]
