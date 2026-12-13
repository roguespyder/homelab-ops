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


class AssetDetail(AssetView):
    kubernetes: bool


class InventoryItem(AssetView):
    health: str | None = None


class AssetPage(BaseModel):
    items: list[InventoryItem]
    total: int


class ObservationView(View):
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
    service: Service,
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
        items = r.assets(
            assessments=assessments,
            kind=asset_type,
            status=status,
            search=search,
            sort=sort,
            descending=direction == "desc",
            limit=limit,
            offset=offset,
        )
        if not paged:
            return items
        return AssetPage(
            items=[
                InventoryItem.model_validate(a).model_copy(
                    update={"health": assessments.get(str(a.id))} if include_health else {}
                )
                for a in items
            ],
            total=r.asset_count(asset_type, status, search),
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
async def asset(service: Service, asset_id: UUID) -> AssetDetail:
    def select(repo):
        item = repo.asset(asset_id)
        if item is None:
            return None
        observations = repo.observations(asset_id, limit=1)
        return AssetDetail(
            **AssetView.model_validate(item).model_dump(),
            kubernetes=bool(observations and observations[0].provider_id == "kubernetes"),
        )

    return await read(service, select)


@router.get("/inventory/assets/{asset_id}/identifiers")
async def identifiers(
    service: Service, asset_id: UUID, limit: Limit = 50, offset: Offset = 0
) -> list[AssetIdentifier]:
    return (await read(service, lambda r: r.asset(asset_id))).identifiers[offset : offset + limit]


@router.get("/inventory/assets/{asset_id}/observations")
async def observations(
    service: Service, asset_id: UUID, limit: Limit = 50, offset: Offset = 0
) -> list[ObservationView]:
    rows = await read(
        service,
        lambda r: (
            r.observations(asset_id, limit=limit, offset=offset) if r.asset(asset_id) else None
        ),
    )
    return [named(service, ObservationView.model_validate(o)) for o in rows]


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
        description=_DESCRIPTIONS.get(type(instance)),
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
