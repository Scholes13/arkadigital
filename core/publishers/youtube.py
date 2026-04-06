"""YouTube Publisher — publishes videos via YouTube Data API v3.

Uses the YouTube Data API v3 for uploading videos, checking status,
retrieving metrics, and deleting posts.

All API calls are isolated in static methods for easy mocking in tests.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from google.auth.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from core.publishers.base import (
    BasePublisher,
    Platform,
    PostMetrics,
    PublishRequest,
    PublishResult,
    PublishStatus,
)

logger = logging.getLogger(__name__)


class YouTubePublisher(BasePublisher):
    """Publishes videos to YouTube via Data API v3."""

    platform = Platform.YOUTUBE

    def __init__(
        self,
        api_key: str | None = None,
        oauth_credentials: Credentials | None = None,
        upload_fn: Any | None = None,
        status_fn: Any | None = None,
        delete_fn: Any | None = None,
        metrics_fn: Any | None = None,
    ) -> None:
        self._api_key = api_key or os.getenv("YOUTUBE_API_KEY", "")
        if oauth_credentials is not None and not isinstance(oauth_credentials, Credentials):
            raise TypeError("oauth_credentials must be a google.auth Credentials instance")
        self._oauth = oauth_credentials
        # Injectable functions for testability
        self._upload_fn = upload_fn or self._default_upload
        self._status_fn = status_fn or self._default_status
        self._delete_fn = delete_fn or self._default_delete
        self._metrics_fn = metrics_fn or self._default_metrics

    async def publish(self, request: PublishRequest) -> PublishResult:
        """Upload a video to YouTube.

        Uses resumable upload via YouTube Data API v3.
        """
        if not os.path.exists(request.video_path):
            return PublishResult(
                post_id="",
                platform=self.platform,
                status=PublishStatus.FAILED,
                error=f"Video file not found: {request.video_path}",
            )

        try:
            body = {
                "snippet": {
                    "title": request.title or request.caption[:100],
                    "description": request.full_caption,
                    "tags": [h.lstrip("#") for h in request.hashtags],
                    "categoryId": request.metadata.get("category_id", "22"),
                },
                "status": {
                    "privacyStatus": request.metadata.get("privacy", "public"),
                    "selfDeclaredMadeForKids": False,
                },
            }

            if request.schedule_time:
                body["status"]["publishAt"] = request.schedule_time
                body["status"]["privacyStatus"] = "private"

            result = await self._upload_fn(
                video_path=request.video_path,
                body=body,
                credentials=self._oauth,
            )

            video_id = result.get("id", "")
            return PublishResult(
                post_id=video_id,
                platform=self.platform,
                status=PublishStatus.PUBLISHED,
                url=f"https://www.youtube.com/watch?v={video_id}",
                metadata=result,
            )

        except Exception as exc:
            logger.error("YouTube upload failed: %s", exc)
            return PublishResult(
                post_id="",
                platform=self.platform,
                status=PublishStatus.FAILED,
                error=str(exc),
            )

    async def check_status(self, post_id: str) -> PublishStatus:
        """Check if a YouTube video is live and processing complete."""
        try:
            auth = self._oauth or self._api_key
            result = await self._status_fn(post_id, auth)
            status = result.get("status", {})
            upload_status = status.get("uploadStatus", "")

            mapping = {
                "uploaded": PublishStatus.PROCESSING,
                "processed": PublishStatus.PUBLISHED,
                "failed": PublishStatus.FAILED,
                "rejected": PublishStatus.FAILED,
                "deleted": PublishStatus.DELETED,
            }
            return mapping.get(upload_status, PublishStatus.PENDING)
        except Exception as exc:
            logger.error("YouTube status check failed: %s", exc)
            return PublishStatus.FAILED

    async def delete_post(self, post_id: str) -> bool:
        """Delete a YouTube video."""
        try:
            await self._delete_fn(post_id, self._oauth)
            return True
        except Exception as exc:
            logger.error("YouTube delete failed: %s", exc)
            return False

    async def get_metrics(self, post_id: str) -> PostMetrics:
        """Retrieve YouTube video metrics via Data API v3."""
        try:
            auth = self._oauth or self._api_key
            data = await self._metrics_fn(post_id, auth)
            stats = data.get("statistics", {})
            metrics = PostMetrics(
                views=int(stats.get("viewCount", 0)),
                likes=int(stats.get("likeCount", 0)),
                comments=int(stats.get("commentCount", 0)),
                shares=0,  # YouTube API doesn't expose shares directly
            )
            metrics.compute_engagement_rate()
            return metrics
        except Exception as exc:
            logger.error("YouTube metrics fetch failed: %s", exc)
            return PostMetrics()

    # -- default stubs (replaced in tests) -----------------------------------

    @staticmethod
    async def _default_upload(
        video_path: str,
        body: dict,
        credentials: Any,
    ) -> dict[str, Any]:
        service = build(
            "youtube",
            "v3",
            credentials=credentials,
            cache_discovery=False,
        )
        media = MediaFileUpload(video_path, resumable=True)
        request = service.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media,
        )
        return await asyncio.to_thread(request.execute)

    @staticmethod
    async def _default_status(post_id: str, auth: Any) -> dict[str, Any]:
        service = build(
            "youtube",
            "v3",
            credentials=auth if auth else None,
            developerKey=auth if isinstance(auth, str) and auth else None,
            cache_discovery=False,
        )
        response = service.videos().list(
            part="status",
            id=post_id,
        )
        response = await asyncio.to_thread(response.execute)
        items = response.get("items", [])
        return items[0] if items else {"status": {"uploadStatus": "failed"}}

    @staticmethod
    async def _default_delete(post_id: str, credentials: Any) -> None:
        service = build(
            "youtube",
            "v3",
            credentials=credentials,
            cache_discovery=False,
        )
        request = service.videos().delete(id=post_id)
        await asyncio.to_thread(request.execute)

    @staticmethod
    async def _default_metrics(post_id: str, auth: Any) -> dict[str, Any]:
        service = build(
            "youtube",
            "v3",
            credentials=auth if auth else None,
            developerKey=auth if isinstance(auth, str) and auth else None,
            cache_discovery=False,
        )
        response = service.videos().list(
            part="statistics",
            id=post_id,
        )
        response = await asyncio.to_thread(response.execute)
        items = response.get("items", [])
        return items[0] if items else {"statistics": {}}
