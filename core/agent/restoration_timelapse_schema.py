"""Schema definitions for restoration timelapse video generation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.publishers.base import PublishResult


@dataclass
class RestorationPhase:
    """Single phase in a restoration timelapse beat sheet."""
    phase_name: str
    duration_seconds: float
    timelapse_speed: float
    prompt: str
    visual_notes: str = ""
    audio_cues: str = ""


@dataclass
class RestorationBeatSheet:
    """Structured beat sheet for a restoration timelapse video."""
    subniche: str
    concept: str
    subject: str
    material: str
    damage_profile: str
    condition_start: str
    finish_state: str
    final_reveal_style: str
    total_duration_seconds: float
    phases: list[RestorationPhase] = field(default_factory=list)
    creative_notes: dict[str, Any] = field(default_factory=dict)


@dataclass
class RestorationCreativePackage:
    """Complete creative package for a restoration timelapse short."""
    platform: str
    niche: str
    subniche: str
    concept: str
    subject: str
    material: str
    damage_profile: str
    condition_start: str
    finish_state: str
    final_reveal_style: str
    hook: str
    beat_sheet: RestorationBeatSheet
    title: str
    description: str
    hashtags: list[str]
    audio_status: str = "planned"
    risk_notes: dict[str, Any] = field(default_factory=dict)


@dataclass
class RestorationSegmentResult:
    """Result of generating a single restoration segment."""
    index: int
    phase_name: str
    mode: str
    prompt: str
    video_path: str
    last_frame_path: str | None = None
    target_duration_seconds: float | None = None
    applied_speed: float = 1.0
    actual_duration_seconds: float | None = None


@dataclass
class RestorationProductionResult:
    """Result of producing a complete restoration timelapse video."""
    project_id: str
    segments: list[RestorationSegmentResult] = field(default_factory=list)
    final_video_path: str = ""
    total_duration_seconds: float = 0.0
    timing_status: str = "unknown"
    timing_notes: dict[str, Any] = field(default_factory=dict)


@dataclass
class RestorationAgentRunResult:
    """Complete result of a restoration timelapse agent run."""
    creative_package: RestorationCreativePackage
    production: RestorationProductionResult
    artifacts_dir: str
    publish_result: PublishResult | None = None
    fingerprint: str = ""

    @property
    def subniche_key(self) -> str:
        """Return the canonical subniche key for tracking."""
        return self.creative_package.subniche
