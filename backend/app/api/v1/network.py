from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.api.v1.operations import Limit, Offset, Service, authorize, read
from app.domain.observations import AssetObservation
from app.inventory.addresses import Claim
from app.inventory.catalog import inventory_id
from app.inventory.names import Name, names
from app.inventory.network import Device, build, project
from app.inventory.topology import Relation, group_links
from app.inventory.vendors import vendor
from app.monitoring import Sample
from app.ordering import address, natural, order

router = APIRouter(dependencies=[Depends(authorize)])
type Key = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
type Identity = Literal["provisional", "verified", "ambiguous"]


class Row(BaseModel):
    inventory_id: UUID
    display_name: str | None
    id: str
    scope: str
    hardware: str | None
    addresses: list[str]
    address_count: int
    historical: list[str]
    claims: list[Claim]
    confirmed_address: str | None
    possible: list[UUID]
    neighbor: bool
    interface_category: str | None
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
    historical: bool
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


def row_for(device, request, entry, aliases=None, owner=None):
    if aliases is None:
        aliases = sorted({n.value for n in names(device, request.app.state.names)})
        owner = vendor(device.hardware, request.app.state.vendors)
    neighbor = next((e for e in device.history if e.provider_id == "neighbors"), None)
    return Row(
        id=device.id,
        inventory_id=inventory_id(device),
        display_name=entry.preview["display_name"],
        scope=device.scope[:128],
        hardware=device.hardware,
        addresses=device.ordered[:16],
        historical=[ip for ip in device.ordered[:16] if ip in device.historical],
        claims=[c for c in device.claims if c.address in device.ordered[:16]][:32],
        confirmed_address=device.confirmed_address,
        possible=[key for key in device.possible if key != device.asset_id][:20],
        neighbor=bool(neighbor),
        interface_category=device.interface_category,
        address_count=len(device.addresses),
        names=sorted(aliases, key=natural)[:8],
        name_count=len(aliases),
        vendor=owner,
        identity=device.identity,
        asset_id=device.asset_id,
        first_seen=device.history[-1].observed_at,
        last_seen=device.history[0].observed_at,
        states=states(neighbor) if neighbor else [],
        observations=len(device.history),
    )


@router.get("/network/devices")
async def devices(
    request: Request,
    service: Service,
    limit: Limit = 25,
    offset: Offset = 0,
    search: Annotated[str, Field(max_length=128)] = "",
    identity: Identity | None = None,
    device_key: Key | None = None,
    sort: Literal[
        "first_seen", "last_seen", "scope", "identity", "hostname", "ip", "vendor", "status"
    ] = "last_seen",
    direction: Literal["asc", "desc"] = "desc",
) -> Page:
    def select(repo):
        devices = project(repo)
        rows = []
        catalog = repo.cached(request.app.state.catalog)
        for device in devices:
            if device_key and device.id != device_key:
                continue
            if identity and identity != device.identity:
                continue
            aliases = sorted({n.value for n in names(device, request.app.state.names)})
            owner = vendor(device.hardware, request.app.state.vendors)
            entry = catalog[inventory_id(device)]
            fields = [
                entry.preview["display_name"],
                device.id,
                device.scope,
                device.hardware or "",
                owner or "",
                *aliases,
                *device.addresses,
            ]
            if search and not any(search.casefold() in f.casefold() for f in fields):
                continue
            rows.append(row_for(device, request, entry, aliases, owner))

        def value(row):
            if sort == "hostname":
                return row.display_name
            if sort == "ip":
                return address(row.addresses[0]) if row.addresses else None
            if sort == "status":
                return ", ".join(row.states)
            return getattr(row, sort)

        order(rows, value, lambda row: row.id, direction)
        return Page(total=len(rows), discovered=len(devices), items=rows[offset : offset + limit])

    return await read(service, select)


async def find(service: Service, key: str) -> Device:
    return await read(service, lambda r: next((d for d in project(r) if d.id == key), None))


@router.get("/network/devices/{key}")
async def detail(request: Request, service: Service, key: Key) -> Row:
    def select(repo):
        for device in project(repo):
            if device.id == key:
                return row_for(
                    device, request, repo.cached(request.app.state.catalog)[inventory_id(device)]
                )

    return await read(service, select)


@router.get("/network/devices/{key}/observations")
async def observations(
    service: Service, key: Key, limit: Limit = 25, offset: Offset = 0
) -> list[Evidence]:
    device = await find(service, key)
    return [
        Evidence(
            id=e.id,
            historical=e.id in device.historical_events,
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


@router.get("/network/devices/{key}/addresses")
async def device_addresses(
    service: Service, key: Key, limit: Limit = 25, offset: Offset = 0
) -> list[str]:
    device = await find(service, key)
    return device.ordered[offset : offset + limit]


@router.get("/network/devices/{key}/names")
async def aliases(
    request: Request, service: Service, key: Key, limit: Limit = 25, offset: Offset = 0
) -> list[Name]:
    device = await find(service, key)
    return names(device, request.app.state.names)[offset : offset + limit]


class Topology(BaseModel):
    total: int
    relationships: int
    interfaces: int
    subnets: int
    gateways: int
    devices: int
    ambiguous: int
    ipv4: int
    ipv6: int
    latest: datetime | None
    endpoints: dict[str, Sample | None]
    items: list[Relation]
    groups: list[dict]
    group_count: int


@router.get("/network/topology")
async def topology(
    request: Request,
    service: Service,
    group: Key | None = None,
    identity: Identity | None = None,
    limit: Limit = 25,
    offset: Offset = 0,
    search: Annotated[str, Field(max_length=128)] = "",
    kind: Literal[
        "interface",
        "subnet",
        "route",
        "neighbor",
        "local address",
        "local link",
        "membership",
        "non-device",
    ]
    | None = None,
) -> Topology:
    samples = request.app.state.monitor.latest.copy()

    def select(repo):
        devices, graph = repo.cached(build)
        matching = set()
        query = search.casefold()
        if query:
            catalog = repo.cached(request.app.state.catalog)
            for device in devices:
                fields = [
                    catalog[inventory_id(device)].preview["display_name"],
                    device.hardware or "",
                    vendor(device.hardware, request.app.state.vendors) or "",
                    *[n.value for n in names(device, request.app.state.names)],
                ]
                if any(query in field.casefold() for field in fields):
                    matching.add(device.id)
        links = [
            link
            for link in graph.links.values()
            if (not identity or link.identity == identity)
            and (not kind or link.kind == kind)
            and (
                not query
                or link.device in matching
                or any(
                    query in field.casefold()
                    for field in (link.scope, link.target, link.via or "", link.kind)
                )
            )
        ]
        links.sort(
            key=lambda link: (
                link.evidence[0].instance,
                link.scope,
                link.kind,
                link.via or "",
                link.target,
                link.table or "",
                link.evidence[0].route_type or "",
                link.device or "",
            )
        )
        groups, links = group_links(links, group)
        return Topology(
            group_count=len(groups),
            groups=groups[:128],
            total=len(links),
            relationships=len(graph.links),
            interfaces=len(graph.interfaces),
            subnets=len(graph.prefixes),
            gateways=len(graph.gateways),
            devices=len(devices),
            ambiguous=sum(d.ambiguous for d in devices),
            ipv4=sum(any(":" not in a for a in d.addresses) for d in devices),
            ipv6=sum(any(":" in a for a in d.addresses) for d in devices),
            latest=max(
                (link.evidence[0].observed_at for link in graph.links.values()), default=None
            ),
            endpoints=samples,
            items=links[offset : offset + limit],
        )

    return await read(service, select)


@router.get("/network/management")
async def managed(request: Request):
    return request.app.state.management.inventory()


@router.post("/network/management/{key}/refresh")
async def refresh_management(key: str, request: Request):
    from fastapi import HTTPException

    if (
        request.query_params
        or request.headers.get("content-length", "0") != "0"
        or "transfer-encoding" in request.headers
    ):
        raise HTTPException(422, "No overrides allowed")
    manager = request.app.state.management
    if key not in manager.devices:
        raise HTTPException(404, "Unknown device")
    try:
        return await manager.refresh(key)
    except RuntimeError:
        raise HTTPException(409, "Busy") from None
