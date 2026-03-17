from __future__ import annotations

import json
import os

from app.config import SchedulerConfig
from app.config import MARKETPLACE_BASE_URLS
from app.bomba_scraper import fetch_bomba_listings
from app.darwin_scraper import fetch_darwin_listings
from app.enter_scraper import fetch_enter_listings
from app.observability import InMemoryMetrics, StructuredLogger
from app.queue import InMemoryQueue
from app.repository import create_listing_repository_from_env
from app.scheduler import MarketplaceScheduler
from app.worker import MarketplaceWorker


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value


def _build_runtime_scrape_fn(logger: StructuredLogger):
    configured_max_pages = _env_int("PARSER_DARWIN_MAX_PAGES", 0)
    max_pages_per_category = configured_max_pages if configured_max_pages > 0 else None
    bomba_limit = _env_int("PARSER_BOMBA_LIMIT", 0)
    bomba_limit = bomba_limit if bomba_limit > 0 else None
    enter_limit = _env_int("PARSER_ENTER_LIMIT", 0)
    enter_limit = enter_limit if enter_limit > 0 else None

    def scrape(source: str, payload: dict) -> list[dict]:
        if source == "darwin":
            try:
                listings = fetch_darwin_listings(
                    MARKETPLACE_BASE_URLS["darwin"],
                    use_playwright=_env_bool("PARSER_DARWIN_USE_PLAYWRIGHT", True),
                    max_pages_per_category=max_pages_per_category,
                )
                if listings:
                    return listings
                logger.emit("scraper.darwin.empty", source="darwin", status="fallback")
            except Exception as exc:  # pragma: no cover - runtime fallback guard
                logger.emit("scraper.darwin.error", source="darwin", status="fallback", reason=str(exc))

        if source == "bomba":
            try:
                listings = fetch_bomba_listings(
                    MARKETPLACE_BASE_URLS["bomba"] + "/ru/",
                    limit=bomba_limit,
                )
                if listings:
                    return listings
                logger.emit("scraper.bomba.empty", source="bomba", status="fallback")
            except Exception as exc:  # pragma: no cover - runtime fallback guard
                logger.emit("scraper.bomba.error", source="bomba", status="fallback", reason=str(exc))

        if source == "enter":
            try:
                listings = fetch_enter_listings(
                    MARKETPLACE_BASE_URLS["enter"] + "/ru/telefony/smartfony",
                    limit=enter_limit,
                )
                if listings:
                    return listings
                logger.emit("scraper.enter.empty", source="enter", status="fallback")
            except Exception as exc:  # pragma: no cover - runtime fallback guard
                logger.emit("scraper.enter.error", source="enter", status="fallback", reason=str(exc))

        return [
            {
                "listingId": f"{source}-sample",
                "source": source,
                "name": "Sample",
                "price": 999.0,
                "currency": "MDL",
                "availability": "in_stock",
                "url": MARKETPLACE_BASE_URLS.get(source),
            }
        ]

    return scrape


def run_once_cycle() -> dict:
    config = SchedulerConfig.from_env()
    queue = InMemoryQueue()
    repository, db_info = create_listing_repository_from_env()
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
        scrape_fn=_build_runtime_scrape_fn(logger),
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
        "database": db_info,
        "sourceFreshness": repository.source_freshness,
        "metrics": {
            "counters": metrics.counters,
            "timings": metrics.timings_ms,
        },
        "events": logger.events,
    }


if __name__ == "__main__":
    print(json.dumps(run_once_cycle(), indent=2))
