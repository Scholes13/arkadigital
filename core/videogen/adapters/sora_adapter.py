"""OpenAI Sora 2 direct Video API adapter — Layer 1.

Official docs: https://platform.openai.com/docs/api-reference/videos
Endpoints (per docs):
  - POST   /v1/videos              — create video generation
  - GET    /v1/videos/{id}         — poll status
  - GET    /v1/videos/{id}/content — download completed video
  - DELETE /v1/videos/{id}         — delete video
Models: sora-2, sora-2-pro
Statuses: queued, in_progress, completed, failed
"""

from __future__ import annotations

import logging
from pathlib import Path

import httpx

from core.videogen.adapters.base import (
    BaseAdapter,
    CreditInfo,
    GenerationRequest,
    GenerationResult,
)

logger = logging.getLogger(__name__)

OPENAI_BASE = "https://api.openai.com"


class SoraAdapter(BaseAdapter):
    """Direct API adapter for OpenAI Sora 2 video generation (Layer 1).

    Uses the official ``/v1/videos`` endpoints per OpenAI API reference.
    """

    provider = "sora"
    layer = "api"

    def __init__(self, api_key: str, *, timeout: float = 120.0) -> None:
        self.api_key = api_key
        self._timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _build_payload(self, request: GenerationRequest) -> dict:
        payload: dict = {
            "model": "sora-2",
            "input": {
                "prompt": request.prompt,
            },
            "duration": request.duration,
            "aspect_ratio": request.aspect_ratio,
            "resolution": request.resolution,
        }
        if request.image_url:
            payload["input"]["image_url"] = request.image_url
        if request.style_hint:
            payload["style"] = request.style_hint
        payload.update(request.extra)
        return payload

    async def _submit_job(self, payload: dict) -> dict:
        url = f"{OPENAI_BASE}/v1/videos"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(url, json=payload, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    async def _poll_status(self, job_id: str) -> dict:
        url = f"{OPENAI_BASE}/v1/videos/{job_id}"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(url, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        payload = self._build_payload(request)
        raw = await self._submit_job(payload)
        job_id = raw.get("id", "")
        return GenerationResult(job_id=job_id, status="pending", raw=raw)

    async def check_credits(self) -> CreditInfo:
        return CreditInfo(
            balance=-1,
            unit="usd",
            raw={"note": "OpenAI billing checked via dashboard"},
        )

    async def get_status(self, job_id: str) -> GenerationResult:
        raw = await self._poll_status(job_id)
        status = self._map_status(raw.get("status", "unknown"))
        video_url = None
        if status == "completed":
            # Per docs: download via GET /v1/videos/{id}/content
            video_url = f"{OPENAI_BASE}/v1/videos/{job_id}/content"
        return GenerationResult(
            job_id=job_id, status=status, video_url=video_url, raw=raw
        )

    async def download(self, job_id: str, output_path: str) -> str:
        status = await self.get_status(job_id)
        if status.status != "completed":
            raise RuntimeError(f"Job {job_id} not ready (status={status.status})")
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        # Download via /v1/videos/{id}/content with auth header
        url = f"{OPENAI_BASE}/v1/videos/{job_id}/content"
        async with httpx.AsyncClient(timeout=300) as client:
            resp = await client.get(url, headers=self._headers())
            resp.raise_for_status()
            out.write_bytes(resp.content)
        return str(out)

    @staticmethod
    def _map_status(status: str) -> str:
        # Per official docs: queued, in_progress, completed, failed
        mapping = {
            "queued": "pending",
            "in_progress": "processing",
            "completed": "completed",
            "failed": "failed",
        }
        return mapping.get(status.lower(), "pending")
