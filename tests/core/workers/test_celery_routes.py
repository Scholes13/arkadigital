from core.workers.celery_app import (
    QUEUE_ANALYTICS,
    QUEUE_CLIP,
    QUEUE_PUBLISH,
    QUEUE_VIDEOGEN,
    app,
    get_celery_config,
)
from core.workers.scheduler import get_beat_schedule


def test_content_run_tasks_route_to_correct_queues():
    config = get_celery_config()
    routes = config["task_routes"]

    assert routes["core.workers.analytics_worker.plan_content_run"]["queue"] == QUEUE_ANALYTICS
    assert routes["core.workers.videogen_worker.generate_content_run_video"]["queue"] == QUEUE_VIDEOGEN
    assert routes["core.workers.videogen_worker.edit_content_run_video"]["queue"] == QUEUE_CLIP
    assert routes["core.workers.analytics_worker.review_content_run_video"]["queue"] == QUEUE_ANALYTICS
    assert routes["core.workers.publish_worker.upload_content_run_to_youtube"]["queue"] == QUEUE_PUBLISH


def test_scheduler_tasks_are_registered_with_celery_app():
    if not hasattr(app, "tasks"):
        import pytest

        pytest.skip("Celery is not installed in this environment")

    registered_names = set(app.tasks.keys())
    beat_task_names = {entry["task"] for entry in get_beat_schedule().values()}

    assert beat_task_names.issubset(registered_names)


def test_scheduler_entries_include_explicit_queue_options():
    schedule = get_beat_schedule()

    assert schedule["heartbeat-30min"]["options"]["queue"] == QUEUE_ANALYTICS
    assert schedule["trend-analysis-1h"]["options"]["queue"] == QUEUE_ANALYTICS
    assert schedule["performance-scrape-6h"]["options"]["queue"] == QUEUE_ANALYTICS
    assert schedule["credit-check-1h"]["options"]["queue"] == QUEUE_VIDEOGEN
    assert schedule["prune-old-metrics-daily"]["options"]["queue"] == QUEUE_ANALYTICS
