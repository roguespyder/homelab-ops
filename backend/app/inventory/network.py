"""Read-only projection over durable observation history, newest evidence first."""

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from ipaddress import ip_address
from uuid import UUID

from app.discovery.providers.linux import mac
from app.domain.observations import AssetObservation
from app.persistence.contracts import Repositories


@dataclass
class Device:
    id: str
    instance: str
    scope: str
    hardware: str | None
    addresses: set[str] = field(default_factory=set)
    history: list[AssetObservation] = field(default_factory=list)
    ambiguous: bool = False
    asset_id: UUID | None = None

    @property
    def identity(self) -> str:
        if self.ambiguous:
            return "ambiguous"
        return "verified" if self.asset_id else "provisional"


def project(repo: Repositories) -> list[Device]:
    devices: dict[str, Device] = {}
    claims = defaultdict(set)
    for event in repo.network_history():
        scopes = {
            i.scope
            for i in event.identifiers
            if i.identifier_type in ("ipv4", "ipv6", "mac_address", "interface")
        }
        for scope in scopes:
            if not scope:
                continue
            ids = [i for i in event.identifiers if i.scope == scope]
            addresses = set()
            for item in ids:
                if item.identifier_type in ("ipv4", "ipv6"):
                    try:
                        address = ip_address(item.value)
                    except ValueError:
                        continue
                    if not address.is_multicast and not address.is_unspecified:
                        addresses.add(str(address))
            hardware = {
                value for i in ids if i.identifier_type == "mac_address" and (value := mac(i.value))
            }
            if len(hardware) > 1 or not (addresses or hardware):
                continue
            link = next(iter(hardware), None)
            instance = event.provider_instance_id
            key = json.dumps([instance, scope, link or sorted(addresses)])
            uid = hashlib.sha256(key.encode()).hexdigest()
            device = devices.setdefault(uid, Device(uid, instance, scope, link))
            device.history.append(event)
            device.addresses.update(addresses)
            for ip in addresses:
                claims[instance, scope, ip].add(uid)

    for device in devices.values():
        assets = {e.asset_id for e in device.history if e.asset_id}
        device.ambiguous = len(assets) > 1 or any(
            len(claims[device.instance, device.scope, ip]) > 1 for ip in device.addresses
        )
        if assets and not device.ambiguous and device.hardware:
            device.asset_id = assets.pop()
    return list(devices.values())
