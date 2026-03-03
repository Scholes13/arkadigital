from shared.config import Settings


def test_settings_loads_defaults():
    settings = Settings(
        DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
        REDIS_URL="redis://localhost:6379/0",
        CREDENTIAL_ENCRYPTION_KEY="test-key-32-chars-long-enough!!",
    )
    assert settings.DATABASE_URL.startswith("postgresql")
    assert settings.REDIS_URL.startswith("redis")
