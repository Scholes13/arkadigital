"""Tests for publishers package — base, YouTube, TikTok, Instagram, Facebook.

All publishers use official platform APIs:
  - YouTube: Data API v3
  - TikTok: Content Posting API v2
  - Instagram: Graph API (via Facebook Login)
  - Facebook: Graph API
"""

import os
import pytest
from google.oauth2.credentials import Credentials

from core.publishers.base import (
    BasePublisher,
    Platform,
    PostMetrics,
    PublishRequest,
    PublishResult,
    PublishStatus,
)
from core.publishers.youtube import YouTubePublisher
from core.publishers.tiktok import TikTokPublisher
from core.publishers.instagram import InstagramPublisher
from core.publishers.facebook import FacebookPublisher
from core.resilience.circuit_breaker import CircuitBreaker


# ===================================================================
# Base types
# ===================================================================


class TestPostMetrics:
    def test_defaults(self):
        m = PostMetrics()
        assert m.views == 0
        assert m.engagement_rate == 0.0

    def test_engagement_rate(self):
        m = PostMetrics(views=1000, likes=50, comments=10, shares=5)
        rate = m.compute_engagement_rate()
        assert rate == pytest.approx(0.065)
        assert m.engagement_rate == pytest.approx(0.065)

    def test_engagement_rate_zero_views(self):
        m = PostMetrics(views=0, likes=10)
        assert m.compute_engagement_rate() == 0.0


class TestPublishRequest:
    def test_full_caption(self):
        r = PublishRequest(
            video_path="/tmp/v.mp4",
            caption="Check this out!",
            hashtags=["gaming", "#fps"],
        )
        assert "#gaming" in r.full_caption
        assert "#fps" in r.full_caption
        assert "Check this out!" in r.full_caption

    def test_full_caption_no_hashtags(self):
        r = PublishRequest(video_path="/tmp/v.mp4", caption="Hello")
        assert r.full_caption == "Hello"


class TestPublishStatus:
    def test_enum_values(self):
        assert PublishStatus.PUBLISHED == "published"
        assert PublishStatus.FAILED == "failed"


class TestPlatform:
    def test_enum_values(self):
        assert Platform.YOUTUBE == "youtube"
        assert Platform.TIKTOK == "tiktok"
        assert Platform.INSTAGRAM == "instagram"
        assert Platform.FACEBOOK == "facebook"


# ===================================================================
# YouTube Publisher
# ===================================================================


class TestYouTubePublisher:
    def test_rejects_non_credentials_oauth_payload(self):
        with pytest.raises(TypeError, match="Credentials instance"):
            YouTubePublisher(oauth_credentials={"token": "abc"})  # type: ignore[arg-type]

    @pytest.mark.asyncio
    async def test_publish_success(self, tmp_path):
        video = tmp_path / "test.mp4"
        video.write_bytes(b"\x00" * 100)

        async def mock_upload(video_path, body, credentials):
            return {"id": "yt-abc123", "snippet": {"title": body["snippet"]["title"]}}

        pub = YouTubePublisher(
            oauth_credentials=Credentials(token="test-token"),
            upload_fn=mock_upload,
        )
        req = PublishRequest(
            video_path=str(video),
            title="My Video",
            caption="Great content",
            hashtags=["gaming"],
            platform=Platform.YOUTUBE,
        )
        result = await pub.publish(req)

        assert result.status == PublishStatus.PUBLISHED
        assert result.post_id == "yt-abc123"
        assert "youtube.com" in result.url

    @pytest.mark.asyncio
    async def test_publish_file_not_found(self):
        pub = YouTubePublisher()
        req = PublishRequest(video_path="/nonexistent/video.mp4")
        result = await pub.publish(req)
        assert result.status == PublishStatus.FAILED
        assert "not found" in result.error

    @pytest.mark.asyncio
    async def test_publish_upload_error(self, tmp_path):
        video = tmp_path / "test.mp4"
        video.write_bytes(b"\x00")

        async def failing_upload(video_path, body, credentials):
            raise RuntimeError("Auth expired")

        pub = YouTubePublisher(upload_fn=failing_upload)
        result = await pub.publish(PublishRequest(video_path=str(video)))
        assert result.status == PublishStatus.FAILED
        assert "Auth expired" in result.error

    @pytest.mark.asyncio
    async def test_check_status_processed(self):
        async def mock_status(post_id, api_key):
            return {"status": {"uploadStatus": "processed"}}

        pub = YouTubePublisher(status_fn=mock_status)
        status = await pub.check_status("yt-123")
        assert status == PublishStatus.PUBLISHED

    @pytest.mark.asyncio
    async def test_check_status_failed(self):
        async def mock_status(post_id, api_key):
            return {"status": {"uploadStatus": "failed"}}

        pub = YouTubePublisher(status_fn=mock_status)
        assert await pub.check_status("yt-123") == PublishStatus.FAILED

    @pytest.mark.asyncio
    async def test_delete_success(self):
        async def mock_delete(post_id, creds):
            pass

        pub = YouTubePublisher(delete_fn=mock_delete)
        assert await pub.delete_post("yt-123") is True

    @pytest.mark.asyncio
    async def test_delete_failure(self):
        async def mock_delete(post_id, creds):
            raise RuntimeError("Forbidden")

        pub = YouTubePublisher(delete_fn=mock_delete)
        assert await pub.delete_post("yt-123") is False

    @pytest.mark.asyncio
    async def test_get_metrics(self):
        async def mock_metrics(post_id, api_key):
            return {"statistics": {"viewCount": "1000", "likeCount": "50", "commentCount": "10"}}

        pub = YouTubePublisher(metrics_fn=mock_metrics)
        metrics = await pub.get_metrics("yt-123")
        assert metrics.views == 1000
        assert metrics.likes == 50
        assert metrics.comments == 10
        assert metrics.engagement_rate > 0

    @pytest.mark.asyncio
    async def test_get_metrics_error(self):
        async def mock_metrics(post_id, api_key):
            raise RuntimeError("API quota")

        pub = YouTubePublisher(metrics_fn=mock_metrics)
        metrics = await pub.get_metrics("yt-123")
        assert metrics.views == 0

    @pytest.mark.asyncio
    async def test_publish_scheduled(self, tmp_path):
        video = tmp_path / "test.mp4"
        video.write_bytes(b"\x00")
        captured = {}

        async def mock_upload(video_path, body, credentials):
            captured["body"] = body
            return {"id": "yt-sched"}

        pub = YouTubePublisher(upload_fn=mock_upload)
        req = PublishRequest(
            video_path=str(video),
            schedule_time="2026-01-01T12:00:00Z",
        )
        result = await pub.publish(req)
        assert result.post_id == "yt-sched"
        assert captured["body"]["status"]["privacyStatus"] == "private"
        assert captured["body"]["status"]["publishAt"] == "2026-01-01T12:00:00Z"

    @pytest.mark.asyncio
    async def test_health_check(self):
        pub = YouTubePublisher()
        assert await pub.health_check() is True


# ===================================================================
# TikTok Publisher (Content Posting API v2)
# ===================================================================


class TestTikTokPublisher:
    """Tests for TikTok publisher using official Content Posting API."""

    def _fresh_circuits(self):
        """Create isolated circuit breakers per test."""
        return (
            CircuitBreaker("test_tt_pub", failure_threshold=3, cooldown_seconds=1),
            CircuitBreaker("test_tt_met", failure_threshold=3, cooldown_seconds=1),
        )

    @pytest.mark.asyncio
    async def test_publish_success(self, tmp_path):
        video = tmp_path / "tiktok.mp4"
        video.write_bytes(b"\x00")
        pub_cb, met_cb = self._fresh_circuits()

        async def mock_upload(
            video_path, title, access_token, privacy_level, disable_comment, schedule_time=None
        ):
            return {"publish_id": "v_pub_file~v2-1.123", "post_id": "tt-999"}

        pub = TikTokPublisher(
            access_token="act.test",
            upload_fn=mock_upload,
            publish_circuit=pub_cb,
            metrics_circuit=met_cb,
        )
        req = PublishRequest(
            video_path=str(video),
            caption="TikTok vibes",
            hashtags=["fyp"],
            platform=Platform.TIKTOK,
        )
        result = await pub.publish(req)

        assert result.status == PublishStatus.PUBLISHED
        assert result.post_id == "tt-999"
        assert "tiktok.com" in result.url
        assert result.metadata["publish_id"] == "v_pub_file~v2-1.123"

    @pytest.mark.asyncio
    async def test_publish_file_missing(self):
        pub_cb, met_cb = self._fresh_circuits()
        pub = TikTokPublisher(publish_circuit=pub_cb, metrics_circuit=met_cb)
        result = await pub.publish(PublishRequest(video_path="/no/file.mp4"))
        assert result.status == PublishStatus.FAILED
        assert "not found" in result.error

    @pytest.mark.asyncio
    async def test_publish_api_error_records_failure(self, tmp_path):
        video = tmp_path / "tiktok.mp4"
        video.write_bytes(b"\x00")
        pub_cb, met_cb = self._fresh_circuits()

        async def failing_upload(**kwargs):
            raise RuntimeError("access_token expired")

        pub = TikTokPublisher(
            upload_fn=failing_upload,
            publish_circuit=pub_cb,
            metrics_circuit=met_cb,
        )
        result = await pub.publish(PublishRequest(video_path=str(video)))

        assert result.status == PublishStatus.FAILED
        assert "access_token expired" in result.error
        assert pub_cb.stats.consecutive_failures == 1

    @pytest.mark.asyncio
    async def test_publish_circuit_breaker_open(self, tmp_path):
        video = tmp_path / "tiktok.mp4"
        video.write_bytes(b"\x00")
        pub_cb, met_cb = self._fresh_circuits()

        # Trip the circuit breaker
        for _ in range(3):
            await pub_cb.record_failure("API down")

        pub = TikTokPublisher(publish_circuit=pub_cb, metrics_circuit=met_cb)
        result = await pub.publish(PublishRequest(video_path=str(video)))

        assert result.status == PublishStatus.FAILED
        assert "Circuit breaker" in result.error
        assert "OPEN" in result.error

    @pytest.mark.asyncio
    async def test_publish_passes_privacy_level(self, tmp_path):
        video = tmp_path / "tiktok.mp4"
        video.write_bytes(b"\x00")
        pub_cb, met_cb = self._fresh_circuits()
        captured = {}

        async def mock_upload(**kwargs):
            captured.update(kwargs)
            return {"publish_id": "pub-1", "post_id": "tt-1"}

        pub = TikTokPublisher(
            access_token="act.tok",
            upload_fn=mock_upload,
            publish_circuit=pub_cb,
            metrics_circuit=met_cb,
        )
        req = PublishRequest(
            video_path=str(video),
            caption="Private test",
            metadata={"privacy_level": "SELF_ONLY", "disable_comment": True},
        )
        await pub.publish(req)

        assert captured["privacy_level"] == "SELF_ONLY"
        assert captured["disable_comment"] is True
        assert captured["access_token"] == "act.tok"

    @pytest.mark.asyncio
    async def test_check_status_publish_complete(self):
        pub_cb, met_cb = self._fresh_circuits()

        async def mock_status(post_id, token):
            return {"status": "PUBLISH_COMPLETE"}

        pub = TikTokPublisher(
            status_fn=mock_status, publish_circuit=pub_cb, metrics_circuit=met_cb,
        )
        assert await pub.check_status("tt-1") == PublishStatus.PUBLISHED

    @pytest.mark.asyncio
    async def test_check_status_processing(self):
        pub_cb, met_cb = self._fresh_circuits()

        async def mock_status(post_id, token):
            return {"status": "PROCESSING"}

        pub = TikTokPublisher(
            status_fn=mock_status, publish_circuit=pub_cb, metrics_circuit=met_cb,
        )
        assert await pub.check_status("tt-1") == PublishStatus.PROCESSING

    @pytest.mark.asyncio
    async def test_check_status_failed(self):
        pub_cb, met_cb = self._fresh_circuits()

        async def mock_status(post_id, token):
            return {"status": "FAILED"}

        pub = TikTokPublisher(
            status_fn=mock_status, publish_circuit=pub_cb, metrics_circuit=met_cb,
        )
        assert await pub.check_status("tt-1") == PublishStatus.FAILED

    @pytest.mark.asyncio
    async def test_check_status_unknown_returns_pending(self):
        pub_cb, met_cb = self._fresh_circuits()

        async def mock_status(post_id, token):
            return {"status": "SENDING_TO_TIKTOK"}

        pub = TikTokPublisher(
            status_fn=mock_status, publish_circuit=pub_cb, metrics_circuit=met_cb,
        )
        assert await pub.check_status("tt-1") == PublishStatus.PENDING

    @pytest.mark.asyncio
    async def test_check_status_exception(self):
        pub_cb, met_cb = self._fresh_circuits()

        async def mock_status(post_id, token):
            raise ConnectionError("Network")

        pub = TikTokPublisher(
            status_fn=mock_status, publish_circuit=pub_cb, metrics_circuit=met_cb,
        )
        assert await pub.check_status("tt-1") == PublishStatus.FAILED

    @pytest.mark.asyncio
    async def test_delete_success(self):
        pub_cb, met_cb = self._fresh_circuits()

        async def mock_delete(post_id, token):
            pass

        pub = TikTokPublisher(
            delete_fn=mock_delete, publish_circuit=pub_cb, metrics_circuit=met_cb,
        )
        assert await pub.delete_post("tt-1") is True

    @pytest.mark.asyncio
    async def test_delete_failure(self):
        pub_cb, met_cb = self._fresh_circuits()

        async def mock_delete(post_id, token):
            raise RuntimeError("Forbidden")

        pub = TikTokPublisher(
            delete_fn=mock_delete, publish_circuit=pub_cb, metrics_circuit=met_cb,
        )
        assert await pub.delete_post("tt-1") is False

    @pytest.mark.asyncio
    async def test_get_metrics_success(self):
        pub_cb, met_cb = self._fresh_circuits()

        async def mock_metrics(post_id, token):
            return {"views": 5000, "likes": 200, "comments": 30, "shares": 10}

        pub = TikTokPublisher(
            metrics_fn=mock_metrics, publish_circuit=pub_cb, metrics_circuit=met_cb,
        )
        m = await pub.get_metrics("tt-1")
        assert m.views == 5000
        assert m.shares == 10
        assert m.engagement_rate > 0

    @pytest.mark.asyncio
    async def test_get_metrics_circuit_open(self):
        pub_cb, met_cb = self._fresh_circuits()

        # Trip the metrics circuit
        for _ in range(3):
            await met_cb.record_failure("Display API down")

        pub = TikTokPublisher(publish_circuit=pub_cb, metrics_circuit=met_cb)
        m = await pub.get_metrics("tt-1")
        assert m.views == 0  # Empty fallback

    @pytest.mark.asyncio
    async def test_get_metrics_error_records_failure(self):
        pub_cb, met_cb = self._fresh_circuits()

        async def failing_metrics(post_id, token):
            raise RuntimeError("Timeout")

        pub = TikTokPublisher(
            metrics_fn=failing_metrics, publish_circuit=pub_cb, metrics_circuit=met_cb,
        )
        m = await pub.get_metrics("tt-1")
        assert m.views == 0
        assert met_cb.stats.consecutive_failures == 1

    @pytest.mark.asyncio
    async def test_publish_fallback_post_id_from_publish_id(self, tmp_path):
        """When response has publish_id but no post_id, use publish_id."""
        video = tmp_path / "tiktok.mp4"
        video.write_bytes(b"\x00")
        pub_cb, met_cb = self._fresh_circuits()

        async def mock_upload(**kwargs):
            return {"publish_id": "v_pub_url~v2.789"}

        pub = TikTokPublisher(
            upload_fn=mock_upload, publish_circuit=pub_cb, metrics_circuit=met_cb,
        )
        result = await pub.publish(PublishRequest(video_path=str(video)))
        assert result.post_id == "v_pub_url~v2.789"


# ===================================================================
# Instagram Publisher
# ===================================================================


class TestInstagramPublisher:
    @pytest.mark.asyncio
    async def test_publish_success(self, tmp_path):
        video = tmp_path / "reel.mp4"
        video.write_bytes(b"\x00")

        async def mock_upload(video_path, caption, access_token, ig_user_id, thumbnail_path=None):
            return {"id": "ig-reel-001"}

        pub = InstagramPublisher(upload_fn=mock_upload)
        req = PublishRequest(video_path=str(video), caption="Insta reel")
        result = await pub.publish(req)
        assert result.status == PublishStatus.PUBLISHED
        assert result.post_id == "ig-reel-001"
        assert "instagram.com" in result.url

    @pytest.mark.asyncio
    async def test_publish_file_missing(self):
        pub = InstagramPublisher()
        result = await pub.publish(PublishRequest(video_path="/nope.mp4"))
        assert result.status == PublishStatus.FAILED

    @pytest.mark.asyncio
    async def test_check_status_finished(self):
        async def mock_status(post_id, token):
            return {"status_code": "FINISHED"}

        pub = InstagramPublisher(status_fn=mock_status)
        assert await pub.check_status("ig-1") == PublishStatus.PUBLISHED

    @pytest.mark.asyncio
    async def test_check_status_processing(self):
        async def mock_status(post_id, token):
            return {"status_code": "IN_PROGRESS"}

        pub = InstagramPublisher(status_fn=mock_status)
        assert await pub.check_status("ig-1") == PublishStatus.PROCESSING

    @pytest.mark.asyncio
    async def test_delete(self):
        async def mock_delete(post_id, token):
            pass

        pub = InstagramPublisher(delete_fn=mock_delete)
        assert await pub.delete_post("ig-1") is True

    @pytest.mark.asyncio
    async def test_get_metrics(self):
        async def mock_metrics(post_id, token):
            return {"impressions": 3000, "likes": 150, "comments": 20, "shares": 5}

        pub = InstagramPublisher(metrics_fn=mock_metrics)
        m = await pub.get_metrics("ig-1")
        assert m.views == 3000
        assert m.likes == 150


# ===================================================================
# Facebook Publisher
# ===================================================================


class TestFacebookPublisher:
    @pytest.mark.asyncio
    async def test_publish_success(self, tmp_path):
        video = tmp_path / "fb.mp4"
        video.write_bytes(b"\x00")

        async def mock_upload(video_path, description, access_token, page_id):
            return {"id": "fb-vid-001"}

        pub = FacebookPublisher(upload_fn=mock_upload, page_id="12345")
        req = PublishRequest(video_path=str(video), caption="FB post")
        result = await pub.publish(req)
        assert result.status == PublishStatus.PUBLISHED
        assert result.post_id == "fb-vid-001"
        assert "facebook.com" in result.url

    @pytest.mark.asyncio
    async def test_publish_file_missing(self):
        pub = FacebookPublisher()
        result = await pub.publish(PublishRequest(video_path="/nope.mp4"))
        assert result.status == PublishStatus.FAILED

    @pytest.mark.asyncio
    async def test_check_status_ready(self):
        async def mock_status(post_id, token):
            return {"status": {"video_status": "ready"}}

        pub = FacebookPublisher(status_fn=mock_status)
        assert await pub.check_status("fb-1") == PublishStatus.PUBLISHED

    @pytest.mark.asyncio
    async def test_check_status_processing(self):
        async def mock_status(post_id, token):
            return {"status": {"video_status": "processing"}}

        pub = FacebookPublisher(status_fn=mock_status)
        assert await pub.check_status("fb-1") == PublishStatus.PROCESSING

    @pytest.mark.asyncio
    async def test_delete(self):
        async def mock_delete(post_id, token):
            pass

        pub = FacebookPublisher(delete_fn=mock_delete)
        assert await pub.delete_post("fb-1") is True

    @pytest.mark.asyncio
    async def test_delete_failure(self):
        async def mock_delete(post_id, token):
            raise RuntimeError("Not authorized")

        pub = FacebookPublisher(delete_fn=mock_delete)
        assert await pub.delete_post("fb-1") is False

    @pytest.mark.asyncio
    async def test_get_metrics(self):
        async def mock_metrics(post_id, token):
            return {"views": 2000, "likes": 100, "comments": 15, "shares": 8}

        pub = FacebookPublisher(metrics_fn=mock_metrics)
        m = await pub.get_metrics("fb-1")
        assert m.views == 2000
        assert m.shares == 8
        assert m.engagement_rate > 0
