"""Tests for the provider models registry."""

import pytest

from core.videogen.models_registry import ModelInfo, ModelsRegistry


class TestModelInfo:
    def test_defaults(self):
        m = ModelInfo(provider="test", model_name="test_1.0")
        assert m.provider == "test"
        assert m.model_name == "test_1.0"
        assert m.supported_modes == ["t2v"]
        assert m.max_duration == 10
        assert m.quality_score == 5
        assert m.cost_per_second == 0.10

    def test_custom(self):
        m = ModelInfo(
            provider="kling",
            model_name="kling_3.0",
            supported_modes=["t2v", "i2v"],
            max_duration=10,
            max_resolution="4k",
            quality_score=9,
            cost_per_second=0.40,
            best_for=["cinematic"],
            access_layers=["api", "oauth", "playwright"],
            web_url="https://klingai.com",
            oauth_provider="google",
        )
        assert "i2v" in m.supported_modes
        assert m.quality_score == 9


class TestModelsRegistry:
    def setup_method(self):
        self.registry = ModelsRegistry()

    # -- basic queries -------------------------------------------------------

    def test_has_hardcoded_defaults(self):
        """Registry should be pre-populated with known models."""
        all_models = self.registry.all()
        assert len(all_models) >= 9  # 9 defaults defined
        names = [m.model_name for m in all_models]
        assert "kling_3.0" in names
        assert "sora_2" in names
        assert "wan_2.6" in names

    def test_get_existing(self):
        info = self.registry.get("kling_3.0")
        assert info is not None
        assert info.provider == "kling"
        assert info.quality_score == 9

    def test_get_missing(self):
        assert self.registry.get("nonexistent_model") is None

    # -- filters -------------------------------------------------------------

    def test_filter_by_mode_t2v(self):
        results = self.registry.filter_by_mode("t2v")
        assert len(results) >= 9  # all defaults support t2v

    def test_filter_by_mode_i2v(self):
        results = self.registry.filter_by_mode("i2v")
        # hailuo_minimax only supports t2v, so i2v count should be less
        assert len(results) < len(self.registry.all())

    def test_filter_by_provider(self):
        results = self.registry.filter_by_provider("kling")
        assert len(results) == 1
        assert results[0].model_name == "kling_3.0"

    def test_filter_by_layer_api(self):
        results = self.registry.filter_by_layer("api")
        # all defaults have api layer
        assert len(results) == len(self.registry.all())

    def test_filter_by_layer_playwright(self):
        results = self.registry.filter_by_layer("playwright")
        # wan and seedance don't have playwright
        assert len(results) < len(self.registry.all())

    def test_filter_by_quality_high(self):
        results = self.registry.filter_by_quality(min_score=8)
        assert all(m.quality_score >= 8 for m in results)
        # should be sorted desc
        scores = [m.quality_score for m in results]
        assert scores == sorted(scores, reverse=True)

    def test_filter_capable_t2v(self):
        results = self.registry.filter_capable("t2v")
        assert len(results) >= 1
        # sorted by quality desc
        scores = [m.quality_score for m in results]
        assert scores == sorted(scores, reverse=True)

    def test_filter_capable_with_style(self):
        results = self.registry.filter_capable("t2v", style="cinematic")
        assert all("cinematic" in m.best_for for m in results)

    def test_filter_capable_with_min_duration(self):
        results = self.registry.filter_capable("t2v", min_duration=15)
        assert all(m.max_duration >= 15 for m in results)

    # -- cost estimation -----------------------------------------------------

    def test_estimate_cost_known(self):
        cost = self.registry.estimate_cost("wan_2.6", 5)
        assert cost is not None
        assert cost == pytest.approx(0.25, abs=0.01)  # $0.05/s * 5s

    def test_estimate_cost_unknown(self):
        cost = self.registry.estimate_cost("nonexistent", 5)
        assert cost is None

    def test_estimate_cost_premium(self):
        cost = self.registry.estimate_cost("sora_2", 10)
        assert cost is not None
        assert cost == pytest.approx(5.0, abs=0.01)  # $0.50/s * 10s
