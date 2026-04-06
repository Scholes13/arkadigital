"""Google Flow adapter for live video generation via CDP-backed browser sessions."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse

from core.videogen.adapters.base import (
    BaseAdapter,
    CreditInfo,
    GenerationMode,
    GenerationRequest,
    GenerationResult,
)
from scripts.flow_api_client import FlowAPIClient


class FlowAdapter(BaseAdapter):
    """Dedicated Flow runtime for the live generated-video lane.

    This adapter wraps ``scripts.flow_api_client.FlowAPIClient`` so the backend
    uses the same proven CDP-backed Flow path as the manual operator tooling.
    """

    provider = "flow"
    layer = "playwright"

    def __init__(
        self,
        *,
        account_id: str,
        credentials: dict[str, Any] | None = None,
    ) -> None:
        self._account_id = account_id
        self._credentials = credentials or {}

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        client = await self._build_client()
        try:
            credits_raw = await client.get_credits()
            credits_balance = self._extract_credit_balance(credits_raw)
            required_credits = self._required_credits_for_request(request)
            if credits_balance is not None and credits_balance < required_credits:
                return GenerationResult(
                    job_id="",
                    status="failed",
                    error=(
                        f"Insufficient AI credits for Flow generation: "
                        f"{credits_balance:.0f} available, {required_credits:.0f} required"
                    ),
                    raw={
                        "provider": self.provider,
                        "account_id": self._account_id,
                        "available_credits": credits_balance,
                        "required_credits": required_credits,
                    },
                )

            project_id = str(
                request.extra.get("project_id")
                or await client.create_project(title=self._project_title(request.prompt))
            )
            model = str(request.extra.get("model") or "veo3.1")
            aspect_ratio = request.aspect_ratio or "9:16"

            if request.mode == GenerationMode.I2V and request.image_url:
                raw = await client.generate_image_to_video(
                    prompt=request.prompt,
                    project_id=project_id,
                    start_image_path=request.image_url,
                    aspect_ratio=aspect_ratio,
                    seed=request.seed,
                )
            else:
                raw = await client.generate_text_to_video(
                    prompt=request.prompt,
                    project_id=project_id,
                    aspect_ratio=aspect_ratio,
                    model=model,
                    seed=request.seed,
                )

            operations = raw.get("operations", [])
            if not operations:
                error = str(raw.get("error") or "Flow generate returned no operations")
                return GenerationResult(
                    job_id="",
                    status="failed",
                    error=error,
                    raw=raw,
                )

            media_name = str(operations[0].get("operation", {}).get("name", ""))
            if not media_name:
                return GenerationResult(
                    job_id="",
                    status="failed",
                    error="Flow generate returned an empty media name",
                    raw=raw,
                )

            return GenerationResult(
                job_id=f"{project_id}:{media_name}",
                status="processing",
                raw={
                    **raw,
                    "account_id": self._account_id,
                    "project_id": project_id,
                    "media_name": media_name,
                    "model": model,
                    "provider": self.provider,
                },
            )
        finally:
            await client.close()

    async def check_credits(self) -> CreditInfo:
        client = await self._build_client()
        try:
            raw = await client.get_credits()
            balance = self._extract_credit_balance(raw) or 0.0
            return CreditInfo(balance=balance, unit="credits", raw=raw)
        finally:
            await client.close()

    async def get_status(self, job_id: str) -> GenerationResult:
        project_id, media_name = self._parse_job_id(job_id)
        client = await self._build_client()
        try:
            raw = await client.check_status(media_name, project_id)
            media_list = raw.get("media", [])
            media = media_list[0] if media_list else {}
            status = self._map_status(media)
            return GenerationResult(
                job_id=job_id,
                status=status,
                raw={
                    **raw,
                    "project_id": project_id,
                    "media_name": media_name,
                    "provider": self.provider,
                },
            )
        finally:
            await client.close()

    async def download(self, job_id: str, output_path: str) -> str:
        project_id, media_name = self._parse_job_id(job_id)
        client = await self._build_client()
        try:
            media = await client.wait_for_completion(media_name, project_id)
            status = self._map_status(media)
            if status == "failed":
                raise RuntimeError(f"Flow generation failed for {job_id}")

            download_dir = str(Path(output_path).parent)
            downloaded = await client.download_video(
                media_name,
                download_dir,
                project_id=project_id,
            )
            if not downloaded:
                raise RuntimeError(f"Flow download failed for {job_id}")

            target = Path(output_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            if Path(downloaded).resolve() != target.resolve():
                shutil.move(downloaded, target)
            return str(target)
        finally:
            await client.close()

    async def _build_client(self) -> FlowAPIClient:
        access_token = self._resolved_access_token()
        cdp_url = self._resolved_cdp_url()
        if not access_token:
            if not cdp_url:
                if self._allow_global_runtime_fallback():
                    raise RuntimeError(
                        "Flow adapter requires either an access_token credential or FLOW/PLAYWRIGHT CDP URL"
                    )
                raise RuntimeError(
                    "Flow adapter requires account-scoped runtime credentials "
                    "(cdp_url or access_token) for account-backed execution"
                )
            access_token = await FlowAPIClient.get_token_from_cdp(cdp_url)
        return FlowAPIClient(access_token=access_token, cdp_url=cdp_url)

    def _resolved_access_token(self) -> str:
        value = self._credentials.get("access_token")
        if not value and self._allow_global_runtime_fallback():
            value = os.getenv("FLOW_ACCESS_TOKEN", "")
        return value.strip() if isinstance(value, str) else ""

    def _resolved_cdp_url(self) -> str | None:
        candidates = [self._credentials.get("cdp_url")]
        if self._allow_global_runtime_fallback():
            candidates.extend(
                [
                    os.getenv("FLOW_PLAYWRIGHT_CDP_URL", ""),
                    os.getenv("PLAYWRIGHT_CDP_URL", ""),
                ]
            )
        for candidate in candidates:
            if isinstance(candidate, str) and candidate.strip():
                return self._rewrite_loopback_cdp_url(candidate.strip())
        return None

    def _allow_global_runtime_fallback(self) -> bool:
        return not bool(str(self._account_id).strip())

    @staticmethod
    def _rewrite_loopback_cdp_url(cdp_url: str) -> str:
        gateway_host = os.getenv("FLOW_DOCKER_HOST_GATEWAY", "").strip()
        if not gateway_host or not Path("/.dockerenv").exists():
            return cdp_url

        parsed = urlparse(cdp_url)
        hostname = (parsed.hostname or "").strip().lower()
        if hostname not in {"127.0.0.1", "localhost"}:
            return cdp_url

        netloc = gateway_host
        if parsed.port:
            netloc = f"{gateway_host}:{parsed.port}"
        return urlunparse(parsed._replace(netloc=netloc))

    @staticmethod
    def _project_title(prompt: str) -> str:
        title = " ".join(prompt.strip().split())
        return title[:80] or "Arka Flow Project"

    @staticmethod
    def _required_credits_for_request(request: GenerationRequest) -> float:
        # Flow currently surfaces a 20-credit baseline for standard video creation.
        return 20.0

    @staticmethod
    def _extract_credit_balance(raw: dict[str, Any]) -> float | None:
        if "credits" not in raw:
            return None
        value = raw.get("credits")
        if value in (None, ""):
            return None
        return float(value)

    @staticmethod
    def _parse_job_id(job_id: str) -> tuple[str, str]:
        if ":" not in job_id:
            raise RuntimeError(f"Invalid Flow job id: {job_id}")
        project_id, media_name = job_id.split(":", 1)
        if not project_id or not media_name:
            raise RuntimeError(f"Invalid Flow job id: {job_id}")
        return project_id, media_name

    @staticmethod
    def _map_status(media: dict[str, Any]) -> str:
        metadata = media.get("mediaMetadata", {}) if isinstance(media, dict) else {}
        media_status = metadata.get("mediaStatus", {}) if isinstance(metadata, dict) else {}
        raw_status = str(
            media_status.get("mediaGenerationStatus")
            or metadata.get("status")
            or media.get("status")
            or "PENDING"
        ).upper()
        if any(token in raw_status for token in ("SUCCESSFUL", "COMPLETED", "COMPLETE")):
            return "completed"
        if any(token in raw_status for token in ("FAILED", "ERROR")):
            return "failed"
        if any(token in raw_status for token in ("RUNNING", "PROCESS", "IN_PROGRESS")):
            return "processing"
        return "pending"

    @staticmethod
    def parse_credentials(credentials: Any) -> dict[str, Any]:
        if isinstance(credentials, dict):
            return dict(credentials)
        if isinstance(credentials, str):
            raw = credentials.strip()
            if not raw:
                return {}
            if raw.startswith("{"):
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError:
                    return {"access_token": raw}
                return parsed if isinstance(parsed, dict) else {"access_token": raw}
            return {"access_token": raw}
        return {}

    @staticmethod
    def has_runtime_credentials(credentials: Any) -> bool:
        parsed = FlowAdapter.parse_credentials(credentials)
        for key in ("cdp_url", "access_token"):
            value = parsed.get(key)
            if isinstance(value, str) and value.strip():
                return True
        return False
