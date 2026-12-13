"""Read-only projection over durable observation history, newest evidence first."""

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field, replace
from ipaddress import ip_address
from uuid import UUID

from app.discovery.providers.linux import mac
from app.domain.observations import AssetObservation
from app.inventory.topology import Graph
from app.persistence.contracts import Repositories


@dataclass
class Device:
    id: str
    instance: str
    scope: str
    hardware: str | None
    addresses: set[str] = field(default_factory=set)
    history: list[AssetObservation] = field(default_factory=list)
    named: list[AssetObservation] = field(default_factory=list)
    sources: dict[str, AssetObservation] = field(default_factory=dict)
    ambiguous: bool = False
    asset_id: UUID | None = None

    @property
    def identity(self) -> str:
        if self.ambiguous:
            return "ambiguous"
        return "verified" if self.asset_id else "provisional"


def build(repo: Repositories):
    graph = Graph()
    events = list(repo.network_history())
    for event in events:
        graph.inspect(event)
    devices: dict[str, Device] = {}
    claims = defaultdict(set)
    for event in events:
        if event.provider_id == "routes":
            continue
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
                    if address := graph.classify(event, scope, item.value):
                        addresses.add(address)
            hardware = {
                value for i in ids if i.identifier_type == "mac_address" and (value := mac(i.value))
            }
            if not addresses and any(i.identifier_type in ("ipv4", "ipv6") for i in ids):
                continue
            if len(hardware) > 1 or not (addresses or hardware):
                continue
            link = next(iter(hardware), None)
            instance = event.provider_instance_id
            key = json.dumps([instance, scope, link or sorted(addresses)])
            uid = hashlib.sha256(key.encode()).hexdigest()
            device = devices.setdefault(uid, Device(uid, instance, scope, link))
            device.history.append(event)
            if not addresses:
                graph.add(event, scope, "local link", link, device=uid)
            if any(i.identifier_type in ("hostname", "fqdn") for i in event.identifiers):
                device.named.append(event)
            for address in sorted(addresses):
                device.sources.setdefault(address, event)
                graph.add(
                    event,
                    scope,
                    "local address" if event.provider_id == "interfaces" else "neighbor",
                    address,
                    device=uid,
                )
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
    for device in devices.values():
        for address, event in device.sources.items():
            ip = ip_address(address)
            scope = device.scope
            for net, basis in graph.by_scope.get((device.instance, scope), {}).items():
                if ip in net:
                    graph.add(
                        event,
                        scope,
                        "membership",
                        address,
                        via=str(net),
                        device=device.id,
                        basis=basis,
                    )
    for key, relation in graph.links.items():
        if relation.device:
            graph.links[key] = replace(relation, identity=devices[relation.device].identity)
    return list(devices.values()), graph


def project(repo: Repositories) -> list[Device]:
    return repo.cached(build)[0]
