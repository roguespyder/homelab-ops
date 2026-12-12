import secrets
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from app.discovery.execution import DiscoveryErrorCode, DiscoveryResult, DiscoveryRunStatus
from app.discovery.models import DiscoveryCapability, DiscoveryMode, ProviderHealthStatus
from app.discovery.service import Busy, DiscoveryService, Key
from app.domain.assets import AssetIdentifier, AssetStatus, AssetType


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


class ObservationView(View):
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
    total: int
    by_status: dict[AssetStatus, int]


class ProviderView(BaseModel):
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


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_id: Identity
    provider_instance_id: Identity


class Problem(View):
    code: DiscoveryErrorCode
    retryable: bool
    occurred_at: datetime


class RunView(View):
    discovery_run_id: UUID
    provider_id: str
    provider_instance_id: str
    started_at: datetime
    completed_at: datetime
    status: DiscoveryRunStatus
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


@router.get("/inventory/assets")
async def assets(
    service: Service,
    asset_type: AssetType | None = None,
    status: AssetStatus | None = None,
    search: Annotated[str, Query(max_length=128)] = "",
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[AssetView]:
    return await read(
        service,
        lambda r: r.assets(
            kind=asset_type, status=status, search=search, limit=limit, offset=offset
        ),
    )


@router.get("/inventory/summary")
async def summary(service: Service) -> Summary:
    counts = await read(service, lambda r: r.summary())
    return Summary(total=sum(counts.values()), by_status=counts)


@router.get("/inventory/assets/{asset_id}")
async def asset(service: Service, asset_id: UUID) -> AssetView:
    return await read(service, lambda r: r.asset(asset_id))


@router.get("/inventory/assets/{asset_id}/identifiers")
async def identifiers(
    service: Service, asset_id: UUID, limit: Limit = 50, offset: Offset = 0
) -> list[AssetIdentifier]:
    return (await read(service, lambda r: r.asset(asset_id))).identifiers[offset : offset + limit]


@router.get("/inventory/assets/{asset_id}/observations")
async def observations(
    service: Service, asset_id: UUID, limit: Limit = 50, offset: Offset = 0
) -> list[ObservationView]:
    return await read(
        service,
        lambda r: (
            r.observations(asset_id, limit=limit, offset=offset) if r.asset(asset_id) else None
        ),
    )


def describe(service: DiscoveryService, key: Key) -> ProviderView:
    try:
        meta = service.registry.get(*key).metadata
    except (KeyError, ValueError):
        raise HTTPException(404, "Unknown provider") from None
    return ProviderView(
        provider_id=key[0],
        provider_instance_id=key[1],
        name=meta.name,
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
    return Health(status=await service.health(key))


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


@router.get("/discovery/runs")
async def runs(
    service: Service, provider_id: Identity | None = None, limit: Limit = 50, offset: Offset = 0
) -> list[RunView]:
    return await read(service, lambda r: r.results(provider_id, limit=limit, offset=offset))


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
        **RunView.model_validate(stored).model_dump(),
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
