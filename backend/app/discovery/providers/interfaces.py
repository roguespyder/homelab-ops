import hmac
import os
import re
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
from app.domain.assets import AssetIdentifier, IdentifierType
from app.domain.observations import AssetObservation

SYS_NET = Path("/sys/class/net")


class Address(BaseModel):
    model_config = ConfigDict(strict=True)
    family: str
    local: str
    prefixlen: int = Field(ge=0, le=128)
    scope: str | None = None
    tentative: bool = False
    dadfailed: bool = False
    deprecated: bool = False
    secondary: bool = False
    temporary: bool = False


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


def installation_key() -> str | None:
    """Keep the machine ID private. This key identifies an OS installation, not hardware."""
    try:
        with Path("/etc/machine-id").open("rb") as stream:
            raw = stream.read(34).strip()
    except OSError:
        return None
    if not re.fullmatch(b"[0-9a-f]{32}", raw) or len(set(raw)) == 1:
        return None
    return hmac.digest(
        bytes.fromhex(raw.decode()), b"roguespyder-ops/local-host/v1", "sha256"
    ).hex()


class Interfaces(LinuxProvider):
    metadata = metadata("interfaces", "Local interfaces", DiscoveryCapability.NETWORK_INTERFACES)

    def __init__(self, *, local_host: bool = False):
        self.local_host = local_host

    def observations(self, source, evidence):
        """Bind only the filtered links returned by this exact read to the installation."""
        rows = super().observations(source, evidence)
        if not self.local_host:
            return rows
        system = os.uname()
        name = system.nodename
        host = name if name.isprintable() and name.strip() and len(name) <= 253 else None
        key = installation_key()
        # Preserve separate link observations. One aggregate per snapshot avoids
        # replaying the host's entire reconciliation history for every link.
        ids = []
        for row in rows:
            if row.attributes["kind"] == "loopback":
                continue
            if host:
                row.identifiers.append(AssetIdentifier(identifier_type="hostname", value=host))
            ids.extend(i for i in row.identifiers if i.identifier_type != "hostname")
        if key:
            ids.append(
                AssetIdentifier(identifier_type="provider_id", value=key, scope="installation")
            )
            if host:
                ids.append(AssetIdentifier(identifier_type="hostname", value=host))
            rows.append(
                AssetObservation(
                    **source,
                    identifiers=ids,
                    name=host,
                    operating_system=system.sysname + " " + system.release,
                    attributes={"execution_host": True},
                )
            )
        return rows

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
