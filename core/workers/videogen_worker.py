"""VideoGen Worker — Celery task for AI video generation.

Receives job parameters, calls VideoGenRouter, updates job status.
"""

from __future__ import annotations

import inspect
import json
import logging
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.videogen.adapters.base import BudgetMode
from shared.async_runtime import run_async

logger = logging.getLogger(__name__)

_GENERATE_NOOP_STATUSES = {
    "generating",
    "queued_for_edit",
    "editing",
    "queued_for_review",
    "reviewing",
    "queued_for_upload",
    "uploading",
    "published",
    "failed",
}
_EDIT_NOOP_STATUSES = {"editing", "queued_for_review", "reviewing", "queued_for_upload", "uploading", "published", "failed"}


def _rewrite_chain_manifest(
    manifest_path: str,
    *,
    persisted_segment_paths: list[str],
) -> str:
    with open(manifest_path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)

    segments = list(payload.get("segments", []))
    for index, segment in enumerate(segments):
        if index < len(persisted_segment_paths):
            segment["file_path"] = persisted_segment_paths[index]
    payload["segments"] = segments

    tmp_dir = Path(tempfile.mkdtemp(prefix="arka_manifest_"))
    normalized_path = tmp_dir / "chain_manifest.json"
    with open(normalized_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)
    return str(normalized_path)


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
    segment_paths: list[str] = field(default_factory=list)
    manifest_path: str | None = None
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
            result = await _default_generate_videogen_task(task)

        if status_fn:
            await status_fn(task.job_id, "completed")

        return VideoGenTaskResult(
            job_id=task.job_id,
            success=True,
            output_path=result.get("output_path", ""),
            model_used=result.get("model_used", ""),
            credits_used=result.get("credits_used", 0.0),
            segment_paths=list(result.get("segment_paths", [])),
            manifest_path=result.get("manifest_path"),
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


async def _default_generate_videogen_task(task: VideoGenTask) -> dict[str, Any]:
    from core.videogen.router import VideoGenRouter
    from core.videogen.scene_chain import SceneChainPipeline
    from shared.config import settings
    from shared.db.session import async_session

    rows = []
    account_id = task.metadata.get("videogen_account_id") if isinstance(task.metadata, dict) else None
    provider_allowlist = ["flow"]

    async with async_session() as db:
        from apps.api.src.models.videogen_account import VideoGenAccount
        from sqlalchemy import select

        stmt = select(VideoGenAccount).where(VideoGenAccount.status == "active")
        stmt = stmt.where(VideoGenAccount.provider.in_(provider_allowlist))
        if account_id:
            stmt = stmt.where(VideoGenAccount.id == int(account_id))
        result = await db.execute(stmt.order_by(VideoGenAccount.priority.asc(), VideoGenAccount.id.asc()))
        rows = list(result.scalars().all())

    if not rows:
        raise RuntimeError("No active Flow video-gen accounts configured")

    from core.videogen.account_pool import AccountPool

    pool = AccountPool()
    loaded = pool.load_database_accounts(
        rows,
        encryption_key=settings.CREDENTIAL_ENCRYPTION_KEY,
    )
    if loaded == 0:
        raise RuntimeError("No usable video-gen accounts could be loaded")

    router = VideoGenRouter(pool=pool)
    pipeline = SceneChainPipeline(router=router)

    budget_mode = _parse_budget_mode(task.budget_mode)
    segment_prompts = task.metadata.get("segment_prompts") if isinstance(task.metadata, dict) else None
    prompts = segment_prompts or [task.prompt]
    chain_result = await pipeline.generate_chained(
        prompts,
        segment_duration=task.duration,
        budget_mode=budget_mode,
        style_hint=str(task.metadata.get("style_hint", "")) or None,
        request_extra={"provider_allowlist": provider_allowlist},
        stop_on_first_error=True,
    )

    if chain_result.errors:
        raise RuntimeError(chain_result.errors[0])

    if not chain_result.segments or not chain_result.segments[0].segment.file_path:
        raise RuntimeError("Video generation completed without a local asset")

    first_segment = chain_result.segments[0]
    segment_paths = [
        chained.segment.file_path
        for chained in chain_result.segments
        if chained.segment.file_path
    ]
    manifest_path = None
    if segment_paths and getattr(pipeline, "output_dir", None):
        manifest_path = str(pipeline.output_dir) + "/chain_manifest.json"
        with open(manifest_path, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "segments": [
                        {
                            "segment_index": chained.index + 1,
                            "file_path": chained.segment.file_path,
                            "duration_seconds": chained.segment.duration,
                            "prompt": chained.segment.prompt,
                            "reference_image": chained.segment.reference_image,
                            "model": chained.segment.model,
                        }
                        for chained in chain_result.segments
                        if chained.segment.file_path
                    ],
                    "total_cost": chain_result.total_cost,
                    "model": first_segment.generation_result.raw.get("model", task.model or "auto"),
                    "provider": "flow",
                },
                handle,
            )
    return {
        "output_path": first_segment.segment.file_path,
        "model_used": first_segment.generation_result.raw.get("model", task.model or "auto"),
        "credits_used": round(chain_result.total_cost, 4),
        "segment_paths": segment_paths,
        "manifest_path": manifest_path,
    }


def _parse_budget_mode(raw: str | None) -> BudgetMode:
    try:
        return BudgetMode(raw or BudgetMode.STANDARD.value)
    except ValueError:
        return BudgetMode.STANDARD


async def check_all_credits(
    check_fn: Any | None = None,
) -> dict[str, Any]:
    """Check credits for all video gen accounts."""
    if check_fn:
        return await check_fn()
    return {"status": "no_checker_configured"}


async def _generate_content_run_video_async(run_id: int) -> dict[str, Any]:
    from apps.api.src.services.content_runs import load_run, record_failure, transition_run
    from core.pipeline.contracts import PromptPackage
    from core.workers.content_run_dispatch import enqueue_content_run_stage
    from shared.db.session import async_session
    from shared.job_events import publish_job_event
    from shared.pipeline_assets import persist_asset

    async with async_session() as db:
        run = await load_run(db, run_id)
        if run is None:
            raise ValueError(f"Content run {run_id} not found")

        if run.video_asset_uri and run.status in _GENERATE_NOOP_STATUSES:
            return {
                "run_id": run.id,
                "status": run.status,
                "current_stage": run.current_stage,
                "video_asset_uri": run.video_asset_uri,
                "model_used": "",
                "credits_used": 0.0,
                "noop": True,
            }

        if run.status == "queued_for_generation":
            run = await transition_run(db, run, "generating")

        await publish_job_event(
            job_id=run.id,
            status=run.status,
            stage=run.current_stage,
            job_type=run.lane,
            source="worker",
            metadata={"topic_input": run.topic_input},
        )

        try:
            prompt_package = PromptPackage.model_validate(run.prompt_package_json or {})
        except Exception as exc:
            run = await record_failure(
                db,
                run,
                error_code="videogen_invalid_prompt_package",
                error_message=str(exc),
            )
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

        first_segment = prompt_package.segment_prompts[0]
        task = VideoGenTask(
            job_id=str(run.id),
            prompt=first_segment.prompt,
            model=(prompt_package.provider_preferences or [""])[0],
            duration=first_segment.duration_seconds,
            niche_id=run.niche_key or "",
            budget_mode="standard",
            metadata={
                "content_run_id": run.id,
                "style_hint": prompt_package.visual_concept,
                "videogen_account_id": run.account_id,
                "segment_prompts": [segment.model_dump(mode="json") for segment in prompt_package.segment_prompts],
            },
        )
        result = await execute_videogen_task(task)
        if not result.success:
            run = await record_failure(
                db,
                run,
                error_code="videogen_generation_failed",
                error_message=result.error or "Video generation failed",
            )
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

        try:
            result_segment_paths = list(getattr(result, "segment_paths", []) or [])
            result_manifest_path = getattr(result, "manifest_path", None)
            persisted_segment_paths: list[str] = []
            for index, segment_path in enumerate(result_segment_paths):
                persisted_segment_paths.append(
                    persist_asset(
                        segment_path,
                        run_id=run.id,
                        stage="generated",
                        filename=f"seg{index}.mp4",
                    )
                )

            if result_manifest_path:
                normalized_manifest_path = _rewrite_chain_manifest(
                    result_manifest_path,
                    persisted_segment_paths=persisted_segment_paths,
                )
                persist_asset(
                    normalized_manifest_path,
                    run_id=run.id,
                    stage="generated",
                    filename="chain_manifest.json",
                )

            persisted_video_path = (
                persisted_segment_paths[0]
                if persisted_segment_paths
                else persist_asset(
                    result.output_path,
                    run_id=run.id,
                    stage="generated",
                )
            )
        except FileNotFoundError as exc:
            run = await record_failure(
                db,
                run,
                error_code="videogen_asset_persist_failed",
                error_message=str(exc),
            )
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

        run.video_asset_uri = persisted_video_path
        run.error_code = None
        run.error_message = None
        await db.commit()
        await db.refresh(run)

        run = await transition_run(db, run, "queued_for_edit")
        dispatch_result = await enqueue_content_run_stage(run.status, run.id)
        if dispatch_result is False:
            run = await record_failure(
                db,
                run,
                error_code="edit_enqueue_failed",
                error_message=f"Failed to enqueue content run {run.id} for stage {run.status}",
            )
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
                "video_asset_uri": run.video_asset_uri,
                "model_used": result.model_used,
                "credits_used": result.credits_used,
                "error": run.error_message,
            }

        await publish_job_event(
            job_id=run.id,
            status=run.status,
            stage=run.current_stage,
            job_type=run.lane,
            source="worker",
            metadata={
                "topic_input": run.topic_input,
                "video_asset_uri": run.video_asset_uri,
                "model_used": result.model_used,
            },
        )
        return {
            "run_id": run.id,
            "status": run.status,
            "current_stage": run.current_stage,
            "video_asset_uri": run.video_asset_uri,
            "model_used": result.model_used,
            "credits_used": result.credits_used,
        }


def generate_content_run_video(run_id: int) -> dict[str, Any]:
    result = _generate_content_run_video_async(run_id)
    return run_async(result) if inspect.isawaitable(result) else result


async def _edit_content_run_video_async(run_id: int) -> dict[str, Any]:
    from apps.api.src.services.content_runs import load_run, record_failure, transition_run
    from core.pipeline.edit_service import EditService
    from core.workers.content_run_dispatch import enqueue_content_run_stage
    from shared.db.session import async_session
    from shared.job_events import publish_job_event
    from shared.pipeline_assets import persist_asset

    async with async_session() as db:
        run = await load_run(db, run_id)
        if run is None:
            raise ValueError(f"Content run {run_id} not found")

        if run.video_asset_uri and run.thumbnail_asset_uri and run.status in _EDIT_NOOP_STATUSES:
            return {
                "run_id": run.id,
                "status": run.status,
                "current_stage": run.current_stage,
                "video_asset_uri": run.video_asset_uri,
                "thumbnail_asset_uri": run.thumbnail_asset_uri,
                "noop": True,
            }

        if run.status == "queued_for_edit":
            run = await transition_run(db, run, "editing")

        await publish_job_event(
            job_id=run.id,
            status=run.status,
            stage=run.current_stage,
            job_type=run.lane,
            source="worker",
            metadata={"topic_input": run.topic_input},
        )

        try:
            prepared = await EditService().prepare_publish_asset(
                run.video_asset_uri or "",
                run_id=run.id,
            )
        except Exception as exc:
            run = await record_failure(
                db,
                run,
                error_code="edit_prepare_failed",
                error_message=str(exc),
            )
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

        try:
            persisted_video_path = persist_asset(
                prepared.output_path,
                run_id=run.id,
                stage="edited",
                filename="final.mp4",
            )
            persisted_thumbnail_path = persist_asset(
                prepared.thumbnail_path,
                run_id=run.id,
                stage="edited",
                filename="thumbnail.png",
            )
        except FileNotFoundError as exc:
            run = await record_failure(
                db,
                run,
                error_code="edit_asset_persist_failed",
                error_message=str(exc),
            )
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

        run.video_asset_uri = persisted_video_path
        run.thumbnail_asset_uri = persisted_thumbnail_path
        run.error_code = None
        run.error_message = None
        await db.commit()
        await db.refresh(run)

        run = await transition_run(db, run, "queued_for_review")
        dispatch_result = await enqueue_content_run_stage(run.status, run.id)
        if dispatch_result is False:
            run = await record_failure(
                db,
                run,
                error_code="review_enqueue_failed",
                error_message=f"Failed to enqueue content run {run.id} for stage {run.status}",
            )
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
                "video_asset_uri": run.video_asset_uri,
                "thumbnail_asset_uri": run.thumbnail_asset_uri,
                "error": run.error_message,
            }

        await publish_job_event(
            job_id=run.id,
            status=run.status,
            stage=run.current_stage,
            job_type=run.lane,
            source="worker",
            metadata={
                "topic_input": run.topic_input,
                "video_asset_uri": run.video_asset_uri,
                "thumbnail_asset_uri": run.thumbnail_asset_uri,
            },
        )
        return {
            "run_id": run.id,
            "status": run.status,
            "current_stage": run.current_stage,
            "video_asset_uri": run.video_asset_uri,
            "thumbnail_asset_uri": run.thumbnail_asset_uri,
        }


def edit_content_run_video(run_id: int) -> dict[str, Any]:
    result = _edit_content_run_video_async(run_id)
    return run_async(result) if inspect.isawaitable(result) else result


def check_all_credits_task() -> dict[str, Any]:
    return run_async(check_all_credits())


try:
    from core.workers.celery_app import app as celery_app

    if hasattr(celery_app, "task"):
        celery_app.task(name="core.workers.videogen_worker.check_all_credits_task")(check_all_credits_task)
        celery_app.task(name="core.workers.videogen_worker.generate_content_run_video")(generate_content_run_video)
        celery_app.task(name="core.workers.videogen_worker.edit_content_run_video")(edit_content_run_video)
except Exception:  # pragma: no cover
    pass
