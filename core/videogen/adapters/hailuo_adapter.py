"""Hailuo / MiniMax direct API adapter — Layer 1.

Official docs: https://platform.minimaxi.com/docs/api-reference/video-generation
Endpoints (per docs):
  - POST  https://api.minimaxi.com/v1/video_generation          — create task
  - GET   https://api.minimaxi.com/v1/query/video_generation?task_id=  — poll
  - GET   https://api.minimaxi.com/v1/files/retrieve?file_id=   — download
Models: MiniMax-Hailuo-2.3, MiniMax-Hailuo-02, T2V-01-Director, T2V-01
Statuses: Preparing, Queueing, Processing, Success, Fail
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

HAILUO_BASE = "https://api.minimaxi.com"


class HailuoAdapter(BaseAdapter):
    """Direct API adapter for Hailuo / MiniMax video generation (Layer 1).

    Uses the official MiniMax API at ``api.minimaxi.com``.
    """

    provider = "hailuo"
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
            "model": "T2V-01",
            "prompt": request.prompt,
        }
        if request.image_url:
            payload["first_frame_image"] = request.image_url
        payload.update(request.extra)
        return payload

    async def _submit_job(self, payload: dict) -> dict:
        url = f"{HAILUO_BASE}/v1/video_generation"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(url, json=payload, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    async def _poll_status(self, task_id: str) -> dict:
        url = f"{HAILUO_BASE}/v1/query/video_generation"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(
                url,
                params={"task_id": task_id},
                headers=self._headers(),
            )
            resp.raise_for_status()
            return resp.json()

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        payload = self._build_payload(request)
        raw = await self._submit_job(payload)
        task_id = raw.get("task_id", raw.get("id", ""))
        return GenerationResult(job_id=task_id, status="pending", raw=raw)

    async def check_credits(self) -> CreditInfo:
        return CreditInfo(
            balance=-1,
            unit="usd",
            raw={"note": "MiniMax billing via dashboard"},
        )

    async def get_status(self, job_id: str) -> GenerationResult:
        raw = await self._poll_status(job_id)
        status = self._map_status(raw.get("status", "unknown"))
        file_id = raw.get("file_id")
        video_url = None
        if status == "completed" and file_id:
            video_url = (
                f"{HAILUO_BASE}/v1/files/retrieve?file_id={file_id}"
            )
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
            resp = await client.get(status.video_url, headers=self._headers())
            resp.raise_for_status()
            out.write_bytes(resp.content)
        return str(out)

    @staticmethod
    def _map_status(status: str) -> str:
        # Per official docs: Preparing, Queueing, Processing, Success, Fail
        mapping = {
            "Preparing": "pending",
            "Queueing": "pending",
            "Processing": "processing",
            "Success": "completed",
            "Fail": "failed",
        }
        return mapping.get(status, "pending")
