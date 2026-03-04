"""Trending Scraper — Playwright-based scraping of YouTube and TikTok trending pages.

Scrapes:
  - YouTube Trending page (by country)
  - TikTok trending hashtags page
  - TikTok discover page per niche

All Playwright calls are behind injectable callables for testability.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable

logger = logging.getLogger(__name__)


@dataclass
class ScrapedTrend:
    """A trending item scraped from a platform."""

    title: str
    url: str = ""
    platform: str = ""
    country: str = "US"
    views: int = 0
    hashtag: str = ""
    category: str = ""
    rank: int = 0


class TrendingScraper:
    """Scrapes trending pages on YouTube and TikTok via Playwright.

    Usage::

        scraper = TrendingScraper()
        yt_trends = await scraper.scrape_youtube_trending("US")
        tt_hashtags = await scraper.scrape_tiktok_hashtags()
        tt_discover = await scraper.scrape_tiktok_discover("gaming")
    """

    def __init__(
        self,
        yt_scrape_fn: Callable[[str], Awaitable[list[dict[str, Any]]]] | None = None,
        tt_hashtag_fn: Callable[[], Awaitable[list[dict[str, Any]]]] | None = None,
        tt_discover_fn: Callable[[str], Awaitable[list[dict[str, Any]]]] | None = None,
    ) -> None:
        self._yt_scrape_fn = yt_scrape_fn or self._default_yt
        self._tt_hashtag_fn = tt_hashtag_fn or self._default_tt_hashtags
        self._tt_discover_fn = tt_discover_fn or self._default_tt_discover

    async def scrape_youtube_trending(
        self,
        country: str = "US",
    ) -> list[ScrapedTrend]:
        """Scrape YouTube Trending page for a country."""
        raw = await self._yt_scrape_fn(country)
        return [
            ScrapedTrend(
                title=item.get("title", ""),
                url=item.get("url", ""),
                platform="youtube",
                country=country,
                views=item.get("views", 0),
                category=item.get("category", ""),
                rank=idx + 1,
            )
            for idx, item in enumerate(raw)
        ]

    async def scrape_tiktok_hashtags(self) -> list[ScrapedTrend]:
        """Scrape TikTok trending hashtags page."""
        raw = await self._tt_hashtag_fn()
        return [
            ScrapedTrend(
                title=item.get("hashtag", ""),
                hashtag=item.get("hashtag", ""),
                url=item.get("url", ""),
                platform="tiktok",
                views=item.get("views", 0),
                rank=idx + 1,
            )
            for idx, item in enumerate(raw)
        ]

    async def scrape_tiktok_discover(
        self,
        niche: str,
    ) -> list[ScrapedTrend]:
        """Scrape TikTok discover page for a specific niche."""
        raw = await self._tt_discover_fn(niche)
        return [
            ScrapedTrend(
                title=item.get("title", ""),
                url=item.get("url", ""),
                platform="tiktok",
                views=item.get("views", 0),
                hashtag=item.get("hashtag", ""),
                category=niche,
                rank=idx + 1,
            )
            for idx, item in enumerate(raw)
        ]

    # -- Default stubs -------------------------------------------------------

    @staticmethod
    async def _default_yt(country: str) -> list[dict[str, Any]]:
        return []

    @staticmethod
    async def _default_tt_hashtags() -> list[dict[str, Any]]:
        return []

    @staticmethod
    async def _default_tt_discover(niche: str) -> list[dict[str, Any]]:
        return []
