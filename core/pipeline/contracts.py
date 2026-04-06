from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class PromptSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_index: int = Field(ge=1)
    duration_seconds: int = Field(ge=1, le=60)
    prompt: str = Field(min_length=10)


class PromptPackage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    working_title: str = Field(min_length=5)
    hook: str = Field(min_length=5)
    visual_concept: str = Field(min_length=5)
    segment_prompts: list[PromptSegment] = Field(min_length=1)
    provider_preferences: list[str] = Field(default_factory=list)
    duration_target_seconds: int = Field(default=30, ge=5, le=180)
    caption_intent: str = Field(min_length=5)
    youtube_title: str = Field(min_length=5, max_length=100)
    youtube_description: str = Field(min_length=5)
    youtube_tags: list[str] = Field(default_factory=list)
    review_focus_points: list[str] = Field(default_factory=list)


class ReviewReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quality_score: float = Field(ge=0.0, le=1.0)
    recommendation: str
    failure_reasons: list[str] = Field(default_factory=list)
    prompt_changes: list[str] = Field(default_factory=list)
    metadata_changes: dict[str, str] = Field(default_factory=dict)


class PublishSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    video_id: str
    canonical_url: str
    privacy_status: str
    uploaded_title: str
    uploaded_description: str
    uploaded_at: datetime | None = None
