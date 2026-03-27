import unittest
from datetime import UTC, datetime, timedelta

from app.observability import InMemoryMetrics, StructuredLogger
from app.queue import InMemoryQueue
from app.repository import InMemoryListingRepository
from app.worker import MarketplaceWorker, TransientScrapeError


class WorkerTests(unittest.TestCase):
    def _job(self) -> dict:
        return {
            "jobName": "parser.fetch_marketplace",
            "payload": {
                "jobId": "job-1",
                "requestId": "req-1",
                "traceId": "trc-1",
                "source": "darwin",
                "requestedAt": "2026-02-20T10:00:00Z",
                "payload": {},
                "attempt": 0,
                "maxAttempts": 3,
            },
        }

    def test_worker_retries_then_routes_to_dlq(self) -> None:
        queue = InMemoryQueue()
        repo = InMemoryListingRepository()
        logger = StructuredLogger()
        metrics = InMemoryMetrics()
        current_time = datetime(2026, 2, 20, 10, 0, tzinfo=UTC)

        def failing_scrape(_source: str, _payload: dict) -> list[dict]:
            raise TransientScrapeError("temporary parse issue")

        worker = MarketplaceWorker(
            queue=queue,
            repository=repo,
            logger=logger,
            metrics=metrics,
            scrape_fn=failing_scrape,
            now_provider=lambda: current_time.isoformat().replace("+00:00", "Z"),
            now_dt_provider=lambda: current_time,
        )

        first = worker.process(self._job())
        self.assertEqual(first["status"], "retry")
        self.assertEqual(queue.delayed_jobs[0]["payload"]["attempt"], 1)
        self.assertEqual(queue.delayed_jobs[0]["payload"]["retryBackoffSeconds"], 2)

        current_time = current_time + timedelta(seconds=2)
        second_job = queue.dequeue(now=current_time)
        second = worker.process(second_job)
        self.assertEqual(second["status"], "retry")
        self.assertEqual(queue.delayed_jobs[0]["payload"]["attempt"], 2)
        self.assertEqual(queue.delayed_jobs[0]["payload"]["retryBackoffSeconds"], 4)

        current_time = current_time + timedelta(seconds=4)
        third_job = queue.dequeue(now=current_time)
        third = worker.process(third_job)
        self.assertEqual(third["status"], "dlq")
        self.assertEqual(len(queue.dlq), 1)
        self.assertEqual(queue.dlq[0]["failureReason"], "temporary parse issue")
        self.assertEqual(queue.dlq[0]["failedAt"], "2026-02-20T10:00:06Z")

    def test_worker_success_updates_last_updated_at(self) -> None:
        queue = InMemoryQueue()
        repo = InMemoryListingRepository()
        logger = StructuredLogger()
        metrics = InMemoryMetrics()

        def scrape(_source: str, _payload: dict) -> list[dict]:
            return [
                {
                    "listingId": "l-1",
                    "name": "Phone",
                    "source": "darwin",
                    "price": 1200,
                    "currency": "MDL",
                    "availability": "in_stock",
                }
            ]

        worker = MarketplaceWorker(
            queue=queue,
            repository=repo,
            logger=logger,
            metrics=metrics,
            scrape_fn=scrape,
            now_provider=lambda: "2026-02-20T11:00:00Z",
        )

        result = worker.process(self._job())

        self.assertEqual(result["status"], "success")
        self.assertEqual(repo.get_source_freshness("darwin"), "2026-02-20T11:00:00Z")
        self.assertEqual(repo.listings["l-1"]["lastUpdatedAt"], "2026-02-20T11:00:00Z")
        self.assertEqual(repo.listings["l-1"]["title"], "Phone")
        self.assertEqual(repo.listings["l-1"]["currency"], "MDL")
        self.assertEqual(logger.events[-1]["eventType"], "worker.success")

    def test_worker_output_is_searchable_via_api_helpers(self) -> None:
        from app.catalog_api import search_products

        queue = InMemoryQueue()
        repo = InMemoryListingRepository()
        logger = StructuredLogger()
        metrics = InMemoryMetrics()

        def scrape(_source: str, _payload: dict) -> list[dict]:
            return [
                {
                    "listingId": "l-2",
                    "name": "Laptop Pro",
                    "source": "darwin",
                    "price": 2500,
                    "currency": "EUR",
                    "availability": "in_stock",
                }
            ]

        worker = MarketplaceWorker(
            queue=queue,
            repository=repo,
            logger=logger,
            metrics=metrics,
            scrape_fn=scrape,
            now_provider=lambda: "2026-02-20T13:00:00Z",
        )

        worker.process(self._job())
        response = search_products(repo, "laptop")

        self.assertEqual(response["data"]["count"], 1)
        self.assertEqual(response["data"]["items"][0]["listingId"], "l-2")

    def test_worker_skips_darwin_out_of_stock_products(self) -> None:
        queue = InMemoryQueue()
        repo = InMemoryListingRepository()
        logger = StructuredLogger()
        metrics = InMemoryMetrics()

        def scrape(_source: str, _payload: dict) -> list[dict]:
            return [
                {
                    "listingId": "l-3",
                    "name": "Phone OOS",
                    "source": "darwin",
                    "price": 999,
                    "currency": "MDL",
                    "availability": "out_of_stock",
                }
            ]

        worker = MarketplaceWorker(
            queue=queue,
            repository=repo,
            logger=logger,
            metrics=metrics,
            scrape_fn=scrape,
            now_provider=lambda: "2026-02-20T14:00:00Z",
        )

        result = worker.process(self._job())

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["items"], 0)
        self.assertIsNone(repo.get_listing("l-3"))

    def test_worker_merges_bomba_url_into_existing_listing(self) -> None:
        queue = InMemoryQueue()
        repo = InMemoryListingRepository()
        logger = StructuredLogger()
        metrics = InMemoryMetrics()

        repo.upsert_listing(
            listing_id="d-iphone-15",
            listing_data={
                "listingId": "d-iphone-15",
                "source": "darwin",
                "title": "Apple iPhone 15 128 GB Black",
                "category": "Телефоны | Планшеты",
                "sourceMetadata": {"raw": {"source": "darwin"}},
            },
            last_updated_at="2026-02-20T10:00:00Z",
        )

        def scrape(_source: str, _payload: dict) -> list[dict]:
            return [
                {
                    "productId": "937767",
                    "productName": "Apple iPhone 15 128 GB Black",
                    "brandName": "Apple",
                    "categoryName": "Смартфоны",
                    "currentPrice": "13999.00",
                    "currency": "MDL",
                    "available": True,
                    "productUrl": "https://bomba.md/ru/product/smartfon-apple-iphone-15-128gb-black-937767/",
                }
            ]

        worker = MarketplaceWorker(
            queue=queue,
            repository=repo,
            logger=logger,
            metrics=metrics,
            scrape_fn=scrape,
            now_provider=lambda: "2026-02-20T14:00:00Z",
        )

        job = self._job()
        job["payload"]["source"] = "bomba"
        result = worker.process(job)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["items"], 1)
        self.assertIsNone(repo.get_listing("937767"))

        existing = repo.get_listing("d-iphone-15")
        self.assertIsNotNone(existing)
        self.assertEqual(existing["category"], "Телефоны | Планшеты")
        self.assertEqual(existing["bombaUrl"], "https://bomba.md/ru/product/smartfon-apple-iphone-15-128gb-black-937767/")
        self.assertEqual(existing["sourceMetadata"]["marketplaceUrls"]["bomba"], existing["bombaUrl"])

    def test_worker_merges_bomba_when_title_has_prefix_and_gb_format_diff(self) -> None:
        queue = InMemoryQueue()
        repo = InMemoryListingRepository()
        logger = StructuredLogger()
        metrics = InMemoryMetrics()

        repo.upsert_listing(
            listing_id="d-iphone-15-v2",
            listing_data={
                "listingId": "d-iphone-15-v2",
                "source": "darwin",
                "title": "Apple iPhone 15 128 GB Black",
                "category": "Телефоны | Планшеты",
            },
            last_updated_at="2026-02-20T10:00:00Z",
        )

        def scrape(_source: str, _payload: dict) -> list[dict]:
            return [
                {
                    "productId": "937768",
                    "productName": "Смартфон Apple iPhone 15 128GB Black",
                    "brandName": "Apple",
                    "categoryName": "Смартфоны",
                    "currentPrice": "13999.00",
                    "currency": "MDL",
                    "available": True,
                    "productUrl": "https://bomba.md/ru/product/smartfon-apple-iphone-15-128gb-black-937768/",
                }
            ]

        worker = MarketplaceWorker(
            queue=queue,
            repository=repo,
            logger=logger,
            metrics=metrics,
            scrape_fn=scrape,
            now_provider=lambda: "2026-02-20T14:00:00Z",
        )

        job = self._job()
        job["payload"]["source"] = "bomba"
        result = worker.process(job)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["items"], 1)

        existing = repo.get_listing("d-iphone-15-v2")
        self.assertIsNotNone(existing)
        self.assertEqual(existing["category"], "Телефоны | Планшеты")
        self.assertEqual(existing["bombaUrl"], "https://bomba.md/ru/product/smartfon-apple-iphone-15-128gb-black-937768/")

    def test_worker_merges_bomba_using_token_similarity(self) -> None:
        queue = InMemoryQueue()
        repo = InMemoryListingRepository()
        logger = StructuredLogger()
        metrics = InMemoryMetrics()

        repo.upsert_listing(
            listing_id="d-iphone-15-v3",
            listing_data={
                "listingId": "d-iphone-15-v3",
                "source": "darwin",
                "title": "Apple iPhone 15 128 GB Black",
                "category": "Телефоны | Планшеты",
            },
            last_updated_at="2026-02-20T10:00:00Z",
        )

        def scrape(_source: str, _payload: dict) -> list[dict]:
            return [
                {
                    "productId": "937769",
                    "productName": "Apple iPhone 15 Black 128GB",
                    "brandName": "Apple",
                    "categoryName": "Смартфоны",
                    "currentPrice": "13999.00",
                    "currency": "MDL",
                    "available": True,
                    "productUrl": "https://bomba.md/ru/product/smartfon-apple-iphone-15-128gb-black-937769/",
                }
            ]

        worker = MarketplaceWorker(
            queue=queue,
            repository=repo,
            logger=logger,
            metrics=metrics,
            scrape_fn=scrape,
            now_provider=lambda: "2026-02-20T14:00:00Z",
        )

        job = self._job()
        job["payload"]["source"] = "bomba"
        result = worker.process(job)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["items"], 1)
        existing = repo.get_listing("d-iphone-15-v3")
        self.assertIsNotNone(existing)
        self.assertEqual(existing["category"], "Телефоны | Планшеты")
        self.assertEqual(existing["bombaUrl"], "https://bomba.md/ru/product/smartfon-apple-iphone-15-128gb-black-937769/")

    def test_worker_inserts_bomba_when_no_matching_listing(self) -> None:
        queue = InMemoryQueue()
        repo = InMemoryListingRepository()
        logger = StructuredLogger()
        metrics = InMemoryMetrics()

        repo.upsert_listing(
            listing_id="d-iphone-15-v4",
            listing_data={
                "listingId": "d-iphone-15-v4",
                "source": "darwin",
                "title": "Apple iPhone 15 128 GB Black",
                "category": "Телефоны | Планшеты",
            },
            last_updated_at="2026-02-20T10:00:00Z",
        )

        def scrape(_source: str, _payload: dict) -> list[dict]:
            return [
                {
                    "productId": "937770",
                    "productName": "Apple iPhone 15 256GB Black",
                    "brandName": "Apple",
                    "categoryName": "Смартфоны",
                    "currentPrice": "14999.00",
                    "currency": "MDL",
                    "available": True,
                    "productUrl": "https://bomba.md/ru/product/smartfon-apple-iphone-15-256gb-black-937770/",
                }
            ]

        worker = MarketplaceWorker(
            queue=queue,
            repository=repo,
            logger=logger,
            metrics=metrics,
            scrape_fn=scrape,
            now_provider=lambda: "2026-02-20T14:00:00Z",
        )

        job = self._job()
        job["payload"]["source"] = "bomba"
        result = worker.process(job)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["items"], 1)
        existing = repo.get_listing("d-iphone-15-v4")
        self.assertIsNotNone(existing)
        self.assertIsNone(existing.get("bombaUrl"))
        inserted = repo.get_listing("937770")
        self.assertIsNotNone(inserted)
        self.assertEqual(inserted["source"], "bomba")
        self.assertEqual(inserted["title"], "Apple iPhone 15 256GB Black")

    def test_worker_merges_enter_url_into_existing_listing(self) -> None:
        queue = InMemoryQueue()
        repo = InMemoryListingRepository()
        logger = StructuredLogger()
        metrics = InMemoryMetrics()

        repo.upsert_listing(
            listing_id="d-iphone-15-enter",
            listing_data={
                "listingId": "d-iphone-15-enter",
                "source": "darwin",
                "title": "Apple iPhone 15 128 GB Black",
                "category": "Телефоны | Планшеты",
                "sourceMetadata": {"raw": {"source": "darwin"}},
            },
            last_updated_at="2026-02-20T10:00:00Z",
        )

        def scrape(_source: str, _payload: dict) -> list[dict]:
            return [
                {
                    "sku": "00-01180354-005",
                    "title": "Apple iPhone 15 128 GB Black",
                    "maker": "Apple",
                    "group": "Смартфоны",
                    "price_amount": 10999,
                    "price_currency": "MDL",
                    "in_stock": True,
                    "product_url": "https://enter.online/ru/telefony/smartfony/apple-iphone-15-128-gb-black",
                }
            ]

        worker = MarketplaceWorker(
            queue=queue,
            repository=repo,
            logger=logger,
            metrics=metrics,
            scrape_fn=scrape,
            now_provider=lambda: "2026-02-20T14:00:00Z",
        )

        job = self._job()
        job["payload"]["source"] = "enter"
        result = worker.process(job)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["items"], 1)
        self.assertIsNone(repo.get_listing("00-01180354-005"))

        existing = repo.get_listing("d-iphone-15-enter")
        self.assertIsNotNone(existing)
        self.assertEqual(existing["category"], "Телефоны | Планшеты")
        self.assertEqual(existing["enterUrl"], "https://enter.online/ru/telefony/smartfony/apple-iphone-15-128-gb-black")
        self.assertEqual(existing["sourceMetadata"]["marketplaceUrls"]["enter"], existing["enterUrl"])

    def test_worker_inserts_enter_without_matching_listing(self) -> None:
        queue = InMemoryQueue()
        repo = InMemoryListingRepository()
        logger = StructuredLogger()
        metrics = InMemoryMetrics()

        repo.upsert_listing(
            listing_id="d-iphone-15-enter-v2",
            listing_data={
                "listingId": "d-iphone-15-enter-v2",
                "source": "darwin",
                "title": "Apple iPhone 15 128 GB Black",
                "category": "Телефоны | Планшеты",
            },
            last_updated_at="2026-02-20T10:00:00Z",
        )

        def scrape(_source: str, _payload: dict) -> list[dict]:
            return [
                {
                    "sku": "00-01180354-999",
                    "title": "Samsung Galaxy S24 FE 128 GB",
                    "maker": "Samsung",
                    "group": "Смартфоны",
                    "price_amount": 9999,
                    "price_currency": "MDL",
                    "in_stock": True,
                    "product_url": "https://enter.online/ru/telefony/smartfony/samsung-galaxy-s24-fe-128-gb",
                }
            ]

        worker = MarketplaceWorker(
            queue=queue,
            repository=repo,
            logger=logger,
            metrics=metrics,
            scrape_fn=scrape,
            now_provider=lambda: "2026-02-20T14:00:00Z",
        )

        job = self._job()
        job["payload"]["source"] = "enter"
        result = worker.process(job)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["items"], 1)
        existing = repo.get_listing("d-iphone-15-enter-v2")
        self.assertIsNotNone(existing)
        self.assertIsNone(existing.get("enterUrl"))
        inserted = repo.get_listing("00-01180354-999")
        self.assertIsNotNone(inserted)
        self.assertEqual(inserted["source"], "enter")
        self.assertEqual(inserted["title"], "Samsung Galaxy S24 FE 128 GB")

    def test_worker_accumulates_links_for_all_three_marketplaces(self) -> None:
        queue = InMemoryQueue()
        repo = InMemoryListingRepository()
        logger = StructuredLogger()
        metrics = InMemoryMetrics()

        repo.upsert_listing(
            listing_id="d-iphone-15-all",
            listing_data={
                "listingId": "d-iphone-15-all",
                "source": "darwin",
                "title": "Apple iPhone 15 128 GB Black",
                "sourceUrl": "https://darwin.md/ru/iphone-15-128-black.html",
                "sourceMetadata": {"raw": {"source": "darwin"}},
            },
            last_updated_at="2026-02-20T10:00:00Z",
        )

        def enter_scrape(_source: str, _payload: dict) -> list[dict]:
            return [
                {
                    "sku": "00-enter-iphone-15",
                    "title": "Apple iPhone 15 128 GB Black",
                    "maker": "Apple",
                    "group": "Смартфоны",
                    "price_amount": 10999,
                    "price_currency": "MDL",
                    "in_stock": True,
                    "product_url": "https://enter.online/ru/telefony/smartfony/apple-iphone-15-128-gb-black",
                }
            ]

        enter_worker = MarketplaceWorker(
            queue=queue,
            repository=repo,
            logger=logger,
            metrics=metrics,
            scrape_fn=enter_scrape,
            now_provider=lambda: "2026-02-20T14:00:00Z",
        )
        enter_job = self._job()
        enter_job["payload"]["source"] = "enter"
        enter_worker.process(enter_job)

        def bomba_scrape(_source: str, _payload: dict) -> list[dict]:
            return [
                {
                    "productId": "937777",
                    "productName": "Apple iPhone 15 128 GB Black",
                    "brandName": "Apple",
                    "categoryName": "Смартфоны",
                    "currentPrice": "11999.00",
                    "currency": "MDL",
                    "available": True,
                    "productUrl": "https://bomba.md/ru/product/smartfon-apple-iphone-15-128gb-black-937777/",
                }
            ]

        bomba_worker = MarketplaceWorker(
            queue=queue,
            repository=repo,
            logger=logger,
            metrics=metrics,
            scrape_fn=bomba_scrape,
            now_provider=lambda: "2026-02-20T15:00:00Z",
        )
        bomba_job = self._job()
        bomba_job["payload"]["source"] = "bomba"
        bomba_worker.process(bomba_job)

        existing = repo.get_listing("d-iphone-15-all")
        self.assertIsNotNone(existing)
        self.assertIsNone(repo.get_listing("00-enter-iphone-15"))
        self.assertIsNone(repo.get_listing("937777"))
        self.assertEqual(existing["sourceMetadata"]["marketplaceUrls"]["darwin"], "https://darwin.md/ru/iphone-15-128-black.html")
        self.assertEqual(existing["sourceMetadata"]["marketplaceUrls"]["enter"], "https://enter.online/ru/telefony/smartfony/apple-iphone-15-128-gb-black")
        self.assertEqual(existing["sourceMetadata"]["marketplaceUrls"]["bomba"], "https://bomba.md/ru/product/smartfon-apple-iphone-15-128gb-black-937777/")

    def test_worker_merges_darwin_into_existing_enter_listing(self) -> None:
        queue = InMemoryQueue()
        repo = InMemoryListingRepository()
        logger = StructuredLogger()
        metrics = InMemoryMetrics()

        repo.upsert_listing(
            listing_id="enter-iphone-15-base",
            listing_data={
                "listingId": "enter-iphone-15-base",
                "source": "enter",
                "title": "Apple iPhone 15 128 GB Black",
                "sourceUrl": "https://enter.online/ru/telefony/smartfony/apple-iphone-15-128-gb-black",
                "sourceMetadata": {
                    "raw": {"source": "enter"},
                    "marketplaceUrls": {
                        "enter": "https://enter.online/ru/telefony/smartfony/apple-iphone-15-128-gb-black"
                    },
                },
            },
            last_updated_at="2026-02-20T10:00:00Z",
        )

        def darwin_scrape(_source: str, _payload: dict) -> list[dict]:
            return [
                {
                    "listingId": "darwin-iphone-15-new",
                    "name": "Apple iPhone 15 128 GB Black",
                    "brand": "Apple",
                    "category": "Телефоны",
                    "price": 12000,
                    "currency": "MDL",
                    "availability": "in_stock",
                    "url": "https://darwin.md/ru/iphone-15-128-black.html",
                }
            ]

        worker = MarketplaceWorker(
            queue=queue,
            repository=repo,
            logger=logger,
            metrics=metrics,
            scrape_fn=darwin_scrape,
            now_provider=lambda: "2026-02-20T14:00:00Z",
        )

        job = self._job()
        job["payload"]["source"] = "darwin"
        result = worker.process(job)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["items"], 1)
        self.assertIsNone(repo.get_listing("darwin-iphone-15-new"))

        existing = repo.get_listing("enter-iphone-15-base")
        self.assertIsNotNone(existing)
        self.assertEqual(existing["sourceMetadata"]["marketplaceUrls"]["enter"], "https://enter.online/ru/telefony/smartfony/apple-iphone-15-128-gb-black")
        self.assertEqual(existing["sourceMetadata"]["marketplaceUrls"]["darwin"], "https://darwin.md/ru/iphone-15-128-black.html")
        self.assertEqual(existing["darwinUrl"], "https://darwin.md/ru/iphone-15-128-black.html")


if __name__ == "__main__":
    unittest.main()
