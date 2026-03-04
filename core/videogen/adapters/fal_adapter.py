"""fal.ai aggregator adapter — Layer 1 (API).

Supports multiple models via fal.ai's unified API:
  Kling 3.0, Sora 2, Veo 3.1, Wan 2.6, Pika 2.2, Runway Gen-4, Luma, Hailuo, etc.

Uses the ``fal-client`` SDK for async job submission and polling.
Falls back to raw ``httpx`` if fal-client is unavailable.
"""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

import httpx

from core.videogen.adapters.base import (
    BaseAdapter,
    CreditInfo,
    GenerationRequest,
    GenerationResult,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Endpoint mapping — model_name → fal.ai endpoint
# Verify against https://fal.ai/models before first real call.
# ---------------------------------------------------------------------------

FAL_ENDPOINTS: dict[str, str] = {
    # Kling
    "kling_3.0": "fal-ai/kling-video/v2/master",
    "kling_2.0": "fal-ai/kling-video/v1/standard",
    # Sora
    "sora_2": "fal-ai/sora",
    # Veo
    "veo_3.1": "fal-ai/veo3",
    # Wan
    "wan_2.6": "fal-ai/wan/v2.6/1080p",
    "wan_2.6_i2v": "fal-ai/wan/v2.6/image-to-video/1080p",
    # Pika
    "pika_2.2": "fal-ai/pika/v2.2",
    # Runway
    "runway_gen4": "fal-ai/runway-gen4/turbo/image-to-video",
    # Luma
    "luma_dream_machine": "fal-ai/luma-dream-machine",
    # Hailuo / MiniMax
    "hailuo_minimax": "fal-ai/minimax-video/video-01-live",
    # Seedance
    "seedance_2.0": "fal-ai/seedance-1.0",
}

# Default API base URL
FAL_API_BASE = "https://queue.fal.run"
FAL_STATUS_BASE = "https://queue.fal.run"


class FalAdapter(BaseAdapter):
    """Adapter for fal.ai aggregator API (Layer 1).

    Parameters
    ----------
    api_key : str
        fal.ai API key (``FAL_KEY_ID:FAL_KEY_SECRET`` or key-secret format).
    model : str
        One of the model names defined in ``FAL_ENDPOINTS``.
    timeout : float
        HTTP request timeout in seconds (default 120).
    """

    provider = "fal"
    layer = "api"

    def __init__(
        self,
        api_key: str,
        model: str = "wan_2.6",
        *,
        timeout: float = 120.0,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self._timeout = timeout

        endpoint = FAL_ENDPOINTS.get(model)
        if endpoint is None:
            raise ValueError(
                f"Unknown model '{model}'. Known: {list(FAL_ENDPOINTS)}"
            )
        self._endpoint = endpoint

    # -- helpers -------------------------------------------------------------

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Key {self.api_key}",
            "Content-Type": "application/json",
        }

    def _build_payload(self, request: GenerationRequest) -> dict:
        """Map a GenerationRequest to fal.ai input payload."""
        payload: dict = {
            "prompt": request.prompt,
            "aspect_ratio": request.aspect_ratio,
        }
        if request.duration:
            payload["duration"] = f"{request.duration}s"
        if request.image_url:
            payload["image_url"] = request.image_url
        if request.negative_prompt:
            payload["negative_prompt"] = request.negative_prompt
        if request.seed is not None:
            payload["seed"] = request.seed
        # merge provider-specific overrides
        payload.update(request.extra)
        return payload

    # -- internal HTTP calls -------------------------------------------------

    async def _submit_job(self, payload: dict) -> dict:
        """Submit to fal.ai queue and return raw response (contains request_id)."""
        url = f"{FAL_API_BASE}/{self._endpoint}"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(url, json=payload, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    async def _poll_status(self, request_id: str) -> dict:
        """Poll fal.ai for job status."""
        url = f"{FAL_STATUS_BASE}/{self._endpoint}/requests/{request_id}/status"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(url, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    async def _get_result(self, request_id: str) -> dict:
        """Fetch completed job result from fal.ai."""
        url = f"{FAL_STATUS_BASE}/{self._endpoint}/requests/{request_id}"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(url, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    # -- BaseAdapter interface -----------------------------------------------

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        payload = self._build_payload(request)
        raw = await self._submit_job(payload)

        request_id = raw.get("request_id", "")
        status = raw.get("status", "QUEUED")

        return GenerationResult(
            job_id=request_id,
            status=self._map_status(status),
            raw=raw,
        )

    async def check_credits(self) -> CreditInfo:
        """fal.ai is pay-per-use; there's no explicit balance endpoint.

        We return a synthetic CreditInfo.  The actual cost is deducted per
        job via usage logs.  To get real balance info you'd poll the fal.ai
        billing dashboard (not available via API as of 2026-03).
        """
        return CreditInfo(
            balance=-1,  # unknown; -1 signals "check dashboard"
            unit="usd",
            raw={"note": "fal.ai is pay-per-use, no balance API"},
        )

    async def get_status(self, job_id: str) -> GenerationResult:
        raw = await self._poll_status(job_id)
        status_str = raw.get("status", "UNKNOWN")
        mapped = self._map_status(status_str)

        video_url = None
        cost = 0.0

        # If completed, fetch the full result
        if mapped == "completed":
            result = await self._get_result(job_id)
            video_url = self._extract_video_url(result)
            raw = result

        return GenerationResult(
            job_id=job_id,
            status=mapped,
            video_url=video_url,
            cost=cost,
            raw=raw,
        )

    async def download(self, job_id: str, output_path: str) -> str:
        """Download the generated video to a local file."""
        status = await self.get_status(job_id)
        if status.status != "completed" or not status.video_url:
            raise RuntimeError(
                f"Job {job_id} not ready for download (status={status.status})"
            )

        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)

        async with httpx.AsyncClient(timeout=300) as client:
            resp = await client.get(status.video_url)
            resp.raise_for_status()
            out.write_bytes(resp.content)

        return str(out)

    async def cancel(self, job_id: str) -> bool:
        """Attempt to cancel a queued fal.ai job."""
        url = f"{FAL_STATUS_BASE}/{self._endpoint}/requests/{job_id}/cancel"
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.put(url, headers=self._headers())
                return resp.status_code < 400
        except Exception:
            return False

    # -- polling helper (convenience) ----------------------------------------

    async def generate_and_wait(
        self,
        request: GenerationRequest,
        *,
        poll_interval: float = 5.0,
        max_wait: float = 600.0,
    ) -> GenerationResult:
        """Submit a job and poll until completion or timeout."""
        result = await self.generate(request)
        elapsed = 0.0
        while result.status in ("pending", "processing") and elapsed < max_wait:
            await asyncio.sleep(poll_interval)
            elapsed += poll_interval
            result = await self.get_status(result.job_id)

        return result

    # -- private helpers -----------------------------------------------------

    @staticmethod
    def _map_status(fal_status: str) -> str:
        """Map fal.ai status strings to our canonical set."""
        mapping = {
            "QUEUED": "pending",
            "IN_QUEUE": "pending",
            "IN_PROGRESS": "processing",
            "PROCESSING": "processing",
            "COMPLETED": "completed",
            "FAILED": "failed",
        }
        return mapping.get(fal_status.upper(), "pending")

    @staticmethod
    def _extract_video_url(result: dict) -> str | None:
        """Best-effort extraction of video URL from fal.ai result payload."""
        # Common patterns in fal.ai responses:
        # {"video": {"url": "..."}}
        # {"output": {"video": "..."}}
        # {"video_url": "..."}
        if "video" in result:
            v = result["video"]
            if isinstance(v, dict) and "url" in v:
                return v["url"]
            if isinstance(v, str):
                return v
        if "video_url" in result:
            return result["video_url"]
        if "output" in result:
            out = result["output"]
            if isinstance(out, dict):
                return out.get("video") or out.get("video_url") or out.get("url")
        return None
