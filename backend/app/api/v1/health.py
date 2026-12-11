from datetime import UTC, datetime

from fastapi import APIRouter

from app.core.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
async def health():
    settings = get_settings()

    return {
        "status": "healthy",
        "service": settings.service_name,
        "version": settings.app_version,
        "timestamp": datetime.now(UTC).isoformat(),
    }
