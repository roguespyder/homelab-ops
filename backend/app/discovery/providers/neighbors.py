"""ARP and NDP cache evidence. No reachability inference."""

import asyncio

from pydantic import BaseModel, ConfigDict, Field

from app.discovery.execution import DiscoveryScope
from app.discovery.models import DiscoveryCapability, DiscoveryMode
from app.discovery.providers.linux import (
    LinuxProvider,
    Snapshot,
    address,
    collect,
    excluded,
    identifier,
    ip_id,
    mac,
    metadata,
)
from app.discovery.providers.reverse_dns import Resolver
from app.domain.assets import IdentifierType
from app.domain.base import utc_now


class Entry(BaseModel):
    model_config = ConfigDict(strict=True)
    dst: str
    dev: str = Field(pattern=r"^[^/\s]+$", min_length=1, max_length=15)
    lladdr: str | None = None
    state: list[str] | str = []


class Neighbors(LinuxProvider):
    metadata = metadata("neighbors", "Cached neighbors", DiscoveryCapability.NETWORK_NEIGHBORS)

    def __init__(self, resolver: Resolver | None = None):
        self.resolver = resolver
        if resolver:
            self.metadata = self.metadata.model_copy(
                update={
                    "discovery_modes": self.metadata.discovery_modes | {DiscoveryMode.ACTIVE},
                    "capabilities": self.metadata.capabilities
                    | {DiscoveryCapability.DNS_RESOLUTION},
                }
            )

    async def discover(self, context):
        deadline = asyncio.get_running_loop().time() + context.timeout_seconds * 0.8
        result = await super().discover(context)
        if self.resolver and result.observations:
            # Optional enrichment may exhaust its budget without losing the cache read.
            try:
                async with asyncio.timeout_at(deadline):
                    await self.resolver.enrich(result.observations, context)
            except TimeoutError:
                pass
            result.completed_at = utc_now()
        return result

    async def read(self, scope: DiscoveryScope):
        result = []
        seen = set()
        for row in await collect(Snapshot.NEIGHBORS):
            entry = Entry.model_validate(row)
            ip = address(entry.dst)
            if excluded(ip, scope):
                continue
            dev = entry.dev
            hardware = mac(entry.lladdr)
            raw = [entry.state] if isinstance(entry.state, str) else entry.state
            states = tuple(sorted({s.upper() for s in raw}))
            key = (dev, ip, hardware, states)
            if key in seen:
                continue
            seen.add(key)
            ids = [ip_id(ip, dev)]
            if hardware:
                ids.append(identifier(IdentifierType.MAC_ADDRESS, hardware, dev))
            result.append((ids, {"family": ip.version, "dev": dev, "states": list(states)}))
        return result
