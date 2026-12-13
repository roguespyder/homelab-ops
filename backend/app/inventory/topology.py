"""Latest support for each logical relationship across retained snapshots."""

from dataclasses import dataclass
from datetime import datetime
from ipaddress import ip_address, ip_network
from uuid import UUID

from app.domain.observations import AssetObservation


@dataclass(frozen=True)
class Support:
    observation: UUID
    run: UUID | None
    provider: str
    instance: str
    observed_at: datetime
    confidence: float | None
    route_type: str | None
    metric: int | None

    @classmethod
    def of(cls, event: AssetObservation):
        return cls(
            event.id,
            event.discovery_run_id,
            event.provider_id,
            event.provider_instance_id,
            event.observed_at,
            event.confidence,
            str(event.attributes.get("type", "unicast")) if event.provider_id == "routes" else None,
            event.attributes.get("metric")
            if event.provider_id == "routes" and type(event.attributes.get("metric")) is int
            else None,
        )


@dataclass(frozen=True)
class Relation:
    scope: str
    kind: str
    target: str
    via: str | None
    table: str | None
    device: str | None
    certainty: str
    evidence: list[Support]
    identity: str | None = None


class Graph:
    def __init__(self):
        self.links = {}
        self.prefixes = {}
        self.by_scope = {}
        self.broadcasts = set()
        self.interfaces = set()
        self.gateways = set()

    def add(self, event, scope, kind, target, *, via=None, table=None, device=None, basis=None):
        route_type = str(event.attributes.get("type", "unicast")) if kind == "route" else None
        key = (event.provider_instance_id, scope, kind, target, via, table, device, route_type)
        if key in self.links:
            return
        evidence = [Support.of(event)]
        if basis:
            evidence.append(Support.of(basis))
        self.links[key] = Relation(
            scope,
            kind,
            target,
            via,
            table,
            device,
            "unknown" if scope == "Unknown interface" else "inferred" if basis else "observed",
            evidence,
        )

    def prefix(self, event, scope, value, table=None):
        try:
            net = ip_network(value, strict=False)
        except ValueError:
            return
        group = (event.provider_instance_id, scope)
        self.prefixes.setdefault((group, net), event)
        self.by_scope.setdefault(group, {}).setdefault(net, event)
        if net.version == 4 and net.prefixlen < 31:
            self.broadcasts.add((group, str(net.broadcast_address)))
        self.add(event, scope, "subnet", str(net), table=table)

    def inspect(self, event):
        attrs = event.attributes
        if event.provider_id == "interfaces":
            for identifier in event.identifiers:
                if identifier.identifier_type != "interface" or not identifier.scope:
                    continue
                scope = identifier.scope
                self.interfaces.add((event.provider_instance_id, scope))
                self.add(event, scope, "interface", identifier.value)
                entries = attrs.get("addresses")
                if isinstance(entries, list):
                    for entry in entries:
                        if isinstance(entry, dict):
                            self.prefix(
                                event, scope, f"{entry.get('local')}/{entry.get('prefixlen')}"
                            )
        elif event.provider_id == "routes" and isinstance(attrs.get("prefix"), str):
            dev = attrs.get("dev")
            scope = f"local/{dev}" if dev else "Unknown interface"
            table = str(attrs.get("table", "unknown"))
            prefix = attrs["prefix"]
            gateway = attrs.get("gateway")
            via = gateway if isinstance(gateway, str) else None
            if via:
                self.gateways.add((event.provider_instance_id, scope, via))
            if attrs.get("kind") == "connected" and dev and not via:
                self.prefix(event, scope, prefix, table)
            else:
                self.add(event, scope, "route", prefix, via=via, table=table)
                if attrs.get("type") == "broadcast" and dev:
                    self.broadcasts.add(((event.provider_instance_id, scope), prefix.split("/")[0]))

    def classify(self, event, scope, value):
        try:
            ip = ip_address(value)
        except ValueError:
            return None
        group = (event.provider_instance_id, scope)
        if (
            ip.is_loopback
            or ip.is_multicast
            or ip.is_unspecified
            or str(ip) == "255.255.255.255"
            or (group, str(ip)) in self.broadcasts
        ):
            self.add(event, scope, "non-device", str(ip))
            return None
        return str(ip)


def group_links(links, selection=None):
    """Group within provider scope. Membership claims never become verified links."""
    import hashlib
    import json

    groups = {}
    selected = []
    for link in links:
        prefix = (
            link.target
            if link.kind == "subnet"
            else link.via
            if link.kind == "membership"
            else None
        )
        instance = link.evidence[0].instance
        key = (instance, link.scope, prefix)
        if key not in groups:
            groups[key] = dict(
                id=hashlib.sha256(json.dumps(key).encode()).hexdigest(),
                instance=instance,
                scope=link.scope,
                prefix=prefix,
                count=0,
            )
        item = groups[key]
        item["count"] += 1
        if selection == item["id"]:
            selected.append(link)
    return sorted(
        groups.values(), key=lambda x: (-x["count"], x["id"])
    ), selected if selection else links
