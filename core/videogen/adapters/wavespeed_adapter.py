"""WaveSpeedAI aggregator adapter — Layer 1 (API).

Official docs: https://docs.wavespeed.ai/api-reference/submit-task
Exclusive access to ByteDance (Seedance) and Alibaba (Wan) models.
Ultra-fast inference.

API v3 endpoints (per docs):
  - POST  https://api.wavespeed.ai/api/v3/{model-id}                — submit
  - GET   https://api.wavespeed.ai/api/v3/predictions/{task-id}      — poll
Auth: ``Authorization: Bearer {api_key}``
Submit response: ``{"data": {"id": "pred_xxx", "status": "created", "urls": {"get": "..."}}}``
Poll response: ``{"data": {"id": "pred_xxx", "status": "completed", "outputs": ["url"]}}``
Statuses: created → processing → completed | failed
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

WAVESPEED_BASE = "https://api.wavespeed.ai"

# Keys are our internal model aliases; values are the WaveSpeed v3 model path IDs.
WAVESPEED_MODELS: dict[str, str] = {
    "wan_2.6": "wavespeed-ai/wan-2.1-t2v-720p",
    "wan_2.6_i2v": "wavespeed-ai/wan-2.1-i2v-720p",
    "seedance_2.0": "wavespeed-ai/seedance-1.0-turbo",
    "hailuo_minimax": "wavespeed-ai/hailuo-minimax-video-01-live2",
}


class WaveSpeedAdapter(BaseAdapter):
    """Adapter for WaveSpeedAI aggregator API v3 (Layer 1).

    Parameters
    ----------
    api_key : str
        WaveSpeedAI API key.
    model : str
        Model alias (must exist in ``WAVESPEED_MODELS``).
    timeout : float
        HTTP request timeout in seconds.
    """

    provider = "wavespeed"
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

        if model not in WAVESPEED_MODELS:
            raise ValueError(
                f"Unknown model '{model}'. Known: {list(WAVESPEED_MODELS)}"
            )
        self._model_id = WAVESPEED_MODELS[model]

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _build_payload(self, request: GenerationRequest) -> dict:
        payload: dict = {
            "prompt": request.prompt,
        }
        if request.image_url:
            payload["image"] = request.image_url
        if request.negative_prompt:
            payload["negative_prompt"] = request.negative_prompt
        if request.seed is not None:
            payload["seed"] = request.seed
        if request.aspect_ratio:
            payload["size"] = request.aspect_ratio
        payload.update(request.extra)
        return payload

    async def _submit_job(self, payload: dict) -> dict:
        # v3 API: POST /api/v3/{model-id}
        url = f"{WAVESPEED_BASE}/api/v3/{self._model_id}"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(url, json=payload, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    async def _poll_status(self, task_id: str) -> dict:
        # v3 API: GET /api/v3/predictions/{task-id}
        url = f"{WAVESPEED_BASE}/api/v3/predictions/{task_id}"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(url, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    # -- BaseAdapter interface -----------------------------------------------

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        payload = self._build_payload(request)
        raw = await self._submit_job(payload)
        # v3 response: {"data": {"id": "pred_xxx", ...}}
        data = raw.get("data", raw)
        job_id = data.get("id", "")
        return GenerationResult(job_id=job_id, status="pending", raw=raw)

    async def check_credits(self) -> CreditInfo:
        # WaveSpeed doesn't have a well-documented credits endpoint
        return CreditInfo(
            balance=-1,
            unit="usd",
            raw={"note": "WaveSpeed billing checked via dashboard"},
        )

    async def get_status(self, job_id: str) -> GenerationResult:
        raw = await self._poll_status(job_id)
        # v3 response: {"data": {"id": "...", "status": "...", "outputs": [...]}}
        data = raw.get("data", raw)
        status = self._map_status(data.get("status", "unknown"))
        video_url = None
        if status == "completed":
            outputs = data.get("outputs", [])
            if isinstance(outputs, list) and outputs:
                video_url = outputs[0]
        return GenerationResult(
            job_id=job_id,
            status=status,
            video_url=video_url,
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
        # Per WaveSpeed v3 docs: created, processing, completed, failed
        mapping = {
            "created": "pending",
            "queued": "pending",
            "processing": "processing",
            "completed": "completed",
            "succeeded": "completed",
            "failed": "failed",
        }
        return mapping.get(status.lower(), "pending")
