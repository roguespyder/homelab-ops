import secrets
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from app import monitoring
from app.discovery.execution import (
    DiscoveryErrorCode,
    DiscoveryResult,
    DiscoveryRunStatus,
    ReconciliationCounts,
)
from app.discovery.models import DiscoveryCapability, DiscoveryMode, ProviderHealthStatus
from app.discovery.providers.demo import DemoProvider
from app.discovery.providers.interfaces import Interfaces
from app.discovery.providers.kubernetes import Kubernetes
from app.discovery.providers.neighbors import Neighbors
from app.discovery.providers.routes import Routes
from app.discovery.service import Busy, DiscoveryService, Key
from app.domain.assets import AssetIdentifier, AssetStatus, AssetType
from app.inventory.addresses import Claim, Interface
from app.inventory.catalog import reported, search_term
from app.inventory.display_names import DisplayName, save_display_name
from app.inventory.network import project
from app.inventory.resources import health_counts
from app.ordering import order
from app.persistence.contracts import Sort


class Error(BaseModel):
    detail: str


def authorize(
    request: Request,
    auth: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))],
):
    token = request.app.state.api_token
    if not token or not token.get_secret_value().strip():
        raise HTTPException(403, "Operations disabled")
    if not auth or not secrets.compare_digest(
        auth.credentials.encode(), token.get_secret_value().encode()
    ):
        raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})


router = APIRouter(
    dependencies=[Depends(authorize)],
    responses={
        code: {"model": Error, "description": message}
        for code, message in {
            401: "Authentication required",
            403: "Operations or provider disabled",
            404: "Unknown resource",
            409: "Conflicting job state",
            422: "Invalid request",
            500: "Internal failure",
            503: "Storage unavailable",
        }.items()
    },
)


async def discovery(request: Request) -> DiscoveryService:
    return request.app.state.discovery


Service = Annotated[DiscoveryService, Depends(discovery)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=1_000_000)]
Identity = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^\S(?:.*\S)?$")]


class View(BaseModel):
    model_config = ConfigDict(from_attributes=True)


type IdentityState = Literal["verified", "ambiguous", "provisional"]


class AssetView(View):
    id: UUID
    name: str
    asset_type: AssetType
    status: AssetStatus
    first_seen: datetime
    last_seen: datetime
    manufacturer: str | None
    model: str | None
    operating_system: str | None
    display_name: str
    discovered_name: str
    alias: str | None
    revision: int
    editable: bool
    local_host: bool
    identity: IdentityState
    network_key: str | None
    addresses: list[str]
    address_count: int
    address_context: str | None
    possible_match: bool
    hardware: str | None
    vendor: str | None

    @classmethod
    def of(cls, entry, **extra):
        fields = {k: getattr(entry.asset, k) for k in cls.model_fields if hasattr(entry.asset, k)}
        return cls(**fields, **entry.preview, **extra)


class Association(BaseModel):
    key: str
    scope: str
    alias: str | None
    confirmed_address: str | None
    binding_source: str | None
    possible: list[UUID]
    claims: list[Claim]


class AssetDetail(AssetView):
    kubernetes: bool
    interfaces: list[Interface]
    unassociated: list[AssetIdentifier]
    associations: list[Association]
    held_alias: str | None
    alias_conflict: bool


class InventoryItem(AssetView):
    health: str | None = None


class AssetPage(BaseModel):
    items: list[InventoryItem]
    total: int


class ObservationView(View):
    reported_addresses: list[AssetIdentifier] = []
    provider_name: str | None = None
    id: UUID
    provider_id: str
    provider_instance_id: str
    discovery_run_id: UUID | None
    asset_id: UUID | None
    observed_at: datetime
    confidence: float | None
    status: AssetStatus
    identifiers: list[AssetIdentifier]


class Summary(BaseModel):
    kubernetes: dict[str, dict[str, int]] | None
    discovered: int
    total: int
    by_type: dict[AssetType, int]
    registered: int
    enabled: int
    by_status: dict[AssetStatus, int]
    network_devices: int = 0
    network_reachable: int = 0
    network_new: int = 0
    network_last_scan: datetime | None = None


class ProviderView(BaseModel):
    description: str | None
    provider_id: str
    provider_instance_id: str
    name: str
    version: str
    capabilities: list[DiscoveryCapability]
    discovery_modes: list[DiscoveryMode]
    agentless: bool
    enabled: bool


class Health(BaseModel):
    status: ProviderHealthStatus
    checked_at: datetime | None = None
    latency_ms: float | None = None


class RunView(View):
    provider_name: str | None = None
    discovery_run_id: UUID
    provider_id: str
    provider_instance_id: str
    started_at: datetime
    completed_at: datetime
    status: DiscoveryRunStatus
    reconciliation: ReconciliationCounts | None = None
    observation_count: int
    error_count: int


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_id: Identity
    provider_instance_id: Identity


class BatchRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selection: Literal["all_eligible"] = "all_eligible"


class IntegrationCheckInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=180)


class IntegrationView(BaseModel):
    id: str
    category: Literal["discovery", "telemetry", "application", "network"]
    name: str
    source: Literal["demo", "deployment"]
    configured: bool
    enabled: bool
    health: str
    diagnostic: str | None = None
    scope: list[str] = []
    last_execution: datetime | None = None
    history: list[RunView] = []


def integration_source(request: Request) -> str:
    return "demo" if request.app.state.settings.demo_enabled else "deployment"


@router.get("/integrations")
async def integrations(request: Request, service: Service) -> list[IntegrationView]:
    """Summarize configured integrations without returning endpoints or credentials."""
    source = integration_source(request)
    result = []
    runs = await read(service, lambda repo: list(repo.run_summaries(None)))
    recent: dict[Key, list[RunView]] = {}
    summaries = sorted(
        (RunView.model_validate(row) for row in runs),
        key=lambda run: run.completed_at,
        reverse=True,
    )
    for run in summaries:
        key = run.provider_id, run.provider_instance_id
        recent.setdefault(key, []).append(run)
    for provider in service.registry.list_providers():
        key = provider.metadata.provider_id, provider.provider_instance_id
        policy = service._policies.get(key)
        active = any(mode == DiscoveryMode.ACTIVE for mode in provider.metadata.discovery_modes)
        scopes = []
        if policy:
            scopes.extend("authorized " + str(n) for n in policy.scope.authorized_networks[:32])
            scopes.extend("excluded " + str(n) for n in policy.scope.excluded_networks[:32])
            if not active and not policy.scope.authorized_networks:
                scopes.append("provider-defined passive scope")
        last = recent.get(key, [])
        result.append(
            IntegrationView(
                id=f"discovery:{key[0]}:{key[1]}",
                category="discovery",
                name=provider.metadata.name,
                source=source,
                configured=policy is not None,
                enabled=service.enabled(key),
                health="unknown",
                scope=scopes,
                last_execution=last[0].completed_at if last else None,
                history=last[:10],
            )
        )
    configured_sources = request.app.state.telemetry
    for client in configured_sources.values():
        sample = request.app.state.telemetry_cache.status.get(client.config.id)
        result.append(
            IntegrationView(
                id=f"telemetry:{client.config.id}",
                category="telemetry",
                name=client.config.name,
                source=source,
                configured=True,
                enabled=True,
                health=("healthy" if sample[1] else "unavailable") if sample else "unchecked",
                last_execution=sample[0] if sample else None,
                scope=[client.config.kind],
            )
        )
    for alias in sorted(request.app.state.monitor.latest):
        sample = request.app.state.monitor.latest[alias]
        result.append(
            IntegrationView(
                id=f"application:{alias}",
                category="application",
                name=alias,
                source=source,
                configured=True,
                enabled=True,
                health="healthy" if sample.available else "unavailable",
                last_execution=sample.checked_at,
            )
        )
    for alias, device in request.app.state.management.devices.items():
        state = request.app.state.management.latest.get(alias, {}).get("state", "unchecked")
        result.append(
            IntegrationView(
                id=f"network:{alias}",
                category="network",
                name=alias,
                source=source,
                configured=True,
                enabled=device.adapter not in ("pfsense", "omada"),
                health=state,
                last_execution=request.app.state.management.latest.get(alias, {}).get(
                    "observed_at"
                ),
                diagnostic="Adapter is not implemented."
                if device.adapter in ("pfsense", "omada")
                else None,
            )
        )
    return result


@router.post("/integrations/check")
async def check_integration(request: Request, body: IntegrationCheckInput):
    """Run one explicit bounded check against a deployment-configured target."""
    if request.query_params or request.headers.get("content-length", "0") == "0":
        raise HTTPException(422, "Integration target is required")
    kind, _, target = body.id.partition(":")
    if not target or request.app.state.settings.demo_enabled:
        raise HTTPException(403, "Integration check is unavailable")
    if kind == "discovery":
        provider_id, separator, instance = target.partition(":")
        if not separator:
            raise HTTPException(404, "Unknown integration")
        key = provider_id, instance
        try:
            describe(request.app.state.discovery, key)
        except HTTPException:
            raise HTTPException(404, "Unknown integration") from None
        status, report = await request.app.state.discovery.health_details(key)
        return {
            "state": status.value,
            "checked_at": report.checked_at if report else None,
            "diagnostic": None,
        }
    if kind == "telemetry":
        client = request.app.state.telemetry.get(target)
        if not client:
            raise HTTPException(404, "Unknown integration")
        report = await client.status()
        request.app.state.telemetry_cache.status[target] = (datetime.now(UTC), report["connected"])
        return {
            "state": "healthy" if report["connected"] else "unavailable",
            "checked_at": datetime.now(UTC),
            "diagnostic": None,
        }
    if kind == "application":
        manager = request.app.state.monitor
        if target not in manager.latest:
            raise HTTPException(404, "Unknown integration")
        try:
            report = await manager.check(target)
        except monitoring.Busy:
            raise HTTPException(409, "Integration check is busy") from None
        return {
            "state": "healthy" if report.available else "unavailable",
            "checked_at": report.checked_at,
            "diagnostic": report.error,
        }
    if kind == "network":
        manager = request.app.state.management
        device = manager.devices.get(target)
        if not device:
            raise HTTPException(404, "Unknown integration")
        if device.adapter in ("pfsense", "omada"):
            raise HTTPException(409, "Adapter is not implemented")
        try:
            report = await manager.refresh(target)
        except RuntimeError:
            raise HTTPException(409, "Integration check is busy") from None
        return {
            "state": report["state"],
            "checked_at": report.get("observed_at"),
            "diagnostic": None if report["state"] == "observed" else "Integration unavailable.",
        }
    raise HTTPException(404, "Unknown integration")


@router.post("/discovery/runs/batch", status_code=202)
async def submit_batch(service: Service, body: BatchRunRequest, request: Request):
    if request.query_params:
        raise HTTPException(422, "Invalid request")
    keys = [
        (p.metadata.provider_id, p.provider_instance_id)
        for p in service.registry.list_providers()
        if DiscoveryMode.ACTIVE not in p.metadata.discovery_modes
        and service.enabled((p.metadata.provider_id, p.provider_instance_id))
    ]
    if not keys:
        raise HTTPException(409, "No eligible providers")
    try:
        policies = {key: service.policy(key) for key in keys}
        runs = service.request_batch(policies)
    except Busy:
        raise HTTPException(409, "An eligible provider is busy") from None
    except KeyError, PermissionError:
        raise HTTPException(403, "Provider policy changed") from None
    return {"runs": [State(discovery_run_id=run, status="requested") for run in runs]}


class Problem(View):
    code: DiscoveryErrorCode
    retryable: bool
    occurred_at: datetime


class RunDetail(RunView):
    errors: list[Problem]
    observation_ids: list[UUID]


class State(BaseModel):
    discovery_run_id: UUID
    status: (
        DiscoveryRunStatus
        | Literal["requested", "running", "saving", "storage_failed", "cancelling"]
    )


async def read(service: DiscoveryService, operation):
    try:
        result = await service.store.transact(operation)
    except Exception:
        raise HTTPException(503, "Storage unavailable") from None
    if result is None:
        raise HTTPException(404, "Unknown resource")
    return result


@router.get("/inventory/assets", response_model_exclude_unset=True)
async def assets(
    request: Request,
    service: Service,
    view: Literal["infrastructure", "all"] = "all",
    identity: IdentityState | None = None,
    ids: Annotated[list[UUID] | None, Query(max_length=100)] = None,
    asset_type: AssetType | None = None,
    status: AssetStatus | None = None,
    search: Annotated[str, Query(max_length=128)] = "",
    sort: Sort = "id",
    direction: Literal["asc", "desc"] = "asc",
    paged: bool = False,
    include_health: bool = False,
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[AssetView] | AssetPage:
    def select(r):
        assessments = {}
        if include_health or sort == "health":
            health_counts(r, assessments)
        selected = set(ids or [])
        query = search_term(search)
        entries = [
            entry
            for key, entry in r.cached(request.app.state.catalog).items()
            if (not selected or key in selected)
            and (view == "all" or entry.infrastructure)
            and (not identity or identity == entry.preview["identity"])
            and (not asset_type or entry.asset.asset_type == asset_type)
            and (not status or entry.asset.status == status)
            and entry.matches(query)
        ]

        def value(entry):
            if sort == "health":
                return assessments.get(str(entry.asset.id))
            if sort == "name":
                return entry.preview["display_name"]
            return getattr(entry.asset, "asset_type" if sort == "type" else sort)

        order(entries, value, lambda e: e.asset.id, direction)
        items = entries[offset : offset + limit]
        if not paged:
            return [AssetView.of(e) for e in items]
        return AssetPage(
            items=[
                InventoryItem.of(
                    e, **({"health": assessments.get(str(e.asset.id))} if include_health else {})
                )
                for e in items
            ],
            total=len(entries),
        )

    return await read(service, select)


@router.get("/inventory/summary", response_model_exclude_none=True)
async def summary(request: Request, service: Service) -> Summary:
    counts, types, discovered, kube = await read(
        service, lambda r: (r.summary(), r.type_counts(), len(project(r)), health_counts(r))
    )
    instances = service.registry.list_providers()
    discovery = request.app.state.network_discovery
    scans = [s for s in discovery.scans if s.status == "success"]
    return Summary(
        kubernetes=kube,
        discovered=discovered,
        total=sum(counts.values()),
        by_status=counts,
        by_type=types,
        registered=len(instances),
        enabled=sum(
            service.enabled((p.metadata.provider_id, p.provider_instance_id)) for p in instances
        ),
        network_devices=len(discovery.devices),
        network_reachable=sum(d.reachability == "reachable" for d in discovery.devices.values()),
        network_new=sum(d.new and not d.acknowledged for d in discovery.devices.values()),
        network_last_scan=(
            datetime.fromisoformat(scans[-1].completed_at)
            if scans and scans[-1].completed_at
            else None
        ),
    )


def named(service: DiscoveryService, view: RunView | ObservationView):
    try:
        view.provider_name = service.registry.get(
            view.provider_id, view.provider_instance_id
        ).metadata.name
    except KeyError, ValueError:
        pass
    return view


@router.get("/inventory/assets/{asset_id}")
async def asset(request: Request, service: Service, asset_id: UUID) -> AssetDetail:
    entry = await read(service, lambda r: r.cached(request.app.state.catalog).get(asset_id))
    return AssetDetail.of(entry, kubernetes=entry.kubernetes, **entry.detail)


@router.post("/inventory/assets/{asset_id}/display-name")
async def rename(
    request: Request, service: Service, asset_id: UUID, body: DisplayName
) -> DisplayName:
    """Compare and write together. Never redirect a retired candidate to another identity."""
    if request.query_params:
        raise HTTPException(422, "Invalid request")

    result = await read(
        service, lambda repo: save_display_name(repo, request.app.state.catalog, asset_id, body)
    )
    if not result:
        raise HTTPException(409, "Identity or display name changed")
    return result


@router.get("/inventory/assets/{asset_id}/identifiers")
async def identifiers(
    request: Request, service: Service, asset_id: UUID, limit: Limit = 50, offset: Offset = 0
) -> list[AssetIdentifier]:
    entry = await read(service, lambda r: r.cached(request.app.state.catalog).get(asset_id))
    return entry.identifiers[offset : offset + limit]


@router.get("/inventory/assets/{asset_id}/observations")
async def observations(
    request: Request, service: Service, asset_id: UUID, limit: Limit = 50, offset: Offset = 0
) -> list[ObservationView]:
    def select(repo):
        entry = repo.cached(request.app.state.catalog).get(asset_id)
        if entry is None:
            return None
        if entry.passive:
            return entry.passive.history[offset : offset + limit]
        return repo.observations(asset_id, limit=limit, offset=offset)

    rows = await read(service, select)
    result = []
    for event in rows:
        view = named(service, ObservationView.model_validate(event))
        if event.provider_id == "kubernetes":
            view.reported_addresses = list(reported(event))
        result.append(view)
    return result


_DESCRIPTIONS = {
    Kubernetes: "Reads Kubernetes nodes, workloads, services and storage via the read-only API.",
    DemoProvider: DemoProvider.metadata.description,
    Interfaces: "Reads local Linux interfaces and their assigned addresses.",
    Routes: "Reads IPv4 and IPv6 routes from local Linux routing tables.",
    Neighbors: "Reads cached ARP and IPv6 neighbor entries without probing devices.",
}


def describe(service: DiscoveryService, key: Key) -> ProviderView:
    try:
        instance = service.registry.get(*key)
        meta = instance.metadata
    except KeyError, ValueError:
        raise HTTPException(404, "Unknown provider") from None
    return ProviderView(
        provider_id=key[0],
        provider_instance_id=key[1],
        name=meta.name,
        # Publish only reviewed static copy. Third-party metadata can include secrets.
        description=(
            "Reads cached neighbors and requests system reverse lookups within authorized ranges."
            if type(instance) is Neighbors and instance.resolver
            else _DESCRIPTIONS.get(type(instance))
        ),
        version=meta.version,
        capabilities=sorted(meta.capabilities),
        discovery_modes=sorted(meta.discovery_modes),
        agentless=meta.agentless,
        enabled=service.enabled(key),
    )


@router.get("/discovery/providers")
async def providers(service: Service, limit: Limit = 50, offset: Offset = 0) -> list[ProviderView]:
    return [
        describe(service, (p.metadata.provider_id, p.provider_instance_id))
        for p in service.registry.list_providers()[offset : offset + limit]
    ]


@router.get("/discovery/providers/{provider_id}/{instance}")
async def provider(service: Service, provider_id: Identity, instance: Identity) -> ProviderView:
    return describe(service, (provider_id, instance))


@router.get("/discovery/providers/{provider_id}/{instance}/health")
async def health(service: Service, provider_id: Identity, instance: Identity) -> Health:
    key = provider_id, instance
    describe(service, key)
    state, report = await service.health_details(key)
    latency = report.latency_ms if report else None
    return Health(
        status=state,
        checked_at=report.checked_at.astimezone(UTC) if report else None,
        latency_ms=latency if latency is not None and 0 <= latency <= 3_600_000 else None,
    )


@router.post("/discovery/runs", status_code=202)
async def submit(service: Service, body: RunRequest, request: Request) -> State:
    if request.query_params:
        raise HTTPException(422, "Invalid request")
    try:
        run = service.request((body.provider_id, body.provider_instance_id))
    except KeyError:
        raise HTTPException(404, "Unknown provider") from None
    except PermissionError:
        raise HTTPException(403, "Provider disabled") from None
    except Busy:
        raise HTTPException(409, "Instance busy") from None
    return State(discovery_run_id=run, status="requested")


class RunPage(BaseModel):
    total: int
    items: list[RunView]


@router.get("/discovery/runs")
async def runs(
    service: Service,
    provider_id: Identity | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
    paged: bool = False,
    sort: Literal[
        "provider",
        "status",
        "started_at",
        "completed_at",
        "duration",
        "observation_count",
        "error_count",
    ]
    | None = None,
    direction: Literal["asc", "desc"] = "desc",
    search: Annotated[str, Query(max_length=128)] = "",
) -> list[RunView] | RunPage:
    if not paged and not sort and not search and direction == "desc":
        rows = await read(service, lambda r: r.results(provider_id, limit=limit, offset=offset))
        return [named(service, RunView.model_validate(r)) for r in rows]

    def value(row):
        if sort == "duration":
            return row.completed_at - row.started_at
        if sort == "provider":
            return row.provider_name or row.provider_id
        return getattr(row, sort or "started_at")

    def select(repo):
        rows = [named(service, RunView.model_validate(r)) for r in repo.run_summaries(provider_id)]
        if search:
            rows = [
                r
                for r in rows
                if search.casefold()
                in f"{r.provider_name or ''} {r.provider_id} {r.status.value}".casefold()
            ]
        order(rows, value, lambda r: r.discovery_run_id, direction)
        items = rows[offset : offset + limit]
        return RunPage(total=len(rows), items=items) if paged else items

    return await read(service, select)


@router.get("/discovery/runs/{run}/status")
async def status(service: Service, run: UUID) -> State:
    current = service.status(run)
    if not current:
        current = (await read(service, lambda r: r.result(run))).status
    return State(discovery_run_id=run, status=current)


@router.get("/discovery/runs/{run}")
async def result(service: Service, run: UUID, limit: Limit = 50, offset: Offset = 0) -> RunDetail:
    if service.status(run) == "storage_failed":
        raise HTTPException(503, "Storage unavailable")
    if service.status(run):
        raise HTTPException(409, "Result pending")
    stored: DiscoveryResult = await read(service, lambda r: r.result(run))
    return RunDetail(
        **named(service, RunView.model_validate(stored)).model_dump(),
        errors=[Problem.model_validate(e) for e in stored.errors[offset : offset + limit]],
        observation_ids=[o.id for o in stored.observations[offset : offset + limit]],
    )


@router.post("/discovery/runs/{run}/cancel", status_code=202)
async def cancel(service: Service, run: UUID) -> State:
    if not service.cancel(run):
        if not service.status(run):
            await read(service, lambda r: r.result(run))
        raise HTTPException(409, "Cannot cancel")
    return State(discovery_run_id=run, status="cancelling")


@router.get("/monitoring/endpoints")
async def endpoints(request: Request) -> dict[str, monitoring.Sample | None]:
    return request.app.state.monitor.latest


@router.post("/monitoring/endpoints/{key}/check")
async def check_endpoint(request: Request, key: str) -> monitoring.Sample:
    if (
        request.query_params
        or request.headers.get("content-length", "0") != "0"
        or "transfer-encoding" in request.headers
    ):
        raise HTTPException(422, "No overrides allowed")
    monitor = request.app.state.monitor
    if key not in monitor.latest:
        raise HTTPException(404, "Unknown endpoint")
    try:
        return await monitor.check(key)
    except monitoring.Busy:
        raise HTTPException(409, "Monitor busy") from None


@router.get("/inventory/applications")
async def application_inventory(request: Request, service: Service):
    from app.domain.base import utc_now
    from app.inventory.applications import configured, inventory

    external = list(configured(request.app.state.monitor, utc_now()))
    return await read(service, lambda repo: inventory(repo, external))
