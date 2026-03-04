"""Facebook Publisher — publishes Reels via Graph API.

Uses the Facebook Graph API for video/Reels publishing.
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


class FacebookPublisher(BasePublisher):
    """Publishes Reels to Facebook via Graph API."""

    platform = Platform.FACEBOOK

    def __init__(
        self,
        access_token: str | None = None,
        page_id: str | None = None,
        upload_fn: Any | None = None,
        status_fn: Any | None = None,
        delete_fn: Any | None = None,
        metrics_fn: Any | None = None,
    ) -> None:
        self._access_token = access_token or os.getenv("FACEBOOK_ACCESS_TOKEN", "")
        self._page_id = page_id or os.getenv("FACEBOOK_PAGE_ID", "")
        self._upload_fn = upload_fn or self._default_upload
        self._status_fn = status_fn or self._default_status
        self._delete_fn = delete_fn or self._default_delete
        self._metrics_fn = metrics_fn or self._default_metrics

    async def publish(self, request: PublishRequest) -> PublishResult:
        """Publish a Reel to Facebook via Graph API."""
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
                description=request.full_caption,
                access_token=self._access_token,
                page_id=self._page_id,
            )

            post_id = result.get("id", "")
            return PublishResult(
                post_id=post_id,
                platform=self.platform,
                status=PublishStatus.PUBLISHED,
                url=f"https://www.facebook.com/{self._page_id}/videos/{post_id}",
                metadata=result,
            )

        except Exception as exc:
            logger.error("Facebook upload failed: %s", exc)
            return PublishResult(
                post_id="",
                platform=self.platform,
                status=PublishStatus.FAILED,
                error=str(exc),
            )

    async def check_status(self, post_id: str) -> PublishStatus:
        """Check Facebook video processing status."""
        try:
            result = await self._status_fn(post_id, self._access_token)
            fb_status = result.get("status", {}).get("video_status", "")
            mapping = {
                "ready": PublishStatus.PUBLISHED,
                "processing": PublishStatus.PROCESSING,
                "error": PublishStatus.FAILED,
            }
            return mapping.get(fb_status, PublishStatus.PENDING)
        except Exception as exc:
            logger.error("Facebook status check failed: %s", exc)
            return PublishStatus.FAILED

    async def delete_post(self, post_id: str) -> bool:
        """Delete a Facebook post."""
        try:
            await self._delete_fn(post_id, self._access_token)
            return True
        except Exception as exc:
            logger.error("Facebook delete failed: %s", exc)
            return False

    async def get_metrics(self, post_id: str) -> PostMetrics:
        """Retrieve Facebook post metrics via Graph API."""
        try:
            data = await self._metrics_fn(post_id, self._access_token)
            metrics = PostMetrics(
                views=data.get("views", 0),
                likes=data.get("likes", 0),
                comments=data.get("comments", 0),
                shares=data.get("shares", 0),
            )
            metrics.compute_engagement_rate()
            return metrics
        except Exception as exc:
            logger.error("Facebook metrics fetch failed: %s", exc)
            return PostMetrics()

    # -- default stubs -------------------------------------------------------

    @staticmethod
    async def _default_upload(**kwargs: Any) -> dict[str, Any]:
        raise NotImplementedError("Facebook upload requires Graph API token")

    @staticmethod
    async def _default_status(post_id: str, token: str) -> dict[str, Any]:
        raise NotImplementedError("Facebook status requires Graph API token")

    @staticmethod
    async def _default_delete(post_id: str, token: str) -> None:
        raise NotImplementedError("Facebook delete requires Graph API token")

    @staticmethod
    async def _default_metrics(post_id: str, token: str) -> dict[str, Any]:
        raise NotImplementedError("Facebook metrics requires Graph API token")
