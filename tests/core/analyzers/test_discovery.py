"""Tests for ContentDiscovery."""

import pytest

from core.analyzers.discovery import (
    ContentDiscovery,
    DiscoveredVideo,
    WatchlistChannel,
)


class TestWatchlistManagement:
    def test_add_channel(self):
        d = ContentDiscovery()
        ch = d.add_channel("UC123", niche_id="gaming", channel_name="TestCh")
        assert ch.channel_id == "UC123"
        assert ch.niche_id == "gaming"

    def test_remove_channel(self):
        d = ContentDiscovery()
        d.add_channel("UC123")
        assert d.remove_channel("UC123") is True
        assert d.remove_channel("UC123") is False

    def test_list_channels_all(self):
        d = ContentDiscovery()
        d.add_channel("UC1", niche_id="gaming")
        d.add_channel("UC2", niche_id="cooking")
        assert len(d.list_channels()) == 2

    def test_list_channels_by_niche(self):
        d = ContentDiscovery()
        d.add_channel("UC1", niche_id="gaming")
        d.add_channel("UC2", niche_id="cooking")
        gaming = d.list_channels(niche_id="gaming")
        assert len(gaming) == 1
        assert gaming[0].channel_id == "UC1"

    def test_enable_disable(self):
        d = ContentDiscovery()
        d.add_channel("UC1")
        assert d.set_channel_enabled("UC1", False) is True
        assert d._channels["UC1"].enabled is False
        assert d.set_channel_enabled("nope", True) is False


class TestCheckWatchlist:
    @pytest.mark.asyncio
    async def test_discovers_new_videos(self):
        async def mock_rss(channel_ids):
            return [
                {"video_id": "v1", "channel_id": "UC1", "title": "New Video"},
                {"video_id": "v2", "channel_id": "UC1", "title": "Another"},
            ]

        d = ContentDiscovery(rss_fn=mock_rss)
        d.add_channel("UC1", niche_id="gaming")
        videos = await d.check_watchlist()
        assert len(videos) == 2
        assert videos[0].video_id == "v1"
        assert videos[0].niche_id == "gaming"

    @pytest.mark.asyncio
    async def test_skips_seen_videos(self):
        async def mock_rss(channel_ids):
            return [{"video_id": "v1", "channel_id": "UC1", "title": "Old"}]

        d = ContentDiscovery(rss_fn=mock_rss)
        d.add_channel("UC1")
        d.mark_seen("v1")
        videos = await d.check_watchlist()
        assert len(videos) == 0

    @pytest.mark.asyncio
    async def test_filters_by_niche(self):
        async def mock_rss(channel_ids):
            return [{"video_id": f"v_{ch}", "channel_id": ch} for ch in channel_ids]

        d = ContentDiscovery(rss_fn=mock_rss)
        d.add_channel("UC1", niche_id="gaming")
        d.add_channel("UC2", niche_id="cooking")

        gaming_vids = await d.check_watchlist(niche_id="gaming")
        assert len(gaming_vids) == 1

    @pytest.mark.asyncio
    async def test_skips_disabled_channels(self):
        async def mock_rss(channel_ids):
            return [{"video_id": f"v_{ch}", "channel_id": ch} for ch in channel_ids]

        d = ContentDiscovery(rss_fn=mock_rss)
        d.add_channel("UC1", niche_id="gaming")
        d.set_channel_enabled("UC1", False)
        videos = await d.check_watchlist()
        assert len(videos) == 0

    @pytest.mark.asyncio
    async def test_updates_last_checked(self):
        async def mock_rss(channel_ids):
            return []

        d = ContentDiscovery(rss_fn=mock_rss)
        d.add_channel("UC1")
        assert d._channels["UC1"].last_checked == 0.0
        await d.check_watchlist()
        assert d._channels["UC1"].last_checked > 0


class TestRSSFeeds:
    @pytest.mark.asyncio
    async def test_check_rss(self):
        async def mock_rss(channel_ids):
            return [{"video_id": "rss1", "channel_id": "UC1", "title": "RSS Vid"}]

        d = ContentDiscovery(rss_fn=mock_rss)
        videos = await d.check_rss_feeds(["UC1"])
        assert len(videos) == 1
        assert videos[0].video_id == "rss1"

    @pytest.mark.asyncio
    async def test_default_returns_empty(self):
        d = ContentDiscovery()
        videos = await d.check_rss_feeds(["UC1"])
        assert videos == []


class TestLiveStreams:
    @pytest.mark.asyncio
    async def test_detect_live(self):
        async def mock_live(channel_ids):
            return [{"video_id": "live1", "channel_id": "UC1", "title": "LIVE NOW"}]

        d = ContentDiscovery(live_fn=mock_live)
        streams = await d.check_live_streams(["UC1"])
        assert len(streams) == 1
        assert streams[0].is_live is True

    @pytest.mark.asyncio
    async def test_uses_watchlist_channels(self):
        async def mock_live(channel_ids):
            return [{"video_id": f"l_{ch}", "channel_id": ch} for ch in channel_ids]

        d = ContentDiscovery(live_fn=mock_live)
        d.add_channel("UC1")
        d.add_channel("UC2")
        streams = await d.check_live_streams()
        assert len(streams) == 2

    @pytest.mark.asyncio
    async def test_default_returns_empty(self):
        d = ContentDiscovery()
        assert await d.check_live_streams(["UC1"]) == []


class TestSearchYouTube:
    @pytest.mark.asyncio
    async def test_search(self):
        async def mock_search(query, keywords):
            return [
                {"video_id": "s1", "channel_id": "UC1", "title": f"Result: {query}", "views": 1000},
            ]

        d = ContentDiscovery(search_fn=mock_search)
        results = await d.search_youtube("gaming highlights")
        assert len(results) == 1
        assert results[0].views == 1000

    @pytest.mark.asyncio
    async def test_default_returns_empty(self):
        d = ContentDiscovery()
        results = await d.search_youtube("test")
        assert results == []


class TestSeenManagement:
    def test_mark_seen(self):
        d = ContentDiscovery()
        d.mark_seen("v1")
        assert "v1" in d._seen_videos

    def test_clear_seen(self):
        d = ContentDiscovery()
        d.mark_seen("v1")
        d.clear_seen()
        assert len(d._seen_videos) == 0
