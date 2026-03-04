import os
import tempfile
import unittest
from datetime import UTC, datetime

from app.config import SchedulerConfig
from app.observability import InMemoryMetrics, StructuredLogger
from app.pause_state import PauseStateStore
from app.queue import InMemoryQueue
from app.scheduler import MarketplaceScheduler


class SchedulerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._original = os.environ.copy()

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._original)

    def test_scheduler_reads_env_intervals_within_range(self) -> None:
        os.environ["SCRAPE_INTERVAL_DARWIN_HOURS"] = "2"
        os.environ["SCRAPE_INTERVAL_ENTER_HOURS"] = "3"
        os.environ["SCRAPE_INTERVAL_BOMBA_HOURS"] = "4"

        config = SchedulerConfig.from_env()

        self.assertEqual(config.intervals_hours["darwin"], 2.0)
        self.assertEqual(config.intervals_hours["enter"], 3.0)
        self.assertEqual(config.intervals_hours["bomba"], 4.0)

    def test_scheduler_defaults_when_interval_env_is_invalid(self) -> None:
        os.environ["SCRAPE_INTERVAL_DARWIN_HOURS"] = "invalid"
        os.environ["SCRAPE_INTERVAL_ENTER_HOURS"] = "9"

        config = SchedulerConfig.from_env()

        self.assertEqual(config.intervals_hours["darwin"], 2.0)
        self.assertEqual(config.intervals_hours["enter"], 2.0)

    def test_scheduler_enqueues_one_job_per_marketplace(self) -> None:
        os.environ["SCRAPE_SCHEDULER_ENABLED"] = "true"
        config = SchedulerConfig.from_env()
        queue = InMemoryQueue()
        logger = StructuredLogger()
        metrics = InMemoryMetrics()

        scheduler = MarketplaceScheduler(
            config=config,
            queue=queue,
            logger=logger,
            metrics=metrics,
            now_provider=lambda: "2026-02-20T10:00:00Z",
        )

        payloads = scheduler.run_once()

        self.assertEqual(len(payloads), 3)
        self.assertEqual(len(queue.jobs), 3)
        for job in queue.jobs:
            self.assertEqual(job["jobName"], "parser.fetch_marketplace")
            payload = job["payload"]
            self.assertIn("jobId", payload)
            self.assertIn("source", payload)
            self.assertIn("requestedAt", payload)
            self.assertIn("payload", payload)
            self.assertEqual(payload["requestedAt"], "2026-02-20T10:00:00Z")

    def test_scheduler_can_be_paused_by_config_flag(self) -> None:
        os.environ["SCRAPE_SCHEDULER_ENABLED"] = "false"
        config = SchedulerConfig.from_env()
        queue = InMemoryQueue()
        logger = StructuredLogger()
        metrics = InMemoryMetrics()

        scheduler = MarketplaceScheduler(
            config=config,
            queue=queue,
            logger=logger,
            metrics=metrics,
        )

        payloads = scheduler.run_once()

        self.assertEqual(payloads, [])
        self.assertEqual(len(queue.jobs), 0)
        self.assertEqual(logger.events[0]["eventType"], "scheduler.paused")

    def test_scheduler_tick_runs_marketplaces_on_independent_cadence(self) -> None:
        os.environ["SCRAPE_INTERVAL_DARWIN_HOURS"] = "2"
        os.environ["SCRAPE_INTERVAL_ENTER_HOURS"] = "3"
        os.environ["SCRAPE_INTERVAL_BOMBA_HOURS"] = "4"
        config = SchedulerConfig.from_env()
        queue = InMemoryQueue()
        logger = StructuredLogger()
        metrics = InMemoryMetrics()

        scheduler = MarketplaceScheduler(
            config=config,
            queue=queue,
            logger=logger,
            metrics=metrics,
            now_provider=lambda: "2026-02-20T10:00:00Z",
            now_dt_provider=lambda: datetime(2026, 2, 20, 10, 0, tzinfo=UTC),
        )

        first = scheduler.tick(datetime(2026, 2, 20, 10, 0, tzinfo=UTC))
        second = scheduler.tick(datetime(2026, 2, 20, 12, 0, tzinfo=UTC))
        third = scheduler.tick(datetime(2026, 2, 20, 13, 0, tzinfo=UTC))
        fourth = scheduler.tick(datetime(2026, 2, 20, 14, 0, tzinfo=UTC))

        self.assertEqual(len(first), 3)
        self.assertEqual(len(second), 1)
        self.assertEqual(second[0]["source"], "darwin")
        self.assertEqual(len(third), 1)
        self.assertEqual(third[0]["source"], "enter")
        self.assertEqual(len(fourth), 2)
        self.assertEqual({item["source"] for item in fourth}, {"darwin", "bomba"})

    def test_scheduler_skips_paused_sources(self) -> None:
        os.environ["SCRAPE_INTERVAL_DARWIN_HOURS"] = "2"
        os.environ["SCRAPE_INTERVAL_ENTER_HOURS"] = "2"
        os.environ["SCRAPE_INTERVAL_BOMBA_HOURS"] = "2"
        config = SchedulerConfig.from_env()
        queue = InMemoryQueue()
        logger = StructuredLogger()
        metrics = InMemoryMetrics()

        with tempfile.TemporaryDirectory() as temp_dir:
            pause_store = PauseStateStore(os.path.join(temp_dir, "pause.json"))
            pause_store.set_pause("darwin", True, "maintenance")

            scheduler = MarketplaceScheduler(
                config=config,
                queue=queue,
                logger=logger,
                metrics=metrics,
                pause_store=pause_store,
                now_provider=lambda: "2026-02-20T10:00:00Z",
                now_dt_provider=lambda: datetime(2026, 2, 20, 10, 0, tzinfo=UTC),
            )

            enqueued = scheduler.tick(datetime(2026, 2, 20, 10, 0, tzinfo=UTC))

            self.assertEqual({item["source"] for item in enqueued}, {"enter", "bomba"})
            self.assertTrue(any(event["eventType"] == "scheduler.skipped" for event in logger.events))


if __name__ == "__main__":
    unittest.main()
