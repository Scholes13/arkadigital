"""Publish Worker — Celery task for content publishing.

Receives job parameters, calls the appropriate publisher, updates job status.
"""

from __future__ import annotations

import inspect
import logging
from dataclasses import dataclass, field
from typing import Any

from core.publishers.base import Platform, PublishRequest, PublishStatus
from core.publishers.youtube import YouTubePublisher
from shared.async_runtime import run_async

logger = logging.getLogger(__name__)

_UPLOAD_NOOP_STATUSES = {"uploading", "published", "failed"}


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
            result = await _default_publish_task(task)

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


async def _default_publish_task(task: PublishTask) -> dict[str, Any]:
    if task.platform != "youtube":
        raise NotImplementedError(
            f"Unsupported publish platform for autopilot runtime: {task.platform}"
        )

    from shared.db.session import async_session
    from core.pipeline.youtube_credentials import load_youtube_credentials

    async with async_session() as db:
        credentials = await load_youtube_credentials(db, task.account_id)

    publisher = YouTubePublisher(oauth_credentials=credentials)
    request = PublishRequest(
        video_path=task.video_path,
        caption=task.caption,
        hashtags=task.hashtags,
        account_id=task.account_id,
        platform=Platform.YOUTUBE,
        title=task.title,
        description=task.metadata.get("description", ""),
        thumbnail_path=task.metadata.get("thumbnail_path"),
        schedule_time=task.schedule_time,
        metadata={
            "privacy": task.metadata.get("privacy", "unlisted"),
            "category_id": task.metadata.get("category_id", "22"),
        },
    )
    result = await publisher.publish(request)
    if result.status != PublishStatus.PUBLISHED:
        raise RuntimeError(result.error or "YouTube upload failed")
    return {
        "post_id": result.post_id,
        "url": result.url,
        "metadata": result.metadata,
    }


async def _upload_content_run_to_youtube_async(run_id: int) -> dict[str, Any]:
    from apps.api.src.services.content_runs import load_run, record_failure, transition_run
    from core.pipeline.contracts import PromptPackage
    from shared.db.session import async_session
    from shared.job_events import publish_job_event

    async with async_session() as db:
        run = await load_run(db, run_id)
        if run is None:
            raise ValueError(f"Content run {run_id} not found")

        if (
            run.publish_status == "published"
            and run.publish_video_id
            and run.publish_url
            and run.status in _UPLOAD_NOOP_STATUSES
        ):
            return {
                "run_id": run.id,
                "status": run.status,
                "current_stage": run.current_stage,
                "publish_video_id": run.publish_video_id,
                "publish_url": run.publish_url,
                "noop": True,
            }

        if run.status == "queued_for_upload":
            run = await transition_run(db, run, "uploading")

        await publish_job_event(
            job_id=run.id,
            status=run.status,
            stage=run.current_stage,
            job_type=run.lane,
            source="worker",
            metadata={"topic_input": run.topic_input},
        )

        prompt_package = PromptPackage.model_validate(run.prompt_package_json or {})
        task = PublishTask(
            job_id=str(run.id),
            video_path=run.video_asset_uri or "",
            platform="youtube",
            account_id=run.account_id or 0,
            caption=prompt_package.hook,
            hashtags=prompt_package.youtube_tags,
            title=prompt_package.youtube_title,
            metadata={
                "description": prompt_package.youtube_description,
                "thumbnail_path": run.thumbnail_asset_uri,
                "privacy": "unlisted",
            },
        )
        result = await execute_publish_task(task)
        if not result.success:
            run = await record_failure(
                db,
                run,
                error_code="youtube_publish_failed",
                error_message=result.error or "YouTube upload failed",
            )
            run.publish_status = "failed"
            await db.commit()
            await db.refresh(run)
            await publish_job_event(
                job_id=run.id,
                status=run.status,
                stage=run.current_stage,
                job_type=run.lane,
                source="worker",
                error_message=run.error_message,
                metadata={"topic_input": run.topic_input},
            )
            return {
                "run_id": run.id,
                "status": run.status,
                "current_stage": run.current_stage,
                "error": run.error_message,
            }

        run.publish_status = "published"
        run.publish_video_id = result.post_id
        run.publish_url = result.url
        run.error_code = None
        run.error_message = None
        await db.commit()
        await db.refresh(run)

        run = await transition_run(db, run, "published")

        await publish_job_event(
            job_id=run.id,
            status=run.status,
            stage=run.current_stage,
            job_type=run.lane,
            source="worker",
            metadata={
                "topic_input": run.topic_input,
                "publish_video_id": run.publish_video_id,
                "publish_url": run.publish_url,
            },
        )
        return {
            "run_id": run.id,
            "status": run.status,
            "current_stage": run.current_stage,
            "publish_video_id": run.publish_video_id,
            "publish_url": run.publish_url,
        }


def upload_content_run_to_youtube(run_id: int) -> dict[str, Any]:
    result = _upload_content_run_to_youtube_async(run_id)
    return run_async(result) if inspect.isawaitable(result) else result


try:
    from core.workers.celery_app import app as celery_app

    if hasattr(celery_app, "task"):
        celery_app.task(name="core.workers.publish_worker.upload_content_run_to_youtube")(upload_content_run_to_youtube)
except Exception:  # pragma: no cover
    pass
