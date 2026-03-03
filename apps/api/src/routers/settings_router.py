from fastapi import APIRouter

router = APIRouter()


@router.get("")
async def get_settings():
    """Return non-sensitive application settings."""
    return {
        "version": "0.1.0",
        "features": {
            "video_generation": True,
            "analytics": True,
            "multi_platform": True,
        },
    }
