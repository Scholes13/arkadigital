from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from .enums import JobStatus, JobType


class JobCreate(BaseModel):
    type: JobType
    niche_id: int | None = None
    account_id: int | None = None
    source_url: str | None = None
    output_path: str | None = None
    metadata: dict = {}


class JobUpdate(BaseModel):
    status: JobStatus | None = None
    source_url: str | None = None
    output_path: str | None = None
    metadata: dict | None = None
    error_message: str | None = None


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    status: str
    niche_id: int | None
    account_id: int | None
    source_url: str | None
    output_path: str | None
    metadata: dict | None = Field(default=None, validation_alias="metadata_")
    error_message: str | None
    created_at: datetime | None
    updated_at: datetime | None
