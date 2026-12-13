"""ARP and NDP cache evidence. No reachability inference."""

from pydantic import BaseModel, ConfigDict, Field

from app.discovery.execution import DiscoveryScope
from app.discovery.models import DiscoveryCapability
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
from app.domain.assets import IdentifierType


class Entry(BaseModel):
    model_config = ConfigDict(strict=True)
    dst: str
    dev: str = Field(pattern=r"^[^/\s]+$", min_length=1, max_length=15)
    lladdr: str | None = None
    state: list[str] | str = []


class Neighbors(LinuxProvider):
    metadata = metadata("neighbors", "Cached neighbors", DiscoveryCapability.NETWORK_NEIGHBORS)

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
