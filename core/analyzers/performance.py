"""Performance Tracker — scrape, track, prune, and aggregate post metrics.

Implements a 30-day lifecycle for post metrics:
1. Track a post after publishing
2. Periodically scrape metrics from platform APIs
3. Aggregate insights into the niche playbook before pruning
4. Prune metrics older than 30 days
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Awaitable

logger = logging.getLogger(__name__)

RETENTION_DAYS = 30


@dataclass
class TrackedPost:
    """A post being tracked for metrics."""

    post_id: str
    platform: str
    niche_id: str = ""
    published_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_scraped: datetime | None = None
    metrics: dict[str, int] = field(default_factory=dict)
    content_type: str = ""  # "clip" | "ai_generated" | "mixed"


@dataclass
class AggregatedInsights:
    """Aggregated insights from tracked posts for a niche."""

    niche_id: str
    total_posts: int = 0
    avg_views: float = 0.0
    avg_likes: float = 0.0
    avg_comments: float = 0.0
    avg_shares: float = 0.0
    avg_engagement_rate: float = 0.0
    best_hashtags: list[str] = field(default_factory=list)
    best_posting_hours: list[int] = field(default_factory=list)
    content_type_scores: dict[str, float] = field(default_factory=dict)


class PerformanceTracker:
    """Tracks and analyzes post performance across platforms.

    Usage::

        tracker = PerformanceTracker()
        tracker.track_post("post-123", "tiktok", niche_id="gaming")
        metrics = await tracker.scrape_metrics("post-123", "tiktok")
        pruned = tracker.prune_old_metrics()
        insights = tracker.aggregate_to_playbook("gaming")
    """

    def __init__(
        self,
        scrape_fn: Callable[[str, str], Awaitable[dict[str, int]]] | None = None,
        retention_days: int = RETENTION_DAYS,
    ) -> None:
        self._scrape_fn = scrape_fn or self._default_scrape
        self._retention_days = retention_days
        self._tracked: dict[str, TrackedPost] = {}  # post_id → TrackedPost

    # -- Tracking ------------------------------------------------------------

    def track_post(
        self,
        post_id: str,
        platform: str,
        niche_id: str = "",
        content_type: str = "",
        published_at: datetime | None = None,
    ) -> TrackedPost:
        """Add a post to the tracking queue."""
        post = TrackedPost(
            post_id=post_id,
            platform=platform,
            niche_id=niche_id,
            content_type=content_type,
            published_at=published_at or datetime.now(timezone.utc),
        )
        self._tracked[post_id] = post
        return post

    def untrack_post(self, post_id: str) -> bool:
        """Remove a post from tracking."""
        if post_id in self._tracked:
            del self._tracked[post_id]
            return True
        return False

    def get_tracked(self, post_id: str) -> TrackedPost | None:
        """Get a tracked post by ID."""
        return self._tracked.get(post_id)

    def list_tracked(self, niche_id: str | None = None) -> list[TrackedPost]:
        """List all tracked posts, optionally filtered by niche."""
        posts = list(self._tracked.values())
        if niche_id:
            posts = self._posts_for_niche(niche_id, posts)
        return posts

    # -- Scraping ------------------------------------------------------------

    async def scrape_metrics(self, post_id: str, platform: str) -> dict[str, int]:
        """Scrape current metrics for a post from its platform.

        Updates the tracked post record.
        """
        metrics = await self._scrape_fn(post_id, platform)

        if post_id in self._tracked:
            self._tracked[post_id].metrics = metrics
            self._tracked[post_id].last_scraped = datetime.now(timezone.utc)

        return metrics

    async def scrape_all(self) -> int:
        """Scrape metrics for all tracked posts. Returns count scraped."""
        count = 0
        for post in list(self._tracked.values()):
            try:
                await self.scrape_metrics(post.post_id, post.platform)
                count += 1
            except Exception as exc:
                logger.error("Failed to scrape %s: %s", post.post_id, exc)
        return count

    # -- Pruning -------------------------------------------------------------

    def should_prune(self, published_at: datetime) -> bool:
        """Check if a date is older than the retention window."""
        now = datetime.now(timezone.utc)
        if published_at.tzinfo is None:
            published_at = published_at.replace(tzinfo=timezone.utc)
        return (now - published_at) > timedelta(days=self._retention_days)

    def prune_old_metrics(self) -> int:
        """Remove tracked posts older than retention_days. Returns count pruned."""
        to_prune = [
            pid for pid, post in self._tracked.items()
            if self.should_prune(post.published_at)
        ]
        for pid in to_prune:
            del self._tracked[pid]
        return len(to_prune)

    # -- Aggregation ---------------------------------------------------------

    def aggregate_to_playbook(self, niche_id: str) -> AggregatedInsights:
        """Compute aggregated insights for a niche from tracked posts."""
        posts = self._posts_for_niche(niche_id, list(self._tracked.values()))

        if not posts:
            return AggregatedInsights(niche_id=niche_id)

        total = len(posts)
        total_views = sum(p.metrics.get("views", 0) for p in posts)
        total_likes = sum(p.metrics.get("likes", 0) for p in posts)
        total_comments = sum(p.metrics.get("comments", 0) for p in posts)
        total_shares = sum(p.metrics.get("shares", 0) for p in posts)

        avg_views = total_views / total
        avg_likes = total_likes / total
        avg_eng = (total_likes + total_comments + total_shares) / max(total_views, 1)

        # Content type scores
        type_views: dict[str, list[int]] = {}
        for p in posts:
            ct = p.content_type or "unknown"
            type_views.setdefault(ct, []).append(p.metrics.get("views", 0))
        content_scores = {
            ct: sum(views) / len(views) for ct, views in type_views.items()
        }

        # Best posting hours
        hour_views: dict[int, list[int]] = {}
        for p in posts:
            hour = p.published_at.hour
            hour_views.setdefault(hour, []).append(p.metrics.get("views", 0))
        best_hours = sorted(
            hour_views.keys(),
            key=lambda h: sum(hour_views[h]) / len(hour_views[h]),
            reverse=True,
        )[:3]

        return AggregatedInsights(
            niche_id=niche_id,
            total_posts=total,
            avg_views=avg_views,
            avg_likes=avg_likes,
            avg_comments=total_comments / total,
            avg_shares=total_shares / total,
            avg_engagement_rate=avg_eng,
            best_posting_hours=best_hours,
            content_type_scores=content_scores,
        )

    @staticmethod
    def parent_niche_id(niche_id: str) -> str | None:
        """Return the parent niche id for hierarchical niche keys."""
        if ":" not in niche_id:
            return None
        return niche_id.split(":", 1)[0]

    def child_niche_ids(self, parent_niche_id: str) -> list[str]:
        """Return tracked child niche ids for a parent niche."""
        children = {
            post.niche_id
            for post in self._tracked.values()
            if post.niche_id.startswith(f"{parent_niche_id}:")
        }
        return sorted(children)

    def _posts_for_niche(self, niche_id: str, posts: list[TrackedPost]) -> list[TrackedPost]:
        """Return direct or rolled-up posts for a niche id."""
        if ":" in niche_id:
            return [post for post in posts if post.niche_id == niche_id]
        return [
            post
            for post in posts
            if post.niche_id == niche_id or post.niche_id.startswith(f"{niche_id}:")
        ]

    # -- Stats ---------------------------------------------------------------

    def stats(self) -> dict[str, Any]:
        """Get tracker stats."""
        return {
            "total_tracked": len(self._tracked),
            "niches": list({p.niche_id for p in self._tracked.values() if p.niche_id}),
            "platforms": list({p.platform for p in self._tracked.values()}),
        }

    # -- Default stubs -------------------------------------------------------

    @staticmethod
    async def _default_scrape(post_id: str, platform: str) -> dict[str, int]:
        """Default: no metrics."""
        return {"views": 0, "likes": 0, "comments": 0, "shares": 0}
