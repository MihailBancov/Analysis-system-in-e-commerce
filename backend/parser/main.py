from __future__ import annotations

import json
import os
import time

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


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    if value <= 0:
        return default
    return value


def _env_csv(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if raw is None:
        return default
    parsed = [value.strip() for value in raw.split(",") if value.strip()]
    return parsed or default


def _dedupe_listings(listings: list[dict]) -> list[dict]:
    unique: list[dict] = []
    seen: set[str] = set()
    for item in listings:
        key = str(item.get("listingId") or item.get("productId") or item.get("sku") or item.get("productUrl") or item.get("product_url") or item.get("url") or item.get("name") or item.get("title"))
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def _build_runtime_scrape_fn(logger: StructuredLogger):
    configured_max_pages = _env_int("PARSER_DARWIN_MAX_PAGES", 3)
    max_pages_per_category = configured_max_pages if configured_max_pages > 0 else 3
    configured_enter_max_pages = _env_int("PARSER_ENTER_MAX_PAGES", 5)
    enter_max_pages = configured_enter_max_pages if configured_enter_max_pages > 0 else 5
    configured_bomba_max_pages = _env_int("PARSER_BOMBA_MAX_PAGES", 5)
    bomba_max_pages = configured_bomba_max_pages if configured_bomba_max_pages > 0 else 5
    enter_category_urls = _env_csv(
        "PARSER_ENTER_CATEGORY_URLS",
        [MARKETPLACE_BASE_URLS["enter"] + "/ru/"],
    )
    bomba_category_urls = _env_csv(
        "PARSER_BOMBA_CATEGORY_URLS",
        [MARKETPLACE_BASE_URLS["bomba"] + "/ru/"],
    )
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
                listings: list[dict] = []
                for category_url in bomba_category_urls:
                    listings.extend(
                        fetch_bomba_listings(
                            category_url,
                            limit=None,
                            max_pages=bomba_max_pages,
                            use_playwright=_env_bool("PARSER_BOMBA_USE_PLAYWRIGHT", False),
                        )
                    )
                listings = _dedupe_listings(listings)
                if bomba_limit is not None:
                    listings = listings[:bomba_limit]
                if listings:
                    return listings
                logger.emit("scraper.bomba.empty", source="bomba", status="fallback")
            except Exception as exc:  # pragma: no cover - runtime fallback guard
                logger.emit("scraper.bomba.error", source="bomba", status="fallback", reason=str(exc))

        if source == "enter":
            try:
                listings: list[dict] = []
                for category_url in enter_category_urls:
                    listings.extend(
                        fetch_enter_listings(
                            category_url,
                            limit=None,
                            max_pages=enter_max_pages,
                        )
                    )
                listings = _dedupe_listings(listings)
                if enter_limit is not None:
                    listings = listings[:enter_limit]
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
        enable_cross_source_merge=_env_bool("PARSER_ENABLE_CROSS_SOURCE_MERGE", False),
        darwin_only_in_stock=_env_bool("PARSER_DARWIN_ONLY_IN_STOCK", False),
    )

    return _run_cycle(
        scheduler=scheduler,
        worker=worker,
        queue=queue,
        repository=repository,
        db_info=db_info,
        metrics=metrics,
        logger=logger,
        config=config,
    )


def _run_cycle(
    *,
    scheduler: MarketplaceScheduler,
    worker: MarketplaceWorker,
    queue: InMemoryQueue,
    repository,
    db_info: dict,
    metrics: InMemoryMetrics,
    logger: StructuredLogger,
    config: SchedulerConfig,
) -> dict:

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


def run_scheduler_loop() -> None:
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
        enable_cross_source_merge=_env_bool("PARSER_ENABLE_CROSS_SOURCE_MERGE", False),
        darwin_only_in_stock=_env_bool("PARSER_DARWIN_ONLY_IN_STOCK", False),
    )

    sleep_seconds = _env_float("PARSER_LOOP_SLEEP_SECONDS", 30.0)
    while True:
        cycle = _run_cycle(
            scheduler=scheduler,
            worker=worker,
            queue=queue,
            repository=repository,
            db_info=db_info,
            metrics=metrics,
            logger=logger,
            config=config,
        )
        print(json.dumps(cycle, indent=2), flush=True)
        time.sleep(sleep_seconds)


if __name__ == "__main__":
    if _env_bool("PARSER_RUN_FOREVER", False):
        run_scheduler_loop()
    else:
        print(json.dumps(run_once_cycle(), indent=2))
