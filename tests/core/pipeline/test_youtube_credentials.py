import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from shared.db.base import Base
from shared.encryption import encrypt_credentials


@pytest.mark.asyncio
async def test_load_youtube_credentials_decrypts_account_payload(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.account import Account
    from core.pipeline.youtube_credentials import load_youtube_credentials

    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    key = "test-key-32-chars-long-enough!!"
    payload = {
        "token": "access-token",
        "refresh_token": "refresh-token",
        "token_uri": "https://oauth2.googleapis.com/token",
        "client_id": "client-id",
        "client_secret": "client-secret",
        "scopes": ["https://www.googleapis.com/auth/youtube.upload"],
    }

    async with session_factory() as session:
        account = Account(
            platform="youtube",
            username="@arka",
            credentials_encrypted=encrypt_credentials(json.dumps(payload), key),
            status="active",
        )
        session.add(account)
        await session.commit()
        await session.refresh(account)
        account_id = account.id

        monkeypatch.setattr("shared.config.settings.CREDENTIAL_ENCRYPTION_KEY", key)
        credentials = await load_youtube_credentials(session, account_id)

        assert credentials.token == "access-token"
        assert credentials.refresh_token == "refresh-token"

    await engine.dispose()


@pytest.mark.asyncio
async def test_load_youtube_credentials_refreshes_and_persists(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.account import Account
    from core.pipeline.youtube_credentials import load_youtube_credentials
    from shared.encryption import decrypt_credentials

    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    key = "test-key-32-chars-long-enough!!"
    payload = {
        "token": "stale-token",
        "refresh_token": "refresh-token",
        "token_uri": "https://oauth2.googleapis.com/token",
        "client_id": "client-id",
        "client_secret": "client-secret",
        "scopes": ["https://www.googleapis.com/auth/youtube.upload"],
        "expiry": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
    }

    async with session_factory() as session:
        account = Account(
            platform="youtube",
            username="@arka",
            credentials_encrypted=encrypt_credentials(json.dumps(payload), key),
            status="active",
        )
        session.add(account)
        await session.commit()
        await session.refresh(account)
        account_id = account.id

        monkeypatch.setattr("shared.config.settings.CREDENTIAL_ENCRYPTION_KEY", key)

        def fake_refresh(self, request):
            self.token = "fresh-token"
            self.expiry = datetime.now(timezone.utc) + timedelta(hours=1)

        monkeypatch.setattr(
            "google.oauth2.credentials.Credentials.refresh",
            fake_refresh,
        )

        credentials = await load_youtube_credentials(session, account_id)
        await session.refresh(account)

        decrypted = decrypt_credentials(account.credentials_encrypted, key)
        persisted = json.loads(decrypted)

        assert credentials.token == "fresh-token"
        assert persisted["token"] == "fresh-token"

    await engine.dispose()
