"""Tests for Celery workers, app config, and scheduler."""

import asyncio

import pytest

from core.workers.celery_app import (
    ALL_QUEUES,
    QUEUE_ANALYTICS,
    QUEUE_CLIP,
    QUEUE_PUBLISH,
    QUEUE_VIDEOGEN,
    get_celery_config,
)
from core.workers.clip_worker import ClipTask, ClipTaskResult, execute_clip_task
from core.workers.videogen_worker import (
    VideoGenTask,
    VideoGenTaskResult,
    check_all_credits,
    edit_content_run_video,
    execute_videogen_task,
    generate_content_run_video,
)
from core.workers.publish_worker import (
    PublishTask,
    PublishTaskResult,
    execute_publish_task,
    upload_content_run_to_youtube,
)
from core.workers.analytics_worker import (
    AnalyticsTaskResult,
    analyze_trends,
    plan_content_run,
    prune_old_metrics,
    review_content_run_video,
    run_heartbeat,
    scrape_performance,
)
from core.workers.scheduler import get_beat_schedule, get_schedule_summary


# ===================================================================
# Celery App Config
# ===================================================================


class TestCeleryConfig:
    def test_default_config(self):
        config = get_celery_config()
        assert "broker_url" in config
        assert "result_backend" in config
        assert "task_queues" in config
        assert len(config["task_queues"]) == 4

    def test_custom_urls(self):
        config = get_celery_config(
            broker_url="redis://custom:6379/1",
            result_backend="redis://custom:6379/2",
        )
        assert config["broker_url"] == "redis://custom:6379/1"
        assert config["result_backend"] == "redis://custom:6379/2"

    def test_all_queues_present(self):
        config = get_celery_config()
        for queue in ALL_QUEUES:
            assert queue in config["task_queues"]

    def test_task_routes(self):
        config = get_celery_config()
        routes = config["task_routes"]
        assert "core.workers.clip_worker.*" in routes
        assert "core.workers.videogen_worker.*" in routes
        assert "core.workers.publish_worker.*" in routes
        assert "core.workers.analytics_worker.*" in routes

    def test_queue_constants(self):
        assert QUEUE_CLIP == "clip"
        assert QUEUE_VIDEOGEN == "videogen"
        assert QUEUE_PUBLISH == "publish"
        assert QUEUE_ANALYTICS == "analytics"


# ===================================================================
# Clip Worker
# ===================================================================


class TestClipWorker:
    @pytest.mark.asyncio
    async def test_execute_success(self):
        async def mock_clip(task):
            return {"output_path": f"/tmp/{task.job_id}.mp4"}

        statuses = []

        async def mock_status(job_id, status):
            statuses.append(status)

        task = ClipTask(job_id="j1", source_url="https://yt.com/v1")
        result = await execute_clip_task(task, clip_fn=mock_clip, status_fn=mock_status)

        assert result.success
        assert result.output_path == "/tmp/j1.mp4"
        assert statuses == ["running", "completed"]

    @pytest.mark.asyncio
    async def test_execute_failure(self):
        async def failing_clip(task):
            raise RuntimeError("Download failed")

        statuses = []

        async def mock_status(job_id, status):
            statuses.append(status)

        task = ClipTask(job_id="j1", source_url="https://yt.com/v1")
        result = await execute_clip_task(task, clip_fn=failing_clip, status_fn=mock_status)

        assert not result.success
        assert "Download failed" in result.error
        assert "failed" in statuses

    @pytest.mark.asyncio
    async def test_execute_default(self):
        task = ClipTask(job_id="j1", source_url="url")
        result = await execute_clip_task(task)
        assert result.success

    def test_clip_task_defaults(self):
        t = ClipTask(job_id="j1", source_url="url")
        assert t.crop_vertical is True
        assert t.start_time is None


# ===================================================================
# VideoGen Worker
# ===================================================================


class TestVideoGenWorker:
    @pytest.mark.asyncio
    async def test_execute_success(self):
        async def mock_gen(task):
            return {"output_path": "/tmp/gen.mp4", "model_used": "kling_3.0", "credits_used": 2.5}

        task = VideoGenTask(job_id="j1", prompt="A cat")
        result = await execute_videogen_task(task, generate_fn=mock_gen)

        assert result.success
        assert result.model_used == "kling_3.0"
        assert result.credits_used == 2.5

    @pytest.mark.asyncio
    async def test_execute_failure(self):
        async def failing_gen(task):
            raise RuntimeError("GPU OOM")

        task = VideoGenTask(job_id="j1", prompt="A cat")
        result = await execute_videogen_task(task, generate_fn=failing_gen)

        assert not result.success
        assert "GPU OOM" in result.error

    @pytest.mark.asyncio
    async def test_check_credits(self):
        async def mock_check():
            return {"total_credits": 100, "used": 30}

        result = await check_all_credits(check_fn=mock_check)
        assert result["total_credits"] == 100

    @pytest.mark.asyncio
    async def test_check_credits_default(self):
        result = await check_all_credits()
        assert "no_checker_configured" in result["status"]

    @pytest.mark.asyncio
    async def test_execute_default_delegates_to_runtime_generator(self, monkeypatch):
        async def fake_default(task):
            return {
                "output_path": "/tmp/runtime.mp4",
                "model_used": "wan_2.6",
                "credits_used": 0.25,
            }

        monkeypatch.setattr(
            "core.workers.videogen_worker._default_generate_videogen_task",
            fake_default,
        )

        task = VideoGenTask(job_id="j1", prompt="A cat")
        result = await execute_videogen_task(task)

        assert result.success
        assert result.output_path == "/tmp/runtime.mp4"
        assert result.model_used == "wan_2.6"

    def test_generate_content_run_video_wrapper(self, monkeypatch):
        monkeypatch.setattr(
            "core.workers.videogen_worker._generate_content_run_video_async",
            lambda run_id: {"run_id": run_id, "status": "generating"},
        )

        result = generate_content_run_video(11)

        assert result == {"run_id": 11, "status": "generating"}

    def test_generate_content_run_video_wrapper_reuses_async_runtime(self, monkeypatch):
        async def fake_async(run_id):
            await asyncio.sleep(0)
            return {"run_id": run_id, "loop_id": id(asyncio.get_running_loop())}

        monkeypatch.setattr(
            "core.workers.videogen_worker._generate_content_run_video_async",
            fake_async,
        )

        first = generate_content_run_video(11)
        second = generate_content_run_video(12)

        assert first["loop_id"] == second["loop_id"]

    def test_edit_content_run_video_wrapper(self, monkeypatch):
        monkeypatch.setattr(
            "core.workers.videogen_worker._edit_content_run_video_async",
            lambda run_id: {"run_id": run_id, "status": "editing"},
        )

        result = edit_content_run_video(22)

        assert result == {"run_id": 22, "status": "editing"}


# ===================================================================
# Publish Worker
# ===================================================================


class TestPublishWorker:
    @pytest.mark.asyncio
    async def test_execute_success(self):
        async def mock_pub(task):
            return {"post_id": "p123", "url": "https://tiktok.com/p123"}

        task = PublishTask(job_id="j1", video_path="/tmp/v.mp4", platform="tiktok")
        result = await execute_publish_task(task, publish_fn=mock_pub)

        assert result.success
        assert result.post_id == "p123"
        assert "tiktok.com" in result.url

    @pytest.mark.asyncio
    async def test_execute_failure(self):
        async def failing_pub(task):
            raise RuntimeError("Rate limited")

        task = PublishTask(job_id="j1", video_path="/tmp/v.mp4", platform="tiktok")
        result = await execute_publish_task(task, publish_fn=failing_pub)

        assert not result.success
        assert "Rate limited" in result.error

    @pytest.mark.asyncio
    async def test_execute_default(self):
        async def fake_default(task):
            return {"post_id": "yt_j1", "url": "https://www.youtube.com/watch?v=yt_j1"}

        task = PublishTask(job_id="j1", video_path="/tmp/v.mp4", platform="youtube")
        from core.workers import publish_worker

        original = publish_worker._default_publish_task if hasattr(publish_worker, "_default_publish_task") else None
        publish_worker._default_publish_task = fake_default
        result = await execute_publish_task(task)
        if original is None:
            delattr(publish_worker, "_default_publish_task")
        else:
            publish_worker._default_publish_task = original
        assert result.success
        assert result.post_id == "yt_j1"

    @pytest.mark.asyncio
    async def test_execute_default_rejects_unsupported_platform(self):
        task = PublishTask(job_id="j1", video_path="/tmp/v.mp4", platform="tiktok")

        result = await execute_publish_task(task)

        assert not result.success
        assert "Unsupported publish platform" in (result.error or "")

    def test_upload_content_run_to_youtube_wrapper(self, monkeypatch):
        monkeypatch.setattr(
            "core.workers.publish_worker._upload_content_run_to_youtube_async",
            lambda run_id: {"run_id": run_id, "status": "uploading"},
        )

        result = upload_content_run_to_youtube(33)

        assert result == {"run_id": 33, "status": "uploading"}

    def test_upload_content_run_to_youtube_wrapper_reuses_async_runtime(self, monkeypatch):
        async def fake_async(run_id):
            await asyncio.sleep(0)
            return {"run_id": run_id, "loop_id": id(asyncio.get_running_loop())}

        monkeypatch.setattr(
            "core.workers.publish_worker._upload_content_run_to_youtube_async",
            fake_async,
        )

        first = upload_content_run_to_youtube(33)
        second = upload_content_run_to_youtube(34)

        assert first["loop_id"] == second["loop_id"]


# ===================================================================
# Analytics Worker
# ===================================================================


class TestAnalyticsWorker:
    @pytest.mark.asyncio
    async def test_heartbeat_success(self):
        async def mock_hb():
            return {"items_checked": 9, "actions_taken": 2}

        result = await run_heartbeat(heartbeat_fn=mock_hb)
        assert result.success
        assert result.data["items_checked"] == 9

    @pytest.mark.asyncio
    async def test_heartbeat_failure(self):
        async def failing_hb():
            raise RuntimeError("Redis down")

        result = await run_heartbeat(heartbeat_fn=failing_hb)
        assert not result.success
        assert "Redis down" in result.error

    @pytest.mark.asyncio
    async def test_heartbeat_default(self):
        result = await run_heartbeat()
        assert result.success
        assert "items_checked" in result.data

    @pytest.mark.asyncio
    async def test_heartbeat_default_uses_runtime_bootstrap(self, monkeypatch):
        async def fake_runtime():
            return {"items_checked": 9, "actions_taken": 2, "ok": 7}

        monkeypatch.setattr(
            "core.workers.analytics_worker._run_bootstrapped_heartbeat",
            fake_runtime,
        )

        result = await run_heartbeat()

        assert result.success
        assert result.data["items_checked"] == 9
        assert result.data["actions_taken"] == 2

    @pytest.mark.asyncio
    async def test_analyze_trends_success(self):
        async def mock_analyze(platform, country):
            return {"trends_found": 15}

        result = await analyze_trends(analyze_fn=mock_analyze)
        assert result.success
        assert result.data["trends_found"] == 15

    @pytest.mark.asyncio
    async def test_analyze_trends_failure(self):
        async def failing_analyze(platform, country):
            raise RuntimeError("Scrape blocked")

        result = await analyze_trends(analyze_fn=failing_analyze)
        assert not result.success

    @pytest.mark.asyncio
    async def test_scrape_performance(self):
        async def mock_scrape():
            return {"posts_scraped": 42}

        result = await scrape_performance(scrape_fn=mock_scrape)
        assert result.success
        assert result.data["posts_scraped"] == 42

    @pytest.mark.asyncio
    async def test_scrape_performance_default_includes_synced_niches(self, monkeypatch):
        async def fake_runtime():
            return {"posts_scraped": 3, "synced_niches": ["gaming", "history"]}

        monkeypatch.setattr(
            "core.workers.analytics_worker._run_bootstrapped_performance_scrape",
            fake_runtime,
        )

        result = await scrape_performance()

        assert result.success
        assert result.data["posts_scraped"] == 3
        assert result.data["synced_niches"] == ["gaming", "history"]

    @pytest.mark.asyncio
    async def test_prune_success(self):
        async def mock_prune():
            return {"pruned": 10}

        result = await prune_old_metrics(prune_fn=mock_prune)
        assert result.success
        assert result.data["pruned"] == 10

    @pytest.mark.asyncio
    async def test_prune_failure(self):
        async def failing_prune():
            raise RuntimeError("DB locked")

        result = await prune_old_metrics(prune_fn=failing_prune)
        assert not result.success

    def test_plan_content_run_wrapper(self, monkeypatch):
        monkeypatch.setattr(
            "core.workers.analytics_worker._plan_content_run_async",
            lambda run_id: {"run_id": run_id, "status": "planning"},
        )

        result = plan_content_run(44)

        assert result == {"run_id": 44, "status": "planning"}

    def test_plan_content_run_wrapper_reuses_async_runtime(self, monkeypatch):
        async def fake_async(run_id):
            await asyncio.sleep(0)
            return {"run_id": run_id, "loop_id": id(asyncio.get_running_loop())}

        monkeypatch.setattr(
            "core.workers.analytics_worker._plan_content_run_async",
            fake_async,
        )

        first = plan_content_run(44)
        second = plan_content_run(45)

        assert first["loop_id"] == second["loop_id"]

    def test_review_content_run_video_wrapper(self, monkeypatch):
        monkeypatch.setattr(
            "core.workers.analytics_worker._review_content_run_video_async",
            lambda run_id: {"run_id": run_id, "status": "reviewing"},
        )

        result = review_content_run_video(55)

        assert result == {"run_id": 55, "status": "reviewing"}


# ===================================================================
# Scheduler
# ===================================================================


class TestScheduler:
    def test_beat_schedule_has_all_tasks(self):
        schedule = get_beat_schedule()
        assert "heartbeat-30min" in schedule
        assert "trend-analysis-1h" in schedule
        assert "performance-scrape-6h" in schedule
        assert "credit-check-1h" in schedule
        assert "prune-old-metrics-daily" in schedule

    def test_beat_schedule_structure(self):
        schedule = get_beat_schedule()
        for name, entry in schedule.items():
            assert "task" in entry
            assert "schedule" in entry
            assert isinstance(entry["schedule"], dict)

    def test_schedule_summary(self):
        summary = get_schedule_summary()
        assert len(summary) == 5
        assert all("name" in item for item in summary)
        assert all("task" in item for item in summary)

    def test_heartbeat_every_30_min(self):
        schedule = get_beat_schedule()
        assert schedule["heartbeat-30min"]["schedule"]["minute"] == "*/30"

    def test_prune_daily_3am(self):
        schedule = get_beat_schedule()
        prune = schedule["prune-old-metrics-daily"]["schedule"]
        assert prune["hour"] == "3"
        assert prune["minute"] == "0"

    def test_schedule_uses_registered_sync_task_names(self):
        schedule = get_beat_schedule()
        assert schedule["heartbeat-30min"]["task"] == "core.workers.analytics_worker.run_heartbeat_task"
        assert schedule["trend-analysis-1h"]["task"] == "core.workers.analytics_worker.analyze_trends_task"
        assert schedule["performance-scrape-6h"]["task"] == "core.workers.analytics_worker.scrape_performance_task"
        assert schedule["credit-check-1h"]["task"] == "core.workers.videogen_worker.check_all_credits_task"
        assert schedule["prune-old-metrics-daily"]["task"] == "core.workers.analytics_worker.prune_old_metrics_task"
