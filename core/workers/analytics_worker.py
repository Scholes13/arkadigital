"""Analytics Worker — Celery tasks for metrics scraping, trend analysis, heartbeat.

Handles periodic analytics jobs:
  - run_heartbeat: Execute the heartbeat checklist
  - analyze_trends: Scrape and analyze trending topics
  - scrape_performance: Scrape post metrics
  - prune_old_metrics: Delete metrics older than 30 days
"""

from __future__ import annotations

import inspect
import logging
from dataclasses import asdict, dataclass
from typing import Any

from shared.async_runtime import run_async
from shared.observability import log_event

logger = logging.getLogger(__name__)

_REVIEW_NOOP_STATUSES = {"reviewing", "queued_for_upload", "uploading", "published", "failed"}


async def _run_bootstrapped_heartbeat() -> dict[str, Any]:
    from core.agent.bootstrap import run_runtime_heartbeat

    return await run_runtime_heartbeat()


async def _run_bootstrapped_trend_analysis(
    platform: str,
    country: str,
) -> dict[str, Any]:
    from core.agent.bootstrap import bootstrap_agent_system

    system = await bootstrap_agent_system()
    snapshot = await system.trend_analyzer.scrape_trending(platform, country)
    return {
        "platform": snapshot.platform,
        "country": snapshot.country,
        "trends_found": len(snapshot.items),
    }


async def _run_bootstrapped_performance_scrape() -> dict[str, Any]:
    from core.agent.bootstrap import bootstrap_agent_system
    from core.agent.analyzer_bridge import sync_tracker_playbooks_to_memory

    system = await bootstrap_agent_system()
    scraped = await system.performance_tracker.scrape_all()
    synced_niches = await sync_tracker_playbooks_to_memory(
        system.performance_tracker,
        system.playbook_builder,
        memory_manager=system.memory,
    )
    return {"posts_scraped": scraped, "synced_niches": synced_niches}


async def _run_bootstrapped_prune() -> dict[str, Any]:
    from core.agent.bootstrap import bootstrap_agent_system

    system = await bootstrap_agent_system()
    pruned = system.performance_tracker.prune_old_metrics()
    return {"pruned": pruned}


@dataclass
class AnalyticsTaskResult:
    """Result of an analytics task."""

    task_name: str
    success: bool
    data: dict[str, Any] | None = None
    error: str | None = None


async def run_heartbeat(
    heartbeat_fn: Any | None = None,
) -> AnalyticsTaskResult:
    """Execute the heartbeat checklist."""
    try:
        if heartbeat_fn:
            result = await heartbeat_fn()
        else:
            result = await _run_bootstrapped_heartbeat()

        return AnalyticsTaskResult(
            task_name="heartbeat",
            success=True,
            data=result if isinstance(result, dict) else {"result": str(result)},
        )
    except Exception as exc:
        logger.error("Heartbeat failed: %s", exc)
        return AnalyticsTaskResult(
            task_name="heartbeat",
            success=False,
            error=str(exc),
        )


async def analyze_trends(
    analyze_fn: Any | None = None,
    platform: str = "tiktok",
    country: str = "US",
) -> AnalyticsTaskResult:
    """Scrape and analyze trending topics."""
    try:
        if analyze_fn:
            result = await analyze_fn(platform, country)
        else:
            result = await _run_bootstrapped_trend_analysis(platform, country)

        return AnalyticsTaskResult(
            task_name="analyze_trends",
            success=True,
            data=result if isinstance(result, dict) else {"result": str(result)},
        )
    except Exception as exc:
        logger.error("Trend analysis failed: %s", exc)
        return AnalyticsTaskResult(
            task_name="analyze_trends",
            success=False,
            error=str(exc),
        )


async def scrape_performance(
    scrape_fn: Any | None = None,
) -> AnalyticsTaskResult:
    """Scrape post metrics for all tracked posts."""
    try:
        if scrape_fn:
            result = await scrape_fn()
        else:
            result = await _run_bootstrapped_performance_scrape()

        return AnalyticsTaskResult(
            task_name="scrape_performance",
            success=True,
            data=result if isinstance(result, dict) else {"result": str(result)},
        )
    except Exception as exc:
        logger.error("Performance scrape failed: %s", exc)
        return AnalyticsTaskResult(
            task_name="scrape_performance",
            success=False,
            error=str(exc),
        )


async def prune_old_metrics(
    prune_fn: Any | None = None,
) -> AnalyticsTaskResult:
    """Delete metrics older than 30 days."""
    try:
        if prune_fn:
            result = await prune_fn()
        else:
            result = await _run_bootstrapped_prune()

        return AnalyticsTaskResult(
            task_name="prune_old_metrics",
            success=True,
            data=result if isinstance(result, dict) else {"result": str(result)},
        )
    except Exception as exc:
        logger.error("Prune failed: %s", exc)
        return AnalyticsTaskResult(
            task_name="prune_old_metrics",
            success=False,
            error=str(exc),
        )


async def _process_analyze_job_async(job_id: int) -> dict[str, Any]:
    """Load a DB job row, execute an analytics task, and persist status."""
    from apps.api.src.models.job import Job
    from shared.job_events import publish_job_event
    from shared.db.session import async_session

    async with async_session() as db:
        job = await db.get(Job, job_id)
        if job is None:
            raise ValueError(f"Job {job_id} not found")

        metadata = job.metadata_ or {}
        analyze_type = str(metadata.get("analyze_type", "heartbeat")).lower()

        job.status = "processing"
        job.error_message = None
        await db.commit()
        log_event(
            logger,
            "job.worker.status",
            level="info",
            job_id=job.id,
            job_type=job.type,
            status=job.status,
            source="worker.analytics",
        )
        await publish_job_event(
            job_id=job.id,
            status=job.status,
            job_type=job.type,
            source="worker",
        )

        if analyze_type == "trends":
            result = await analyze_trends(
                platform=str(metadata.get("platform", "tiktok")),
                country=str(metadata.get("country", "US")),
            )
        elif analyze_type == "performance":
            result = await scrape_performance()
        elif analyze_type == "prune":
            result = await prune_old_metrics()
        else:
            result = await run_heartbeat()

        if result.success:
            job.status = "completed"
            merged = dict(metadata)
            merged["analyze_result"] = result.data or {}
            job.metadata_ = merged
            job.error_message = None
        else:
            job.status = "failed"
            job.error_message = result.error

        await db.commit()
        await db.refresh(job)
        log_event(
            logger,
            "job.worker.status",
            level="info",
            job_id=job.id,
            job_type=job.type,
            status=job.status,
            source="worker.analytics",
            error=job.error_message,
            output_path=job.output_path,
        )
        await publish_job_event(
            job_id=job.id,
            status=job.status,
            job_type=job.type,
            source="worker",
            error_message=job.error_message,
            output_path=job.output_path,
            metadata=job.metadata_,
        )
        return {
            "job_id": job.id,
            "status": job.status,
            "output_path": job.output_path,
            "error": job.error_message,
        }


async def _plan_content_run_async(run_id: int) -> dict[str, Any]:
    from apps.api.src.services.content_runs import load_run, record_failure, transition_run
    from core.pipeline.planning_service import PlanningService
    from core.workers.content_run_dispatch import enqueue_content_run_stage
    from shared.db.session import async_session
    from shared.job_events import publish_job_event

    async with async_session() as db:
        run = await load_run(db, run_id)
        if run is None:
            raise ValueError(f"Content run {run_id} not found")

        if run.status == "planned":
            run = await transition_run(db, run, "planning")

        await publish_job_event(
            job_id=run.id,
            status=run.status,
            stage=run.current_stage,
            job_type=run.lane,
            source="worker",
            metadata={"topic_input": run.topic_input},
        )

        planner = PlanningService()
        try:
            prompt_package = await planner.build_prompt_package(
                topic_input=run.topic_input,
                lane=run.lane,
                niche_key=run.niche_key,
            )
        except ValueError as exc:
            run = await record_failure(
                db,
                run,
                error_code="planning_invalid_prompt_package",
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

        run.prompt_package_json = prompt_package.model_dump(mode="json")
        run.error_code = None
        run.error_message = None
        await db.commit()
        await db.refresh(run)

        run = await transition_run(db, run, "queued_for_generation")
        dispatch_result = await enqueue_content_run_stage(run.status, run.id)
        if dispatch_result is False:
            run = await record_failure(
                db,
                run,
                error_code="generation_enqueue_failed",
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
                "prompt_package": prompt_package.model_dump(mode="json"),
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
                "youtube_title": prompt_package.youtube_title,
            },
        )
        return {
            "run_id": run.id,
            "status": run.status,
            "current_stage": run.current_stage,
            "prompt_package": prompt_package.model_dump(mode="json"),
        }


def plan_content_run(run_id: int) -> dict[str, Any]:
    result = _plan_content_run_async(run_id)
    return run_async(result) if inspect.isawaitable(result) else result


async def _review_content_run_video_async(run_id: int) -> dict[str, Any]:
    from apps.api.src.services.content_runs import load_run, record_failure, transition_run
    from core.pipeline.contracts import PromptPackage
    from core.pipeline.review_service import ReviewService
    from core.workers.content_run_dispatch import enqueue_content_run_stage
    from shared.db.session import async_session
    from shared.job_events import publish_job_event

    async with async_session() as db:
        run = await load_run(db, run_id)
        if run is None:
            raise ValueError(f"Content run {run_id} not found")

        if run.review_report_json and run.status in _REVIEW_NOOP_STATUSES:
            return {
                "run_id": run.id,
                "status": run.status,
                "current_stage": run.current_stage,
                "review_report": dict(run.review_report_json),
                "noop": True,
            }

        if run.status == "queued_for_review":
            run = await transition_run(db, run, "reviewing")

        await publish_job_event(
            job_id=run.id,
            status=run.status,
            stage=run.current_stage,
            job_type=run.lane,
            source="worker",
            metadata={"topic_input": run.topic_input},
        )

        prompt_package = PromptPackage.model_validate(run.prompt_package_json or {})
        reviewer = ReviewService()
        review_report = await reviewer.review_run(
            prompt_package=prompt_package,
            video_asset_uri=run.video_asset_uri,
            transcript_text=run.transcript_text,
            revision_count=run.revision_count,
            max_revisions=run.max_revisions,
        )
        run.review_report_json = review_report.model_dump(mode="json")

        recommendation = review_report.recommendation
        if recommendation == "approve_for_upload":
            await db.commit()
            await db.refresh(run)
            run = await transition_run(db, run, "queued_for_upload")
            dispatch_result = await enqueue_content_run_stage(run.status, run.id)
            if dispatch_result is False:
                run = await record_failure(
                    db,
                    run,
                    error_code="upload_enqueue_failed",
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
                    "review_report": review_report.model_dump(mode="json"),
                    "error": run.error_message,
                }
        elif recommendation == "revise_metadata":
            updated = dict(run.prompt_package_json or {})
            if not updated.get("youtube_tags"):
                updated["youtube_tags"] = [
                    tag
                    for tag in [run.niche_key or "", "arka autopilot", "youtube shorts"]
                    if tag
                ]
            description = str(updated.get("youtube_description", "")).strip()
            if len(description) < 30:
                updated["youtube_description"] = (
                    description or f"Autopilot-generated short about {run.topic_input}."
                )
            run.prompt_package_json = updated
            await db.commit()
            await db.refresh(run)
            run = await transition_run(db, run, "queued_for_upload")
            dispatch_result = await enqueue_content_run_stage(run.status, run.id)
            if dispatch_result is False:
                run = await record_failure(
                    db,
                    run,
                    error_code="upload_enqueue_failed",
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
                    "review_report": review_report.model_dump(mode="json"),
                    "error": run.error_message,
                }
        elif recommendation == "regenerate_video":
            run.revision_count += 1
            await db.commit()
            await db.refresh(run)
            run = await transition_run(db, run, "needs_revision")
            await publish_job_event(
                job_id=run.id,
                status=run.status,
                stage=run.current_stage,
                job_type=run.lane,
                source="worker",
                metadata={"topic_input": run.topic_input},
            )
            run = await transition_run(db, run, "queued_for_generation")
            dispatch_result = await enqueue_content_run_stage(run.status, run.id)
            if dispatch_result is False:
                run = await record_failure(
                    db,
                    run,
                    error_code="generation_enqueue_failed",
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
                    "review_report": review_report.model_dump(mode="json"),
                    "error": run.error_message,
                }
        else:
            run = await record_failure(
                db,
                run,
                error_code="review_terminal_failure",
                error_message="; ".join(review_report.failure_reasons)
                or "Review rejected the content run",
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
                "review_report": review_report.model_dump(mode="json"),
                "error": run.error_message,
            }

        await publish_job_event(
            job_id=run.id,
            status=run.status,
            stage=run.current_stage,
            job_type=run.lane,
            source="worker",
            metadata={"topic_input": run.topic_input},
        )
        return {
            "run_id": run.id,
            "status": run.status,
            "current_stage": run.current_stage,
            "review_report": review_report.model_dump(mode="json"),
        }


def review_content_run_video(run_id: int) -> dict[str, Any]:
    result = _review_content_run_video_async(run_id)
    return run_async(result) if inspect.isawaitable(result) else result


def run_heartbeat_task() -> dict[str, Any]:
    return asdict(run_async(run_heartbeat()))


def analyze_trends_task(platform: str = "tiktok", country: str = "US") -> dict[str, Any]:
    return asdict(run_async(analyze_trends(platform=platform, country=country)))


def scrape_performance_task() -> dict[str, Any]:
    return asdict(run_async(scrape_performance()))


def prune_old_metrics_task() -> dict[str, Any]:
    return asdict(run_async(prune_old_metrics()))


def process_analyze_job(job_id: int) -> dict[str, Any]:
    """Celery entrypoint for an analyze job row."""
    return run_async(_process_analyze_job_async(job_id))


try:
    from core.workers.celery_app import app as celery_app

    if hasattr(celery_app, "task"):
        celery_app.task(name="core.workers.analytics_worker.run_heartbeat_task")(run_heartbeat_task)
        celery_app.task(name="core.workers.analytics_worker.analyze_trends_task")(analyze_trends_task)
        celery_app.task(name="core.workers.analytics_worker.scrape_performance_task")(scrape_performance_task)
        celery_app.task(name="core.workers.analytics_worker.prune_old_metrics_task")(prune_old_metrics_task)
        celery_app.task(name="core.workers.analytics_worker.plan_content_run")(plan_content_run)
        celery_app.task(name="core.workers.analytics_worker.review_content_run_video")(review_content_run_video)
        celery_app.task(name="core.workers.analytics_worker.process_analyze_job")(process_analyze_job)
except Exception:  # pragma: no cover
    # Keep module importable in test envs without celery runtime.
    pass
