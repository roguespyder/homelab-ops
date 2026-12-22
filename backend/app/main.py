from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import router as api_v1_router
from app.core.config import Settings, get_settings
from app.discovery.execution import DiscoveryScope, IPNetwork
from app.discovery.models import DiscoveryMode
from app.discovery.providers.demo import DemoProvider
from app.discovery.providers.interfaces import Interfaces
from app.discovery.providers.kube_auth import connections
from app.discovery.providers.kubernetes import Kubernetes
from app.discovery.providers.management import Management
from app.discovery.providers.neighbors import Neighbors
from app.discovery.providers.reverse_dns import Resolver
from app.discovery.providers.routes import Routes
from app.discovery.registry import DiscoveryProviderRegistry
from app.discovery.service import DiscoveryService, Policy
from app.intelligence.configuration import ConfigurationError, ProviderConfiguration
from app.intelligence.conversation import Conversations
from app.intelligence.tools import Actions
from app.inventory.catalog import Catalog
from app.inventory.names import load_names
from app.inventory.vendors import allocations
from app.monitoring import Monitor
from app.network_discovery import NetworkDiscovery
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
            (
                settings.interfaces_enabled,
                lambda: Interfaces(local_host=settings.local_host_enabled),
            ),
            (settings.routes_enabled, Routes),
            (
                settings.neighbors_enabled,
                lambda: Neighbors(Resolver(settings) if settings.reverse_dns_networks else None),
            ),
        ]:
            if enabled:
                passive = factory()
                registry.register(passive)
                policy = Policy(enabled=True, scope=scope)
                if isinstance(passive, Neighbors) and passive.resolver:
                    policy.scope = DiscoveryScope(
                        active_discovery_enabled=True,
                        authorized_networks=settings.reverse_dns_networks,
                        excluded_networks=settings.passive_excluded_networks,
                    )
                    policy.max_concurrency = settings.reverse_dns_concurrency
                policies[(passive.metadata.provider_id, passive.provider_instance_id)] = policy
    return DiscoveryService(
        registry,
        SQLiteStore(path, demo=settings.demo_enabled),
        policies,
        slots=settings.provider_slots,
    )


def active_network_policy(
    service: DiscoveryService,
) -> tuple[tuple[IPNetwork, ...], tuple[IPNetwork, ...]]:
    """Collect only effective scopes from enabled active discovery providers."""
    authorized = []
    excluded = []
    for provider in service.registry.list_providers():
        if DiscoveryMode.ACTIVE not in provider.metadata.discovery_modes:
            continue
        try:
            policy = service.policy((provider.metadata.provider_id, provider.provider_instance_id))
        except PermissionError:
            continue
        if not policy.scope.active_discovery_enabled:
            continue
        authorized.extend(policy.scope.authorized_networks)
        excluded.extend(policy.scope.excluded_networks)
    return tuple(authorized), tuple(excluded)


def create_app(
    settings: Settings | None = None, service_factory: Callable[[], DiscoveryService] | None = None
) -> FastAPI:
    """Build one application with shared process-local services and a single discovery store."""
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
        authorized_networks, excluded_networks = active_network_policy(service)
        network_discovery = application.state.network_discovery = NetworkDiscovery(
            service.store,
            settings.demo_enabled,
            authorized_networks,
            excluded_networks,
        )
        # The Assistant borrows these sources. It starts no pollers and
        # leaves database shutdown to the discovery service that owns it.
        application.state.provider_configuration = ProviderConfiguration(application.state)
        application.state.names = load_names(settings)
        application.state.vendors = allocations(settings)
        application.state.catalog = Catalog(application.state.names, application.state.vendors)
        application.state.conversations = Conversations(application.state)
        actions = application.state.actions = Actions(application.state)
        try:
            await application.state.provider_configuration.load()
            await actions.recover()
            await network_discovery.load()
            await network_discovery.start()
            await service.start(scheduled=settings.scheduling_enabled)
            yield
        finally:
            await actions.close()
            await network_discovery.close()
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

    @application.exception_handler(ConfigurationError)
    async def provider_configuration_error(request, exc):
        return JSONResponse(
            {"detail": str(exc)}, status_code=exc.status_code, headers={"Cache-Control": "no-store"}
        )

    @application.exception_handler(Exception)
    async def internal(request, exc):
        return JSONResponse({"detail": "Internal failure"}, status_code=500)

    application.include_router(api_v1_router)

    @application.get("/")
    async def root():
        return {"application": settings.app_name, "version": settings.app_version}

    return application


app = create_app()
