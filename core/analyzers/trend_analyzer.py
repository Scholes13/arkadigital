"""Trend Analyzer — scrape trending topics, compute velocity, detect emerging trends.

Provides:
  - scrape_trending(platform, country) → trending hashtags/topics
  - compute_velocity(hashtag, timeframe) → velocity score
  - detect_emerging_trends(niche_id) → new trends not yet in playbook
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable

logger = logging.getLogger(__name__)


@dataclass
class TrendItem:
    """A single trending topic/hashtag."""

    tag: str
    platform: str
    country: str = "US"
    views: int = 0
    post_count: int = 0
    velocity: float = 0.0  # rate of growth
    scraped_at: float = field(default_factory=time.time)


@dataclass
class TrendSnapshot:
    """A snapshot of trending items at a point in time."""

    platform: str
    country: str
    items: list[TrendItem] = field(default_factory=list)
    scraped_at: float = field(default_factory=time.time)


class TrendAnalyzer:
    """Analyzes trends across platforms.

    Usage::

        analyzer = TrendAnalyzer()
        snapshot = await analyzer.scrape_trending("tiktok", "US")
        velocity = analyzer.compute_velocity("#gaming", snapshots)
        emerging = analyzer.detect_emerging_trends("gaming", known_tags)
    """

    def __init__(
        self,
        scrape_fn: Callable[[str, str], Awaitable[list[dict[str, Any]]]] | None = None,
    ) -> None:
        self._scrape_fn = scrape_fn or self._default_scrape
        self._history: list[TrendSnapshot] = []

    async def scrape_trending(
        self,
        platform: str,
        country: str = "US",
    ) -> TrendSnapshot:
        """Scrape current trending topics for a platform/country."""
        raw_items = await self._scrape_fn(platform, country)

        items = [
            TrendItem(
                tag=item.get("tag", ""),
                platform=platform,
                country=country,
                views=item.get("views", 0),
                post_count=item.get("post_count", 0),
            )
            for item in raw_items
        ]

        snapshot = TrendSnapshot(
            platform=platform,
            country=country,
            items=items,
        )
        self._history.append(snapshot)
        return snapshot

    def compute_velocity(
        self,
        tag: str,
        snapshots: list[TrendSnapshot] | None = None,
    ) -> float:
        """Compute velocity (rate of growth) for a hashtag.

        Velocity = (latest_views - earliest_views) / time_delta_hours.
        Returns 0.0 if insufficient data.
        """
        snaps = snapshots or self._history
        tag_lower = tag.lower().lstrip("#")

        # Collect (timestamp, views) data points for this tag
        data_points: list[tuple[float, int]] = []
        for snapshot in snaps:
            for item in snapshot.items:
                if item.tag.lower().lstrip("#") == tag_lower:
                    data_points.append((snapshot.scraped_at, item.views))

        if len(data_points) < 2:
            return 0.0

        data_points.sort(key=lambda dp: dp[0])
        earliest_time, earliest_views = data_points[0]
        latest_time, latest_views = data_points[-1]

        time_delta_hours = (latest_time - earliest_time) / 3600
        if time_delta_hours <= 0:
            return 0.0

        return (latest_views - earliest_views) / time_delta_hours

    def detect_emerging_trends(
        self,
        niche_id: str,
        known_tags: list[str] | None = None,
        niche_keywords: list[str] | None = None,
    ) -> list[TrendItem]:
        """Detect trending items that are new (not in known tags).

        Filters by niche_keywords if provided — only returns trends
        whose tag contains any of the niche keywords.
        """
        known_set = {t.lower().lstrip("#") for t in (known_tags or [])}
        keywords = [kw.lower() for kw in (niche_keywords or [])]

        if not self._history:
            return []

        latest = self._history[-1]
        emerging = []

        for item in latest.items:
            tag_clean = item.tag.lower().lstrip("#")
            if tag_clean in known_set:
                continue

            # If keywords provided, only include relevant trends
            if keywords and not any(kw in tag_clean for kw in keywords):
                continue

            emerging.append(item)

        return emerging

    def get_top_trends(
        self,
        platform: str | None = None,
        n: int = 10,
    ) -> list[TrendItem]:
        """Get top N trending items from the latest snapshot."""
        if not self._history:
            return []

        latest = self._history[-1]
        if platform and latest.platform != platform:
            # Search for the latest snapshot for this platform
            for snap in reversed(self._history):
                if snap.platform == platform:
                    latest = snap
                    break
            else:
                return []

        sorted_items = sorted(latest.items, key=lambda i: i.views, reverse=True)
        return sorted_items[:n]

    def clear_history(self) -> int:
        """Clear all history. Returns count of snapshots cleared."""
        count = len(self._history)
        self._history.clear()
        return count

    # -- Default stubs -------------------------------------------------------

    @staticmethod
    async def _default_scrape(
        platform: str,
        country: str,
    ) -> list[dict[str, Any]]:
        return []
