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


if __name__ == "__main__":
    unittest.main()
