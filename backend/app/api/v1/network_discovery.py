import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict

from app.api.v1.operations import authorize
from app.network_discovery import Network

router = APIRouter(dependencies=[Depends(authorize)])


class NetworkInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    cidr: str
    description: str | None = None
    enabled: bool = False
    interval_seconds: int = 3600


@router.get("/network-discovery/networks")
async def networks(request: Request):
    return list(request.app.state.network_discovery.networks.values())


@router.post("/network-discovery/networks", status_code=201)
async def create_network(body: NetworkInput, request: Request):
    try:
        return request.app.state.network_discovery.add(Network(**body.model_dump()))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.put("/network-discovery/networks/{key}")
async def update_network(key: uuid.UUID, body: NetworkInput, request: Request):
    service = request.app.state.network_discovery
    if key not in service.networks:
        raise HTTPException(404, "Network not found")
    try:
        return service.add(Network(id=key, **body.model_dump()))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.delete("/network-discovery/networks/{key}", status_code=204)
async def delete_network(key: uuid.UUID, request: Request):
    service = request.app.state.network_discovery
    if key not in service.networks:
        raise HTTPException(404, "Network not found")
    if any(d.network_id == key for d in service.devices.values()):
        raise HTTPException(409, "Network has retained inventory")
    del service.networks[key]; service._save()
    return Response(status_code=204)


@router.post("/network-discovery/networks/{key}/scan")
async def scan(key: uuid.UUID, request: Request):
    try:
        result = await request.app.state.network_discovery.scan(key)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from None
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from None
    return result


@router.get("/network-discovery/devices")
async def devices(request: Request, new: bool = False, search: str = ""):
    values = list(request.app.state.network_discovery.devices.values())
    return [d for d in values if (not new or (d.new and not d.acknowledged)) and
            (not search or search.casefold() in " ".join(filter(None, [d.ip, d.mac, d.hostname])).casefold())]


@router.post("/network-discovery/devices/acknowledge-all", status_code=204)
async def acknowledge_all(request: Request):
    request.app.state.network_discovery.acknowledge_all()
    return Response(status_code=204)


@router.post("/network-discovery/devices/acknowledge/{key}", status_code=204)
async def acknowledge(key: str, request: Request):
    try: request.app.state.network_discovery.acknowledge(key)
    except KeyError: raise HTTPException(404, "Device not found") from None
    return Response(status_code=204)


@router.get("/network-discovery/scans")
async def scans(request: Request):
    return list(reversed(request.app.state.network_discovery.scans[-50:]))
