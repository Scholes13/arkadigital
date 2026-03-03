from datetime import datetime

from pydantic import BaseModel, ConfigDict

from .enums import AccessLayer, AccountType, QualityTier, VideoGenProvider


class VideoGenAccountCreate(BaseModel):
    provider: VideoGenProvider
    aggregator: str | None = None
    access_layer: AccessLayer
    account_type: AccountType
    account_name: str
    credentials: str  # plaintext, will be encrypted on save
    models_available: list[str] = []
    quality_tier: QualityTier = QualityTier.STANDARD
    daily_limit: float | None = None
    monthly_limit: float | None = None
    subscription_plan: str | None = None
    priority: int = 10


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
    provider: str
    aggregator: str | None
    access_layer: str
    account_type: str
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
