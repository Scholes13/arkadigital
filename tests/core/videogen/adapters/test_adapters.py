"""Tests for PiAPI, WaveSpeed, Runway, Sora, Veo, Hailuo adapters."""

import pytest
from unittest.mock import AsyncMock, patch

from core.videogen.adapters.base import (
    CreditInfo,
    GenerationMode,
    GenerationRequest,
    GenerationResult,
)
from core.videogen.adapters.piapi_adapter import PiAPIAdapter, PIAPI_MODELS
from core.videogen.adapters.wavespeed_adapter import WaveSpeedAdapter, WAVESPEED_MODELS
from core.videogen.adapters.runway_adapter import RunwayAdapter
from core.videogen.adapters.sora_adapter import SoraAdapter
from core.videogen.adapters.veo_adapter import VeoAdapter
from core.videogen.adapters.hailuo_adapter import HailuoAdapter


# ===================================================================
# PiAPI Adapter
# ===================================================================

class TestPiAPIAdapterInit:
    def test_valid_model(self):
        adapter = PiAPIAdapter(api_key="test", model="kling_3.0")
        assert adapter.provider == "piapi"
        assert adapter.model == "kling_3.0"
        assert adapter.byoa is False

    def test_byoa_mode(self):
        adapter = PiAPIAdapter(api_key="test", model="kling_3.0", byoa=True)
        assert adapter.byoa is True
        headers = adapter._headers()
        assert headers["X-Billing-Mode"] == "byoa"

    def test_invalid_model_raises(self):
        with pytest.raises(ValueError, match="Unknown model"):
            PiAPIAdapter(api_key="test", model="nonexistent")

    def test_all_models_mapped(self):
        assert len(PIAPI_MODELS) >= 8


class TestPiAPIAdapterGenerate:
    @pytest.mark.asyncio
    async def test_generate_returns_result(self):
        adapter = PiAPIAdapter(api_key="test", model="kling_3.0")
        with patch.object(adapter, "_submit_job", new_callable=AsyncMock) as mock:
            mock.return_value = {
                "data": {"task_id": "piapi-001"},
                "status": "success",
            }
            result = await adapter.generate(
                GenerationRequest(prompt="A sunset")
            )
            assert result.job_id == "piapi-001"
            assert result.status == "pending"

    @pytest.mark.asyncio
    async def test_get_status_completed(self):
        adapter = PiAPIAdapter(api_key="test", model="kling_3.0")
        with patch.object(adapter, "_poll_status", new_callable=AsyncMock) as mock:
            mock.return_value = {
                "data": {
                    "status": "completed",
                    "output": {"video_url": "https://cdn.piapi.ai/video.mp4"},
                    "cost": 0.50,
                }
            }
            result = await adapter.get_status("piapi-001")
            assert result.status == "completed"
            assert result.video_url == "https://cdn.piapi.ai/video.mp4"

    @pytest.mark.asyncio
    async def test_check_credits(self):
        adapter = PiAPIAdapter(api_key="test", model="kling_3.0")
        with patch("core.videogen.adapters.piapi_adapter.httpx.AsyncClient") as MockClient:
            mock_client = AsyncMock()
            mock_resp = AsyncMock()
            # json() is a regular method on httpx.Response, not a coroutine
            mock_resp.json = lambda: {"data": {"balance": 42.50}}
            mock_resp.raise_for_status = lambda: None
            mock_client.get = AsyncMock(return_value=mock_resp)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = mock_client

            info = await adapter.check_credits()
            assert isinstance(info, CreditInfo)
            assert info.balance == 42.50


class TestPiAPIAdapterStatusMapping:
    def test_mappings(self):
        assert PiAPIAdapter._map_status("pending") == "pending"
        assert PiAPIAdapter._map_status("processing") == "processing"
        assert PiAPIAdapter._map_status("completed") == "completed"
        assert PiAPIAdapter._map_status("success") == "completed"
        assert PiAPIAdapter._map_status("failed") == "failed"
        assert PiAPIAdapter._map_status("error") == "failed"
        assert PiAPIAdapter._map_status("unknown") == "pending"


# ===================================================================
# WaveSpeed Adapter
# ===================================================================

class TestWaveSpeedAdapterInit:
    def test_valid_model(self):
        adapter = WaveSpeedAdapter(api_key="test", model="wan_2.6")
        assert adapter.provider == "wavespeed"
        assert adapter.model == "wan_2.6"

    def test_invalid_model_raises(self):
        with pytest.raises(ValueError, match="Unknown model"):
            WaveSpeedAdapter(api_key="test", model="nonexistent")

    def test_bearer_auth(self):
        adapter = WaveSpeedAdapter(api_key="my-key", model="wan_2.6")
        assert adapter._headers()["Authorization"] == "Bearer my-key"


class TestWaveSpeedAdapterGenerate:
    @pytest.mark.asyncio
    async def test_generate_returns_result(self):
        adapter = WaveSpeedAdapter(api_key="test", model="seedance_2.0")
        with patch.object(adapter, "_submit_job", new_callable=AsyncMock) as mock:
            mock.return_value = {"data": {"id": "ws-001", "status": "created"}}
            result = await adapter.generate(GenerationRequest(prompt="Ocean waves"))
            assert result.job_id == "ws-001"
            assert result.status == "pending"


class TestWaveSpeedStatusMapping:
    def test_mappings(self):
        assert WaveSpeedAdapter._map_status("queued") == "pending"
        assert WaveSpeedAdapter._map_status("created") == "pending"
        assert WaveSpeedAdapter._map_status("processing") == "processing"
        assert WaveSpeedAdapter._map_status("completed") == "completed"
        assert WaveSpeedAdapter._map_status("failed") == "failed"


# ===================================================================
# Runway Adapter
# ===================================================================

class TestRunwayAdapterInit:
    def test_init(self):
        adapter = RunwayAdapter(api_key="test")
        assert adapter.provider == "runway"
        assert adapter.layer == "api"

    def test_headers(self):
        adapter = RunwayAdapter(api_key="test")
        h = adapter._headers()
        assert h["Authorization"] == "Bearer test"
        assert "X-Runway-Version" in h


class TestRunwayAdapterGenerate:
    @pytest.mark.asyncio
    async def test_generate_returns_result(self):
        adapter = RunwayAdapter(api_key="test")
        with patch.object(adapter, "_submit_job", new_callable=AsyncMock) as mock:
            mock.return_value = {"id": "rw-001"}
            result = await adapter.generate(GenerationRequest(prompt="Dancing robot"))
            assert result.job_id == "rw-001"
            assert result.status == "pending"

    @pytest.mark.asyncio
    async def test_get_status_completed(self):
        adapter = RunwayAdapter(api_key="test")
        with patch.object(adapter, "_poll_status", new_callable=AsyncMock) as mock:
            mock.return_value = {
                "status": "SUCCEEDED",
                "output": ["https://cdn.runway.com/video.mp4"],
            }
            result = await adapter.get_status("rw-001")
            assert result.status == "completed"
            assert result.video_url == "https://cdn.runway.com/video.mp4"


class TestRunwayStatusMapping:
    def test_mappings(self):
        assert RunwayAdapter._map_status("PENDING") == "pending"
        assert RunwayAdapter._map_status("RUNNING") == "processing"
        assert RunwayAdapter._map_status("SUCCEEDED") == "completed"
        assert RunwayAdapter._map_status("FAILED") == "failed"
        assert RunwayAdapter._map_status("THROTTLED") == "pending"


# ===================================================================
# Sora Adapter
# ===================================================================

class TestSoraAdapterInit:
    def test_init(self):
        adapter = SoraAdapter(api_key="test")
        assert adapter.provider == "sora"
        assert adapter.layer == "api"


class TestSoraAdapterGenerate:
    @pytest.mark.asyncio
    async def test_generate_returns_result(self):
        adapter = SoraAdapter(api_key="test")
        with patch.object(adapter, "_submit_job", new_callable=AsyncMock) as mock:
            mock.return_value = {"id": "sora-001"}
            result = await adapter.generate(GenerationRequest(prompt="Galaxy forming"))
            assert result.job_id == "sora-001"

    @pytest.mark.asyncio
    async def test_get_status_with_data_array(self):
        adapter = SoraAdapter(api_key="test")
        with patch.object(adapter, "_poll_status", new_callable=AsyncMock) as mock:
            mock.return_value = {
                "status": "completed",
            }
            result = await adapter.get_status("sora-001")
            assert result.status == "completed"
            # Per docs: video_url is constructed as /v1/videos/{id}/content
            assert "sora-001" in result.video_url
            assert "/content" in result.video_url

    def test_payload_includes_style(self):
        adapter = SoraAdapter(api_key="test")
        req = GenerationRequest(prompt="test", style_hint="cinematic")
        payload = adapter._build_payload(req)
        assert payload["style"] == "cinematic"


class TestSoraStatusMapping:
    def test_mappings(self):
        assert SoraAdapter._map_status("pending") == "pending"
        assert SoraAdapter._map_status("in_progress") == "processing"
        assert SoraAdapter._map_status("completed") == "completed"
        assert SoraAdapter._map_status("failed") == "failed"


# ===================================================================
# Veo Adapter
# ===================================================================

class TestVeoAdapterInit:
    def test_init(self):
        adapter = VeoAdapter(api_key="test")
        assert adapter.provider == "veo"
        assert adapter.layer == "api"


class TestVeoAdapterGenerate:
    @pytest.mark.asyncio
    async def test_generate_returns_operation(self):
        adapter = VeoAdapter(api_key="test")
        with patch.object(adapter, "_submit_job", new_callable=AsyncMock) as mock:
            mock.return_value = {"name": "operations/veo-001"}
            result = await adapter.generate(GenerationRequest(prompt="Mountain sunset"))
            assert result.job_id == "operations/veo-001"

    @pytest.mark.asyncio
    async def test_get_status_done(self):
        adapter = VeoAdapter(api_key="test")
        with patch.object(adapter, "_poll_status", new_callable=AsyncMock) as mock:
            mock.return_value = {
                "done": True,
                "response": {
                    "generatedVideos": [
                        {"video": {"uri": "gs://bucket/veo-output.mp4"}}
                    ]
                },
            }
            result = await adapter.get_status("operations/veo-001")
            assert result.status == "completed"
            assert result.video_url == "gs://bucket/veo-output.mp4"

    @pytest.mark.asyncio
    async def test_get_status_error(self):
        adapter = VeoAdapter(api_key="test")
        with patch.object(adapter, "_poll_status", new_callable=AsyncMock) as mock:
            mock.return_value = {
                "done": True,
                "error": {"code": 400, "message": "Invalid prompt"},
            }
            result = await adapter.get_status("operations/veo-001")
            assert result.status == "failed"

    @pytest.mark.asyncio
    async def test_get_status_not_done(self):
        adapter = VeoAdapter(api_key="test")
        with patch.object(adapter, "_poll_status", new_callable=AsyncMock) as mock:
            mock.return_value = {"done": False}
            result = await adapter.get_status("operations/veo-001")
            assert result.status == "processing"


class TestVeoPayload:
    def test_with_image(self):
        adapter = VeoAdapter(api_key="test")
        req = GenerationRequest(prompt="test", image_url="gs://img.jpg")
        payload = adapter._build_payload(req)
        assert payload["instances"][0]["image"]["gcsUri"] == "gs://img.jpg"

    def test_with_seed(self):
        adapter = VeoAdapter(api_key="test")
        req = GenerationRequest(prompt="test", seed=42)
        payload = adapter._build_payload(req)
        assert payload["parameters"]["seed"] == 42


# ===================================================================
# Hailuo Adapter
# ===================================================================

class TestHailuoAdapterInit:
    def test_init(self):
        adapter = HailuoAdapter(api_key="test")
        assert adapter.provider == "hailuo"
        assert adapter.layer == "api"


class TestHailuoAdapterGenerate:
    @pytest.mark.asyncio
    async def test_generate_returns_result(self):
        adapter = HailuoAdapter(api_key="test")
        with patch.object(adapter, "_submit_job", new_callable=AsyncMock) as mock:
            mock.return_value = {"task_id": "hl-001"}
            result = await adapter.generate(GenerationRequest(prompt="Cute puppy"))
            assert result.job_id == "hl-001"
            assert result.status == "pending"

    @pytest.mark.asyncio
    async def test_get_status_completed(self):
        adapter = HailuoAdapter(api_key="test")
        with patch.object(adapter, "_poll_status", new_callable=AsyncMock) as mock:
            mock.return_value = {
                "status": "Success",
                "file_id": "file-abc123",
            }
            result = await adapter.get_status("hl-001")
            assert result.status == "completed"
            assert "file-abc123" in result.video_url


class TestHailuoStatusMapping:
    def test_mappings(self):
        assert HailuoAdapter._map_status("Preparing") == "pending"
        assert HailuoAdapter._map_status("Queueing") == "pending"
        assert HailuoAdapter._map_status("Processing") == "processing"
        assert HailuoAdapter._map_status("Success") == "completed"
        assert HailuoAdapter._map_status("Fail") == "failed"


class TestHailuoPayload:
    def test_basic(self):
        adapter = HailuoAdapter(api_key="test")
        req = GenerationRequest(prompt="A landscape")
        payload = adapter._build_payload(req)
        assert payload["model"] == "T2V-01"
        assert payload["prompt"] == "A landscape"

    def test_with_image(self):
        adapter = HailuoAdapter(api_key="test")
        req = GenerationRequest(prompt="Animate", image_url="https://img.jpg")
        payload = adapter._build_payload(req)
        assert payload["first_frame_image"] == "https://img.jpg"
