from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from .config import MARKETPLACES, SchedulerConfig
from .observability import InMemoryMetrics, StructuredLogger, utc_now_iso
from .pause_state import PauseStateStore
from .queue import InMemoryQueue


class MarketplaceScheduler:
    def __init__(
        self,
        *,
        config: SchedulerConfig,
        queue: InMemoryQueue,
        logger: StructuredLogger,
        metrics: InMemoryMetrics,
        pause_store: PauseStateStore | None = None,
        now_provider: Callable[[], str] = utc_now_iso,
        now_dt_provider: Callable[[], datetime] | None = None,
    ) -> None:
        self.config = config
        self.queue = queue
        self.logger = logger
        self.metrics = metrics
        self.pause_store = pause_store
        self.now_provider = now_provider
        self.now_dt_provider = now_dt_provider or (lambda: datetime.now(UTC))
        now = self.now_dt_provider()
        self.next_run_at: dict[str, datetime] = {source: now for source in MARKETPLACES}

    def _build_payload(self, source: str) -> dict:
        now = self.now_provider()
        return {
            "jobId": str(uuid.uuid4()),
            "requestId": str(uuid.uuid4()),
            "traceId": str(uuid.uuid4()),
            "source": source,
            "requestedAt": now,
            "payload": {"intervalHours": self.config.intervals_hours[source]},
            "attempt": 0,
            "maxAttempts": 3,
        }

    def tick(self, current_time: datetime | None = None) -> list[dict]:
        if not self.config.enabled:
            self.logger.emit("scheduler.paused", reason="SCRAPE_SCHEDULER_ENABLED=false")
            return []

        now = (current_time or self.now_dt_provider()).astimezone(UTC)
        enqueued = []
        for source in MARKETPLACES:
            if self.pause_store is not None and self.pause_store.is_paused(source):
                self.logger.emit(
                    "scheduler.skipped",
                    source=source,
                    status="paused",
                )
                continue
            if now < self.next_run_at[source]:
                continue
            payload = self._build_payload(source)
            self.queue.enqueue("parser.fetch_marketplace", payload)
            self.metrics.increment("scheduler.jobs.enqueued")
            self.logger.emit(
                "scheduler.enqueued",
                source=source,
                jobId=payload["jobId"],
                requestId=payload["requestId"],
                traceId=payload["traceId"],
                requestedAt=payload["requestedAt"],
                status="queued",
            )
            self.next_run_at[source] = now + timedelta(hours=self.config.intervals_hours[source])
            enqueued.append(payload)
        return enqueued

    def run_once(self) -> list[dict]:
        return self.tick()
