"""Base Publisher ABC and shared types for all platform publishers.

Every publisher implements:
  - publish(video_path, caption, hashtags, account) → post_id
  - check_status(post_id) → PublishStatus
  - delete_post(post_id) → bool
  - get_metrics(post_id) → PostMetrics
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class Platform(str, Enum):
    YOUTUBE = "youtube"
    TIKTOK = "tiktok"
    INSTAGRAM = "instagram"
    FACEBOOK = "facebook"


class PublishStatus(str, Enum):
    PENDING = "pending"
    UPLOADING = "uploading"
    PROCESSING = "processing"
    PUBLISHED = "published"
    FAILED = "failed"
    DELETED = "deleted"


@dataclass
class PostMetrics:
    """Engagement metrics for a published post."""

    views: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    watch_time_seconds: float = 0.0
    engagement_rate: float = 0.0

    def compute_engagement_rate(self) -> float:
        """Compute engagement rate as (likes + comments + shares) / views."""
        if self.views == 0:
            return 0.0
        self.engagement_rate = (self.likes + self.comments + self.shares) / self.views
        return self.engagement_rate


@dataclass
class PublishRequest:
    """Request to publish content to a platform."""

    video_path: str
    caption: str = ""
    hashtags: list[str] = field(default_factory=list)
    account_id: int = 0
    platform: Platform = Platform.YOUTUBE
    title: str = ""
    description: str = ""
    thumbnail_path: str | None = None
    schedule_time: str | None = None  # ISO 8601 for scheduled publishing
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def full_caption(self) -> str:
        """Caption with hashtags appended."""
        tags = " ".join(f"#{h.lstrip('#')}" for h in self.hashtags)
        if tags:
            return f"{self.caption}\n\n{tags}"
        return self.caption


@dataclass
class PublishResult:
    """Result of a publish operation."""

    post_id: str
    platform: Platform
    status: PublishStatus = PublishStatus.PUBLISHED
    url: str = ""
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class BasePublisher(ABC):
    """Abstract base class for platform publishers."""

    platform: Platform

    @abstractmethod
    async def publish(self, request: PublishRequest) -> PublishResult:
        """Publish a video to the platform.

        Returns a PublishResult with the post_id and status.
        """

    @abstractmethod
    async def check_status(self, post_id: str) -> PublishStatus:
        """Check the current status of a published post."""

    @abstractmethod
    async def delete_post(self, post_id: str) -> bool:
        """Delete a published post. Returns True if successful."""

    @abstractmethod
    async def get_metrics(self, post_id: str) -> PostMetrics:
        """Retrieve engagement metrics for a post."""

    async def health_check(self) -> bool:
        """Check if the publisher is operational.

        Default returns True; override to add real checks.
        """
        return True
