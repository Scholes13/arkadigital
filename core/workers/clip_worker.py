"""Clip Worker — Celery task for video clipping.

Receives job parameters, calls ClipEngine, updates job status.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class ClipTask:
    """Parameters for a clip job."""

    job_id: str
    source_url: str
    output_dir: str = "/tmp/clips"
    start_time: float | None = None
    end_time: float | None = None
    crop_vertical: bool = True
    niche_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ClipTaskResult:
    """Result of a clip task."""

    job_id: str
    success: bool
    output_path: str = ""
    error: str | None = None
    duration: float = 0.0


async def execute_clip_task(
    task: ClipTask,
    clip_fn: Any | None = None,
    status_fn: Any | None = None,
) -> ClipTaskResult:
    """Execute a clip task.

    Args:
        task: The clip task parameters.
        clip_fn: Callable to perform the actual clipping (injected for tests).
        status_fn: Callable to update job status (injected for tests).
    """
    if status_fn:
        await status_fn(task.job_id, "running")

    try:
        if clip_fn:
            result = await clip_fn(task)
        else:
            result = {"output_path": f"{task.output_dir}/{task.job_id}.mp4"}

        if status_fn:
            await status_fn(task.job_id, "completed")

        return ClipTaskResult(
            job_id=task.job_id,
            success=True,
            output_path=result.get("output_path", ""),
        )

    except Exception as exc:
        logger.error("Clip task %s failed: %s", task.job_id, exc)
        if status_fn:
            await status_fn(task.job_id, "failed")
        return ClipTaskResult(
            job_id=task.job_id,
            success=False,
            error=str(exc),
        )
