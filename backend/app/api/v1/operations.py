import secrets
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, field_validator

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


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_id: Identity
    provider_instance_id: Identity


class Problem(View):
    code: DiscoveryErrorCode
    retryable: bool
    occurred_at: datetime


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
async def summary(service: Service) -> Summary:
    counts, types, discovered, kube = await read(
        service, lambda r: (r.summary(), r.type_counts(), len(project(r)), health_counts(r))
    )
    instances = service.registry.list_providers()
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
    )


def named(service: DiscoveryService, view: RunView | ObservationView):
    try:
        view.provider_name = service.registry.get(
            view.provider_id, view.provider_instance_id
        ).metadata.name
    except (KeyError, ValueError):
        pass
    return view


@router.get("/inventory/assets/{asset_id}")
async def asset(request: Request, service: Service, asset_id: UUID) -> AssetDetail:
    entry = await read(service, lambda r: r.cached(request.app.state.catalog).get(asset_id))
    return AssetDetail.of(entry, kubernetes=entry.kubernetes, **entry.detail)


class DisplayName(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    alias: str | None = Field(max_length=80)
    revision: int = Field(ge=0, lt=2**53)

    @field_validator("alias")
    @classmethod
    def printable(cls, value):
        if value is None:
            return None
        if not value.strip() or not value.isprintable():
            raise ValueError("Invalid display name")
        return value.strip()


@router.post("/inventory/assets/{asset_id}/display-name")
async def rename(
    request: Request, service: Service, asset_id: UUID, body: DisplayName
) -> DisplayName:
    """Compare and write together. Never redirect a retired candidate to another identity."""
    if request.query_params:
        raise HTTPException(422, "Invalid request")

    def save(repo):
        entry = repo.cached(request.app.state.catalog).get(asset_id)
        if not entry:
            return None
        if not entry.preview["editable"] or body.revision != entry.preview["revision"]:
            return False
        repo.set_display_name(entry.subject, body.alias, body.revision)
        return True

    if not await read(service, save):
        raise HTTPException(409, "Identity or display name changed")
    return DisplayName(alias=body.alias, revision=body.revision + 1)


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
    except (KeyError, ValueError):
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
