from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NicheCreate(BaseModel):
    name: str
    watchlist_channels: list[str] = []
    keywords: list[str] = []
    posting_schedule: dict = {}
    settings: dict = {}


class NicheUpdate(BaseModel):
    name: str | None = None
    watchlist_channels: list[str] | None = None
    keywords: list[str] | None = None
    posting_schedule: dict | None = None
    settings: dict | None = None


class NicheResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    watchlist_channels: list | None
    keywords: list | None
    posting_schedule: dict | None
    settings: dict | None
    created_at: datetime | None
    updated_at: datetime | None
