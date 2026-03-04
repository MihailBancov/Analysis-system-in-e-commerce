from __future__ import annotations

import json

from app.config import SchedulerConfig
from app.observability import InMemoryMetrics, StructuredLogger
from app.queue import InMemoryQueue
from app.repository import InMemoryListingRepository
from app.scheduler import MarketplaceScheduler
from app.worker import MarketplaceWorker


def run_once_cycle() -> dict:
    config = SchedulerConfig.from_env()
    queue = InMemoryQueue()
    repository = InMemoryListingRepository()
    logger = StructuredLogger()
    metrics = InMemoryMetrics()

    scheduler = MarketplaceScheduler(
        config=config,
        queue=queue,
        logger=logger,
        metrics=metrics,
    )
    worker = MarketplaceWorker(
        queue=queue,
        repository=repository,
        logger=logger,
        metrics=metrics,
    )

    enqueued = scheduler.run_once()
    processed = []
    while True:
        queued_job = queue.dequeue()
        if queued_job is None:
            break
        processed.append(worker.process(queued_job))

    return {
        "schedulerEnabled": config.enabled,
        "intervalsHours": config.intervals_hours,
        "enqueued": len(enqueued),
        "processed": processed,
        "dlqCount": len(queue.dlq),
        "sourceFreshness": repository.source_freshness,
        "metrics": {
            "counters": metrics.counters,
            "timings": metrics.timings_ms,
        },
        "events": logger.events,
    }


if __name__ == "__main__":
    print(json.dumps(run_once_cycle(), indent=2))
