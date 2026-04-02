from pydantic_settings import BaseSettings
from pydantic import ConfigDict


class Settings(BaseSettings):
    model_config = ConfigDict(env_file=".env", extra="ignore")

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://arka:arka@localhost:5432/arka"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # MinIO
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin"
    MINIO_BUCKET: str = "arka-media"

    # 9Router - unified LLM routing
    NINEROUTER_URL: str = "http://ninerouter:20128/v1"
    NINEROUTER_API_KEY: str = ""

    # LLM
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    GEMINI_API_KEY: str = ""

    # OAuth LLM Providers (free access)
    ANTIGRAVITY_CLIENT_ID: str = ""
    ANTIGRAVITY_CLIENT_SECRET: str = ""
    CODEX_CLIENT_ID: str = "app_EMoamEEZ73f0CkXaXp7hrann"

    # Antigravity quota protection (ToS compliance)
    ANTIGRAVITY_QUOTA_THRESHOLD: float = 0.20  # auto-switch when remaining ≤ 20%
    ANTIGRAVITY_QUOTA_WINDOW: int = 3600  # rolling window in seconds
    ANTIGRAVITY_DAILY_CALL_LIMIT: int = 500  # max daily calls across all models
    ANTIGRAVITY_COOLDOWN_SECONDS: int = 300  # cooldown after quota breach

    # Video Gen Aggregators
    FAL_API_KEY: str = ""
    PIAPI_API_KEY: str = ""
    WAVESPEED_API_KEY: str = ""

    # Security
    CREDENTIAL_ENCRYPTION_KEY: str = ""

    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_JSON: bool = True
    LOG_FILE: str = ""


settings = Settings()
