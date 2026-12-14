"""Operator inventory. A projected row is never an input to reconciliation."""

import re
from collections import defaultdict
from dataclasses import dataclass
from ipaddress import ip_address
from uuid import NAMESPACE_URL, UUID, uuid5

from app.domain.assets import Asset, AssetIdentifier
from app.domain.observations import AssetObservation
from app.inventory.addresses import Evidence, addresses, reported_groups
from app.inventory.names import names
from app.inventory.network import Device, project
from app.inventory.vendors import vendor
from app.persistence.contracts import Repositories


def inventory_id(device: Device) -> UUID:
    """Namespace synthetic routing keys separately from durable identity evidence."""
    return device.asset_id or uuid5(NAMESPACE_URL, "roguespyder:passive:" + device.id)


def reported(asset: Asset | AssetObservation):
    """Read only reviewed Kubernetes facts, including snapshots from older collectors."""
    facts = asset.attributes
    groups = reported_groups(asset.asset_type, facts)
    for kind, values in groups.items():
        for value in values:
            if value == "None":
                continue
            try:
                family = "ipv" + str(ip_address(value).version)
            except ValueError:
                family = "fqdn"
            yield AssetIdentifier(
                identifier_type=family,
                value=value,
                scope=f"Kubernetes · {kind} · {facts.get('cluster_uid')}",
            )


@dataclass
class Entry:
    asset: Asset
    subject: str
    identifiers: list[AssetIdentifier]
    passive: Device | None
    kubernetes: bool
    infrastructure: bool
    fields: str
    preview: dict
    detail: dict

    def matches(self, query: str) -> bool:
        return query in self.fields or (len(query) >= 4 and query in str(self.asset.id))


def unassociated(ids, interfaces):
    # Only remove exact scoped triples from the unassociated view. In
    # particular, a neighbor scope names the collector port, never a
    # remote interface. Keep every identifier in the raw paged API.
    grouped = set()
    for link in interfaces:
        grouped.add((link.scope, "interface", link.name))
        grouped.add((link.scope, "mac_address", link.mac))
        grouped.update((link.scope, "ipv6" if ":" in ip else "ipv4", ip) for ip in link.addresses)
    return [
        i
        for i in ids
        if i.identifier_type in ("interface", "mac_address", "ipv4", "ipv6", "hostname", "fqdn")
        and (i.scope, i.identifier_type, i.value) not in grouped
    ]


class Catalog:
    """Build once per database revision, using this app's offline hint tables."""

    def __init__(self, records, vendors):
        self.records = records
        self.vendors = vendors

    def __call__(self, repo: Repositories) -> dict[UUID, Entry]:
        labels = repo.display_names()
        evidence = repo.cached(Evidence)
        links = defaultdict(list)
        rows = {}
        for device in project(repo):
            if device.asset_id:
                links[device.asset_id].append(device)
                continue
            key = inventory_id(device)
            asset = Asset(
                id=key,
                name=device.hardware or device.id,
                asset_type="network_device",
                first_seen=device.history[-1].observed_at,
                last_seen=device.history[0].observed_at,
            )
            rows[key] = self.entry(asset, labels, evidence, [device], passive=device)
        for asset, provider in repo.inventory():
            rows[asset.id] = self.entry(asset, labels, evidence, links[asset.id], provider=provider)
        return rows

    def entry(
        self,
        asset: Asset,
        labels,
        evidence: Evidence,
        devices: list[Device],
        *,
        passive: Device | None = None,
        provider: str | None = None,
    ) -> Entry:
        """Keep display state separate from identity. Hide labels on disputed links."""
        kube = provider == "kubernetes"
        local = provider == "interfaces" and asset.attributes.get("execution_host") is True
        subject = "link:" + passive.id if passive else "asset:" + str(asset.id)
        editable = not passive or bool(passive.hardware and not passive.ambiguous)
        alias, revision = labels.get(subject, (None, 0))
        held_alias = None
        if not editable:
            held_alias, alias = alias, None
        links = evidence.interfaces
        interfaces = list(links.by_asset.get(asset.id, ()))
        if passive:
            interfaces = [links.by_event[e.id] for e in passive.history if e.id in links.by_event]
        interfaces.sort(key=lambda i: (i.category, i.name))
        associations = []
        ids = list(asset.identifiers)
        fields = [asset.name, asset.manufacturer, asset.model, *asset.aliases]
        if kube:
            ids.extend(reported(asset))
            facts = asset.attributes
            fields.extend(facts.get(k) for k in ("namespace", "kind", "system_uuid", "cluster_uid"))
            fields.extend(c["name"] for c in facts.get("containers", []))
            fields.extend(r.get("host") for r in facts.get("routes", []))
        hints = []
        for device in devices:
            candidates = names(device, self.records)
            link_alias = labels.get("link:" + device.id, (None, 0))[0]
            if device.asset_id and link_alias:
                fields.append(link_alias)
            if (
                device.confirmed_address
                or (device.asset_id and link_alias)
                or device.possible
                or device.claims
            ):
                associations.append(
                    dict(
                        key=device.id,
                        scope=device.scope,
                        alias=link_alias if device.asset_id else None,
                        confirmed_address=device.confirmed_address,
                        binding_source=device.binding_source,
                        possible=[key for key in device.possible if key != asset.id][:20],
                        claims=device.claims,
                    )
                )
            fields.extend([device.scope, device.id, *(n.value for n in candidates)])
            if not device.ambiguous:
                hints.extend(
                    n
                    for n in candidates
                    if n.address not in device.services
                    and n.address not in device.historical
                    and (n.source != "resolver" or device.sources[n.address].id == n.observation)
                )
            if device.asset_id:
                # Include linked history in search without treating every old
                # neighbor report as an identifier asserted by this asset.
                fields.extend(
                    [*device.addresses, device.hardware, vendor(device.hardware, self.vendors)]
                )
            else:
                if device.hardware:
                    ids.append(
                        AssetIdentifier(
                            identifier_type="mac_address", value=device.hardware, scope=device.scope
                        )
                    )
                for ip in device.ordered:
                    ids.append(
                        AssetIdentifier(
                            identifier_type="ipv6" if ":" in ip else "ipv4",
                            value=ip,
                            scope=device.scope,
                        )
                    )
                for n in candidates:
                    ids.append(
                        AssetIdentifier(
                            identifier_type="hostname",
                            value=n.value,
                            scope=n.source + " · " + device.scope,
                        )
                    )
        ips = addresses(i.value for i in ids if i.identifier_type in ("ipv4", "ipv6"))
        if passive:
            ips = passive.ordered
        elif interfaces or local:
            # The durable identifier union includes retired links. Only
            # same-run assignments are eligible for the host summary.
            ips = links.preferred(interfaces)
        elif kube and asset.asset_type == "compute_node":
            internal = set(asset.attributes.get("addresses", {}).get("InternalIP", []))
            ips = addresses(ips, {ip: (evidence.service(ip), ip not in internal) for ip in ips})
        macs = [i.value for i in ids if i.identifier_type == "mac_address"]
        if interfaces:
            macs = [i.mac for i in interfaces if i.mac and (not ips or ips[0] in i.addresses)]
        elif kube:
            macs.extend(d.hardware for d in devices if d.confirmed_address)
        owners = [vendor(m, self.vendors) for m in macs]
        fields.extend(owners)
        fields.extend(m.replace(":", "") for m in macs)
        for item in ids:
            fields.extend([item.value, item.scope])
        # An unnamed reconciled asset can carry its strong key as the original name.
        fallback = passive or any(
            i.value == asset.name
            and i.identifier_type in ("provider_id", "system_uuid", "serial_number")
            for i in ids
        )
        discovered = None if fallback else asset.name
        if not passive:
            for kind in ("hostname", "fqdn"):
                discovered = discovered or next(
                    (i.value for i in ids if i.identifier_type == kind), None
                )
        if not discovered and hints:
            best = min(
                hints,
                key=lambda n: (
                    n.source == "resolver",
                    not n.observation,
                    -(n.confidence or 0),
                    n.address not in ips[:1],
                    -n.observed_at.timestamp(),
                    n.value,
                ),
            )
            discovered = best.value
        # Do not name a neighbor after a Service that happens to use its MAC.
        candidates = [ip for ip in ips if not passive or ip not in passive.services]
        discovered = (
            discovered
            or next((ip for ip in candidates if not ip_address(ip).is_link_local), None)
            or next(iter(candidates), None)
            or next(iter(macs), None)
            or ("Local host · " + str(asset.id)[:8] if local else asset.name)
        )
        fields.extend([alias, discovered])
        families = {ip_address(ip).version for ip in ips}
        aliases = {a["alias"] for a in associations if a["alias"]}
        if alias:
            aliases.add(alias)
        context = None
        if passive and ips:
            if ips[0] in passive.historical:
                context = "Historical association"
            elif ips[0] in passive.services:
                context = "Service overlap · ownership unresolved"
            elif passive.sources[ips[0]].provider_id == "neighbors":
                context = "Neighbor · ownership unresolved"
        preview = dict(
            display_name=alias or discovered,
            discovered_name=discovered,
            alias=alias,
            revision=revision,
            editable=editable,
            local_host=local,
            identity=passive.identity if passive else "verified",
            network_key=passive.id if passive else None,
            addresses=ips[: len(families)],
            address_count=len(ips),
            possible_match=any(a["possible"] for a in associations),
            address_context=context,
            hardware=next(iter(macs), None),
            vendor=next(iter(owners), None),
        )
        infrastructure = asset.asset_type not in {
            "workload",
            "container",
            "service",
            "application",
            "database",
            "endpoint",
        } and not (kube and asset.asset_type == "storage")
        return Entry(
            asset,
            subject,
            ids,
            passive,
            kube,
            infrastructure,
            "\n".join(v.casefold() for v in fields if isinstance(v, str)),
            preview,
            dict(
                interfaces=interfaces,
                unassociated=unassociated(ids, interfaces),
                associations=associations,
                held_alias=held_alias,
                alias_conflict=len(aliases) > 1,
            ),
        )


def search_term(raw):
    value = raw.strip().casefold()
    if re.fullmatch(r"(?:[a-f0-9]{2}-){5}[a-f0-9]{2}", value):
        return value.replace("-", ":")
    try:
        return str(ip_address(value))
    except ValueError:
        return value
