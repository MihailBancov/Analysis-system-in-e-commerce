from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime


@dataclass
class InMemoryQueue:
    jobs: list[dict] = field(default_factory=list)
    delayed_jobs: list[dict] = field(default_factory=list)
    dlq: list[dict] = field(default_factory=list)

    def enqueue(self, job_name: str, payload: dict) -> None:
        self.jobs.append({"jobName": job_name, "payload": payload})

    def enqueue_delayed(self, job_name: str, payload: dict, available_at: datetime) -> None:
        self.delayed_jobs.append(
            {
                "jobName": job_name,
                "payload": payload,
                "availableAt": available_at.astimezone(UTC),
            }
        )

    def dequeue(self, now: datetime | None = None) -> dict | None:
        if not self.jobs:
            if now is None:
                return None
            for index, job in enumerate(self.delayed_jobs):
                if job["availableAt"] <= now.astimezone(UTC):
                    return self.delayed_jobs.pop(index)
            return None
        return self.jobs.pop(0)

    def enqueue_dlq(self, payload: dict) -> None:
        self.dlq.append(payload)
