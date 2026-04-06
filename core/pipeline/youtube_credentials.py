from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.src.models.account import Account
from shared.config import settings
from shared.encryption import decrypt_credentials, encrypt_credentials

YOUTUBE_UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube.upload"
YOUTUBE_READONLY_SCOPE = "https://www.googleapis.com/auth/youtube.readonly"


def _payload_to_credentials(payload: dict[str, Any]) -> Credentials:
    scopes = payload.get("scopes") or [YOUTUBE_UPLOAD_SCOPE]
    expiry_raw = payload.get("expiry")
    expiry = None
    if expiry_raw:
        expiry = datetime.fromisoformat(expiry_raw.replace("Z", "+00:00"))
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        expiry = expiry.astimezone(timezone.utc).replace(tzinfo=None)

    return Credentials(
        token=payload.get("token"),
        refresh_token=payload.get("refresh_token"),
        token_uri=payload.get("token_uri"),
        client_id=payload.get("client_id"),
        client_secret=payload.get("client_secret"),
        scopes=scopes,
        expiry=expiry,
    )


def _credentials_to_payload(credentials: Credentials) -> dict[str, Any]:
    payload = {
        "token": credentials.token,
        "refresh_token": credentials.refresh_token,
        "token_uri": credentials.token_uri,
        "client_id": credentials.client_id,
        "client_secret": credentials.client_secret,
        "scopes": list(credentials.scopes or [YOUTUBE_UPLOAD_SCOPE]),
    }
    if credentials.expiry:
        expiry = credentials.expiry
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        payload["expiry"] = expiry.astimezone(timezone.utc).isoformat()
    return payload


async def load_youtube_credentials(db: AsyncSession, account_id: int) -> Credentials:
    account = await db.get(Account, account_id)
    if account is None:
        raise ValueError(f"YouTube account {account_id} not found")
    if account.platform != "youtube":
        raise ValueError(f"Account {account_id} is not a YouTube account")
    if not settings.CREDENTIAL_ENCRYPTION_KEY:
        raise ValueError("CREDENTIAL_ENCRYPTION_KEY is required to load YouTube credentials")

    decrypted = decrypt_credentials(
        account.credentials_encrypted,
        settings.CREDENTIAL_ENCRYPTION_KEY,
    )
    payload = json.loads(decrypted)
    credentials = _payload_to_credentials(payload)

    if credentials.expired and credentials.refresh_token:
        try:
            await asyncio.to_thread(credentials.refresh, Request())
            refreshed_payload = _credentials_to_payload(credentials)
            account.credentials_encrypted = encrypt_credentials(
                json.dumps(refreshed_payload),
                settings.CREDENTIAL_ENCRYPTION_KEY,
            )
            await db.commit()
            await db.refresh(account)
        except Exception as exc:
            raise RuntimeError(f"YouTube OAuth refresh failed for account {account_id}: {exc}") from exc

    return credentials
