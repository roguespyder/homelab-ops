from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import router as api_v1_router
from app.core.config import Settings, get_settings
from app.discovery.execution import DiscoveryScope
from app.discovery.providers.demo import DemoProvider
from app.discovery.providers.interfaces import Interfaces
from app.discovery.providers.kube_auth import connections
from app.discovery.providers.kubernetes import Kubernetes
from app.discovery.providers.management import Management
from app.discovery.providers.neighbors import Neighbors
from app.discovery.providers.routes import Routes
from app.discovery.registry import DiscoveryProviderRegistry
from app.discovery.service import DiscoveryService, Policy
from app.inventory.names import load_names
from app.inventory.vendors import allocations
from app.monitoring import Monitor
from app.persistence.sqlite import SQLiteStore
from app.telemetry.client import sources
from app.telemetry.metrics import Cache


def configured_service(settings: Settings) -> DiscoveryService:
    registry = DiscoveryProviderRegistry()
    policies = {}
    path = settings.database_path
    if settings.demo_enabled:
        provider = DemoProvider()
        registry.register(provider)
        policies[(provider.metadata.provider_id, provider.provider_instance_id)] = Policy(
            enabled=True
        )
        path = settings.demo_database_path
        if path and settings.database_path and path.resolve() == settings.database_path.resolve():
            raise ValueError("Use separate demonstration storage")
    else:
        for config in connections(settings.kubernetes_file):
            registry.register(Kubernetes(config))
            policies[("kubernetes", config.id)] = Policy(enabled=True)
        scope = DiscoveryScope(excluded_networks=settings.passive_excluded_networks)
        for enabled, factory in [
            (settings.interfaces_enabled, Interfaces),
            (settings.routes_enabled, Routes),
            (settings.neighbors_enabled, Neighbors),
        ]:
            if enabled:
                passive = factory()
                registry.register(passive)
                policies[(passive.metadata.provider_id, passive.provider_instance_id)] = Policy(
                    enabled=True, scope=scope
                )
    return DiscoveryService(
        registry,
        SQLiteStore(path, demo=settings.demo_enabled),
        policies,
        slots=settings.provider_slots,
    )


def create_app(
    settings: Settings | None = None, service_factory: Callable[[], DiscoveryService] | None = None
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        yellow, orange, red = settings.utilization_thresholds
        if not 0 < yellow < orange < red <= 100:
            raise ValueError("Invalid utilization thresholds")
        application.state.monitor = Monitor(settings)
        application.state.management = Management(settings)
        application.state.telemetry = sources(settings)
        application.state.telemetry_cache = Cache()
        service = service_factory() if service_factory else configured_service(settings)
        application.state.discovery = service
        application.state.names = load_names(settings)
        application.state.vendors = allocations(settings)
        try:
            await service.start(scheduled=settings.scheduling_enabled)
            yield
        finally:
            await service.close()

    application = FastAPI(
        title=settings.app_name,
        description=settings.app_description,
        version=settings.app_version,
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET"],
        allow_headers=["*"],
    )
    application.state.settings = settings
    application.state.api_token = settings.api_token

    @application.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "Invalid request"}, status_code=422)

    @application.exception_handler(Exception)
    async def internal(request, exc):
        return JSONResponse({"detail": "Internal failure"}, status_code=500)

    application.include_router(api_v1_router)

    @application.get("/")
    async def root():
        return {"application": settings.app_name, "version": settings.app_version}

    return application


app = create_app()
