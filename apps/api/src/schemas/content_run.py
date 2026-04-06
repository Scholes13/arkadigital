from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ContentRunCreate(BaseModel):
    lane: str
    topic_input: str
    niche_id: int | None = None
    niche_key: str | None = None
    account_id: int | None = None
    max_revisions: int = 2
    publish_target: str = "youtube"


class ContentRunRetry(BaseModel):
    reset_revision_count: bool = False


class ContentRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    lane: str
    niche_id: int | None
    niche_key: str | None
    account_id: int | None
    topic_input: str
    status: str
    current_stage: str
    revision_count: int
    max_revisions: int
    prompt_package_json: dict | None = Field(default=None)
    review_report_json: dict | None = Field(default=None)
    video_asset_uri: str | None
    thumbnail_asset_uri: str | None
    transcript_text: str | None
    publish_target: str
    publish_status: str | None
    publish_video_id: str | None
    publish_url: str | None
    error_code: str | None
    error_message: str | None
    created_at: datetime | None
    updated_at: datetime | None
