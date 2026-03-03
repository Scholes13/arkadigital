import datetime as dt

from pydantic import BaseModel, ConfigDict


class PostMetricResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    post_id: str
    platform: str
    account_id: int
    views: int
    likes: int
    comments: int
    shares: int
    caption: str | None
    hashtags: list | None
    posted_at: dt.datetime | None
    tracked_date: dt.date
    created_at: dt.datetime | None


class NichePlaybookResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    niche_id: int
    platform: str
    top_hashtags: list | None
    best_times: list | None
    caption_patterns: list | None
    content_scores: dict | None
    updated_at: dt.datetime | None


class TrendingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    platform: str
    niche_id: int | None
    hashtag: str
    velocity_score: float
    detected_at: dt.datetime | None
