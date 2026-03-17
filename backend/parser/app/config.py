from __future__ import annotations

import os
from dataclasses import dataclass

MARKETPLACES = ("darwin", "enter", "bomba")
MARKETPLACE_BASE_URLS = {
    "darwin": "https://darwin.md/ru",
    "enter": "https://enter.online",
    "bomba": "https://bomba.md",
}


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_interval(source: str, default: float = 2.0) -> float:
    raw = os.getenv(f"SCRAPE_INTERVAL_{source.upper()}_HOURS")
    if raw is None:
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    if value < 2.0 or value > 4.0:
        return default
    return value


@dataclass(frozen=True)
class SchedulerConfig:
    enabled: bool
    intervals_hours: dict[str, float]

    @classmethod
    def from_env(cls) -> "SchedulerConfig":
        intervals = {source: _parse_interval(source) for source in MARKETPLACES}
        enabled = _parse_bool(os.getenv("SCRAPE_SCHEDULER_ENABLED"), True)
        return cls(enabled=enabled, intervals_hours=intervals)
