"""PiAPI aggregator adapter — Layer 1 (API).

Supports 300+ models with two billing modes:
  - PPU (Pay-Per-Use): credit-based billing
  - BYOA (Bring Your Own Account): uses your own provider subscription

Uses standard REST API with httpx for async HTTP calls.
"""

from __future__ import annotations

import asyncio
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

PIAPI_BASE = "https://api.piapi.ai"

# Model endpoint mapping for PiAPI
PIAPI_MODELS: dict[str, str] = {
    "kling_3.0": "kling",
    "sora_2": "sora",
    "runway_gen4": "runway",
    "luma_dream_machine": "luma",
    "seedance_2.0": "seedance",
    "wan_2.6": "wan",
    "hailuo_minimax": "minimax",
    "pika_2.2": "pika",
    "veo_3.1": "veo",
}


class PiAPIAdapter(BaseAdapter):
    """Adapter for PiAPI aggregator API (Layer 1).

    Parameters
    ----------
    api_key : str
        PiAPI API key.
    model : str
        Model name (must exist in ``PIAPI_MODELS``).
    byoa : bool
        If True, use Bring-Your-Own-Account mode.
    timeout : float
        HTTP request timeout in seconds.
    """

    provider = "piapi"
    layer = "api"

    def __init__(
        self,
        api_key: str,
        model: str = "kling_3.0",
        *,
        byoa: bool = False,
        timeout: float = 120.0,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.byoa = byoa
        self._timeout = timeout

        if model not in PIAPI_MODELS:
            raise ValueError(
                f"Unknown model '{model}'. Known: {list(PIAPI_MODELS)}"
            )
        self._provider_key = PIAPI_MODELS[model]

    def _headers(self) -> dict[str, str]:
        headers = {
            "X-API-Key": self.api_key,
            "Content-Type": "application/json",
        }
        if self.byoa:
            headers["X-Billing-Mode"] = "byoa"
        return headers

    def _build_payload(self, request: GenerationRequest) -> dict:
        payload: dict = {
            "model": self._provider_key,
            "task_type": "video_generation",
            "input": {
                "prompt": request.prompt,
                "duration": request.duration,
                "aspect_ratio": request.aspect_ratio,
            },
        }
        if request.image_url:
            payload["input"]["image_url"] = request.image_url
            payload["input"]["mode"] = "i2v"
        if request.negative_prompt:
            payload["input"]["negative_prompt"] = request.negative_prompt
        payload["input"].update(request.extra)
        return payload

    async def _submit_job(self, payload: dict) -> dict:
        url = f"{PIAPI_BASE}/api/v1/task"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(url, json=payload, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    async def _poll_status(self, task_id: str) -> dict:
        url = f"{PIAPI_BASE}/api/v1/task/{task_id}"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(url, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    # -- BaseAdapter interface -----------------------------------------------

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        payload = self._build_payload(request)
        raw = await self._submit_job(payload)
        task_id = raw.get("data", {}).get("task_id", raw.get("task_id", ""))
        return GenerationResult(
            job_id=task_id,
            status="pending",
            raw=raw,
        )

    async def check_credits(self) -> CreditInfo:
        url = f"{PIAPI_BASE}/api/v1/user/balance"
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(url, headers=self._headers())
            resp.raise_for_status()
            data = resp.json()
        balance = data.get("data", {}).get("balance", 0)
        return CreditInfo(balance=float(balance), unit="usd", raw=data)

    async def get_status(self, job_id: str) -> GenerationResult:
        raw = await self._poll_status(job_id)
        data = raw.get("data", raw)
        status = self._map_status(data.get("status", "unknown"))
        video_url = data.get("output", {}).get("video_url") if isinstance(data.get("output"), dict) else None
        cost = float(data.get("cost", 0))
        return GenerationResult(
            job_id=job_id,
            status=status,
            video_url=video_url,
            cost=cost,
            raw=raw,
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
            "pending": "pending",
            "queued": "pending",
            "processing": "processing",
            "running": "processing",
            "completed": "completed",
            "success": "completed",
            "failed": "failed",
            "error": "failed",
        }
        return mapping.get(status.lower(), "pending")
