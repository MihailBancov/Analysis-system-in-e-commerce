from __future__ import annotations

import uuid

from .observability import InMemoryMetrics, StructuredLogger
from .pause_state import PauseInfo, PauseStateStore


def pause_source(
    *,
    source: str,
    reason: str,
    store: PauseStateStore,
    logger: StructuredLogger,
    metrics: InMemoryMetrics | None = None,
) -> PauseInfo:
    request_id = str(uuid.uuid4())
    trace_id = str(uuid.uuid4())
    info = store.set_pause(source, True, reason)
    logger.emit(
        "ops.pause",
        source=source,
        requestId=request_id,
        traceId=trace_id,
        reason=reason,
        status="paused",
    )
    if metrics is not None:
        metrics.increment("ops.pause")
    return info


def resume_source(
    *,
    source: str,
    reason: str,
    store: PauseStateStore,
    logger: StructuredLogger,
    metrics: InMemoryMetrics | None = None,
) -> PauseInfo:
    request_id = str(uuid.uuid4())
    trace_id = str(uuid.uuid4())
    info = store.set_pause(source, False, reason)
    logger.emit(
        "ops.resume",
        source=source,
        requestId=request_id,
        traceId=trace_id,
        reason=reason,
        status="resumed",
    )
    if metrics is not None:
        metrics.increment("ops.resume")
    return info
