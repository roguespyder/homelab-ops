from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.api.v1.operations import Limit, Offset, Service, authorize, read
from app.domain.observations import AssetObservation
from app.inventory.names import Name, names
from app.inventory.network import Device, project
from app.inventory.vendors import vendor

router = APIRouter(dependencies=[Depends(authorize)])
type Key = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
type Identity = Literal["provisional", "verified", "ambiguous"]


class Row(BaseModel):
    id: str
    scope: str
    hardware: str | None
    addresses: list[str]
    address_count: int
    names: list[str]
    name_count: int
    vendor: str | None
    identity: Identity
    asset_id: UUID | None
    first_seen: datetime
    last_seen: datetime
    states: list[str]
    observations: int


class Page(BaseModel):
    total: int
    discovered: int
    items: list[Row]


class Evidence(BaseModel):
    id: UUID
    run: UUID | None
    provider: str
    instance: str
    observed_at: datetime
    confidence: float | None
    states: list[str]
    addresses: list[str]


def states(event: AssetObservation) -> list[str]:
    raw = event.attributes.get("states")
    return [s[:32] for s in raw[:16] if isinstance(s, str)] if isinstance(raw, list) else []


@router.get("/network/devices")
async def devices(
    request: Request,
    service: Service,
    limit: Limit = 25,
    offset: Offset = 0,
    search: Annotated[str, Field(max_length=128)] = "",
    identity: Identity | None = None,
    sort: Literal["first_seen", "last_seen", "scope", "identity"] = "last_seen",
    direction: Literal["asc", "desc"] = "desc",
) -> Page:
    def select(repo):
        devices = project(repo)
        rows = []
        for device in devices:
            if identity and identity != device.identity:
                continue
            aliases = sorted({n.value for n in names(device, request.app.state.names)})
            owner = vendor(device.hardware, request.app.state.vendors)
            fields = [device.scope, device.hardware or "", owner or "", *aliases, *device.addresses]
            if search and not any(search.casefold() in f.casefold() for f in fields):
                continue
            neighbor = next((e for e in device.history if e.provider_id == "neighbors"), None)
            rows.append(
                Row(
                    id=device.id,
                    scope=device.scope[:128],
                    hardware=device.hardware,
                    addresses=sorted(device.addresses)[:16],
                    address_count=len(device.addresses),
                    names=aliases[:8],
                    name_count=len(aliases),
                    vendor=owner,
                    identity=device.identity,
                    asset_id=device.asset_id,
                    first_seen=device.history[-1].observed_at,
                    last_seen=device.history[0].observed_at,
                    states=states(neighbor) if neighbor else [],
                    observations=len(device.history),
                )
            )
        rows.sort(key=lambda row: (getattr(row, sort), row.id), reverse=direction == "desc")
        return Page(total=len(rows), discovered=len(devices), items=rows[offset : offset + limit])

    return await read(service, select)


async def find(service: Service, key: str) -> Device:
    return await read(service, lambda r: next((d for d in project(r) if d.id == key), None))


@router.get("/network/devices/{key}/observations")
async def observations(
    service: Service, key: Key, limit: Limit = 25, offset: Offset = 0
) -> list[Evidence]:
    device = await find(service, key)
    return [
        Evidence(
            id=e.id,
            run=e.discovery_run_id,
            provider=e.provider_id,
            instance=e.provider_instance_id[:128],
            observed_at=e.observed_at,
            confidence=e.confidence,
            states=states(e),
            addresses=[
                i.value[:64]
                for i in e.identifiers
                if i.scope == device.scope and i.identifier_type in ("ipv4", "ipv6")
            ][:64],
        )
        for e in device.history[offset : offset + limit]
    ]


@router.get("/network/devices/{key}/names")
async def aliases(
    request: Request, service: Service, key: Key, limit: Limit = 25, offset: Offset = 0
) -> list[Name]:
    device = await find(service, key)
    return names(device, request.app.state.names)[offset : offset + limit]
