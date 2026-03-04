"""Provider model registry — static capability index with DB overlay.

The registry knows every video-generation model, its quality scores,
cost estimates, supported modes and which access layers are available.
At startup it loads rows from the ``provider_models`` DB table; if the
table is empty (or unreachable) it falls back to the hardcoded defaults
defined in ``_DEFAULTS``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from core.videogen.adapters.base import GenerationMode


# ---------------------------------------------------------------------------
# Dataclass that mirrors the ``provider_models`` DB row
# ---------------------------------------------------------------------------

@dataclass
class ModelInfo:
    """Capability descriptor for a single video-generation model."""
    provider: str           # e.g. "kling", "sora"
    model_name: str         # e.g. "kling_3.0"
    supported_modes: list[str] = field(default_factory=lambda: ["t2v"])
    max_duration: int = 10
    max_resolution: str = "1080p"
    quality_score: int = 5  # 1-10
    cost_per_second: float = 0.10
    best_for: list[str] = field(default_factory=list)
    access_layers: list[str] = field(default_factory=lambda: ["api"])
    web_url: str | None = None
    oauth_provider: str | None = None


# ---------------------------------------------------------------------------
# Hardcoded fallback data (current as of 2026-03)
# ---------------------------------------------------------------------------

_DEFAULTS: list[ModelInfo] = [
    # --- Kling 3.0 (Kuaishou) ---
    ModelInfo(
        provider="kling",
        model_name="kling_3.0",
        supported_modes=["t2v", "i2v"],
        max_duration=10,
        max_resolution="4k",
        quality_score=9,
        cost_per_second=0.40,
        best_for=["cinematic", "high_quality", "4k"],
        access_layers=["api", "oauth", "playwright"],
        web_url="https://klingai.com",
        oauth_provider="google",
    ),
    # --- Sora 2 (OpenAI) ---
    ModelInfo(
        provider="sora",
        model_name="sora_2",
        supported_modes=["t2v", "i2v"],
        max_duration=20,
        max_resolution="1080p",
        quality_score=9,
        cost_per_second=0.50,
        best_for=["premium", "cinematic", "storytelling"],
        access_layers=["api", "oauth", "playwright"],
        web_url="https://sora.com",
        oauth_provider="openai",
    ),
    # --- Veo 3.1 (Google) ---
    ModelInfo(
        provider="veo",
        model_name="veo_3.1",
        supported_modes=["t2v", "i2v"],
        max_duration=10,
        max_resolution="4k",
        quality_score=9,
        cost_per_second=0.45,
        best_for=["cinematic", "long_form", "4k"],
        access_layers=["api", "oauth", "playwright"],
        web_url="https://videofx.google.com",
        oauth_provider="google",
    ),
    # --- Runway Gen-4 ---
    ModelInfo(
        provider="runway",
        model_name="runway_gen4",
        supported_modes=["t2v", "i2v"],
        max_duration=10,
        max_resolution="1080p",
        quality_score=8,
        cost_per_second=0.35,
        best_for=["professional", "editing", "motion"],
        access_layers=["api", "oauth", "playwright"],
        web_url="https://runwayml.com",
        oauth_provider="google",
    ),
    # --- Pika 2.2 ---
    ModelInfo(
        provider="pika",
        model_name="pika_2.2",
        supported_modes=["t2v", "i2v"],
        max_duration=5,
        max_resolution="1080p",
        quality_score=7,
        cost_per_second=0.15,
        best_for=["viral", "short_form", "fast"],
        access_layers=["api", "oauth", "playwright"],
        web_url="https://pika.art",
        oauth_provider="google",
    ),
    # --- Luma Dream Machine ---
    ModelInfo(
        provider="luma",
        model_name="luma_dream_machine",
        supported_modes=["t2v", "i2v"],
        max_duration=5,
        max_resolution="1080p",
        quality_score=7,
        cost_per_second=0.20,
        best_for=["3d", "natural_motion", "creative"],
        access_layers=["api", "oauth", "playwright"],
        web_url="https://lumalabs.ai",
        oauth_provider="google",
    ),
    # --- Seedance 2.0 (ByteDance) ---
    ModelInfo(
        provider="seedance",
        model_name="seedance_2.0",
        supported_modes=["t2v", "i2v"],
        max_duration=10,
        max_resolution="1080p",
        quality_score=8,
        cost_per_second=0.25,
        best_for=["cinematic", "i2v", "high_quality"],
        access_layers=["api"],
        web_url=None,
        oauth_provider=None,
    ),
    # --- Wan 2.6 (Alibaba) ---
    ModelInfo(
        provider="wan",
        model_name="wan_2.6",
        supported_modes=["t2v", "i2v"],
        max_duration=5,
        max_resolution="1080p",
        quality_score=6,
        cost_per_second=0.05,
        best_for=["budget", "bulk", "fast"],
        access_layers=["api"],
        web_url=None,
        oauth_provider=None,
    ),
    # --- Hailuo / MiniMax ---
    ModelInfo(
        provider="hailuo",
        model_name="hailuo_minimax",
        supported_modes=["t2v"],
        max_duration=5,
        max_resolution="1080p",
        quality_score=5,
        cost_per_second=0.06,
        best_for=["budget", "fast", "simple"],
        access_layers=["api", "playwright"],
        web_url="https://hailuoai.video",
        oauth_provider="email",
    ),
]


# ---------------------------------------------------------------------------
# Registry class
# ---------------------------------------------------------------------------

class ModelsRegistry:
    """In-memory index of all known video-generation models.

    Usage::

        registry = ModelsRegistry()             # loads hardcoded defaults
        await registry.load_from_db(db_session)  # overlay DB rows
        info = registry.get("kling_3.0")
        capable = registry.filter_by_mode("t2v")
    """

    def __init__(self) -> None:
        self._models: dict[str, ModelInfo] = {}
        # seed with hardcoded defaults
        for m in _DEFAULTS:
            self._models[m.model_name] = m

    # -- DB overlay ----------------------------------------------------------

    async def load_from_db(self, db_session) -> int:
        """Load ``provider_models`` rows, overwriting matching defaults.

        Returns the number of rows loaded.
        """
        from apps.api.src.models.provider_model import ProviderModel
        from sqlalchemy import select

        result = await db_session.execute(select(ProviderModel))
        rows = result.scalars().all()
        count = 0
        for row in rows:
            self._models[row.model_name] = ModelInfo(
                provider=row.provider,
                model_name=row.model_name,
                supported_modes=row.supported_modes or ["t2v"],
                max_duration=row.max_duration,
                max_resolution=row.max_resolution,
                quality_score=row.quality_score,
                cost_per_second=row.cost_per_second,
                best_for=row.best_for or [],
                access_layers=row.access_layers or ["api"],
                web_url=row.web_url,
                oauth_provider=row.oauth_provider,
            )
            count += 1
        return count

    # -- queries -------------------------------------------------------------

    def get(self, model_name: str) -> ModelInfo | None:
        """Return info for a single model, or ``None``."""
        return self._models.get(model_name)

    def all(self) -> list[ModelInfo]:
        """Return all known models."""
        return list(self._models.values())

    def filter_by_mode(self, mode: str) -> list[ModelInfo]:
        """Return models that support the given generation mode."""
        return [m for m in self._models.values() if mode in m.supported_modes]

    def filter_by_provider(self, provider: str) -> list[ModelInfo]:
        """Return models belonging to *provider*."""
        return [m for m in self._models.values() if m.provider == provider]

    def filter_by_layer(self, layer: str) -> list[ModelInfo]:
        """Return models available via the given access layer."""
        return [m for m in self._models.values() if layer in m.access_layers]

    def filter_by_quality(self, min_score: int = 1) -> list[ModelInfo]:
        """Return models with quality_score >= *min_score*, sorted desc."""
        return sorted(
            [m for m in self._models.values() if m.quality_score >= min_score],
            key=lambda m: m.quality_score,
            reverse=True,
        )

    def filter_capable(
        self,
        mode: str,
        *,
        min_duration: int = 1,
        style: str | None = None,
    ) -> list[ModelInfo]:
        """Return models capable of the requested task, ordered by quality."""
        results: list[ModelInfo] = []
        for m in self._models.values():
            if mode not in m.supported_modes:
                continue
            if m.max_duration < min_duration:
                continue
            if style and style not in m.best_for:
                continue
            results.append(m)
        return sorted(results, key=lambda m: m.quality_score, reverse=True)

    def estimate_cost(self, model_name: str, duration: int) -> float | None:
        """Rough cost estimate in USD for a given model + duration."""
        m = self._models.get(model_name)
        if m is None:
            return None
        return round(m.cost_per_second * duration, 4)
