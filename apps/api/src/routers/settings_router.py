from fastapi import APIRouter
from shared.config import Settings

router = APIRouter()


@router.get("")
async def get_settings():
    """Return non-sensitive application settings."""
    settings = Settings()
    return {
        "version": "0.1.0",
        "features": {
            "video_generation": True,
            "analytics": True,
            "multi_platform": True,
        },
        "openai_api_key": bool(settings.OPENAI_API_KEY),
        "anthropic_api_key": bool(settings.ANTHROPIC_API_KEY),
        "gemini_api_key": bool(settings.GEMINI_API_KEY),
        "antigravity_client_id": bool(settings.ANTIGRAVITY_CLIENT_ID),
        "antigravity_client_secret": bool(settings.ANTIGRAVITY_CLIENT_SECRET),
        "codex_client_id": bool(settings.CODEX_CLIENT_ID),
        "credential_encryption_key": bool(settings.CREDENTIAL_ENCRYPTION_KEY),
        "minio_endpoint": settings.MINIO_ENDPOINT,
        "minio_bucket": settings.MINIO_BUCKET,
    }


@router.get("/cron-jobs")
async def get_cron_jobs():
    """Return Celery beat schedule (read-only)."""
    return [
        {"name": "heartbeat-30min", "schedule": "*/30 * * * *", "task_type": "heartbeat", "description": "Health check cycle", "status": "active"},
        {"name": "trend-analysis-1h", "schedule": "0 * * * *", "task_type": "analyze", "description": "Analyze trending topics", "status": "active"},
        {"name": "performance-scrape-6h", "schedule": "0 */6 * * *", "task_type": "analyze", "description": "Scrape post performance metrics", "status": "active"},
        {"name": "credit-check-1h", "schedule": "30 * * * *", "task_type": "analyze", "description": "Check video gen credit balances", "status": "active"},
        {"name": "prune-old-metrics-daily", "schedule": "0 3 * * *", "task_type": "analyze", "description": "Remove metrics older than 30 days", "status": "active"},
    ]
