"""Tests for the fal.ai adapter."""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from core.videogen.adapters.fal_adapter import FalAdapter, FAL_ENDPOINTS
from core.videogen.adapters.base import (
    CreditInfo,
    GenerationMode,
    GenerationRequest,
    GenerationResult,
)


class TestFalAdapterInit:
    def test_valid_model(self):
        adapter = FalAdapter(api_key="test-key", model="kling_3.0")
        assert adapter.provider == "fal"
        assert adapter.layer == "api"
        assert adapter.model == "kling_3.0"
        assert adapter.api_key == "test-key"

    def test_invalid_model_raises(self):
        with pytest.raises(ValueError, match="Unknown model"):
            FalAdapter(api_key="test-key", model="nonexistent_model")

    def test_default_model(self):
        adapter = FalAdapter(api_key="test-key")
        assert adapter.model == "wan_2.6"

    def test_all_endpoints_mapped(self):
        """All endpoint keys should be non-empty strings."""
        for name, endpoint in FAL_ENDPOINTS.items():
            assert isinstance(name, str) and len(name) > 0
            assert isinstance(endpoint, str) and endpoint.startswith("fal-ai/")


class TestFalAdapterBuildPayload:
    def setup_method(self):
        self.adapter = FalAdapter(api_key="test-key", model="kling_3.0")

    def test_basic_payload(self):
        req = GenerationRequest(prompt="A cat playing piano")
        payload = self.adapter._build_payload(req)
        assert payload["prompt"] == "A cat playing piano"
        assert payload["aspect_ratio"] == "9:16"
        assert payload["duration"] == "5s"

    def test_i2v_payload(self):
        req = GenerationRequest(
            prompt="Animate this image",
            mode=GenerationMode.I2V,
            image_url="https://example.com/img.jpg",
        )
        payload = self.adapter._build_payload(req)
        assert payload["image_url"] == "https://example.com/img.jpg"

    def test_extra_overrides(self):
        req = GenerationRequest(
            prompt="test",
            extra={"cfg_scale": 7.5, "num_frames": 120},
        )
        payload = self.adapter._build_payload(req)
        assert payload["cfg_scale"] == 7.5
        assert payload["num_frames"] == 120

    def test_negative_prompt(self):
        req = GenerationRequest(prompt="test", negative_prompt="blurry")
        payload = self.adapter._build_payload(req)
        assert payload["negative_prompt"] == "blurry"

    def test_seed(self):
        req = GenerationRequest(prompt="test", seed=42)
        payload = self.adapter._build_payload(req)
        assert payload["seed"] == 42


class TestFalAdapterGenerate:
    def setup_method(self):
        self.adapter = FalAdapter(api_key="test-key", model="kling_3.0")

    @pytest.mark.asyncio
    async def test_generate_returns_result(self):
        with patch.object(
            self.adapter, "_submit_job", new_callable=AsyncMock
        ) as mock_submit:
            mock_submit.return_value = {
                "request_id": "job-123",
                "status": "QUEUED",
            }

            result = await self.adapter.generate(
                GenerationRequest(prompt="A cat playing piano", duration=5)
            )

            assert isinstance(result, GenerationResult)
            assert result.job_id == "job-123"
            assert result.status == "pending"
            mock_submit.assert_called_once()

    @pytest.mark.asyncio
    async def test_generate_passes_correct_payload(self):
        with patch.object(
            self.adapter, "_submit_job", new_callable=AsyncMock
        ) as mock_submit:
            mock_submit.return_value = {"request_id": "j1", "status": "QUEUED"}

            req = GenerationRequest(
                prompt="Sunset on beach",
                duration=10,
                aspect_ratio="16:9",
            )
            await self.adapter.generate(req)

            call_payload = mock_submit.call_args[0][0]
            assert call_payload["prompt"] == "Sunset on beach"
            assert call_payload["duration"] == "10s"
            assert call_payload["aspect_ratio"] == "16:9"


class TestFalAdapterGetStatus:
    def setup_method(self):
        self.adapter = FalAdapter(api_key="test-key", model="wan_2.6")

    @pytest.mark.asyncio
    async def test_status_processing(self):
        with patch.object(
            self.adapter, "_poll_status", new_callable=AsyncMock
        ) as mock_poll:
            mock_poll.return_value = {"status": "IN_PROGRESS"}

            result = await self.adapter.get_status("job-456")
            assert result.status == "processing"
            assert result.job_id == "job-456"

    @pytest.mark.asyncio
    async def test_status_completed_fetches_result(self):
        with patch.object(
            self.adapter, "_poll_status", new_callable=AsyncMock
        ) as mock_poll, patch.object(
            self.adapter, "_get_result", new_callable=AsyncMock
        ) as mock_result:
            mock_poll.return_value = {"status": "COMPLETED"}
            mock_result.return_value = {
                "video": {"url": "https://cdn.fal.ai/video.mp4"},
            }

            result = await self.adapter.get_status("job-789")
            assert result.status == "completed"
            assert result.video_url == "https://cdn.fal.ai/video.mp4"
            mock_result.assert_called_once_with("job-789")

    @pytest.mark.asyncio
    async def test_status_failed(self):
        with patch.object(
            self.adapter, "_poll_status", new_callable=AsyncMock
        ) as mock_poll:
            mock_poll.return_value = {"status": "FAILED"}

            result = await self.adapter.get_status("job-err")
            assert result.status == "failed"


class TestFalAdapterCheckCredits:
    @pytest.mark.asyncio
    async def test_returns_synthetic_credit_info(self):
        adapter = FalAdapter(api_key="test-key", model="wan_2.6")
        info = await adapter.check_credits()
        assert isinstance(info, CreditInfo)
        assert info.unit == "usd"
        assert info.balance == -1  # unknown for pay-per-use


class TestFalAdapterStatusMapping:
    def test_map_queued(self):
        assert FalAdapter._map_status("QUEUED") == "pending"

    def test_map_in_queue(self):
        assert FalAdapter._map_status("IN_QUEUE") == "pending"

    def test_map_in_progress(self):
        assert FalAdapter._map_status("IN_PROGRESS") == "processing"

    def test_map_completed(self):
        assert FalAdapter._map_status("COMPLETED") == "completed"

    def test_map_failed(self):
        assert FalAdapter._map_status("FAILED") == "failed"

    def test_map_unknown_defaults_pending(self):
        assert FalAdapter._map_status("SOMETHING_ELSE") == "pending"


class TestFalAdapterExtractVideoUrl:
    def test_video_dict_url(self):
        url = FalAdapter._extract_video_url({"video": {"url": "https://x.mp4"}})
        assert url == "https://x.mp4"

    def test_video_string(self):
        url = FalAdapter._extract_video_url({"video": "https://x.mp4"})
        assert url == "https://x.mp4"

    def test_video_url_key(self):
        url = FalAdapter._extract_video_url({"video_url": "https://x.mp4"})
        assert url == "https://x.mp4"

    def test_output_dict(self):
        url = FalAdapter._extract_video_url(
            {"output": {"video": "https://x.mp4"}}
        )
        assert url == "https://x.mp4"

    def test_empty_result(self):
        url = FalAdapter._extract_video_url({})
        assert url is None


class TestFalAdapterDownload:
    @pytest.mark.asyncio
    async def test_download_raises_if_not_completed(self):
        adapter = FalAdapter(api_key="test-key", model="wan_2.6")
        with patch.object(
            adapter, "get_status", new_callable=AsyncMock
        ) as mock_status:
            mock_status.return_value = GenerationResult(
                job_id="j1", status="processing"
            )
            with pytest.raises(RuntimeError, match="not ready"):
                await adapter.download("j1", "/tmp/out.mp4")


class TestFalAdapterHeaders:
    def test_headers_contain_auth(self):
        adapter = FalAdapter(api_key="my-secret-key", model="wan_2.6")
        headers = adapter._headers()
        assert headers["Authorization"] == "Key my-secret-key"
        assert headers["Content-Type"] == "application/json"
