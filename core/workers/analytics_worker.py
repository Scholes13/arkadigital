"""Analytics Worker — Celery tasks for metrics scraping, trend analysis, heartbeat.

Handles periodic analytics jobs:
  - run_heartbeat: Execute the heartbeat checklist
  - analyze_trends: Scrape and analyze trending topics
  - scrape_performance: Scrape post metrics
  - prune_old_metrics: Delete metrics older than 30 days
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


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
            result = {"items_checked": 0}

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
            result = {"trends_found": 0}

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
            result = {"posts_scraped": 0}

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
            result = {"pruned": 0}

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
