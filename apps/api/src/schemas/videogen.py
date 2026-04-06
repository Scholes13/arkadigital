from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from .enums import QualityTier


class VideoGenAccountCreate(BaseModel):
    provider: Literal["flow"] = "flow"
    aggregator: str | None = None
    access_layer: Literal["playwright"] = "playwright"
    account_type: Literal["playwright_free", "playwright_paid"] = "playwright_paid"
    account_name: str
    credentials: str  # plaintext, will be encrypted on save
    models_available: list[str] = []
    quality_tier: QualityTier = QualityTier.STANDARD
    daily_limit: float | None = None
    monthly_limit: float | None = None
    subscription_plan: str | None = None
    priority: int = 10

    @model_validator(mode="after")
    def validate_flow_only_runtime(self) -> "VideoGenAccountCreate":
        return self


class VideoGenAccountUpdate(BaseModel):
    account_name: str | None = None
    credentials: str | None = None
    models_available: list[str] | None = None
    quality_tier: QualityTier | None = None
    daily_limit: float | None = None
    monthly_limit: float | None = None
    subscription_plan: str | None = None
    priority: int | None = None
    status: str | None = None


class VideoGenAccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    provider: Literal["flow"]
    aggregator: str | None
    access_layer: Literal["playwright"]
    account_type: Literal["playwright_free", "playwright_paid"]
    account_name: str
    # NOTE: credentials are NEVER returned
    credit_balance: float
    credit_unit: str
    daily_limit: float | None
    daily_used: float
    monthly_limit: float | None
    monthly_used: float
    subscription_plan: str | None
    models_available: list
    quality_tier: str
    priority: int
    status: str
    last_checked_at: datetime | None
    created_at: datetime | None


class CreditSnapshot(BaseModel):
    """Formatted credit info for LLM agent context injection."""

    api_accounts: list[dict]
    oauth_accounts: list[dict]
    free_accounts: list[dict]
    total_api_balance: float
    daily_budget_total: float
    daily_budget_spent: float
    daily_budget_remaining: float
