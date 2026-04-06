from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

_TASK_BY_STAGE = {
    "queued_for_generation": "core.workers.videogen_worker.generate_content_run_video",
    "queued_for_edit": "core.workers.videogen_worker.edit_content_run_video",
    "queued_for_review": "core.workers.analytics_worker.review_content_run_video",
    "queued_for_upload": "core.workers.publish_worker.upload_content_run_to_youtube",
}


def task_name_for_stage(stage: str) -> str:
    if stage not in _TASK_BY_STAGE:
        raise KeyError(f"No content-run task registered for stage: {stage}")
    return _TASK_BY_STAGE[stage]


async def enqueue_content_run_stage(stage: str, run_id: int) -> bool | None:
    if os.getenv("PYTEST_CURRENT_TEST") or os.getenv("ARKA_DISABLE_TASK_QUEUE") == "1":
        return None

    task_name = task_name_for_stage(stage)
    try:
        from core.workers.celery_app import app as celery_app

        if hasattr(celery_app, "send_task"):
            celery_app.send_task(task_name, args=[run_id])
            return True
    except Exception as exc:  # pragma: no cover
        logger.warning(
            "Failed to enqueue content run %s for stage %s (%s): %s",
            run_id,
            stage,
            task_name,
            exc,
        )
        return False

    logger.warning(
        "Celery app does not support send_task while enqueueing content run %s for stage %s (%s)",
        run_id,
        stage,
        task_name,
    )
    return False
