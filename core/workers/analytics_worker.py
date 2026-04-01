"""Analytics Worker — Celery tasks for metrics scraping, trend analysis, heartbeat.

Handles periodic analytics jobs:
  - run_heartbeat: Execute the heartbeat checklist
  - analyze_trends: Scrape and analyze trending topics
  - scrape_performance: Scrape post metrics
  - prune_old_metrics: Delete metrics older than 30 days
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from shared.observability import log_event

logger = logging.getLogger(__name__)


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


def process_analyze_job(job_id: int) -> dict[str, Any]:
    """Celery entrypoint for an analyze job row."""
    return asyncio.run(_process_analyze_job_async(job_id))


try:
    from core.workers.celery_app import app as celery_app

    if hasattr(celery_app, "task"):
        celery_app.task(name="core.workers.analytics_worker.process_analyze_job")(process_analyze_job)
except Exception:  # pragma: no cover
    # Keep module importable in test envs without celery runtime.
    pass
