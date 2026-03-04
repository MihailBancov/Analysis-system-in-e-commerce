from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from datetime import timedelta
from time import perf_counter

from .observability import InMemoryMetrics, StructuredLogger, utc_now_iso
from .queue import InMemoryQueue
from .normalization import normalize_listing_with_reason
from .repository import InMemoryListingRepository


class TransientScrapeError(Exception):
    pass


class MarketplaceWorker:
    def __init__(
        self,
        *,
        queue: InMemoryQueue,
        repository: InMemoryListingRepository,
        logger: StructuredLogger,
        metrics: InMemoryMetrics,
        scrape_fn: Callable[[str, dict], list[dict]] | None = None,
        now_provider: Callable[[], str] = utc_now_iso,
        now_dt_provider: Callable[[], datetime] | None = None,
    ) -> None:
        self.queue = queue
        self.repository = repository
        self.logger = logger
        self.metrics = metrics
        self.scrape_fn = scrape_fn or self._default_scrape
        self.now_provider = now_provider
        self.now_dt_provider = now_dt_provider or (lambda: datetime.now(UTC))

    def _default_scrape(self, source: str, payload: dict) -> list[dict]:
        return [
            {
                "listingId": f"{source}-sample",
                "source": source,
                "name": "Sample",
                "price": 999.0,
                "currency": "MDL",
                "availability": "in_stock",
            }
        ]

    def _backoff_seconds(self, attempt: int) -> int:
        return 2 ** attempt

    def process(self, queued_job: dict) -> dict:
        payload = queued_job["payload"]
        source = payload["source"]
        attempt = int(payload.get("attempt", 0))
        max_attempts = int(payload.get("maxAttempts", 3))

        started = perf_counter()
        self.logger.emit(
            "worker.started",
            source=source,
            jobId=payload["jobId"],
            requestId=payload["requestId"],
            traceId=payload["traceId"],
            status="started",
            retryCount=attempt,
        )

        try:
            results = self.scrape_fn(source, payload)
            completed_at = self.now_provider()
            normalized_count = 0
            for item in results:
                normalized, reason = normalize_listing_with_reason(source, item, completed_at)
                if normalized is None:
                    self.metrics.increment("worker.items.rejected")
                    self.logger.emit(
                        "worker.normalize_skipped",
                        source=source,
                        jobId=payload["jobId"],
                        requestId=payload["requestId"],
                        traceId=payload["traceId"],
                        status="skipped",
                        reason=reason,
                    )
                    continue
                self.repository.upsert_listing(
                    listing_id=normalized.listing_id,
                    listing_data=normalized.to_dict(),
                    last_updated_at=completed_at,
                )
                normalized_count += 1
            if normalized_count > 0:
                self.repository.touch_source(source, completed_at)

            elapsed_ms = int((perf_counter() - started) * 1000)
            self.metrics.increment("worker.jobs.success")
            self.metrics.timing("worker.duration", elapsed_ms, source=source, status="success")
            self.logger.emit(
                "worker.success",
                source=source,
                jobId=payload["jobId"],
                requestId=payload["requestId"],
                traceId=payload["traceId"],
                status="success",
                retryCount=attempt,
                durationMs=elapsed_ms,
            )
            return {"status": "success", "updatedAt": completed_at, "items": normalized_count}

        except TransientScrapeError as exc:
            elapsed_ms = int((perf_counter() - started) * 1000)
            self.metrics.increment("worker.jobs.transient_failure")
            self.metrics.timing("worker.duration", elapsed_ms, source=source, status="retry")

            if attempt + 1 < max_attempts:
                backoff_seconds = self._backoff_seconds(attempt + 1)
                retry_payload = {
                    **payload,
                    "attempt": attempt + 1,
                    "retryBackoffSeconds": backoff_seconds,
                }
                self.queue.enqueue_delayed(
                    "parser.fetch_marketplace",
                    retry_payload,
                    self.now_dt_provider() + timedelta(seconds=backoff_seconds),
                )
                self.logger.emit(
                    "worker.retry",
                    source=source,
                    jobId=payload["jobId"],
                    requestId=payload["requestId"],
                    traceId=payload["traceId"],
                    status="retry",
                    retryCount=attempt + 1,
                    retryBackoffSeconds=backoff_seconds,
                    reason=str(exc),
                )
                return {"status": "retry", "attempt": attempt + 1}

            dlq_payload = {
                "jobName": queued_job["jobName"],
                "payload": payload,
                "failureReason": str(exc),
                "failedAt": self.now_provider(),
            }
            self.queue.enqueue_dlq(dlq_payload)
            self.metrics.increment("worker.jobs.dlq")
            self.logger.emit(
                "worker.dlq",
                source=source,
                jobId=payload["jobId"],
                requestId=payload["requestId"],
                traceId=payload["traceId"],
                status="dlq",
                retryCount=attempt,
                reason=str(exc),
            )
            return {"status": "dlq", "attempt": attempt}
