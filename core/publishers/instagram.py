"""Instagram Publisher — publishes Reels via Instagram Graph API.

Uses the official Instagram Platform API (Graph API) for:
  - Reels / Video / Story publishing (POST /<IG_ID>/media + media_publish)
  - Container status polling
  - Post deletion
  - Insights metrics retrieval

API Reference:
  https://developers.facebook.com/docs/instagram-platform/content-publishing

Authentication:
  Requires a long-lived access token from Facebook Login and an
  Instagram Professional (Business/Creator) account.
  Rate limit: 100 API-published posts per 24-hour rolling window.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from core.publishers.base import (
    BasePublisher,
    Platform,
    PostMetrics,
    PublishRequest,
    PublishResult,
    PublishStatus,
)

logger = logging.getLogger(__name__)


class InstagramPublisher(BasePublisher):
    """Publishes Reels to Instagram via the Graph API."""

    platform = Platform.INSTAGRAM

    def __init__(
        self,
        access_token: str | None = None,
        ig_user_id: str | None = None,
        upload_fn: Any | None = None,
        status_fn: Any | None = None,
        delete_fn: Any | None = None,
        metrics_fn: Any | None = None,
    ) -> None:
        self._access_token = access_token or os.getenv("INSTAGRAM_ACCESS_TOKEN", "")
        self._ig_user_id = ig_user_id or os.getenv("INSTAGRAM_USER_ID", "")
        self._upload_fn = upload_fn or self._default_upload
        self._status_fn = status_fn or self._default_status
        self._delete_fn = delete_fn or self._default_delete
        self._metrics_fn = metrics_fn or self._default_metrics

    async def publish(self, request: PublishRequest) -> PublishResult:
        """Publish a Reel to Instagram."""
        if not os.path.exists(request.video_path):
            return PublishResult(
                post_id="",
                platform=self.platform,
                status=PublishStatus.FAILED,
                error=f"Video file not found: {request.video_path}",
            )

        try:
            result = await self._upload_fn(
                video_path=request.video_path,
                caption=request.full_caption,
                access_token=self._access_token,
                ig_user_id=self._ig_user_id,
                thumbnail_path=request.thumbnail_path,
            )

            post_id = result.get("id", "")
            return PublishResult(
                post_id=post_id,
                platform=self.platform,
                status=PublishStatus.PUBLISHED,
                url=f"https://www.instagram.com/reel/{post_id}/",
                metadata=result,
            )

        except Exception as exc:
            logger.error("Instagram upload failed: %s", exc)
            return PublishResult(
                post_id="",
                platform=self.platform,
                status=PublishStatus.FAILED,
                error=str(exc),
            )

    async def check_status(self, post_id: str) -> PublishStatus:
        """Check Instagram post status via Graph API."""
        try:
            result = await self._status_fn(post_id, self._access_token)
            ig_status = result.get("status_code", "")
            if ig_status == "FINISHED":
                return PublishStatus.PUBLISHED
            if ig_status == "IN_PROGRESS":
                return PublishStatus.PROCESSING
            if ig_status == "ERROR":
                return PublishStatus.FAILED
            return PublishStatus.PENDING
        except Exception as exc:
            logger.error("Instagram status check failed: %s", exc)
            return PublishStatus.FAILED

    async def delete_post(self, post_id: str) -> bool:
        """Delete an Instagram post via Graph API."""
        try:
            await self._delete_fn(post_id, self._access_token)
            return True
        except Exception as exc:
            logger.error("Instagram delete failed: %s", exc)
            return False

    async def get_metrics(self, post_id: str) -> PostMetrics:
        """Retrieve Instagram post metrics via Graph API."""
        try:
            data = await self._metrics_fn(post_id, self._access_token)
            metrics = PostMetrics(
                views=data.get("impressions", 0),
                likes=data.get("likes", 0),
                comments=data.get("comments", 0),
                shares=data.get("shares", 0),
            )
            metrics.compute_engagement_rate()
            return metrics
        except Exception as exc:
            logger.error("Instagram metrics fetch failed: %s", exc)
            return PostMetrics()

    # -- default stubs -------------------------------------------------------

    @staticmethod
    async def _default_upload(**kwargs: Any) -> dict[str, Any]:
        raise NotImplementedError("Instagram upload requires Graph API token")

    @staticmethod
    async def _default_status(post_id: str, token: str) -> dict[str, Any]:
        raise NotImplementedError("Instagram status requires Graph API token")

    @staticmethod
    async def _default_delete(post_id: str, token: str) -> None:
        raise NotImplementedError("Instagram delete requires Graph API token")

    @staticmethod
    async def _default_metrics(post_id: str, token: str) -> dict[str, Any]:
        raise NotImplementedError("Instagram metrics requires Graph API token")
