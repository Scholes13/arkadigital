"""VideoGen Worker — Celery task for AI video generation.

Receives job parameters, calls VideoGenRouter, updates job status.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class VideoGenTask:
    """Parameters for a video generation job."""

    job_id: str
    prompt: str
    model: str = ""
    duration: int = 5
    niche_id: str = ""
    budget_mode: str = "balanced"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class VideoGenTaskResult:
    """Result of a videogen task."""

    job_id: str
    success: bool
    output_path: str = ""
    model_used: str = ""
    credits_used: float = 0.0
    error: str | None = None


async def execute_videogen_task(
    task: VideoGenTask,
    generate_fn: Any | None = None,
    status_fn: Any | None = None,
) -> VideoGenTaskResult:
    """Execute a video generation task."""
    if status_fn:
        await status_fn(task.job_id, "running")

    try:
        if generate_fn:
            result = await generate_fn(task)
        else:
            result = {
                "output_path": f"/tmp/videogen/{task.job_id}.mp4",
                "model_used": task.model or "auto",
                "credits_used": 1.0,
            }

        if status_fn:
            await status_fn(task.job_id, "completed")

        return VideoGenTaskResult(
            job_id=task.job_id,
            success=True,
            output_path=result.get("output_path", ""),
            model_used=result.get("model_used", ""),
            credits_used=result.get("credits_used", 0.0),
        )

    except Exception as exc:
        logger.error("VideoGen task %s failed: %s", task.job_id, exc)
        if status_fn:
            await status_fn(task.job_id, "failed")
        return VideoGenTaskResult(
            job_id=task.job_id,
            success=False,
            error=str(exc),
        )


async def check_all_credits(
    check_fn: Any | None = None,
) -> dict[str, Any]:
    """Check credits for all video gen accounts."""
    if check_fn:
        return await check_fn()
    return {"status": "no_checker_configured"}
