"""Tests for TrendAnalyzer."""

import time
import pytest

from core.analyzers.trend_analyzer import (
    TrendAnalyzer,
    TrendItem,
    TrendSnapshot,
)


class TestTrendItem:
    def test_defaults(self):
        t = TrendItem(tag="gaming", platform="tiktok")
        assert t.country == "US"
        assert t.velocity == 0.0


class TestScrapeTrending:
    @pytest.mark.asyncio
    async def test_scrape_returns_snapshot(self):
        async def mock_scrape(platform, country):
            return [
                {"tag": "#gaming", "views": 50000, "post_count": 1000},
                {"tag": "#fps", "views": 20000, "post_count": 500},
            ]

        analyzer = TrendAnalyzer(scrape_fn=mock_scrape)
        snapshot = await analyzer.scrape_trending("tiktok", "US")
        assert len(snapshot.items) == 2
        assert snapshot.platform == "tiktok"
        assert snapshot.items[0].tag == "#gaming"
        assert snapshot.items[0].views == 50000

    @pytest.mark.asyncio
    async def test_empty_scrape(self):
        analyzer = TrendAnalyzer()
        snapshot = await analyzer.scrape_trending("tiktok")
        assert len(snapshot.items) == 0

    @pytest.mark.asyncio
    async def test_scrape_adds_to_history(self):
        async def mock_scrape(platform, country):
            return [{"tag": "t1", "views": 100}]

        analyzer = TrendAnalyzer(scrape_fn=mock_scrape)
        await analyzer.scrape_trending("tiktok")
        await analyzer.scrape_trending("youtube")
        assert len(analyzer._history) == 2


class TestComputeVelocity:
    def test_velocity_with_growth(self):
        analyzer = TrendAnalyzer()
        now = time.time()
        snaps = [
            TrendSnapshot(
                platform="tiktok",
                country="US",
                items=[TrendItem(tag="#gaming", platform="tiktok", views=1000)],
                scraped_at=now - 3600,  # 1 hour ago
            ),
            TrendSnapshot(
                platform="tiktok",
                country="US",
                items=[TrendItem(tag="#gaming", platform="tiktok", views=5000)],
                scraped_at=now,
            ),
        ]
        velocity = analyzer.compute_velocity("#gaming", snaps)
        assert velocity == pytest.approx(4000.0)  # 4000 views/hour

    def test_velocity_insufficient_data(self):
        analyzer = TrendAnalyzer()
        assert analyzer.compute_velocity("#nothing") == 0.0

    def test_velocity_single_snapshot(self):
        analyzer = TrendAnalyzer()
        snap = TrendSnapshot(
            platform="tiktok",
            country="US",
            items=[TrendItem(tag="#gaming", platform="tiktok", views=1000)],
        )
        assert analyzer.compute_velocity("#gaming", [snap]) == 0.0

    def test_velocity_case_insensitive(self):
        analyzer = TrendAnalyzer()
        now = time.time()
        snaps = [
            TrendSnapshot(
                platform="tiktok", country="US",
                items=[TrendItem(tag="#Gaming", platform="tiktok", views=100)],
                scraped_at=now - 7200,
            ),
            TrendSnapshot(
                platform="tiktok", country="US",
                items=[TrendItem(tag="#gaming", platform="tiktok", views=500)],
                scraped_at=now,
            ),
        ]
        velocity = analyzer.compute_velocity("gaming", snaps)
        assert velocity == pytest.approx(200.0)  # 400/2 hours


class TestDetectEmergingTrends:
    @pytest.mark.asyncio
    async def test_detects_new_trends(self):
        async def mock_scrape(platform, country):
            return [
                {"tag": "#gaming", "views": 5000},
                {"tag": "#newtrend", "views": 3000},
                {"tag": "#oldtag", "views": 2000},
            ]

        analyzer = TrendAnalyzer(scrape_fn=mock_scrape)
        await analyzer.scrape_trending("tiktok")

        emerging = analyzer.detect_emerging_trends(
            "gaming",
            known_tags=["gaming", "oldtag"],
        )
        assert len(emerging) == 1
        assert emerging[0].tag == "#newtrend"

    @pytest.mark.asyncio
    async def test_filters_by_keywords(self):
        async def mock_scrape(platform, country):
            return [
                {"tag": "#gamingclips", "views": 5000},
                {"tag": "#cooking101", "views": 3000},
            ]

        analyzer = TrendAnalyzer(scrape_fn=mock_scrape)
        await analyzer.scrape_trending("tiktok")

        emerging = analyzer.detect_emerging_trends(
            "gaming",
            niche_keywords=["gaming"],
        )
        assert len(emerging) == 1
        assert "gaming" in emerging[0].tag.lower()

    def test_no_history_returns_empty(self):
        analyzer = TrendAnalyzer()
        assert analyzer.detect_emerging_trends("gaming") == []


class TestGetTopTrends:
    @pytest.mark.asyncio
    async def test_get_top_n(self):
        async def mock_scrape(platform, country):
            return [
                {"tag": f"#tag{i}", "views": (10 - i) * 1000}
                for i in range(8)
            ]

        analyzer = TrendAnalyzer(scrape_fn=mock_scrape)
        await analyzer.scrape_trending("tiktok")

        top = analyzer.get_top_trends(n=3)
        assert len(top) == 3
        assert top[0].views > top[1].views > top[2].views

    def test_empty_history(self):
        analyzer = TrendAnalyzer()
        assert analyzer.get_top_trends() == []

    @pytest.mark.asyncio
    async def test_filter_by_platform(self):
        async def mock_scrape(platform, country):
            return [{"tag": f"#{platform}_tag", "views": 1000}]

        analyzer = TrendAnalyzer(scrape_fn=mock_scrape)
        await analyzer.scrape_trending("tiktok")
        await analyzer.scrape_trending("youtube")

        top = analyzer.get_top_trends(platform="tiktok")
        assert len(top) == 1
        assert "tiktok" in top[0].tag


class TestClearHistory:
    @pytest.mark.asyncio
    async def test_clear(self):
        async def mock_scrape(platform, country):
            return [{"tag": "#x", "views": 1}]

        analyzer = TrendAnalyzer(scrape_fn=mock_scrape)
        await analyzer.scrape_trending("tiktok")
        cleared = analyzer.clear_history()
        assert cleared == 1
        assert len(analyzer._history) == 0
