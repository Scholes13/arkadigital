"""Tests for PerformanceTracker."""

import pytest
from datetime import datetime, timedelta, timezone

from core.analyzers.performance import (
    AggregatedInsights,
    PerformanceTracker,
    TrackedPost,
)


class TestTrackedPost:
    def test_defaults(self):
        p = TrackedPost(post_id="p1", platform="tiktok")
        assert p.niche_id == ""
        assert p.metrics == {}
        assert p.last_scraped is None


class TestTracking:
    def test_track_post(self):
        tracker = PerformanceTracker()
        post = tracker.track_post("p1", "tiktok", niche_id="gaming", content_type="clip")
        assert post.post_id == "p1"
        assert post.platform == "tiktok"
        assert post.niche_id == "gaming"

    def test_untrack_existing(self):
        tracker = PerformanceTracker()
        tracker.track_post("p1", "tiktok")
        assert tracker.untrack_post("p1") is True
        assert tracker.get_tracked("p1") is None

    def test_untrack_nonexistent(self):
        tracker = PerformanceTracker()
        assert tracker.untrack_post("nope") is False

    def test_get_tracked(self):
        tracker = PerformanceTracker()
        tracker.track_post("p1", "tiktok")
        assert tracker.get_tracked("p1") is not None
        assert tracker.get_tracked("nope") is None

    def test_list_tracked_all(self):
        tracker = PerformanceTracker()
        tracker.track_post("p1", "tiktok", niche_id="gaming")
        tracker.track_post("p2", "youtube", niche_id="cooking")
        assert len(tracker.list_tracked()) == 2

    def test_list_tracked_by_niche(self):
        tracker = PerformanceTracker()
        tracker.track_post("p1", "tiktok", niche_id="gaming")
        tracker.track_post("p2", "tiktok", niche_id="cooking")
        gaming = tracker.list_tracked(niche_id="gaming")
        assert len(gaming) == 1
        assert gaming[0].post_id == "p1"


class TestScraping:
    @pytest.mark.asyncio
    async def test_scrape_metrics(self):
        async def mock_scrape(post_id, platform):
            return {"views": 5000, "likes": 200}

        tracker = PerformanceTracker(scrape_fn=mock_scrape)
        tracker.track_post("p1", "tiktok")
        metrics = await tracker.scrape_metrics("p1", "tiktok")
        assert metrics["views"] == 5000

        post = tracker.get_tracked("p1")
        assert post.metrics["views"] == 5000
        assert post.last_scraped is not None

    @pytest.mark.asyncio
    async def test_scrape_all(self):
        call_count = [0]

        async def mock_scrape(post_id, platform):
            call_count[0] += 1
            return {"views": 100}

        tracker = PerformanceTracker(scrape_fn=mock_scrape)
        tracker.track_post("p1", "tiktok")
        tracker.track_post("p2", "youtube")
        count = await tracker.scrape_all()
        assert count == 2
        assert call_count[0] == 2

    @pytest.mark.asyncio
    async def test_default_scrape(self):
        tracker = PerformanceTracker()
        metrics = await tracker.scrape_metrics("p1", "tiktok")
        assert metrics["views"] == 0


class TestPruning:
    def test_should_prune_old(self):
        tracker = PerformanceTracker()
        old = datetime.now(timezone.utc) - timedelta(days=31)
        assert tracker.should_prune(old) is True

    def test_should_not_prune_recent(self):
        tracker = PerformanceTracker()
        assert tracker.should_prune(datetime.now(timezone.utc)) is False

    def test_should_prune_naive_datetime(self):
        tracker = PerformanceTracker()
        old = datetime.utcnow() - timedelta(days=31)
        assert tracker.should_prune(old) is True

    def test_prune_old_metrics(self):
        tracker = PerformanceTracker()
        old_date = datetime.now(timezone.utc) - timedelta(days=35)
        tracker.track_post("old", "tiktok", published_at=old_date)
        tracker.track_post("new", "tiktok")
        pruned = tracker.prune_old_metrics()
        assert pruned == 1
        assert tracker.get_tracked("old") is None
        assert tracker.get_tracked("new") is not None

    def test_custom_retention(self):
        tracker = PerformanceTracker(retention_days=7)
        old = datetime.now(timezone.utc) - timedelta(days=8)
        assert tracker.should_prune(old) is True
        recent = datetime.now(timezone.utc) - timedelta(days=5)
        assert tracker.should_prune(recent) is False


class TestAggregation:
    def test_aggregate_empty(self):
        tracker = PerformanceTracker()
        insights = tracker.aggregate_to_playbook("gaming")
        assert insights.total_posts == 0
        assert insights.niche_id == "gaming"

    def test_aggregate_with_data(self):
        tracker = PerformanceTracker()

        p1 = tracker.track_post("p1", "tiktok", niche_id="gaming", content_type="clip")
        p1.metrics = {"views": 1000, "likes": 50, "comments": 10, "shares": 5}
        p1.published_at = datetime(2026, 1, 1, 18, 0, tzinfo=timezone.utc)

        p2 = tracker.track_post("p2", "tiktok", niche_id="gaming", content_type="ai_generated")
        p2.metrics = {"views": 2000, "likes": 100, "comments": 20, "shares": 10}
        p2.published_at = datetime(2026, 1, 1, 20, 0, tzinfo=timezone.utc)

        insights = tracker.aggregate_to_playbook("gaming")
        assert insights.total_posts == 2
        assert insights.avg_views == 1500.0
        assert insights.avg_likes == 75.0
        assert "clip" in insights.content_type_scores
        assert "ai_generated" in insights.content_type_scores
        assert insights.content_type_scores["ai_generated"] > insights.content_type_scores["clip"]

    def test_aggregate_ignores_other_niches(self):
        tracker = PerformanceTracker()
        p1 = tracker.track_post("p1", "tiktok", niche_id="gaming")
        p1.metrics = {"views": 1000}
        tracker.track_post("p2", "tiktok", niche_id="cooking")

        insights = tracker.aggregate_to_playbook("gaming")
        assert insights.total_posts == 1


class TestStats:
    def test_stats(self):
        tracker = PerformanceTracker()
        tracker.track_post("p1", "tiktok", niche_id="gaming")
        tracker.track_post("p2", "youtube", niche_id="cooking")
        stats = tracker.stats()
        assert stats["total_tracked"] == 2
        assert "gaming" in stats["niches"]
        assert "tiktok" in stats["platforms"]


class TestRestorationHierarchy:
    def test_parent_niche_id_returns_parent_for_subniche(self):
        tracker = PerformanceTracker()
        assert tracker.parent_niche_id("restorasi:restorasi-mobil") == "restorasi"
        assert tracker.parent_niche_id("gaming") is None

    def test_aggregate_parent_restorasi_collects_children(self):
        tracker = PerformanceTracker()

        mobil = tracker.track_post("p1", "youtube", niche_id="restorasi:restorasi-mobil", content_type="ai_generated")
        mobil.metrics = {"views": 1000, "likes": 100, "comments": 10, "shares": 5}

        rumah = tracker.track_post("p2", "youtube", niche_id="restorasi:renovasi-rumah", content_type="ai_generated")
        rumah.metrics = {"views": 3000, "likes": 150, "comments": 20, "shares": 10}

        insights = tracker.aggregate_to_playbook("restorasi")

        assert insights.total_posts == 2
        assert insights.avg_views == 2000.0
        assert insights.content_type_scores["ai_generated"] == 2000.0
