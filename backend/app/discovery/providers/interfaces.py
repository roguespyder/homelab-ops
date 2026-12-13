from pathlib import Path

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

SYS_NET = Path("/sys/class/net")


class Address(BaseModel):
    model_config = ConfigDict(strict=True)
    family: str
    local: str
    prefixlen: int = Field(ge=0, le=128)
    scope: str | None = None


class LinkInfo(BaseModel):
    info_kind: str | None = None


class Link(BaseModel):
    model_config = ConfigDict(strict=True)
    ifname: str = Field(pattern=r"^[^/\s]+$", min_length=1, max_length=15)
    ifindex: int = Field(gt=0)
    link_type: str | None = None
    linkinfo: LinkInfo | None = None
    operstate: str | None = None
    mtu: int | None = Field(default=None, ge=0)
    master: str | None = None
    link_index: int | None = None
    flags: list[str] = []
    address: str | None = None
    addr_info: list[Address] = []


def kind(link: Link) -> str | None:
    if "LOOPBACK" in link.flags:
        return "loopback"
    if link.linkinfo and link.linkinfo.info_kind:
        return link.linkinfo.info_kind
    if link.ifname in {".", ".."}:
        raise ValueError
    path = SYS_NET / link.ifname
    if (path / "wireless").is_dir() or (path / "phy80211").is_dir():
        return "wireless"
    if (path / "device").is_dir():
        return "device-backed"
    return link.link_type


class Interfaces(LinuxProvider):
    metadata = metadata("interfaces", "Local interfaces", DiscoveryCapability.NETWORK_INTERFACES)

    async def read(self, scope: DiscoveryScope):
        result = []
        for row in await collect(Snapshot.LINKS):
            link = Link.model_validate(row)
            dev = link.ifname
            ids = [identifier(IdentifierType.INTERFACE, dev, dev)]
            attrs = link.model_dump(exclude={"address", "addr_info", "linkinfo"}, exclude_none=True)
            attrs["kind"] = kind(link)
            if value := mac(link.address):
                ids.append(identifier(IdentifierType.MAC_ADDRESS, value, dev))
            addresses = []
            for entry in link.addr_info:
                ip = address(entry.local, {"inet": 4, "inet6": 6}[entry.family])
                if entry.prefixlen > ip.max_prefixlen:
                    raise ValueError
                if not excluded(ip, scope):
                    addresses.append(entry.model_copy(update={"local": str(ip)}).model_dump())
                    ids.append(ip_id(ip, dev))
            if link.addr_info and not addresses:
                continue
            attrs["addresses"] = addresses
            result.append((ids, attrs))
        return result
