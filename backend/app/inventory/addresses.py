"""Select previews without changing the identifier union or replaying a routing policy."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from ipaddress import ip_address, ip_network
from uuid import UUID

from app.discovery.providers.linux import mac
from app.domain.observations import AssetObservation


def addresses(values, ranks=None) -> list[str]:
    """Return both family winners before the remainder. Numeric order only breaks ties."""
    parsed = set()
    for value in values:
        try:
            ip = ip_address(value)
        except ValueError:
            continue
        if not (
            ip.is_loopback or ip.is_unspecified or ip.is_multicast or str(ip) == "255.255.255.255"
        ):
            parsed.add(ip)
    ranks = ranks or {}
    ordered = sorted(
        parsed, key=lambda ip: (ip.version, ranks.get(str(ip), ()), ip.is_link_local, int(ip))
    )
    first = {}
    for ip in ordered:
        first.setdefault(ip.version, ip)
    return list(dict.fromkeys(map(str, [*first.values(), *ordered])))


def category(kind):
    """Classify kernel link kinds, never interface name prefixes or IP ranges."""
    if kind in ("device-backed", "physical"):
        return "Physical"
    if kind == "wireless":
        return "Wireless"
    if kind in ("bond", "team", "vlan"):
        return "Bonds and VLANs"
    if kind in ("bridge", "openvswitch"):
        return "Virtual bridges"
    if kind == "veth":
        return "Container / veth"
    if kind in (
        "tun",
        "tap",
        "wireguard",
        "gre",
        "gretap",
        "ip6gre",
        "sit",
        "ipip",
        "ip6tnl",
        "vxlan",
        "geneve",
        "xfrm",
        "ppp",
    ):
        return "Tunnel / VPN"
    if kind == "loopback":
        return "Loopback"
    return "Other"


@dataclass
class Interface:
    name: str
    scope: str
    category: str
    kind: str | None
    state: str | None
    mac: str | None
    addresses: list[str]
    defaults: list[int]
    route_observations: list[UUID]
    observation: UUID
    observed_at: datetime
    run: UUID | None


class Interfaces:
    """Join only the same collector, run and scoped interface, including unnumbered links."""

    def __init__(self, events, current):
        self.by_asset = defaultdict(list)
        self.by_event = {}
        self.ranks = {}
        self.invalid = set()
        self.hosts = {}
        routes = {}
        for event in events:
            a = event.attributes
            if event.provider_id == "interfaces" and a.get("execution_host"):
                if event.discovery_run_id and event.asset_id:
                    self.hosts[event.provider_instance_id, event.discovery_run_id] = event.asset_id
            if event.provider_id != "routes" or not current(event):
                continue
            if (
                a.get("kind") != "default"
                or a.get("type", "unicast") != "unicast"
                or not a.get("dev")
            ):
                continue
            try:
                prefix = ip_network(a.get("prefix"))
            except ValueError:
                continue
            if prefix.prefixlen:
                continue
            key = event.provider_instance_id, "local/" + str(a["dev"]), prefix.version
            metric = a.get("metric")
            score = (
                str(a.get("table", "main")) not in ("main", "254"),
                metric if type(metric) is int else 0,
            )
            routes[key] = min(routes.get(key, (score, event.id)), (score, event.id))

        for event in events:
            if (
                event.provider_id != "interfaces"
                or event.attributes.get("execution_host")
                or not current(event)
            ):
                continue
            names = [i for i in event.identifiers if i.identifier_type == "interface" and i.scope]
            if len(names) != 1:
                continue
            name = names[0]
            link = self._link(event, name, routes)
            self.by_event[event.id] = link
            owner = self.hosts.get(
                (event.provider_instance_id, event.discovery_run_id), event.asset_id
            )
            if owner:
                self.by_asset[owner].append(link)

    def _link(self, event, name, routes):
        a = event.attributes
        kind = a.get("kind") or a.get("link_type")
        group = category(kind)
        state = a.get("operstate")
        flags = a.get("flags") or []
        active = state == "UP" or (state in (None, "UNKNOWN") and "UP" in flags)
        physical = group in ("Physical", "Wireless", "Bonds and VLANs")
        virtual = group in ("Virtual bridges", "Container / veth", "Tunnel / VPN", "Loopback")
        defaults = {
            family: routes[event.provider_instance_id, name.scope, family]
            for family in (4, 6)
            if (event.provider_instance_id, name.scope, family) in routes
        }
        ids = [i for i in event.identifiers if i.scope == name.scope]
        hardware = next((i.value for i in ids if i.identifier_type == "mac_address"), None)
        facts = {e.get("local"): e for e in a.get("addresses", []) if isinstance(e, dict)}
        ranks = {}
        raw = list(dict.fromkeys(i.value for i in ids if i.identifier_type in ("ipv4", "ipv6")))
        for value in addresses(raw):
            ip = ip_address(value)
            info = facts.get(value, {})
            if info.get("tentative") or info.get("dadfailed"):
                self.invalid.add((event.id, value))
            # A default on a tunnel should not displace a working LAN. A
            # known-down physical port is weaker than an operational link.
            ranks[value] = (
                (event.id, value) in self.invalid,
                bool(info.get("deprecated")),
                ip.is_link_local or info.get("scope") in ("link", "host"),
                state in ("DOWN", "LOWERLAYERDOWN", "NOTPRESENT") or "NO-CARRIER" in flags,
                virtual,
                not (physical and active),
                ip.version not in defaults,
                defaults[ip.version][0] if ip.version in defaults else (True, 0),
                not physical,
                not active,
                bool(info.get("secondary") or info.get("temporary")),
            )
        self.ranks[event.id] = ranks
        ordered = addresses(raw, ranks)
        return Interface(
            name.value,
            name.scope,
            group,
            kind,
            state,
            hardware,
            ordered + sorted(set(raw) - set(ordered)),
            sorted(defaults),
            [defaults[v][1] for v in sorted(defaults)],
            event.id,
            event.observed_at,
            event.discovery_run_id,
        )

    def preferred(self, links):
        ranks = {}
        for link in links:
            for value, rank in self.ranks[link.observation].items():
                if (link.observation, value) not in self.invalid:
                    ranks[value] = min(rank, ranks.get(value, rank))
        return addresses(ranks, ranks)


def reported_groups(kind, facts):
    """Read older snapshots too. Endpoint backends are references, never service VIPs."""
    if kind == "compute_node":
        return facts.get("addresses", {})
    if facts.get("kind") in ("Service", "Ingress"):
        return {
            "ClusterIP": facts.get("addresses", []),
            "Service external IP": facts.get("external_ips", []),
            "Load balancer": facts.get("load_balancer_ips", []),
            "Load balancer VIP": facts.get("virtual_ips", []),
        }
    return {"Endpoint": [ip for e in facts.get("endpoints", []) for ip in e["addresses"]]}


@dataclass(frozen=True)
class Claim:
    address: str
    role: str
    instance: str
    asset_id: UUID | None
    observation: UUID
    observed_at: datetime
    historical: bool


class Evidence:
    """Keep a shared snapshot index so catalog, Network and Compute see the same facts."""

    def __init__(self, repo):
        self.events = list(repo.network_history())
        self.heads = repo.snapshot_heads()
        self.recorded = set(self.heads.values())
        self.complete_clusters = set()
        self.interfaces = Interfaces(self.events, self.current)
        self.claims = defaultdict(list)
        self.nodes = defaultdict(list)
        self.bindings = defaultdict(set)
        self.systems = defaultdict(set)
        self.machines = defaultdict(set)
        seen = set()
        for event in repo.compute_history(network_only=True):
            facts = event.attributes
            if event.asset_type == "cluster":
                if (
                    event.asset_id
                    and event.discovery_run_id in self.recorded
                    and self.current(event)
                    and facts.get("nodes_complete")
                ):
                    self.complete_clusters.add((event.discovery_run_id, facts.get("cluster_uid")))
                continue
            node = event.asset_type == "compute_node"
            if not node and facts.get("kind") not in ("Service", "Ingress"):
                continue
            live = self.current(event)
            system = facts.get("system_uuid")
            if node and system and event.asset_id:
                self.systems[event.asset_id].add(system)
                if live:
                    self.machines[system].add(event.asset_id)
            if node and live and event.asset_id:
                for link in facts.get("operator_links", []):
                    if (
                        isinstance(link, dict)
                        and isinstance(link.get("scope"), str)
                        and isinstance(link.get("mac"), str)
                        and (hardware := mac(link["mac"]))
                    ):
                        self.bindings[link["scope"], hardware].add(event.asset_id)
                # A provider with native, separately verified scoped interface
                # identifiers can supply the same evidence without a mapping.
                for item in event.identifiers:
                    if (
                        item.identifier_type == "mac_address"
                        and item.scope
                        and (hardware := mac(item.value))
                    ):
                        self.bindings[item.scope, hardware].add(event.asset_id)
            for role, values in reported_groups(event.asset_type, facts).items():
                for ip in addresses(values):
                    if node and live:
                        self.nodes[ip].append(event)
                    key = (ip, role, event.provider_instance_id, event.asset_id)
                    if key in seen:
                        continue
                    seen.add(key)
                    self.claims[ip].append(
                        Claim(
                            ip,
                            role,
                            event.provider_instance_id,
                            event.asset_id,
                            event.id,
                            event.observed_at,
                            not live,
                        )
                    )

    def current(self, event: AssetObservation) -> bool:
        key = (event.provider_id, event.provider_instance_id)
        # Older imports without a run have no snapshot boundary. They can
        # support a preview but never prove a cross-provider association.
        if event.discovery_run_id:
            self.heads.setdefault(key, event.discovery_run_id)
        return self.heads.get(key) == event.discovery_run_id

    def service(self, ip):
        return any(
            not c.historical and c.role not in ("InternalIP", "ExternalIP")
            for c in self.claims.get(ip, ())
        )
