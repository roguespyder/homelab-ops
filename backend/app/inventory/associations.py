"""Reversible passive associations. Never write through to the identity repository."""

from app.inventory.addresses import Evidence, addresses


def associate(device, evidence: Evidence):
    """A neighbor row is a scoped cache key, not an inventory of owned addresses.

    Require an independently supplied, object-specific binding AND a current
    InternalIP. Neither a repeated IP/MAC pair nor a resolver result is proof.
    Keep the complete set of competing claims for review even after a match.
    """
    links = evidence.interfaces
    current = set()
    overlaps = set()
    possible = set()
    ranks = {}
    for ip, event in device.sources.items():
        live = evidence.current(event)
        if live:
            current.add(ip)
        else:
            device.historical.add(ip)
        service = evidence.service(ip)
        nodes = evidence.nodes.get(ip, ())
        if service:
            device.services.add(ip)
        device.claims.extend(evidence.claims.get(ip, ()))
        possible.update(n.asset_id for n in nodes if n.asset_id)
        if live and not service:
            overlaps.update(n.id for n in nodes)
        rank = links.ranks.get(event.id, {}).get(ip)
        internal = any(ip in n.attributes["addresses"].get("InternalIP", []) for n in nodes)
        ranks[ip] = (not live, service, rank is None, not internal, not nodes, rank or ())
    device.ordered = addresses(device.addresses, ranks)
    device.possible = sorted(possible)
    if device.asset_id or device.ambiguous or not device.hardware or device.instance != "local":
        return
    if (
        len(overlaps) != 1
        or len(possible) != 1
        or any(e.provider_id != "neighbors" for e in device.history)
    ):
        return
    owner = device.possible[0]
    if evidence.bindings.get((device.scope, device.hardware)) != {owner}:
        return
    for ip in device.ordered:
        if ip not in current or ip in device.services:
            continue
        source = device.sources[ip]
        if source.discovery_run_id not in evidence.recorded or set(
            source.attributes.get("states", [])
        ) & {
            "FAILED",
            "INCOMPLETE",
        }:
            continue
        for node in evidence.nodes.get(ip, ()):
            facts = node.attributes
            if (
                node.asset_id != owner
                or (node.discovery_run_id, facts.get("cluster_uid"))
                not in evidence.complete_clusters
                or not facts.get("node_uid")
                or not facts.get("cluster_uid")
                or ip not in facts["addresses"].get("InternalIP", [])
            ):
                continue
            system = facts.get("system_uuid")
            if len(evidence.systems[owner]) > 1 or (system and len(evidence.machines[system]) > 1):
                continue
            device.asset_id = owner
            device.confirmed_address = ip
            device.binding_source = (
                "Operator binding"
                if any(
                    link.get("scope") == device.scope and link.get("mac") == device.hardware
                    for link in facts.get("operator_links", [])
                    if isinstance(link, dict)
                )
                else "Scoped interface"
            )
            return
