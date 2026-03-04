"""Celery Beat Scheduler — periodic task schedule.

Defines the beat schedule for:
  - Heartbeat (every 30 min)
  - Trend analysis (every hour)
  - Performance scrape (every 6 hours)
  - Credit check (every hour at :30)
  - Prune old metrics (daily at 3 AM)
"""

from __future__ import annotations

from typing import Any


def get_beat_schedule() -> dict[str, dict[str, Any]]:
    """Return the Celery Beat schedule configuration.

    Uses crontab-compatible dict format so that it works
    both with real Celery and in unit tests without Celery.
    """
    return {
        "heartbeat-30min": {
            "task": "core.workers.analytics_worker.run_heartbeat",
            "schedule": {"minute": "*/30"},
            "description": "Run heartbeat checklist every 30 minutes",
        },
        "trend-analysis-1h": {
            "task": "core.workers.analytics_worker.analyze_trends",
            "schedule": {"minute": "0"},
            "description": "Analyze trends every hour",
        },
        "performance-scrape-6h": {
            "task": "core.workers.analytics_worker.scrape_performance",
            "schedule": {"minute": "0", "hour": "*/6"},
            "description": "Scrape post metrics every 6 hours",
        },
        "credit-check-1h": {
            "task": "core.workers.videogen_worker.check_all_credits",
            "schedule": {"minute": "30"},
            "description": "Check video gen credits every hour at :30",
        },
        "prune-old-metrics-daily": {
            "task": "core.workers.analytics_worker.prune_old_metrics",
            "schedule": {"minute": "0", "hour": "3"},
            "description": "Prune metrics older than 30 days daily at 3 AM",
        },
    }


def get_schedule_summary() -> list[dict[str, str]]:
    """Get a human-readable summary of the schedule."""
    schedule = get_beat_schedule()
    return [
        {
            "name": name,
            "task": entry["task"],
            "description": entry.get("description", ""),
        }
        for name, entry in schedule.items()
    ]
