from shared.config import Settings


def test_settings_loads_defaults():
    settings = Settings(
        DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
        REDIS_URL="redis://localhost:6379/0",
        CREDENTIAL_ENCRYPTION_KEY="test-key-32-chars-long-enough!!",
    )
    assert settings.DATABASE_URL.startswith("postgresql")
    assert settings.REDIS_URL.startswith("redis")


def test_settings_antigravity_quota_defaults():
    settings = Settings(
        DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
        REDIS_URL="redis://localhost:6379/0",
    )
    assert settings.ANTIGRAVITY_QUOTA_THRESHOLD == 0.20
    assert settings.ANTIGRAVITY_QUOTA_WINDOW == 3600
    assert settings.ANTIGRAVITY_DAILY_CALL_LIMIT == 500
    assert settings.ANTIGRAVITY_COOLDOWN_SECONDS == 300


def test_settings_antigravity_quota_custom():
    settings = Settings(
        DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
        REDIS_URL="redis://localhost:6379/0",
        ANTIGRAVITY_QUOTA_THRESHOLD=0.30,
        ANTIGRAVITY_DAILY_CALL_LIMIT=100,
    )
    assert settings.ANTIGRAVITY_QUOTA_THRESHOLD == 0.30
    assert settings.ANTIGRAVITY_DAILY_CALL_LIMIT == 100
