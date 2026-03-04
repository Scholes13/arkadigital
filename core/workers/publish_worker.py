"""Publish Worker — Celery task for content publishing.

Receives job parameters, calls the appropriate publisher, updates job status.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class PublishTask:
    """Parameters for a publish job."""

    job_id: str
    video_path: str
    platform: str
    account_id: int = 0
    caption: str = ""
    hashtags: list[str] = field(default_factory=list)
    title: str = ""
    schedule_time: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class PublishTaskResult:
    """Result of a publish task."""

    job_id: str
    success: bool
    post_id: str = ""
    url: str = ""
    error: str | None = None


async def execute_publish_task(
    task: PublishTask,
    publish_fn: Any | None = None,
    status_fn: Any | None = None,
) -> PublishTaskResult:
    """Execute a publish task."""
    if status_fn:
        await status_fn(task.job_id, "running")

    try:
        if publish_fn:
            result = await publish_fn(task)
        else:
            result = {
                "post_id": f"post_{task.job_id}",
                "url": f"https://{task.platform}.com/post_{task.job_id}",
            }

        if status_fn:
            await status_fn(task.job_id, "completed")

        return PublishTaskResult(
            job_id=task.job_id,
            success=True,
            post_id=result.get("post_id", ""),
            url=result.get("url", ""),
        )

    except Exception as exc:
        logger.error("Publish task %s failed: %s", task.job_id, exc)
        if status_fn:
            await status_fn(task.job_id, "failed")
        return PublishTaskResult(
            job_id=task.job_id,
            success=False,
            error=str(exc),
        )
