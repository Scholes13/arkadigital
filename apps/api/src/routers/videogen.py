from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.src.models.videogen_account import VideoGenAccount
from apps.api.src.schemas.videogen import (
    VideoGenAccountCreate,
    VideoGenAccountResponse,
    VideoGenAccountUpdate,
)
from shared.config import settings
from shared.db.session import get_db
from shared.encryption import encrypt_credentials

router = APIRouter()


@router.post("/accounts", response_model=VideoGenAccountResponse, status_code=201)
async def create_videogen_account(
    payload: VideoGenAccountCreate,
    db: AsyncSession = Depends(get_db),
):
    account = VideoGenAccount(
        provider=payload.provider.value,
        aggregator=payload.aggregator,
        access_layer=payload.access_layer.value,
        account_type=payload.account_type.value,
        account_name=payload.account_name,
        credentials_encrypted=encrypt_credentials(
            payload.credentials, settings.CREDENTIAL_ENCRYPTION_KEY
        ),
        models_available=payload.models_available,
        quality_tier=payload.quality_tier.value,
        daily_limit=payload.daily_limit,
        monthly_limit=payload.monthly_limit,
        subscription_plan=payload.subscription_plan,
        priority=payload.priority,
    )
    db.add(account)
    await db.commit()
    await db.refresh(account)
    return account


@router.get("/accounts", response_model=list[VideoGenAccountResponse])
async def list_videogen_accounts(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(VideoGenAccount))
    return result.scalars().all()


@router.get("/accounts/{account_id}", response_model=VideoGenAccountResponse)
async def get_videogen_account(
    account_id: int,
    db: AsyncSession = Depends(get_db),
):
    account = await db.get(VideoGenAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="VideoGen account not found")
    return account


@router.patch("/accounts/{account_id}", response_model=VideoGenAccountResponse)
async def update_videogen_account(
    account_id: int,
    payload: VideoGenAccountUpdate,
    db: AsyncSession = Depends(get_db),
):
    account = await db.get(VideoGenAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="VideoGen account not found")

    update_data = payload.model_dump(exclude_unset=True)
    if "credentials" in update_data:
        update_data["credentials_encrypted"] = encrypt_credentials(
            update_data.pop("credentials"), settings.CREDENTIAL_ENCRYPTION_KEY
        )
    if "quality_tier" in update_data and update_data["quality_tier"] is not None:
        update_data["quality_tier"] = update_data["quality_tier"].value

    for field, value in update_data.items():
        setattr(account, field, value)

    await db.commit()
    await db.refresh(account)
    return account


@router.delete("/accounts/{account_id}", status_code=204)
async def delete_videogen_account(
    account_id: int,
    db: AsyncSession = Depends(get_db),
):
    account = await db.get(VideoGenAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="VideoGen account not found")
    await db.delete(account)
    await db.commit()


@router.get("/accounts/{account_id}/credits")
async def get_videogen_credits(
    account_id: int,
    db: AsyncSession = Depends(get_db),
):
    account = await db.get(VideoGenAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="VideoGen account not found")
    return {
        "account_id": account.id,
        "credit_balance": account.credit_balance,
        "credit_unit": account.credit_unit,
        "daily_limit": account.daily_limit,
        "daily_used": account.daily_used,
        "monthly_limit": account.monthly_limit,
        "monthly_used": account.monthly_used,
    }
