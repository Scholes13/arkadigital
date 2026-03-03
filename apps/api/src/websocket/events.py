"""Event schemas for WebSocket channels."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

VALID_CHANNELS: set[str] = {"jobs", "credits", "analytics", "alerts"}


class JobEvent(BaseModel):
    """Event published on the 'jobs' channel."""

    job_id: str
    status: str
    type: str
    progress: float


class CreditEvent(BaseModel):
    """Event published on the 'credits' channel."""

    account_id: str
    provider: str
    balance: float
    unit: str


class AnalyticsEvent(BaseModel):
    """Event published on the 'analytics' channel."""

    metric_type: str
    data: dict[str, Any]


class AlertEvent(BaseModel):
    """Event published on the 'alerts' channel."""

    level: Literal["info", "warning", "error"]
    message: str
    source: str
