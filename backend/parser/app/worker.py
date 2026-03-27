from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from datetime import timedelta
import re
from time import perf_counter

from .config import MARKETPLACE_BASE_URLS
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
        enable_cross_source_merge: bool = True,
        darwin_only_in_stock: bool = True,
    ) -> None:
        self.queue = queue
        self.repository = repository
        self.logger = logger
        self.metrics = metrics
        self.scrape_fn = scrape_fn or self._default_scrape
        self.now_provider = now_provider
        self.now_dt_provider = now_dt_provider or (lambda: datetime.now(UTC))
        self.enable_cross_source_merge = enable_cross_source_merge
        self.darwin_only_in_stock = darwin_only_in_stock

    def _default_scrape(self, source: str, payload: dict) -> list[dict]:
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

    def _backoff_seconds(self, attempt: int) -> int:
        return 2 ** attempt

    def _normalize_title_for_match(self, title: str) -> str:
        normalized = title.lower().replace("ё", "е")
        normalized = re.sub(r"(\d)\s*(gb|tb)\b", r"\1 \2", normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"[^0-9a-zа-я]+", " ", normalized, flags=re.IGNORECASE)
        return " ".join(normalized.split()).strip()

    def _title_tokens(self, title: str) -> set[str]:
        stop_words = {
            "смартфон",
            "телефон",
            "ноутбук",
            "планшет",
            "телевизор",
            "наушники",
            "холодильник",
            "стиральная",
            "машина",
            "smartphone",
            "phone",
            "laptop",
            "tablet",
            "watch",
            "black",
            "white",
            "silver",
            "gray",
            "grey",
            "green",
            "blue",
            "pink",
            "gold",
            "midnight",
        }
        tokens = set(self._normalize_title_for_match(title).split())
        return {token for token in tokens if token and token not in stop_words}

    def _extract_storage(self, title: str) -> str | None:
        match = re.search(r"\b(\d+)\s*(gb|tb)\b", self._normalize_title_for_match(title), flags=re.IGNORECASE)
        if match is None:
            return None
        return f"{match.group(1)} {match.group(2).lower()}"

    def _find_existing_by_token_match(self, normalized: object) -> dict | None:
        source_title = str(getattr(normalized, "title", "") or "").strip()
        if not source_title:
            return None

        source_brand = str(getattr(normalized, "brand", "") or "").strip().lower()
        source_tokens = self._title_tokens(source_title)
        if not source_tokens:
            return None

        source_storage = self._extract_storage(source_title)
        source_numbers = {token for token in source_tokens if token.isdigit()}

        listings = getattr(self.repository, "listings", None)
        if not isinstance(listings, dict):
            return None

        best_listing: dict | None = None
        best_score = 0.0

        for listing in listings.values():
            if not isinstance(listing, dict):
                continue

            candidate_title = str(listing.get("title") or listing.get("name") or "").strip()
            if not candidate_title:
                continue

            candidate_tokens = self._title_tokens(candidate_title)
            if not candidate_tokens:
                continue

            if source_brand and source_brand not in candidate_tokens and source_brand not in self._normalize_title_for_match(candidate_title):
                continue

            candidate_storage = self._extract_storage(candidate_title)
            if source_storage and candidate_storage and source_storage != candidate_storage:
                continue

            candidate_numbers = {token for token in candidate_tokens if token.isdigit()}
            if source_numbers and not (source_numbers & candidate_numbers):
                continue

            intersection = source_tokens & candidate_tokens
            if not intersection:
                continue

            union = source_tokens | candidate_tokens
            jaccard = len(intersection) / len(union)
            coverage = len(intersection) / len(source_tokens)
            score = (0.65 * coverage) + (0.35 * jaccard)

            if score < 0.62:
                continue

            if score > best_score:
                best_score = score
                best_listing = listing

        return best_listing

    def _candidate_titles_for_bomba_match(self, title: str) -> list[str]:
        raw = title.strip()
        if not raw:
            return []

        candidates: list[str] = []

        def add(value: str) -> None:
            normalized = " ".join(value.split()).strip()
            if normalized and normalized not in candidates:
                candidates.append(normalized)

        add(raw)
        add(re.sub(r"(?i)(\d)\s*gb\b", r"\1 GB", raw))
        add(re.sub(r"(?i)(\d)\s*tb\b", r"\1 TB", raw))

        without_prefix = re.sub(
            r"(?iu)^\s*(смартфон|телефон|ноутбук|планшет|телевизор|наушники|холодильник|стиральная\s+машина)\s+",
            "",
            raw,
        )
        add(without_prefix)
        add(re.sub(r"(?i)(\d)\s*gb\b", r"\1 GB", without_prefix))
        add(re.sub(r"(?i)(\d)\s*tb\b", r"\1 TB", without_prefix))

        return candidates

    def _find_existing_listing(self, normalized: object) -> dict | None:
        title = str(getattr(normalized, "title", "") or "").strip()
        if not title:
            return None

        find_by_title = getattr(self.repository, "find_listing_by_title", None)
        existing: dict | None = None
        if callable(find_by_title):
            for candidate_title in self._candidate_titles_for_bomba_match(title):
                maybe_existing = find_by_title(candidate_title)
                if isinstance(maybe_existing, dict):
                    existing = maybe_existing
                    break

        if not isinstance(existing, dict):
            existing = self._find_existing_by_token_match(normalized)
        if not isinstance(existing, dict):
            return None
        return existing

    def _ensure_marketplace_metadata_from_existing(self, existing: dict, source_metadata: dict) -> None:
        marketplace_urls = source_metadata.get("marketplaceUrls")
        if not isinstance(marketplace_urls, dict):
            marketplace_urls = {}

        marketplace_product_ids = source_metadata.get("marketplaceProductIds")
        if not isinstance(marketplace_product_ids, dict):
            marketplace_product_ids = {}

        marketplace_images = source_metadata.get("marketplaceImages")
        if not isinstance(marketplace_images, dict):
            marketplace_images = {}

        existing_source = str(existing.get("source") or "").strip().lower()
        existing_source_url = existing.get("sourceUrl")
        if existing_source in {"darwin", "enter", "bomba"} and existing_source_url and existing_source not in marketplace_urls:
            marketplace_urls[existing_source] = str(existing_source_url)

        for source_key in ("darwin", "enter", "bomba"):
            alias_key = f"{source_key}Url"
            alias_url = existing.get(alias_key)
            if alias_url and source_key not in marketplace_urls:
                marketplace_urls[source_key] = str(alias_url)

            image_alias_key = f"{source_key}ImageUrl"
            alias_image = existing.get(image_alias_key)
            if alias_image and source_key not in marketplace_images:
                marketplace_images[source_key] = str(alias_image)

        existing_image_url = existing.get("imageUrl")
        if existing_source in {"darwin", "enter", "bomba"} and existing_image_url and existing_source not in marketplace_images:
            marketplace_images[existing_source] = str(existing_image_url)

        source_metadata["marketplaceUrls"] = marketplace_urls
        source_metadata["marketplaceProductIds"] = marketplace_product_ids
        source_metadata["marketplaceImages"] = marketplace_images

    def _apply_marketplace_link(self, listing_data: dict, normalized: object) -> dict:
        source_key = str(getattr(normalized, "source", "") or "").strip().lower()
        if source_key not in {"darwin", "enter", "bomba"}:
            return listing_data

        source_metadata = listing_data.get("sourceMetadata")
        if not isinstance(source_metadata, dict):
            source_metadata = {}

        marketplace_urls = source_metadata.get("marketplaceUrls")
        if not isinstance(marketplace_urls, dict):
            marketplace_urls = {}

        source_url = getattr(normalized, "source_url", None)
        if source_url:
            marketplace_urls[source_key] = str(source_url)

        source_metadata["marketplaceUrls"] = marketplace_urls

        source_product_id = getattr(normalized, "source_product_id", None)
        if source_product_id:
            marketplace_product_ids = source_metadata.get("marketplaceProductIds")
            if not isinstance(marketplace_product_ids, dict):
                marketplace_product_ids = {}
            marketplace_product_ids[source_key] = str(source_product_id)
            source_metadata["marketplaceProductIds"] = marketplace_product_ids

        marketplace_images = source_metadata.get("marketplaceImages")
        if not isinstance(marketplace_images, dict):
            marketplace_images = {}

        source_image = getattr(normalized, "image_url", None)
        if source_image:
            marketplace_images[source_key] = str(source_image)
        source_metadata["marketplaceImages"] = marketplace_images

        enriched = {**listing_data, "sourceMetadata": source_metadata}

        if source_url:
            enriched[f"{source_key}Url"] = str(source_url)
            if source_key == "darwin":
                enriched["sourceUrl"] = str(source_url)

        if source_image:
            enriched[f"{source_key}ImageUrl"] = str(source_image)

        if source_key == "darwin" and source_image:
            enriched["imageUrl"] = str(source_image)
        elif not enriched.get("imageUrl") and source_image:
            enriched["imageUrl"] = str(source_image)

        return enriched

    def _merge_source_url_into_existing(self, normalized: object, completed_at: str) -> bool:
        existing = self._find_existing_listing(normalized)
        if not isinstance(existing, dict):
            return False

        existing_listing_id = str(existing.get("listingId") or "")
        if not existing_listing_id:
            return False

        source_metadata = existing.get("sourceMetadata")
        if not isinstance(source_metadata, dict):
            source_metadata = {}

        self._ensure_marketplace_metadata_from_existing(existing, source_metadata)

        merged = self._apply_marketplace_link(
            {
                **existing,
                "sourceMetadata": source_metadata,
            },
            normalized,
        )

        self.repository.upsert_listing(
            listing_id=existing_listing_id,
            listing_data=merged,
            last_updated_at=completed_at,
        )
        return True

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
                if self.darwin_only_in_stock and source == "darwin" and normalized.availability != "in_stock":
                    self.metrics.increment("worker.items.rejected")
                    self.logger.emit(
                        "worker.normalize_skipped",
                        source=source,
                        jobId=payload["jobId"],
                        requestId=payload["requestId"],
                        traceId=payload["traceId"],
                        status="skipped",
                        reason="not_in_stock",
                    )
                    continue

                if self.enable_cross_source_merge:
                    merged = self._merge_source_url_into_existing(normalized, completed_at)
                    if merged:
                        get_listing = getattr(self.repository, "get_listing", None)
                        if callable(get_listing):
                            existing_source_row = get_listing(normalized.listing_id)
                            if isinstance(existing_source_row, dict):
                                refreshed_source_row = self._apply_marketplace_link(normalized.to_dict(), normalized)
                                self.repository.upsert_listing(
                                    listing_id=normalized.listing_id,
                                    listing_data=refreshed_source_row,
                                    last_updated_at=completed_at,
                                )
                        normalized_count += 1
                        continue

                listing_data = self._apply_marketplace_link(normalized.to_dict(), normalized)
                self.repository.upsert_listing(
                    listing_id=normalized.listing_id,
                    listing_data=listing_data,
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
