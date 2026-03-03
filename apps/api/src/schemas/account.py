from datetime import datetime

from pydantic import BaseModel, ConfigDict

from .enums import Platform


class AccountCreate(BaseModel):
    platform: Platform
    username: str
    credentials: str  # plaintext, will be encrypted on save
    niche_id: int | None = None
    status: str = "active"


class AccountUpdate(BaseModel):
    platform: Platform | None = None
    username: str | None = None
    credentials: str | None = None
    niche_id: int | None = None
    status: str | None = None


class AccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    platform: str
    username: str
    # NOTE: credentials are NEVER returned
    niche_id: int | None
    status: str
    created_at: datetime | None
    updated_at: datetime | None
