from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime


def utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass
class StructuredLogger:
    events: list[dict] = field(default_factory=list)

    def emit(self, event_type: str, **fields: object) -> dict:
        event = {"eventType": event_type, "timestamp": utc_now_iso(), **fields}
        self.events.append(event)
        return event


@dataclass
class InMemoryMetrics:
    counters: dict[str, int] = field(default_factory=dict)
    timings_ms: list[dict] = field(default_factory=list)

    def increment(self, name: str, amount: int = 1) -> None:
        self.counters[name] = self.counters.get(name, 0) + amount

    def timing(self, name: str, value_ms: int, **labels: object) -> None:
        self.timings_ms.append({"name": name, "valueMs": value_ms, **labels})
