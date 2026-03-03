from pydantic_settings import BaseSettings
from pydantic import ConfigDict


class Settings(BaseSettings):
    model_config = ConfigDict(env_file=".env")

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://arka:arka@localhost:5432/arka"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # MinIO
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin"
    MINIO_BUCKET: str = "arka-media"

    # LLM
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    GEMINI_API_KEY: str = ""

    # Video Gen Aggregators
    FAL_API_KEY: str = ""
    PIAPI_API_KEY: str = ""
    WAVESPEED_API_KEY: str = ""

    # Security
    CREDENTIAL_ENCRYPTION_KEY: str = ""


settings = Settings()
