from datetime import UTC, datetime

from fastapi import APIRouter, Request

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(request: Request):
    settings = request.app.state.settings

    return {
        "status": "healthy",
        "simulated": settings.demo_enabled,
        "service": settings.service_name,
        "version": settings.app_version,
        "timestamp": datetime.now(UTC).isoformat(),
    }
