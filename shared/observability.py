"""Lightweight structured logging helpers for cross-service tracing."""

from __future__ import annotations

import json
import logging
from typing import Any


def job_correlation_id(job_id: int | str) -> str:
    """Build a stable correlation identifier for one job lifecycle."""
    return f"job-{job_id}"


def log_event(
    logger: logging.Logger,
    event: str,
    *,
    level: str = "info",
    **fields: Any,
) -> None:
    """Emit a structured JSON log line.

    Automatically injects ``correlation_id`` when ``job_id`` is present.
    """
    payload: dict[str, Any] = {"event": event, **fields}
    if "correlation_id" not in payload and "job_id" in payload:
        payload["correlation_id"] = job_correlation_id(payload["job_id"])

    message = json.dumps(payload, default=str, sort_keys=True)
    log_fn = getattr(logger, level, logger.info)
    log_fn(message)
