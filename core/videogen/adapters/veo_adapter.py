"""Google Veo direct adapter — Layer 1.

Official docs:
  https://ai.google.dev/gemini-api/docs/video-generation
  https://ai.google.dev/api/generate-video

Endpoints (Gemini API with API key):
  - POST  generativelanguage.googleapis.com/v1beta/models/{model}:generateVideos?key=
  - GET   generativelanguage.googleapis.com/v1beta/{operation_name}?key=
Models: veo-3.0-generate-preview, veo-2.0-generate (preview names per docs)
Response: Long-running operation → poll until ``done: true``.
Result: ``response.generatedVideos[].video.uri`` (short-lived download URI).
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

VERTEX_BASE = "https://generativelanguage.googleapis.com"


class VeoAdapter(BaseAdapter):
    """Direct API adapter for Google Veo via Gemini API (Layer 1).

    Uses the ``generativelanguage.googleapis.com`` endpoint with an API key.
    """

    provider = "veo"
    layer = "api"

    def __init__(self, api_key: str, *, timeout: float = 120.0) -> None:
        self.api_key = api_key
        self._timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {"Content-Type": "application/json"}

    def _build_payload(self, request: GenerationRequest) -> dict:
        payload: dict = {
            "instances": [
                {
                    "prompt": request.prompt,
                }
            ],
            "parameters": {
                "aspectRatio": request.aspect_ratio,
                "durationSeconds": request.duration,
            },
        }
        if request.image_url:
            payload["instances"][0]["image"] = {"gcsUri": request.image_url}
        if request.negative_prompt:
            payload["parameters"]["negativePrompt"] = request.negative_prompt
        if request.seed is not None:
            payload["parameters"]["seed"] = request.seed
        payload.update(request.extra)
        return payload

    async def _submit_job(self, payload: dict) -> dict:
        # Per docs: POST /v1beta/models/{model}:generateVideos?key=
        url = (
            f"{VERTEX_BASE}/v1beta/models/veo-3.0-generate-preview:generateVideos"
            f"?key={self.api_key}"
        )
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(url, json=payload, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    async def _poll_status(self, operation_name: str) -> dict:
        url = f"{VERTEX_BASE}/v1beta/{operation_name}?key={self.api_key}"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(url, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        payload = self._build_payload(request)
        raw = await self._submit_job(payload)
        op_name = raw.get("name", "")
        return GenerationResult(job_id=op_name, status="pending", raw=raw)

    async def check_credits(self) -> CreditInfo:
        return CreditInfo(
            balance=-1,
            unit="usd",
            raw={"note": "Google Cloud billing checked via console"},
        )

    async def get_status(self, job_id: str) -> GenerationResult:
        raw = await self._poll_status(job_id)
        done = raw.get("done", False)
        if done:
            if "error" in raw:
                return GenerationResult(
                    job_id=job_id,
                    status="failed",
                    error=str(raw["error"]),
                    raw=raw,
                )
            video_url = None
            response = raw.get("response", {})
            videos = response.get("generatedVideos", [])
            if videos:
                video_url = videos[0].get("video", {}).get("uri")
            return GenerationResult(
                job_id=job_id,
                status="completed",
                video_url=video_url,
                raw=raw,
            )
        return GenerationResult(job_id=job_id, status="processing", raw=raw)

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
