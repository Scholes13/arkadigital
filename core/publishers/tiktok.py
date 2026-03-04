"""TikTok Publisher — publishes videos via TikTok Content Posting API.

Uses the official TikTok Content Posting API (v2) for:
  - Direct video posting (FILE_UPLOAD or PULL_FROM_URL)
  - Photo posting
  - Publish status polling
  - Post deletion

API Reference:
  https://developers.tiktok.com/doc/content-posting-api-get-started

Authentication:
  Requires OAuth access token obtained via TikTok Login Kit.
  The app must be approved for the ``video.publish`` scope and
  audited by TikTok for public visibility (unaudited → private only).

Circuit-breaker integration protects against consecutive API failures
(e.g. token expiry, rate limiting, service outages).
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
from core.resilience.circuit_breaker import CircuitBreaker, registry as cb_registry

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Circuit breakers for TikTok API operations
# ---------------------------------------------------------------------------
_publish_circuit = cb_registry.get_or_create(
    "tiktok_publish", failure_threshold=5, cooldown_seconds=600,
)
_metrics_circuit = cb_registry.get_or_create(
    "tiktok_metrics", failure_threshold=8, cooldown_seconds=300,
)


class TikTokPublisher(BasePublisher):
    """Publishes videos to TikTok via the Content Posting API (v2).

    Parameters
    ----------
    access_token : str | None
        OAuth access token for the TikTok user.
    upload_fn, status_fn, delete_fn, metrics_fn : callable | None
        Injectable async callables for each API operation.
        Defaults raise ``NotImplementedError`` — real implementations
        should call ``open.tiktokapis.com`` endpoints.
    publish_circuit, metrics_circuit : CircuitBreaker | None
        Override default circuit breakers (useful for tests).
    """

    platform = Platform.TIKTOK

    def __init__(
        self,
        access_token: str | None = None,
        *,
        upload_fn: Any | None = None,
        status_fn: Any | None = None,
        delete_fn: Any | None = None,
        metrics_fn: Any | None = None,
        publish_circuit: CircuitBreaker | None = None,
        metrics_circuit: CircuitBreaker | None = None,
    ) -> None:
        self._access_token = access_token or os.getenv("TIKTOK_ACCESS_TOKEN", "")
        self._upload_fn = upload_fn or self._default_upload
        self._status_fn = status_fn or self._default_status
        self._delete_fn = delete_fn or self._default_delete
        self._metrics_fn = metrics_fn or self._default_metrics
        self._publish_circuit = publish_circuit or _publish_circuit
        self._metrics_circuit = metrics_circuit or _metrics_circuit

    # ------------------------------------------------------------------ publish

    async def publish(self, request: PublishRequest) -> PublishResult:
        """Upload and publish a video via TikTok Content Posting API.

        Flow (FILE_UPLOAD):
          1. POST /v2/post/publish/video/init/  → ``upload_url`` + ``publish_id``
          2. PUT  upload_url  (chunked video upload)
          3. POST /v2/post/publish/status/fetch/  → poll until done

        The ``upload_fn`` injectable encapsulates steps 1–2 and returns
        ``{"publish_id": "...", "post_id": "..."}``.
        """
        if not self._publish_circuit.is_call_allowed():
            snap = self._publish_circuit.stats
            return PublishResult(
                post_id="",
                platform=self.platform,
                status=PublishStatus.FAILED,
                error=(
                    f"Circuit breaker '{self._publish_circuit.name}' is OPEN "
                    f"({snap.consecutive_failures} consecutive failures). "
                    f"TikTok API may be down — check access token / rate limits."
                ),
            )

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
                title=request.full_caption,
                access_token=self._access_token,
                privacy_level=request.metadata.get(
                    "privacy_level", "PUBLIC_TO_EVERYONE",
                ),
                disable_comment=request.metadata.get("disable_comment", False),
                schedule_time=request.schedule_time,
            )

            publish_id = result.get("publish_id", "")
            post_id = result.get("post_id", publish_id)

            await self._publish_circuit.record_success()
            return PublishResult(
                post_id=post_id,
                platform=self.platform,
                status=PublishStatus.PUBLISHED,
                url=f"https://www.tiktok.com/@user/video/{post_id}",
                metadata=result,
            )

        except Exception as exc:
            logger.error("TikTok publish failed: %s", exc)
            await self._publish_circuit.record_failure(str(exc))
            return PublishResult(
                post_id="",
                platform=self.platform,
                status=PublishStatus.FAILED,
                error=str(exc),
            )

    # -------------------------------------------------------------- check status

    async def check_status(self, post_id: str) -> PublishStatus:
        """Poll publish status via ``/v2/post/publish/status/fetch/``.

        TikTok returns: ``PUBLISH_COMPLETE``, ``PROCESSING``,
        ``FAILED``, ``SEND_TO_TIKTOK_SUCCESS``, etc.
        """
        try:
            result = await self._status_fn(post_id, self._access_token)
            api_status = result.get("status", "")

            mapping = {
                "PUBLISH_COMPLETE": PublishStatus.PUBLISHED,
                "SEND_TO_TIKTOK_SUCCESS": PublishStatus.PUBLISHED,
                "PROCESSING": PublishStatus.PROCESSING,
                "FAILED": PublishStatus.FAILED,
            }
            return mapping.get(api_status, PublishStatus.PENDING)

        except Exception as exc:
            logger.error("TikTok status check failed: %s", exc)
            return PublishStatus.FAILED

    # ------------------------------------------------------------------- delete

    async def delete_post(self, post_id: str) -> bool:
        """Delete a TikTok post (if supported by the app's scopes)."""
        try:
            await self._delete_fn(post_id, self._access_token)
            return True
        except Exception as exc:
            logger.error("TikTok delete failed: %s", exc)
            return False

    # ----------------------------------------------------------------- metrics

    async def get_metrics(self, post_id: str) -> PostMetrics:
        """Retrieve post metrics via TikTok Display API / video query.

        Protected by the metrics circuit breaker.
        """
        if not self._metrics_circuit.is_call_allowed():
            logger.warning(
                "Metrics circuit open — returning empty metrics for %s", post_id,
            )
            return PostMetrics()

        try:
            data = await self._metrics_fn(post_id, self._access_token)
            metrics = PostMetrics(
                views=data.get("views", 0),
                likes=data.get("likes", 0),
                comments=data.get("comments", 0),
                shares=data.get("shares", 0),
            )
            metrics.compute_engagement_rate()
            await self._metrics_circuit.record_success()
            return metrics

        except Exception as exc:
            logger.error("TikTok metrics fetch failed: %s", exc)
            await self._metrics_circuit.record_failure(str(exc))
            return PostMetrics()

    # ------------------------------------------------ default stubs (replaced in tests / prod)

    @staticmethod
    async def _default_upload(**kwargs: Any) -> dict[str, Any]:
        """Stub — real impl calls POST /v2/post/publish/video/init/ + PUT upload_url."""
        raise NotImplementedError(
            "TikTok upload requires Content Posting API access token"
        )

    @staticmethod
    async def _default_status(post_id: str, token: str) -> dict[str, Any]:
        """Stub — real impl calls POST /v2/post/publish/status/fetch/."""
        raise NotImplementedError(
            "TikTok status check requires Content Posting API access token"
        )

    @staticmethod
    async def _default_delete(post_id: str, token: str) -> None:
        """Stub — real impl calls TikTok API delete endpoint."""
        raise NotImplementedError(
            "TikTok delete requires Content Posting API access token"
        )

    @staticmethod
    async def _default_metrics(post_id: str, token: str) -> dict[str, Any]:
        """Stub — real impl calls TikTok Display API / video query."""
        raise NotImplementedError(
            "TikTok metrics requires Display API access token"
        )
