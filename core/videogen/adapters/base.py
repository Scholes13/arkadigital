"""Base adapter ABC and shared dataclasses for all video generation providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class GenerationMode(str, Enum):
    """Supported video generation modes."""
    T2V = "t2v"      # text-to-video
    I2V = "i2v"      # image-to-video
    T2I2V = "t2i2v"  # text-to-image-to-video (two-stage)


class BudgetMode(str, Enum):
    """Budget preference that controls model/account selection."""
    PREMIUM = "premium"    # best quality, highest cost
    STANDARD = "standard"  # good quality, cost-efficient
    BUDGET = "budget"      # cheapest API option
    FREE = "free"          # OAuth subs or Playwright free tier only


# ---------------------------------------------------------------------------
# Request / Result dataclasses
# ---------------------------------------------------------------------------

@dataclass
class GenerationRequest:
    """Parameters for a single video generation job."""
    prompt: str
    mode: GenerationMode = GenerationMode.T2V
    duration: int = 5              # target seconds
    resolution: str = "1080p"
    aspect_ratio: str = "9:16"     # vertical short-form default
    image_url: str | None = None   # required for I2V
    style_hint: str | None = None  # e.g. "cinematic", "viral", "3d"
    negative_prompt: str | None = None
    seed: int | None = None
    extra: dict = field(default_factory=dict)  # provider-specific overrides


@dataclass
class GenerationResult:
    """Outcome of a generation / status poll."""
    job_id: str
    status: str  # "pending", "processing", "completed", "failed"
    video_url: str | None = None
    cost: float = 0.0
    duration_seconds: float = 0.0
    error: str | None = None
    raw: dict = field(default_factory=dict)  # raw provider response


@dataclass
class CreditInfo:
    """Current credit/balance state of an account."""
    balance: float
    unit: str  # "usd", "credits", "generations", "seconds"
    daily_remaining: float | None = None
    monthly_remaining: float | None = None
    raw: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Base adapter
# ---------------------------------------------------------------------------

class BaseAdapter(ABC):
    """Abstract base class every video-gen adapter must implement.

    Subclasses provide concrete logic for a single provider or aggregator,
    handling one access layer (API / OAuth / Playwright).
    """

    provider: str = ""   # e.g. "fal", "piapi", "kling"
    layer: str = "api"   # "api" | "oauth" | "playwright"

    # -- abstract interface --------------------------------------------------

    @abstractmethod
    async def generate(self, request: GenerationRequest) -> GenerationResult:
        """Submit a generation job. Returns a result with at least *job_id*."""
        ...

    @abstractmethod
    async def check_credits(self) -> CreditInfo:
        """Return the current credit / balance state of the account."""
        ...

    @abstractmethod
    async def get_status(self, job_id: str) -> GenerationResult:
        """Poll the status of a previously submitted generation job."""
        ...

    @abstractmethod
    async def download(self, job_id: str, output_path: str) -> str:
        """Download the finished video to *output_path*. Return local path."""
        ...

    # -- optional hooks (override if needed) ---------------------------------

    async def cancel(self, job_id: str) -> bool:
        """Attempt to cancel a running job. Returns ``True`` on success."""
        return False

    async def health_check(self) -> bool:
        """Quick connectivity / auth check. Default: try check_credits."""
        try:
            await self.check_credits()
            return True
        except Exception:
            return False
