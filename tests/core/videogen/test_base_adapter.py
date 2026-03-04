"""Tests for BaseAdapter ABC and shared dataclasses."""

import pytest

from core.videogen.adapters.base import (
    BaseAdapter,
    BudgetMode,
    CreditInfo,
    GenerationMode,
    GenerationRequest,
    GenerationResult,
)


# ---------------------------------------------------------------------------
# BaseAdapter ABC
# ---------------------------------------------------------------------------

class TestBaseAdapterABC:
    def test_cannot_be_instantiated(self):
        """BaseAdapter is abstract — direct instantiation must fail."""
        with pytest.raises(TypeError):
            BaseAdapter()

    def test_defines_required_methods(self):
        assert hasattr(BaseAdapter, "generate")
        assert hasattr(BaseAdapter, "check_credits")
        assert hasattr(BaseAdapter, "get_status")
        assert hasattr(BaseAdapter, "download")

    def test_defines_optional_hooks(self):
        assert hasattr(BaseAdapter, "cancel")
        assert hasattr(BaseAdapter, "health_check")

    def test_concrete_subclass_works(self):
        """A concrete subclass that implements all abstract methods is OK."""

        class DummyAdapter(BaseAdapter):
            provider = "dummy"
            layer = "api"

            async def generate(self, request):
                return GenerationResult(job_id="j1", status="completed")

            async def check_credits(self):
                return CreditInfo(balance=100, unit="usd")

            async def get_status(self, job_id):
                return GenerationResult(job_id=job_id, status="completed")

            async def download(self, job_id, output_path):
                return output_path

        adapter = DummyAdapter()
        assert adapter.provider == "dummy"
        assert adapter.layer == "api"

    def test_partial_subclass_still_abstract(self):
        """Missing any abstract method should prevent instantiation."""

        class IncompleteAdapter(BaseAdapter):
            async def generate(self, request):
                ...

            async def check_credits(self):
                ...

            # missing get_status and download

        with pytest.raises(TypeError):
            IncompleteAdapter()


# ---------------------------------------------------------------------------
# GenerationMode enum
# ---------------------------------------------------------------------------

class TestGenerationMode:
    def test_values(self):
        assert GenerationMode.T2V == "t2v"
        assert GenerationMode.I2V == "i2v"
        assert GenerationMode.T2I2V == "t2i2v"

    def test_from_string(self):
        assert GenerationMode("t2v") is GenerationMode.T2V


# ---------------------------------------------------------------------------
# BudgetMode enum
# ---------------------------------------------------------------------------

class TestBudgetMode:
    def test_values(self):
        assert BudgetMode.PREMIUM == "premium"
        assert BudgetMode.STANDARD == "standard"
        assert BudgetMode.BUDGET == "budget"
        assert BudgetMode.FREE == "free"


# ---------------------------------------------------------------------------
# GenerationRequest dataclass
# ---------------------------------------------------------------------------

class TestGenerationRequest:
    def test_defaults(self):
        req = GenerationRequest(prompt="A cat playing piano")
        assert req.prompt == "A cat playing piano"
        assert req.mode == GenerationMode.T2V
        assert req.duration == 5
        assert req.resolution == "1080p"
        assert req.aspect_ratio == "9:16"
        assert req.image_url is None
        assert req.style_hint is None
        assert req.extra == {}

    def test_custom_values(self):
        req = GenerationRequest(
            prompt="Sunset over ocean",
            mode=GenerationMode.I2V,
            duration=10,
            resolution="4k",
            aspect_ratio="16:9",
            image_url="https://example.com/sunset.jpg",
            style_hint="cinematic",
            negative_prompt="blurry, low quality",
            seed=42,
            extra={"cfg_scale": 7.5},
        )
        assert req.mode == GenerationMode.I2V
        assert req.duration == 10
        assert req.image_url == "https://example.com/sunset.jpg"
        assert req.seed == 42
        assert req.extra["cfg_scale"] == 7.5


# ---------------------------------------------------------------------------
# GenerationResult dataclass
# ---------------------------------------------------------------------------

class TestGenerationResult:
    def test_minimal(self):
        res = GenerationResult(job_id="abc-123", status="pending")
        assert res.job_id == "abc-123"
        assert res.status == "pending"
        assert res.video_url is None
        assert res.cost == 0.0
        assert res.error is None

    def test_completed(self):
        res = GenerationResult(
            job_id="abc-123",
            status="completed",
            video_url="https://cdn.example.com/video.mp4",
            cost=1.50,
            duration_seconds=5.0,
        )
        assert res.video_url is not None
        assert res.cost == 1.50


# ---------------------------------------------------------------------------
# CreditInfo dataclass
# ---------------------------------------------------------------------------

class TestCreditInfo:
    def test_basic(self):
        info = CreditInfo(balance=50.0, unit="usd")
        assert info.balance == 50.0
        assert info.unit == "usd"
        assert info.daily_remaining is None

    def test_with_limits(self):
        info = CreditInfo(
            balance=200,
            unit="credits",
            daily_remaining=50,
            monthly_remaining=800,
        )
        assert info.daily_remaining == 50
        assert info.monthly_remaining == 800
