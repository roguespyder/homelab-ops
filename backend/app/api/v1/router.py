"""Mount versioned routes. Each protected router declares its own authorization dependency."""

from fastapi import APIRouter

from app.api.v1.compute import router as compute_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.health import router as health_router
from app.api.v1.intelligence import router as intelligence_router
from app.api.v1.network import router as network_router
from app.api.v1.network_discovery import router as network_discovery_router
from app.api.v1.operations import router as operations_router
from app.api.v1.telemetry import router as telemetry_router

router = APIRouter(prefix="/api/v1")

router.include_router(health_router)
router.include_router(dashboard_router)
router.include_router(operations_router)
router.include_router(network_router)
router.include_router(network_discovery_router)
router.include_router(compute_router)
router.include_router(telemetry_router)
router.include_router(intelligence_router)
