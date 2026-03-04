"""Runway Gen-4 direct API adapter — Layer 1.

Official docs: https://docs.runwayml.com/reference/create-image-to-video
               https://docs.runwayml.com/reference/create-text-to-video

Endpoints (per docs):
  - POST  https://api.runwayml.com/v1/image_to_video   — image-to-video
  - POST  https://api.runwayml.com/v1/text_to_video     — text-to-video
  - GET   https://api.runwayml.com/v1/tasks/{task_id}    — poll status
Auth: ``Authorization: Bearer {api_key}``
Header: ``X-Runway-Version: 2024-11-06``
Models: gen4_turbo, gen4.5, gen3a_turbo
Statuses: PENDING, THROTTLED, RUNNING, SUCCEEDED, FAILED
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

RUNWAY_BASE = "https://api.runwayml.com"


class RunwayAdapter(BaseAdapter):
    """Direct API adapter for Runway Gen-4 (Layer 1).

    Automatically selects ``/v1/text_to_video`` or ``/v1/image_to_video``
    depending on whether ``image_url`` is provided.
    """

    provider = "runway"
    layer = "api"

    def __init__(self, api_key: str, *, timeout: float = 120.0) -> None:
        self.api_key = api_key
        self._timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "X-Runway-Version": "2024-11-06",
        }

    def _build_payload(self, request: GenerationRequest) -> dict:
        payload: dict = {
            "promptText": request.prompt,
            "model": "gen4_turbo",
            "duration": request.duration,
            "ratio": request.aspect_ratio,
        }
        if request.image_url:
            payload["promptImage"] = request.image_url
        payload.update(request.extra)
        return payload

    async def _submit_job(self, payload: dict) -> dict:
        # Select endpoint based on whether an image is provided
        if "promptImage" in payload:
            url = f"{RUNWAY_BASE}/v1/image_to_video"
        else:
            url = f"{RUNWAY_BASE}/v1/text_to_video"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(url, json=payload, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    async def _poll_status(self, task_id: str) -> dict:
        url = f"{RUNWAY_BASE}/v1/tasks/{task_id}"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(url, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        payload = self._build_payload(request)
        raw = await self._submit_job(payload)
        task_id = raw.get("id", "")
        return GenerationResult(job_id=task_id, status="pending", raw=raw)

    async def check_credits(self) -> CreditInfo:
        return CreditInfo(
            balance=-1,
            unit="credits",
            raw={"note": "Runway credits checked via dashboard"},
        )

    async def get_status(self, job_id: str) -> GenerationResult:
        raw = await self._poll_status(job_id)
        status = self._map_status(raw.get("status", "unknown"))
        video_url = None
        if status == "completed":
            output = raw.get("output", [])
            if isinstance(output, list) and output:
                video_url = output[0]
            elif isinstance(output, str):
                video_url = output
        return GenerationResult(
            job_id=job_id, status=status, video_url=video_url, raw=raw
        )

    async def download(self, job_id: str, output_path: str) -> str:
        status = await self.get_status(job_id)
        if status.status != "completed" or not status.video_url:
            raise RuntimeError(f"Job {job_id} not ready (status={status.status})")
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        async with httpx.AsyncClient(timeout=300) as client:
            resp = await client.get(status.video_url)
            resp.raise_for_status()
            out.write_bytes(resp.content)
        return str(out)

    @staticmethod
    def _map_status(status: str) -> str:
        mapping = {
            "PENDING": "pending",
            "THROTTLED": "pending",
            "RUNNING": "processing",
            "SUCCEEDED": "completed",
            "FAILED": "failed",
        }
        return mapping.get(status.upper(), "pending")
