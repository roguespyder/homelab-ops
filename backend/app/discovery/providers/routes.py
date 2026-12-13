"""Route evidence stays scoped to the local routing table and path."""

import json
from ipaddress import ip_network
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.discovery.execution import DiscoveryScope, IPAddress, IPNetwork
from app.discovery.models import DiscoveryCapability
from app.discovery.providers.linux import (
    LinuxProvider,
    Snapshot,
    address,
    collect,
    excluded,
    metadata,
)
from app.domain.assets import AssetIdentifier, IdentifierType


class NextHop(BaseModel):
    model_config = ConfigDict(strict=True)
    dev: str | None = Field(default=None, min_length=1)
    gateway: str | None = None
    weight: int | None = None


class Entry(NextHop):
    dst: str
    table: str | int = "main"
    metric: int | None = Field(default=None, ge=0)
    type: str = "unicast"
    scope: str | None = None
    protocol: str | int | None = None
    nexthops: list[NextHop] = []


class Route(BaseModel):
    model_config = ConfigDict(frozen=True)
    prefix: IPNetwork
    kind: Literal["connected", "remote", "default", "other"]
    table: str
    dev: str | None
    gateway: IPAddress | None
    metric: int | None
    weight: int | None
    type: str
    scope: str | None
    protocol: str | int | None


def normalize(entry: Entry, version: int, scope: DiscoveryScope):
    destination = entry.dst
    if destination == "default":
        destination = "0.0.0.0/0" if version == 4 else "::/0"
    if "%" in destination:
        raise ValueError
    prefix = ip_network(destination, strict=False)
    if prefix.version != version:
        raise ValueError
    if any(
        prefix.version == net.version and prefix.overlaps(net) for net in scope.excluded_networks
    ):
        return
    for hop in entry.nexthops or [entry]:
        gateway = address(hop.gateway, version) if hop.gateway is not None else None
        if gateway and excluded(gateway, scope):
            continue
        dev = hop.dev or entry.dev
        if prefix.prefixlen == 0:
            kind = "default"
        elif entry.type != "unicast":
            kind = "other"
        elif (
            dev
            and not gateway
            and (entry.scope == "link" or (version == 6 and entry.protocol == "kernel"))
        ):
            kind = "connected"
        else:
            kind = "remote"
        yield Route(
            prefix=prefix,
            kind=kind,
            table=str(entry.table),
            dev=dev,
            gateway=gateway,
            metric=entry.metric,
            weight=hop.weight,
            type=entry.type,
            scope=entry.scope,
            protocol=entry.protocol,
        )


class Routes(LinuxProvider):
    metadata = metadata("routes", "Local routes", DiscoveryCapability.NETWORK_ROUTES)

    async def read(self, scope: DiscoveryScope):
        routes = {}
        for version, snapshot in [(4, Snapshot.ROUTES4), (6, Snapshot.ROUTES6)]:
            for row in await collect(snapshot):
                for route in normalize(Entry.model_validate(row), version, scope):
                    routes[route] = None
                    if len(routes) > 8192:
                        raise ValueError
        return [
            (
                [
                    AssetIdentifier(
                        identifier_type=IdentifierType.NETWORK_PREFIX,
                        value=str(route.prefix),
                        scope=json.dumps(["local", route.table, route.dev]),
                    )
                ],
                route.model_dump(mode="json"),
            )
            for route in routes
        ]
