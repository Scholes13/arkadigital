"""
Full Pipeline Integration Test
===============================
End-to-end test: Clip extraction → Composition → Publish → Track → Learn.

Uses mocked external APIs (yt-dlp, ffmpeg, Playwright) but exercises real
internal logic paths with correct method signatures.
"""

import json
import os
import tempfile
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from google.oauth2.credentials import Credentials


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_account(account_id=1, platform="youtube", username="test_user"):
    return {
        "id": account_id,
        "platform": platform,
        "username": username,
        "status": "active",
        "encrypted_credentials": "enc_data",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def _make_videogen_account(vga_id=1, account_id=1):
    return {
        "id": vga_id,
        "account_id": account_id,
        "provider": "fal",
        "layer": 0,
        "api_key_enc": "enc_key",
        "credits_remaining": 100,
        "daily_budget": 50,
        "daily_used": 0,
        "status": "active",
    }


def _make_niche(niche_id=1):
    return {
        "id": niche_id,
        "name": "Gaming Highlights",
        "description": "Top gaming clips",
        "keywords": ["gaming", "highlights", "esports"],
        "watchlist_channels": ["https://youtube.com/c/gaming"],
    }


# ---------------------------------------------------------------------------
# Test: Full Clip → Compose → Publish Pipeline
# ---------------------------------------------------------------------------


class TestFullClipPipeline:
    """Test the complete clip extraction → composition → publish flow."""

    @pytest.mark.asyncio
    async def test_clip_extraction_download_video(self):
        """Step 1a: Download a full video from a YouTube URL."""
        from core.engines.clip_engine import ClipEngine

        mock_info = {
            "id": "test123",
            "title": "Test Video",
            "duration": 120,
            "channel": "Test",
            "channel_id": "UC123",
            "view_count": 1000,
            "upload_date": "20250101",
            "thumbnail": "",
            "description": "desc",
            "is_live": False,
            "formats": [],
            "requested_downloads": [{"filepath": "/tmp/test123.mp4"}],
            "filesize": 1024,
        }

        engine = ClipEngine(output_dir=tempfile.mkdtemp())

        with patch.object(engine, "_run_download", new_callable=AsyncMock) as mock_dl:
            mock_dl.return_value = mock_info

            result = await engine.download_video(
                url="https://youtube.com/watch?v=test123",
            )

            assert result.video_id == "test123"
            mock_dl.assert_called_once()

    @pytest.mark.asyncio
    async def test_clip_extraction_download_segment(self):
        """Step 1b: Download a time segment from a YouTube URL."""
        from core.engines.clip_engine import ClipEngine

        mock_info = {
            "id": "test123",
            "title": "Test Video",
            "duration": 30,
            "channel": "Test",
            "channel_id": "UC123",
            "view_count": 1000,
            "upload_date": "20250101",
            "thumbnail": "",
            "description": "desc",
            "is_live": False,
            "formats": [],
            "requested_downloads": [{"filepath": "/tmp/test123_seg.mp4"}],
            "filesize": 512,
        }

        engine = ClipEngine(output_dir=tempfile.mkdtemp())

        with patch.object(engine, "_run_download", new_callable=AsyncMock) as mock_dl:
            mock_dl.return_value = mock_info

            result = await engine.download_segment(
                url="https://youtube.com/watch?v=test123",
                start=60,
                end=90,
            )

            assert result.duration == 30
            mock_dl.assert_called_once()

    @pytest.mark.asyncio
    async def test_video_crop_vertical(self):
        """Step 2: Crop video to vertical format (9:16)."""
        from core.engines.editor import VideoEditor

        editor = VideoEditor(output_dir=tempfile.mkdtemp())

        with patch.object(editor, "probe", new_callable=AsyncMock) as mock_probe, \
             patch.object(editor, "_run_ffmpeg", new_callable=AsyncMock) as mock_ff, \
             patch.object(editor, "_build_result") as mock_result:

            mock_probe.return_value = {"width": 1920, "height": 1080}
            mock_result.return_value = MagicMock(
                output_path="/tmp/crop.mp4",
                duration=60.0,
                filesize_bytes=1024,
                filters_applied=["crop(9:16, center)"],
            )

            result = await editor.crop_vertical(
                input_path="/tmp/clip.mp4",
                output_path="/tmp/clip_vertical.mp4",
                aspect="9:16",
            )

            assert result.output_path == "/tmp/crop.mp4"
            mock_ff.assert_called_once()

    @pytest.mark.asyncio
    async def test_add_subtitles(self):
        """Step 3: Burn-in subtitles from SRT file."""
        from core.engines.editor import VideoEditor

        editor = VideoEditor(output_dir=tempfile.mkdtemp())

        with patch.object(editor, "_run_ffmpeg", new_callable=AsyncMock) as mock_ff, \
             patch.object(editor, "_build_result") as mock_result:

            mock_result.return_value = MagicMock(
                output_path="/tmp/subs.mp4",
                duration=60.0,
                filesize_bytes=2048,
                filters_applied=["subtitles"],
            )

            result = await editor.add_subtitles(
                input_path="/tmp/clip_vertical.mp4",
                srt_path="/tmp/subs.srt",
                output_path="/tmp/clip_final.mp4",
                font_size=28,
            )

            assert result.output_path == "/tmp/subs.mp4"
            mock_ff.assert_called_once()

    @pytest.mark.asyncio
    async def test_composition(self):
        """Step 4: Compose final video from recipe using CompositionRecipe."""
        from core.engines.composer import VideoComposer, CompositionRecipe, Segment, SegmentType
        from core.engines.editor import EditResult

        composer = VideoComposer(output_dir=tempfile.mkdtemp())

        recipe = CompositionRecipe(
            target_duration=20,
            segments=[
                Segment(index=0, duration=10, segment_type=SegmentType.CLIP, file_path="/tmp/clip1.mp4"),
                Segment(index=1, duration=10, segment_type=SegmentType.CLIP, file_path="/tmp/clip2.mp4"),
            ],
            transition_type="crossfade",
            transition_duration=0.5,
        )

        assert recipe.is_complete
        assert recipe.segment_count == 2
        assert recipe.total_duration == 20

        with patch.object(
            composer._editor, "add_transition", new_callable=AsyncMock
        ) as mock_transition:
            mock_transition.return_value = EditResult(
                output_path="/tmp/composed.mp4",
                duration=20,
                filesize_bytes=4096,
                filters_applied=["crossfade"],
            )

            result = await composer.compose(recipe)
            assert result.output_path == "/tmp/composed.mp4"
            mock_transition.assert_called_once()


class TestFullPublishPipeline:
    """Test the complete publish flow across platforms using PublishRequest."""

    @pytest.mark.asyncio
    async def test_youtube_publish_flow(self):
        """Publish to YouTube via injectable upload_fn."""
        from core.publishers.youtube import YouTubePublisher
        from core.publishers.base import PublishRequest, Platform, PublishStatus

        async def mock_upload(video_path, body, credentials):
            return {"id": "yt_video_123", "status": {"uploadStatus": "uploaded"}}

        publisher = YouTubePublisher(
            oauth_credentials=Credentials(token="test-token"),
            upload_fn=mock_upload,
        )

        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as f:
            tmp_path = f.name

        try:
            request = PublishRequest(
                video_path=tmp_path,
                caption="Epic Gaming Highlights #1",
                title="Epic Gaming Highlights #1",
                description="Top plays of the week",
                hashtags=["gaming", "highlights"],
                platform=Platform.YOUTUBE,
            )

            result = await publisher.publish(request)

            assert result.status == PublishStatus.PUBLISHED
            assert result.post_id == "yt_video_123"
        finally:
            os.unlink(tmp_path)

    @pytest.mark.asyncio
    async def test_tiktok_publish_flow(self):
        """Publish to TikTok via Content Posting API (injectable upload_fn)."""
        from core.publishers.tiktok import TikTokPublisher
        from core.publishers.base import PublishRequest, Platform, PublishStatus
        from core.resilience.circuit_breaker import CircuitBreaker

        async def mock_upload(
            video_path, title, access_token, privacy_level, disable_comment, schedule_time
        ):
            return {"publish_id": "v_pub_file~v2-1.123", "post_id": "tt_12345"}

        publisher = TikTokPublisher(
            access_token="act.test_token",
            upload_fn=mock_upload,
            publish_circuit=CircuitBreaker("test_pub", failure_threshold=3, cooldown_seconds=1),
            metrics_circuit=CircuitBreaker("test_met", failure_threshold=3, cooldown_seconds=1),
        )

        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as f:
            tmp_path = f.name

        try:
            request = PublishRequest(
                video_path=tmp_path,
                caption="Gaming highlight! 🎮 #gaming",
                platform=Platform.TIKTOK,
            )

            result = await publisher.publish(request)

            assert result.status == PublishStatus.PUBLISHED
            assert result.post_id == "tt_12345"
        finally:
            os.unlink(tmp_path)

    @pytest.mark.asyncio
    async def test_instagram_publish_flow(self):
        """Publish to Instagram via injectable upload_fn."""
        from core.publishers.instagram import InstagramPublisher
        from core.publishers.base import PublishRequest, Platform, PublishStatus

        async def mock_upload(video_path, caption, access_token, ig_user_id, thumbnail_path):
            return {"id": "ig_post_789"}

        publisher = InstagramPublisher(
            access_token="test_token",
            ig_user_id="ig_user_1",
            upload_fn=mock_upload,
        )

        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as f:
            tmp_path = f.name

        try:
            request = PublishRequest(
                video_path=tmp_path,
                caption="Awesome reel",
                platform=Platform.INSTAGRAM,
            )

            result = await publisher.publish(request)

            assert result.status == PublishStatus.PUBLISHED
            assert result.post_id == "ig_post_789"
        finally:
            os.unlink(tmp_path)

    @pytest.mark.asyncio
    async def test_facebook_publish_flow(self):
        """Publish to Facebook via injectable upload_fn."""
        from core.publishers.facebook import FacebookPublisher
        from core.publishers.base import PublishRequest, Platform, PublishStatus

        async def mock_upload(video_path, description, access_token, page_id):
            return {"id": "fb_reel_456"}

        publisher = FacebookPublisher(
            access_token="test_token",
            page_id="page_1",
            upload_fn=mock_upload,
        )

        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as f:
            tmp_path = f.name

        try:
            request = PublishRequest(
                video_path=tmp_path,
                caption="Multi-platform test",
                platform=Platform.FACEBOOK,
            )

            result = await publisher.publish(request)

            assert result.status == PublishStatus.PUBLISHED
            assert result.post_id == "fb_reel_456"
        finally:
            os.unlink(tmp_path)


class TestAgentOrchestration:
    """Test the agent orchestration pipeline."""

    @pytest.mark.asyncio
    async def test_brain_complete(self):
        """Brain.complete() generates a response for a task type."""
        from core.agent.brain import Brain, BrainResponse

        brain = Brain()

        mock_response = MagicMock()
        mock_response.choices = [MagicMock()]
        mock_response.choices[0].message.content = json.dumps({
            "plan": [
                {"step": 1, "action": "search_youtube"},
                {"step": 2, "action": "clip_video"},
                {"step": 3, "action": "publish_content"},
            ],
        })
        mock_response.choices[0].message.tool_calls = None
        mock_response.usage = MagicMock(
            prompt_tokens=100, completion_tokens=50, total_tokens=150,
        )
        mock_response.model_dump.return_value = {}

        with patch.object(brain, "_call_litellm", new_callable=AsyncMock) as mock_llm:
            mock_llm.return_value = mock_response

            result = await brain.complete(
                prompt="Find top gaming highlights and create a TikTok video",
                task_type="content_planning",
                context="Niche: gaming, Platform: tiktok",
            )

            assert isinstance(result, BrainResponse)
            assert result.task_type == "content_planning"
            assert "plan" in result.content
            mock_llm.assert_called_once()

    def test_brain_model_routing(self):
        """Brain selects the correct model for each task type."""
        from core.agent.brain import Brain

        brain = Brain()

        assert brain.get_model_for_task("script_writing") == "antigravity/antigravity-gemini-3-flash"
        assert brain.get_model_for_task("caption_generation") == "antigravity/antigravity-gemini-3-flash"
        assert brain.get_model_for_task("trend_analysis") == "antigravity/antigravity-gemini-3-pro-high"
        assert brain.get_model_for_task("decision_making") == "antigravity/antigravity-claude-sonnet-4-6"
        assert brain.get_model_for_task("unknown_task") == "antigravity/antigravity-gemini-3-flash"

    @pytest.mark.asyncio
    async def test_memory_short_term(self):
        """Memory stores and retrieves short-term values with TTL."""
        from core.agent.memory import MemoryManager

        memory = MemoryManager()

        await memory.store_short_term("task_1", "job-abc-123", ttl=300)
        result = await memory.get_short_term("task_1")
        assert result == "job-abc-123"

        # Missing key returns None
        result = await memory.get_short_term("nonexistent")
        assert result is None

    @pytest.mark.asyncio
    async def test_memory_long_term(self):
        """Memory stores and retrieves long-term values."""
        from core.agent.memory import MemoryManager

        memory = MemoryManager()

        await memory.store(
            key="niche:gaming:top_hashtags",
            value=json.dumps(["#gaming", "#highlights", "#esports"]),
            context="playbook",
        )

        result = await memory.retrieve("niche:gaming:top_hashtags")
        assert result is not None
        parsed = json.loads(result)
        assert "#gaming" in parsed

        # Delete
        deleted = await memory.delete("niche:gaming:top_hashtags")
        assert deleted is True
        assert await memory.retrieve("niche:gaming:top_hashtags") is None

    @pytest.mark.asyncio
    async def test_memory_list_by_context(self):
        """Memory can list entries filtered by context."""
        from core.agent.memory import MemoryManager

        memory = MemoryManager()

        await memory.store("key_a", "val_a", context="playbook")
        await memory.store("key_b", "val_b", context="playbook")
        await memory.store("key_c", "val_c", context="system")

        playbook_entries = await memory.list_by_context("playbook")
        assert len(playbook_entries) == 2

        system_entries = await memory.list_by_context("system")
        assert len(system_entries) == 1


class TestAnalyticsPipeline:
    """Test the analytics collection and learning pipeline."""

    def test_performance_tracking(self):
        """Track a post and verify it's stored (sync API)."""
        from core.analyzers.performance import PerformanceTracker

        tracker = PerformanceTracker()

        post = tracker.track_post(
            post_id="yt_video_123",
            platform="youtube",
            niche_id="gaming",
            content_type="clip",
        )

        assert post.post_id == "yt_video_123"
        assert post.platform == "youtube"
        assert post.niche_id == "gaming"

        found = tracker.get_tracked("yt_video_123")
        assert found is not None
        assert found.post_id == "yt_video_123"

    @pytest.mark.asyncio
    async def test_scrape_metrics(self):
        """Scrape metrics for a tracked post."""
        from core.analyzers.performance import PerformanceTracker

        async def mock_scrape(post_id, platform):
            return {"views": 1500, "likes": 120, "comments": 30, "shares": 15}

        tracker = PerformanceTracker(scrape_fn=mock_scrape)
        tracker.track_post("yt_video_123", "youtube", niche_id="gaming")

        metrics = await tracker.scrape_metrics("yt_video_123", "youtube")
        assert metrics["views"] == 1500
        assert metrics["likes"] == 120

        post = tracker.get_tracked("yt_video_123")
        assert post.metrics["views"] == 1500
        assert post.last_scraped is not None

    @pytest.mark.asyncio
    async def test_trend_analysis(self):
        """Analyze trends by scraping trending topics."""
        from core.analyzers.trend_analyzer import TrendAnalyzer

        async def mock_scrape(platform, country):
            return [
                {"tag": "gaming", "views": 500000, "post_count": 10000},
                {"tag": "highlights", "views": 300000, "post_count": 5000},
                {"tag": "esports", "views": 200000, "post_count": 3000},
            ]

        analyzer = TrendAnalyzer(scrape_fn=mock_scrape)

        snapshot = await analyzer.scrape_trending("tiktok", "US")
        assert snapshot.platform == "tiktok"
        assert len(snapshot.items) == 3
        assert snapshot.items[0].tag == "gaming"
        assert snapshot.items[0].views == 500000

    def test_detect_emerging_trends(self):
        """Detect emerging trends not in the known tags set."""
        from core.analyzers.trend_analyzer import TrendAnalyzer, TrendSnapshot, TrendItem

        analyzer = TrendAnalyzer()

        snapshot = TrendSnapshot(
            platform="tiktok",
            country="US",
            items=[
                TrendItem(tag="gaming", platform="tiktok", views=500000),
                TrendItem(tag="newtrend", platform="tiktok", views=200000),
                TrendItem(tag="esports", platform="tiktok", views=100000),
            ],
        )
        analyzer._history.append(snapshot)

        emerging = analyzer.detect_emerging_trends(
            niche_id="gaming",
            known_tags=["gaming", "esports"],
        )

        assert len(emerging) == 1
        assert emerging[0].tag == "newtrend"

    def test_playbook_learning(self):
        """PlaybookBuilder learns from post performance data (sync API)."""
        from core.analyzers.learning import PlaybookBuilder

        builder = PlaybookBuilder()

        builder.add_post_data(
            niche_id="gaming",
            content_type="clip",
            metrics={"views": 5000, "likes": 400, "comments": 80, "shares": 40},
            hashtags=["gaming", "highlights", "esports"],
            posting_hour=20,
        )

        builder.add_post_data(
            niche_id="gaming",
            content_type="ai_generated",
            metrics={"views": 8000, "likes": 640, "comments": 120, "shares": 60},
            hashtags=["gaming", "clips", "funny"],
            posting_hour=18,
        )

        playbook = builder.update_playbook("gaming")

        assert playbook is not None
        assert playbook.niche_id == "gaming"
        assert playbook.total_posts_analyzed == 2
        assert len(playbook.top_hashtags) > 0
        assert len(playbook.best_posting_hours) > 0
        assert "clip" in playbook.content_type_scores
        assert "ai_generated" in playbook.content_type_scores
        assert playbook.avg_engagement_rate > 0

    def test_playbook_retrieval(self):
        """get_playbook returns None if not built yet, or the playbook."""
        from core.analyzers.learning import PlaybookBuilder

        builder = PlaybookBuilder()

        assert builder.get_playbook("nonexistent") is None

        builder.add_post_data("test_niche", "clip", {"views": 100})
        builder.update_playbook("test_niche")

        playbook = builder.get_playbook("test_niche")
        assert playbook is not None
        assert playbook.niche_id == "test_niche"

    def test_playbook_context_string(self):
        """Playbook generates a formatted context string for LLM."""
        from core.analyzers.learning import PlaybookBuilder

        builder = PlaybookBuilder()
        builder.add_post_data("gaming", "clip", {"views": 5000}, hashtags=["gaming"], posting_hour=20)
        builder.update_playbook("gaming")

        context = builder.get_playbook_context("gaming")
        assert "gaming" in context.lower()
        assert "Playbook" in context


class TestContentDiscoveryPipeline:
    """Test content discovery and trending detection."""

    @pytest.mark.asyncio
    async def test_watchlist_monitoring(self):
        """Monitor watchlist channels for new content using check_watchlist(niche_id)."""
        from core.analyzers.discovery import ContentDiscovery

        async def mock_rss(channel_ids):
            return [
                {
                    "video_id": "vid_1",
                    "channel_id": "UC_gaming",
                    "title": "NEW Gaming Highlights Week 5",
                    "published_at": datetime.now(timezone.utc).isoformat(),
                },
                {
                    "video_id": "vid_2",
                    "channel_id": "UC_gaming",
                    "title": "Pro Player Best Moments",
                    "published_at": datetime.now(timezone.utc).isoformat(),
                },
            ]

        discovery = ContentDiscovery(rss_fn=mock_rss)
        discovery.add_channel("UC_gaming", niche_id="gaming", channel_name="Gaming Channel")

        results = await discovery.check_watchlist(niche_id="gaming")

        assert len(results) == 2
        assert results[0].video_id == "vid_1"
        assert results[0].niche_id == "gaming"
        assert any(
            "highlights" in r.title.lower() or "moments" in r.title.lower()
            for r in results
        )

    @pytest.mark.asyncio
    async def test_watchlist_dedup(self):
        """check_watchlist skips already-seen videos."""
        from core.analyzers.discovery import ContentDiscovery

        async def mock_rss(channel_ids):
            return [
                {"video_id": "vid_same", "channel_id": "UC_gaming", "title": "Same Video"},
            ]

        discovery = ContentDiscovery(rss_fn=mock_rss)
        discovery.add_channel("UC_gaming", niche_id="gaming")

        first = await discovery.check_watchlist("gaming")
        assert len(first) == 1

        second = await discovery.check_watchlist("gaming")
        assert len(second) == 0  # Already seen

    @pytest.mark.asyncio
    async def test_trending_scrape(self):
        """Scrape YouTube trending page using scrape_youtube_trending(country)."""
        from core.analyzers.trending_scraper import TrendingScraper

        async def mock_yt_scrape(country):
            return [
                {"title": "AI Gaming Revolution", "views": 1_000_000, "category": "gaming", "url": "https://youtube.com/1"},
                {"title": "Epic Fails 2025", "views": 500_000, "category": "entertainment", "url": "https://youtube.com/2"},
            ]

        scraper = TrendingScraper(yt_scrape_fn=mock_yt_scrape)

        trending = await scraper.scrape_youtube_trending(country="US")
        assert len(trending) == 2
        assert trending[0].title == "AI Gaming Revolution"
        assert trending[0].platform == "youtube"
        assert trending[0].rank == 1

    @pytest.mark.asyncio
    async def test_tiktok_hashtag_scrape(self):
        """Scrape TikTok trending hashtags."""
        from core.analyzers.trending_scraper import TrendingScraper

        async def mock_tt_hashtags():
            return [
                {"hashtag": "#gaming", "views": 2_000_000, "url": "https://tiktok.com/tag/gaming"},
                {"hashtag": "#fyp", "views": 5_000_000, "url": "https://tiktok.com/tag/fyp"},
            ]

        scraper = TrendingScraper(tt_hashtag_fn=mock_tt_hashtags)

        trending = await scraper.scrape_tiktok_hashtags()
        assert len(trending) == 2
        assert trending[0].hashtag == "#gaming"


class TestWorkerPipeline:
    """Test the Celery worker task flow."""

    def test_celery_app_configuration(self):
        """Verify Celery app config is properly built."""
        from core.workers.celery_app import get_celery_config

        config = get_celery_config(
            broker_url="redis://localhost:6379/0",
            result_backend="redis://localhost:6379/1",
        )

        assert config["broker_url"] == "redis://localhost:6379/0"
        assert config["result_backend"] == "redis://localhost:6379/1"
        assert config["task_serializer"] == "json"
        assert "clip" in config["task_queues"]

    @pytest.mark.asyncio
    async def test_clip_worker_task(self):
        """Test clip worker task execution via execute_clip_task."""
        from core.workers.clip_worker import ClipTask, execute_clip_task

        task = ClipTask(
            job_id="job_123",
            source_url="https://youtube.com/watch?v=test",
            start_time=60,
            end_time=120,
            output_dir="/tmp/clips",
        )

        async def mock_clip(t):
            return {"output_path": f"{t.output_dir}/{t.job_id}.mp4"}

        status_calls = []

        async def mock_status(job_id, status):
            status_calls.append((job_id, status))

        result = await execute_clip_task(
            task=task,
            clip_fn=mock_clip,
            status_fn=mock_status,
        )

        assert result.success is True
        assert result.job_id == "job_123"
        assert "job_123" in result.output_path
        assert ("job_123", "running") in status_calls
        assert ("job_123", "completed") in status_calls

    @pytest.mark.asyncio
    async def test_publish_worker_task(self):
        """Test publish worker task execution via execute_publish_task."""
        from core.workers.publish_worker import PublishTask, execute_publish_task

        task = PublishTask(
            job_id="job_456",
            video_path="/tmp/composed.mp4",
            platform="youtube",
            account_id=1,
            caption="Epic highlight!",
            hashtags=["gaming", "highlights"],
        )

        async def mock_publish(t):
            return {
                "post_id": "yt_123",
                "url": "https://youtube.com/watch?v=yt_123",
            }

        result = await execute_publish_task(
            task=task,
            publish_fn=mock_publish,
        )

        assert result.success is True
        assert result.post_id == "yt_123"

    @pytest.mark.asyncio
    async def test_videogen_worker_task(self):
        """Test videogen worker task execution."""
        from core.workers.videogen_worker import VideoGenTask, execute_videogen_task

        task = VideoGenTask(
            job_id="vg_001",
            prompt="A cinematic shot of a gaming setup",
            model="minimax",
            duration=5,
            niche_id="gaming",
        )

        async def mock_generate(t):
            return {
                "output_path": f"/tmp/videogen/{t.job_id}.mp4",
                "model_used": t.model,
                "credits_used": 2.0,
            }

        result = await execute_videogen_task(
            task=task,
            generate_fn=mock_generate,
        )

        assert result.success is True
        assert result.model_used == "minimax"
        assert result.credits_used == 2.0

    def test_scheduler_configuration(self):
        """Verify all scheduled tasks are configured."""
        from core.workers.scheduler import get_schedule_summary, get_beat_schedule

        summary = get_schedule_summary()
        assert isinstance(summary, list)
        assert len(summary) >= 4

        schedule = get_beat_schedule()
        assert "heartbeat-30min" in schedule
        assert "trend-analysis-1h" in schedule
        assert "performance-scrape-6h" in schedule
        assert "credit-check-1h" in schedule
        assert "prune-old-metrics-daily" in schedule


class TestEndToEndFlow:
    """
    Integration test: simulate the complete user journey.
    Niche setup → Account setup → Agent plan → Clip → Edit → Compose → Publish → Track → Learn
    """

    @pytest.mark.asyncio
    async def test_complete_user_journey(self):
        """Simulate the entire user workflow with correct API signatures."""

        # Step 1: Create niche configuration
        niche = _make_niche()
        assert niche["name"] == "Gaming Highlights"
        assert "gaming" in niche["keywords"]

        # Step 2: Set up accounts
        account = _make_account(platform="youtube", username="gaming_channel")
        videogen_account = _make_videogen_account(account_id=account["id"])
        assert account["status"] == "active"
        assert videogen_account["credits_remaining"] == 100

        # Step 3: Agent generates content plan via Brain.complete()
        from core.agent.brain import Brain, BrainResponse

        brain = Brain()

        mock_response = MagicMock()
        mock_response.choices = [MagicMock()]
        mock_response.choices[0].message.content = json.dumps({
            "plan": [
                {"step": 1, "action": "search_youtube"},
                {"step": 2, "action": "clip_video"},
                {"step": 3, "action": "publish_content"},
            ],
        })
        mock_response.choices[0].message.tool_calls = None
        mock_response.usage = MagicMock(
            prompt_tokens=50, completion_tokens=30, total_tokens=80,
        )
        mock_response.model_dump.return_value = {}

        with patch.object(brain, "_call_litellm", new_callable=AsyncMock) as mock_llm:
            mock_llm.return_value = mock_response
            plan_response = await brain.complete(
                prompt="Create gaming highlight for YouTube",
                task_type="content_planning",
                context=json.dumps(niche),
            )
            assert isinstance(plan_response, BrainResponse)
            assert "plan" in plan_response.content

        # Step 4: Execute clip extraction via ClipEngine.download_segment()
        from core.engines.clip_engine import ClipEngine

        engine = ClipEngine(output_dir=tempfile.mkdtemp())
        with patch.object(engine, "_run_download", new_callable=AsyncMock) as mock_dl:
            mock_dl.return_value = {
                "id": "xyz",
                "title": "Gaming",
                "duration": 60,
                "channel": "ch",
                "channel_id": "UC1",
                "view_count": 100,
                "upload_date": "20250101",
                "thumbnail": "",
                "description": "",
                "is_live": False,
                "formats": [],
                "requested_downloads": [{"filepath": f"{engine.output_dir}/xyz.mp4"}],
                "filesize": 2048,
            }
            clip_result = await engine.download_segment(
                url="https://youtube.com/watch?v=xyz",
                start=30,
                end=90,
            )
            assert clip_result.duration == 60

        # Step 5: Edit to vertical via editor.crop_vertical()
        from core.engines.editor import VideoEditor, EditResult

        editor = VideoEditor(output_dir=tempfile.mkdtemp())
        with patch.object(editor, "probe", new_callable=AsyncMock) as mock_probe, \
             patch.object(editor, "_run_ffmpeg", new_callable=AsyncMock), \
             patch.object(editor, "_build_result") as mock_br:
            mock_probe.return_value = {"width": 1920, "height": 1080}
            mock_br.return_value = EditResult(
                output_path="/tmp/vertical.mp4",
                duration=60,
                filesize_bytes=2048,
                filters_applied=["crop(9:16, center)"],
            )
            edit_result = await editor.crop_vertical(
                input_path="/tmp/gaming_clip.mp4",
                output_path="/tmp/gaming_vertical.mp4",
                aspect="9:16",
            )
            assert edit_result.output_path == "/tmp/vertical.mp4"

        # Step 6: Publish to YouTube via PublishRequest
        from core.publishers.youtube import YouTubePublisher
        from core.publishers.base import PublishRequest, Platform, PublishStatus

        async def mock_upload(video_path, body, credentials):
            return {"id": "yt_final_123"}

        publisher = YouTubePublisher(
            oauth_credentials=Credentials(token="test-token"),
            upload_fn=mock_upload,
        )

        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as f:
            tmp_video = f.name

        try:
            request = PublishRequest(
                video_path=tmp_video,
                caption="Gaming Highlights Week 5 🎮",
                title="Gaming Highlights Week 5 🎮",
                description="Top plays of the week",
                hashtags=["gaming", "highlights"],
                platform=Platform.YOUTUBE,
            )
            pub_result = await publisher.publish(request)
            assert pub_result.status == PublishStatus.PUBLISHED
            post_id = pub_result.post_id
            assert post_id == "yt_final_123"
        finally:
            os.unlink(tmp_video)

        # Step 7: Track performance via PerformanceTracker.track_post() (sync)
        from core.analyzers.performance import PerformanceTracker

        async def mock_scrape(pid, platform):
            return {"views": 2500, "likes": 200, "comments": 45, "shares": 20}

        tracker = PerformanceTracker(scrape_fn=mock_scrape)
        tracked = tracker.track_post(
            post_id=post_id,
            platform="youtube",
            niche_id="gaming",
            content_type="clip",
        )
        assert tracked.post_id == post_id

        metrics = await tracker.scrape_metrics(post_id, "youtube")
        assert metrics["views"] == 2500

        # Step 8: Learn from results via PlaybookBuilder (sync API)
        from core.analyzers.learning import PlaybookBuilder

        builder = PlaybookBuilder()
        builder.add_post_data(
            niche_id="gaming",
            content_type="clip",
            metrics={"views": 2500, "likes": 200, "comments": 45, "shares": 20},
            hashtags=["gaming", "highlights"],
            posting_hour=20,
        )
        playbook = builder.update_playbook("gaming")
        assert playbook is not None
        assert playbook.niche_id == "gaming"
        assert playbook.total_posts_analyzed == 1

    @pytest.mark.asyncio
    async def test_multi_platform_publish(self):
        """Test publishing the same video to multiple platforms."""
        from core.publishers.youtube import YouTubePublisher
        from core.publishers.tiktok import TikTokPublisher
        from core.publishers.instagram import InstagramPublisher
        from core.publishers.facebook import FacebookPublisher
        from core.publishers.base import PublishRequest, Platform, PublishStatus

        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as f:
            tmp_video = f.name

        try:
            platforms_results = {}

            # YouTube
            yt_pub = YouTubePublisher(
                upload_fn=AsyncMock(return_value={"id": "yt_multi_1"}),
            )
            result = await yt_pub.publish(PublishRequest(
                video_path=tmp_video,
                title="Multi-platform test",
                caption="test",
                platform=Platform.YOUTUBE,
            ))
            platforms_results["youtube"] = result

            # TikTok
            tt_pub = TikTokPublisher(
                upload_fn=AsyncMock(return_value={"post_id": "tt_multi_1"}),
            )
            result = await tt_pub.publish(PublishRequest(
                video_path=tmp_video,
                caption="Multi-platform test",
                platform=Platform.TIKTOK,
            ))
            platforms_results["tiktok"] = result

            # Instagram
            ig_pub = InstagramPublisher(
                upload_fn=AsyncMock(return_value={"id": "ig_multi_1"}),
            )
            result = await ig_pub.publish(PublishRequest(
                video_path=tmp_video,
                caption="Multi-platform test",
                platform=Platform.INSTAGRAM,
            ))
            platforms_results["instagram"] = result

            # Facebook
            fb_pub = FacebookPublisher(
                upload_fn=AsyncMock(return_value={"id": "fb_multi_1"}),
            )
            result = await fb_pub.publish(PublishRequest(
                video_path=tmp_video,
                caption="Multi-platform test",
                platform=Platform.FACEBOOK,
            ))
            platforms_results["facebook"] = result

            # All platforms should succeed
            assert all(r.status == PublishStatus.PUBLISHED for r in platforms_results.values())
            assert len(platforms_results) == 4
        finally:
            os.unlink(tmp_video)

    @pytest.mark.asyncio
    async def test_credit_exhaustion_handling(self):
        """Test that the system handles credit exhaustion via check_all_credits."""
        from core.workers.videogen_worker import check_all_credits

        async def mock_check():
            return {
                "status": "low_credits",
                "accounts": [
                    {"id": 1, "has_credits": False, "remaining": 0},
                ],
            }

        result = await check_all_credits(check_fn=mock_check)
        assert result["status"] == "low_credits"
        assert result["accounts"][0]["has_credits"] is False

    @pytest.mark.asyncio
    async def test_heartbeat_pipeline(self):
        """Test the heartbeat system runs checks and takes actions."""
        from core.agent.heartbeat import HeartbeatChecker, CheckStatus
        import tempfile as _tempfile

        checklist_content = """# Heartbeat Checklist

- [ ] DB Connection
- [ ] Redis Connection
- [ ] Celery Workers
- [ ] Credit Levels
- [ ] API Keys Valid
- [ ] Disk Space
- [ ] Queue Depth
- [ ] Error Rate
- [ ] Last Successful Job
"""
        with _tempfile.NamedTemporaryFile(
            mode="w", suffix=".md", delete=False, encoding="utf-8"
        ) as f:
            f.write(checklist_content)
            checklist_path = f.name

        try:
            action_count = 0

            async def mock_check(item_text):
                if "Celery Workers" in item_text:
                    return {"needs_action": True, "details": "1 of 3 workers idle"}
                return {"needs_action": False, "details": "OK"}

            async def mock_action(item_text, details):
                nonlocal action_count
                action_count += 1
                return f"Restarted: {item_text}"

            checker = HeartbeatChecker(
                checklist_path=checklist_path,
                check_fn=mock_check,
                action_fn=mock_action,
            )

            result = await checker.run_heartbeat()

            assert result.finished_at > result.started_at
            assert len(result.items) == 9
            assert result.total_actions == 1
            assert action_count == 1

            # Verify individual check statuses
            celery_item = [i for i in result.items if "Celery" in i.text][0]
            assert celery_item.status == CheckStatus.NEEDS_ACTION
            assert celery_item.action_taken is not None

            ok_items = [i for i in result.items if i.status == CheckStatus.OK]
            assert len(ok_items) == 8
        finally:
            os.unlink(checklist_path)
