"""Tests for TrendingScraper."""

import pytest

from core.analyzers.trending_scraper import ScrapedTrend, TrendingScraper


class TestScrapedTrend:
    def test_defaults(self):
        t = ScrapedTrend(title="Test")
        assert t.country == "US"
        assert t.rank == 0


class TestYouTubeTrending:
    @pytest.mark.asyncio
    async def test_scrape(self):
        async def mock_yt(country):
            return [
                {"title": "Viral Video", "url": "https://yt.com/1", "views": 1_000_000, "category": "Gaming"},
                {"title": "Music Video", "url": "https://yt.com/2", "views": 500_000, "category": "Music"},
            ]

        scraper = TrendingScraper(yt_scrape_fn=mock_yt)
        trends = await scraper.scrape_youtube_trending("US")
        assert len(trends) == 2
        assert trends[0].platform == "youtube"
        assert trends[0].rank == 1
        assert trends[0].country == "US"
        assert trends[0].views == 1_000_000

    @pytest.mark.asyncio
    async def test_different_country(self):
        async def mock_yt(country):
            return [{"title": f"Trending in {country}", "views": 100}]

        scraper = TrendingScraper(yt_scrape_fn=mock_yt)
        trends = await scraper.scrape_youtube_trending("JP")
        assert trends[0].country == "JP"

    @pytest.mark.asyncio
    async def test_default_empty(self):
        scraper = TrendingScraper()
        trends = await scraper.scrape_youtube_trending()
        assert trends == []


class TestTikTokHashtags:
    @pytest.mark.asyncio
    async def test_scrape(self):
        async def mock_tt():
            return [
                {"hashtag": "#fyp", "views": 2_000_000, "url": "https://tiktok.com/tag/fyp"},
                {"hashtag": "#gaming", "views": 1_000_000},
            ]

        scraper = TrendingScraper(tt_hashtag_fn=mock_tt)
        trends = await scraper.scrape_tiktok_hashtags()
        assert len(trends) == 2
        assert trends[0].platform == "tiktok"
        assert trends[0].hashtag == "#fyp"
        assert trends[0].rank == 1

    @pytest.mark.asyncio
    async def test_default_empty(self):
        scraper = TrendingScraper()
        assert await scraper.scrape_tiktok_hashtags() == []


class TestTikTokDiscover:
    @pytest.mark.asyncio
    async def test_scrape(self):
        async def mock_discover(niche):
            return [
                {"title": f"Top {niche} clip", "views": 500_000, "hashtag": f"#{niche}"},
            ]

        scraper = TrendingScraper(tt_discover_fn=mock_discover)
        trends = await scraper.scrape_tiktok_discover("gaming")
        assert len(trends) == 1
        assert trends[0].category == "gaming"
        assert trends[0].hashtag == "#gaming"

    @pytest.mark.asyncio
    async def test_default_empty(self):
        scraper = TrendingScraper()
        assert await scraper.scrape_tiktok_discover("gaming") == []
