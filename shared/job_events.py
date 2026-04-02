"""Helpers for publishing job status events through Redis pub/sub."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from shared.observability import job_correlation_id, log_event
from shared.redis_client import redis_client

logger = logging.getLogger(__name__)

JOB_EVENTS_CHANNEL = "arka:jobs:events"

STATUS_PROGRESS: dict[str, float] = {
    "pending": 0.0,
    "processing": 50.0,
    "completed": 100.0,
    "failed": 100.0,
}


def default_progress_for_status(status: str) -> float:
    """Return the default progress value for a given job status."""
    return STATUS_PROGRESS.get(status, 0.0)


def build_job_event_payload(
    *,
    job_id: int | str,
    status: str,
    job_type: str,
    source: str = "worker",
    correlation_id: str | None = None,
    progress: float | None = None,
    error_message: str | None = None,
    output_path: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a normalized job status event payload."""
    payload: dict[str, Any] = {
        "job_id": str(job_id),
        "status": status,
        "type": job_type,
        "progress": (
            float(progress) if progress is not None else default_progress_for_status(status)
        ),
        "source": source,
        "correlation_id": correlation_id or job_correlation_id(job_id),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    if error_message:
        payload["error_message"] = error_message
    if output_path:
        payload["output_path"] = output_path
    if metadata:
        payload["metadata"] = metadata
    return payload


async def publish_job_event(
    *,
    job_id: int | str,
    status: str,
    job_type: str,
    source: str = "worker",
    correlation_id: str | None = None,
    progress: float | None = None,
    error_message: str | None = None,
    output_path: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Publish a job event to Redis and return the payload.

    Any Redis error is logged and swallowed to avoid breaking request/worker flows.
    """
    payload = build_job_event_payload(
        job_id=job_id,
        status=status,
        job_type=job_type,
        source=source,
        correlation_id=correlation_id,
        progress=progress,
        error_message=error_message,
        output_path=output_path,
        metadata=metadata,
    )
    try:
        await redis_client.publish(JOB_EVENTS_CHANNEL, json.dumps(payload))
        log_event(
            logger,
            "job.event.published",
            level="info",
            job_id=str(job_id),
            status=status,
            job_type=job_type,
            source=source,
            correlation_id=payload.get("correlation_id"),
            channel=JOB_EVENTS_CHANNEL,
        )
    except Exception as exc:  # noqa: BLE001
        log_event(
            logger,
            "job.event.publish_failed",
            level="warning",
            job_id=str(job_id),
            status=status,
            job_type=job_type,
            source=source,
            correlation_id=payload.get("correlation_id"),
            channel=JOB_EVENTS_CHANNEL,
            error=str(exc),
        )
    return payload
