from fastapi import APIRouter

from app.api.v1.compute import router as compute_router
from app.api.v1.health import router as health_router
from app.api.v1.network import router as network_router
from app.api.v1.operations import router as operations_router
from app.api.v1.telemetry import router as telemetry_router

router = APIRouter(prefix="/api/v1")

router.include_router(health_router)
router.include_router(operations_router)
router.include_router(network_router)
router.include_router(compute_router)
router.include_router(telemetry_router)
