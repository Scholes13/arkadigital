"""Celery App Configuration.

Configures the Celery application with dedicated queues per worker type:
  - clip: video clipping tasks
  - videogen: AI video generation tasks
  - publish: content publishing tasks
  - analytics: metrics scraping, trend analysis, heartbeat
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from core.agent.bootstrap import bootstrap_agent_runtime_for_worker
from shared.logging_setup import configure_logging

configure_logging()
logger = logging.getLogger(__name__)

# Queue/exchange names
QUEUE_CLIP = "clip"
QUEUE_VIDEOGEN = "videogen"
QUEUE_PUBLISH = "publish"
QUEUE_ANALYTICS = "analytics"

ALL_QUEUES = [QUEUE_CLIP, QUEUE_VIDEOGEN, QUEUE_PUBLISH, QUEUE_ANALYTICS]


def get_celery_config(
    broker_url: str | None = None,
    result_backend: str | None = None,
) -> dict[str, Any]:
    """Build Celery configuration dict.

    Uses environment variables if explicit values are not provided.
    """
    broker = broker_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
    backend = result_backend or os.getenv("REDIS_URL", "redis://localhost:6379/0")

    return {
        "broker_url": broker,
        "result_backend": backend,
        "task_serializer": "json",
        "result_serializer": "json",
        "accept_content": ["json"],
        "timezone": "UTC",
        "enable_utc": True,
        "task_track_started": True,
        "task_acks_late": True,
        "worker_prefetch_multiplier": 1,
        # Retry defaults — exponential backoff with jitter
        "task_default_retry_delay": 5,
        "task_max_retries": 3,
        "task_retry_backoff": True,       # exponential backoff
        "task_retry_backoff_max": 300,     # max 5 min between retries
        "task_retry_jitter": True,         # add randomness to avoid thundering herd
        # Timeouts — kill hung tasks
        "task_soft_time_limit": 600,       # soft limit 10 min (raises SoftTimeLimitExceeded)
        "task_time_limit": 900,            # hard kill 15 min
        # Result expiry
        "result_expires": 86400,           # 24 hours
        # Ensure worker modules are imported so task registrations are loaded
        "imports": [
            "core.workers.clip_worker",
            "core.workers.videogen_worker",
            "core.workers.publish_worker",
            "core.workers.analytics_worker",
        ],
        "task_queues": {
            QUEUE_CLIP: {"exchange": QUEUE_CLIP, "routing_key": QUEUE_CLIP},
            QUEUE_VIDEOGEN: {"exchange": QUEUE_VIDEOGEN, "routing_key": QUEUE_VIDEOGEN},
            QUEUE_PUBLISH: {"exchange": QUEUE_PUBLISH, "routing_key": QUEUE_PUBLISH},
            QUEUE_ANALYTICS: {"exchange": QUEUE_ANALYTICS, "routing_key": QUEUE_ANALYTICS},
        },
        "task_routes": {
            "core.workers.clip_worker.*": {"queue": QUEUE_CLIP},
            "core.workers.videogen_worker.*": {"queue": QUEUE_VIDEOGEN},
            "core.workers.publish_worker.*": {"queue": QUEUE_PUBLISH},
            "core.workers.analytics_worker.*": {"queue": QUEUE_ANALYTICS},
            "core.workers.analytics_worker.run_heartbeat_task": {"queue": QUEUE_ANALYTICS},
            "core.workers.analytics_worker.analyze_trends_task": {"queue": QUEUE_ANALYTICS},
            "core.workers.analytics_worker.scrape_performance_task": {"queue": QUEUE_ANALYTICS},
            "core.workers.analytics_worker.prune_old_metrics_task": {"queue": QUEUE_ANALYTICS},
            "core.workers.videogen_worker.check_all_credits_task": {"queue": QUEUE_VIDEOGEN},
            "core.workers.analytics_worker.plan_content_run": {"queue": QUEUE_ANALYTICS},
            "core.workers.videogen_worker.generate_content_run_video": {"queue": QUEUE_VIDEOGEN},
            "core.workers.videogen_worker.edit_content_run_video": {"queue": QUEUE_CLIP},
            "core.workers.analytics_worker.review_content_run_video": {"queue": QUEUE_ANALYTICS},
            "core.workers.publish_worker.upload_content_run_to_youtube": {"queue": QUEUE_PUBLISH},
        },
        "task_default_queue": QUEUE_CLIP,
        "task_default_exchange": QUEUE_CLIP,
        "task_default_routing_key": QUEUE_CLIP,
    }


def create_celery_app(
    broker_url: str | None = None,
    result_backend: str | None = None,
) -> Any:
    """Create and configure the Celery application.

    Returns the Celery instance. Imports celery lazily so tests
    that don't have celery installed can still import this module
    for config testing.
    """
    try:
        from celery import Celery
    except ImportError:
        logger.warning("celery not installed — returning config dict only")
        return get_celery_config(broker_url, result_backend)

    app = Celery("arka")
    config = get_celery_config(broker_url, result_backend)
    app.config_from_object(config)

    try:
        from celery.signals import worker_process_init

        @worker_process_init.connect(weak=False)
        def _bootstrap_agent_system_for_worker(**kwargs: Any) -> None:  # noqa: ARG001
            bootstrap_agent_runtime_for_worker()
    except Exception:
        logger.debug("Celery worker bootstrap hook unavailable")

    return app


# Module-level Celery app instance for `celery -A core.workers.celery_app` CLI usage
app = create_celery_app()
