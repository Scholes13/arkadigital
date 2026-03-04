"""Content Discovery — watchlist monitor, RSS feed polling, live stream detection.

Provides:
  - check_watchlist(niche_id) → new videos from watched channels
  - check_rss_feeds(channel_ids) → parse YouTube RSS
  - check_live_streams(channel_ids) → detect active live streams
  - check_youtube_api(query) → search trending in niche
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable

logger = logging.getLogger(__name__)


@dataclass
class DiscoveredVideo:
    """A video discovered from a watched channel or search."""

    video_id: str
    channel_id: str
    title: str = ""
    url: str = ""
    published_at: str = ""
    duration: int = 0  # seconds
    views: int = 0
    is_live: bool = False
    niche_id: str = ""


@dataclass
class WatchlistChannel:
    """A channel in the watchlist."""

    channel_id: str
    channel_name: str = ""
    niche_id: str = ""
    last_checked: float = 0.0
    enabled: bool = True


class ContentDiscovery:
    """Monitors channels and discovers new content.

    Usage::

        discovery = ContentDiscovery()
        discovery.add_channel("UC123", "gaming", "PewDiePie")
        new_videos = await discovery.check_watchlist("gaming")
        live = await discovery.check_live_streams(["UC123"])
    """

    def __init__(
        self,
        rss_fn: Callable[[list[str]], Awaitable[list[dict[str, Any]]]] | None = None,
        search_fn: Callable[[str, list[str]], Awaitable[list[dict[str, Any]]]] | None = None,
        live_fn: Callable[[list[str]], Awaitable[list[dict[str, Any]]]] | None = None,
    ) -> None:
        self._rss_fn = rss_fn or self._default_rss
        self._search_fn = search_fn or self._default_search
        self._live_fn = live_fn or self._default_live
        self._channels: dict[str, WatchlistChannel] = {}
        self._seen_videos: set[str] = set()

    # -- Watchlist management ------------------------------------------------

    def add_channel(
        self,
        channel_id: str,
        niche_id: str = "",
        channel_name: str = "",
    ) -> WatchlistChannel:
        """Add a channel to the watchlist."""
        channel = WatchlistChannel(
            channel_id=channel_id,
            channel_name=channel_name,
            niche_id=niche_id,
        )
        self._channels[channel_id] = channel
        return channel

    def remove_channel(self, channel_id: str) -> bool:
        """Remove a channel from the watchlist."""
        if channel_id in self._channels:
            del self._channels[channel_id]
            return True
        return False

    def list_channels(self, niche_id: str | None = None) -> list[WatchlistChannel]:
        """List watched channels, optionally filtered by niche."""
        channels = list(self._channels.values())
        if niche_id:
            channels = [c for c in channels if c.niche_id == niche_id]
        return channels

    def set_channel_enabled(self, channel_id: str, enabled: bool) -> bool:
        """Enable/disable a channel."""
        if channel_id in self._channels:
            self._channels[channel_id].enabled = enabled
            return True
        return False

    # -- Discovery -----------------------------------------------------------

    async def check_watchlist(self, niche_id: str | None = None) -> list[DiscoveredVideo]:
        """Check all watched channels for new videos.

        Returns only unseen videos.
        """
        channels = self.list_channels(niche_id)
        enabled = [c for c in channels if c.enabled]
        if not enabled:
            return []

        channel_ids = [c.channel_id for c in enabled]
        raw_videos = await self._rss_fn(channel_ids)

        new_videos = []
        for raw in raw_videos:
            vid_id = raw.get("video_id", "")
            if vid_id in self._seen_videos:
                continue

            channel = self._channels.get(raw.get("channel_id", ""))
            video = DiscoveredVideo(
                video_id=vid_id,
                channel_id=raw.get("channel_id", ""),
                title=raw.get("title", ""),
                url=raw.get("url", f"https://www.youtube.com/watch?v={vid_id}"),
                published_at=raw.get("published_at", ""),
                niche_id=channel.niche_id if channel else "",
            )
            new_videos.append(video)
            self._seen_videos.add(vid_id)

        # Update last_checked
        for ch in enabled:
            ch.last_checked = time.time()

        return new_videos

    async def check_rss_feeds(self, channel_ids: list[str]) -> list[DiscoveredVideo]:
        """Parse YouTube RSS feeds for new videos."""
        raw_videos = await self._rss_fn(channel_ids)
        return [
            DiscoveredVideo(
                video_id=v.get("video_id", ""),
                channel_id=v.get("channel_id", ""),
                title=v.get("title", ""),
                url=v.get("url", ""),
                published_at=v.get("published_at", ""),
            )
            for v in raw_videos
        ]

    async def check_live_streams(
        self,
        channel_ids: list[str] | None = None,
    ) -> list[DiscoveredVideo]:
        """Detect currently active live streams."""
        if channel_ids is None:
            channel_ids = [
                c.channel_id for c in self._channels.values() if c.enabled
            ]

        raw_streams = await self._live_fn(channel_ids)
        return [
            DiscoveredVideo(
                video_id=s.get("video_id", ""),
                channel_id=s.get("channel_id", ""),
                title=s.get("title", ""),
                url=s.get("url", ""),
                is_live=True,
            )
            for s in raw_streams
        ]

    async def search_youtube(
        self,
        query: str,
        niche_keywords: list[str] | None = None,
    ) -> list[DiscoveredVideo]:
        """Search YouTube for videos matching a query."""
        raw_results = await self._search_fn(query, niche_keywords or [])
        return [
            DiscoveredVideo(
                video_id=r.get("video_id", ""),
                channel_id=r.get("channel_id", ""),
                title=r.get("title", ""),
                url=r.get("url", ""),
                views=r.get("views", 0),
                duration=r.get("duration", 0),
            )
            for r in raw_results
        ]

    def mark_seen(self, video_id: str) -> None:
        """Mark a video as seen."""
        self._seen_videos.add(video_id)

    def clear_seen(self) -> None:
        """Clear the seen videos cache."""
        self._seen_videos.clear()

    # -- Default stubs -------------------------------------------------------

    @staticmethod
    async def _default_rss(channel_ids: list[str]) -> list[dict[str, Any]]:
        return []

    @staticmethod
    async def _default_search(query: str, keywords: list[str]) -> list[dict[str, Any]]:
        return []

    @staticmethod
    async def _default_live(channel_ids: list[str]) -> list[dict[str, Any]]:
        return []
