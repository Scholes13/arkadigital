from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.src.models.account import Account
from apps.api.src.schemas.account import AccountCreate, AccountResponse, AccountUpdate
from shared.config import settings
from shared.db.session import get_db
from shared.encryption import encrypt_credentials

router = APIRouter()


@router.post("", response_model=AccountResponse, status_code=201)
async def create_account(
    payload: AccountCreate,
    db: AsyncSession = Depends(get_db),
):
    account = Account(
        platform=payload.platform.value,
        username=payload.username,
        credentials_encrypted=encrypt_credentials(
            payload.credentials, settings.CREDENTIAL_ENCRYPTION_KEY
        ),
        niche_id=payload.niche_id,
        status=payload.status,
    )
    db.add(account)
    await db.commit()
    await db.refresh(account)
    return account


@router.get("", response_model=list[AccountResponse])
async def list_accounts(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Account))
    return result.scalars().all()


@router.get("/{account_id}", response_model=AccountResponse)
async def get_account(
    account_id: int,
    db: AsyncSession = Depends(get_db),
):
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return account


@router.patch("/{account_id}", response_model=AccountResponse)
async def update_account(
    account_id: int,
    payload: AccountUpdate,
    db: AsyncSession = Depends(get_db),
):
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    update_data = payload.model_dump(exclude_unset=True)
    if "credentials" in update_data:
        update_data["credentials_encrypted"] = encrypt_credentials(
            update_data.pop("credentials"), settings.CREDENTIAL_ENCRYPTION_KEY
        )
    if "platform" in update_data and update_data["platform"] is not None:
        update_data["platform"] = update_data["platform"].value

    for field, value in update_data.items():
        setattr(account, field, value)

    await db.commit()
    await db.refresh(account)
    return account


@router.delete("/{account_id}", status_code=204)
async def delete_account(
    account_id: int,
    db: AsyncSession = Depends(get_db),
):
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    await db.delete(account)
    await db.commit()
