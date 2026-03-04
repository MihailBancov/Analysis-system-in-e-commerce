import os
import tempfile
import unittest

from app.observability import InMemoryMetrics, StructuredLogger
from app.ops_pause import pause_source, resume_source
from app.pause_state import PauseStateStore


class PauseStateTests(unittest.TestCase):
    def test_pause_state_persists_to_disk(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "pause.json")
            store = PauseStateStore(path)
            store.set_pause("darwin", True, "maintenance")

            reloaded = PauseStateStore(path)

            self.assertTrue(reloaded.is_paused("darwin"))
            info = reloaded.get_info("darwin")
            self.assertEqual(info.reason, "maintenance")

    def test_pause_resume_logs_actions(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "pause.json")
            store = PauseStateStore(path)
            logger = StructuredLogger()
            metrics = InMemoryMetrics()

            pause_source(source="enter", reason="incident", store=store, logger=logger, metrics=metrics)
            resume_source(source="enter", reason="resolved", store=store, logger=logger, metrics=metrics)

            self.assertEqual(logger.events[0]["eventType"], "ops.pause")
            self.assertEqual(logger.events[1]["eventType"], "ops.resume")
            self.assertEqual(metrics.counters["ops.pause"], 1)
            self.assertEqual(metrics.counters["ops.resume"], 1)


if __name__ == "__main__":
    unittest.main()
