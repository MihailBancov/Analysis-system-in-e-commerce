from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any


def _utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class PauseInfo:
    paused: bool
    reason: str | None
    updated_at: str


class PauseStateStore:
    def __init__(self, file_path: str) -> None:
        self.file_path = file_path
        self._cache: dict[str, dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        if not os.path.exists(self.file_path):
            self._cache = {}
            return
        with open(self.file_path, "r", encoding="utf-8") as handle:
            self._cache = json.load(handle)

    def _save(self) -> None:
        directory = os.path.dirname(self.file_path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(self.file_path, "w", encoding="utf-8") as handle:
            json.dump(self._cache, handle, indent=2)

    def set_pause(self, source: str, paused: bool, reason: str | None) -> PauseInfo:
        info = {
            "paused": paused,
            "reason": reason,
            "updatedAt": _utc_now_iso(),
        }
        self._cache[source] = info
        self._save()
        return PauseInfo(paused=paused, reason=reason, updated_at=info["updatedAt"])

    def is_paused(self, source: str) -> bool:
        return bool(self._cache.get(source, {}).get("paused", False))

    def get_info(self, source: str) -> PauseInfo:
        data = self._cache.get(source)
        if data is None:
            return PauseInfo(paused=False, reason=None, updated_at=_utc_now_iso())
        return PauseInfo(
            paused=bool(data.get("paused", False)),
            reason=data.get("reason"),
            updated_at=data.get("updatedAt", _utc_now_iso()),
        )
