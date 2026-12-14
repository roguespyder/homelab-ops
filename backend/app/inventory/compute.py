"""Logical membership and machine candidates from reconciled observation history."""

from collections import defaultdict
from datetime import datetime
from uuid import UUID, uuid5

from app.discovery.providers.kube_nodes import NodeFacts
from app.domain.assets import AssetIdentifier
from app.domain.relationships import AssetRelationship
from app.inventory.catalog import inventory_id
from app.inventory.kube_health import Assessment
from app.inventory.network import project


class Node(NodeFacts):
    name: str
    display_name: str | None = None
    representative: list[str] = []
    instance: str
    cluster: str
    observed_at: datetime
    observation: UUID
    run: UUID
    asset_id: UUID | None
    membership: AssetRelationship | None
    machine: UUID | None = None
    machine_status: str = "unresolved"
    passive_candidates: list[str] = []
    candidate_links: list[dict] = []
    confirmed_links: list[dict] = []
    assessment: Assessment | None = None
    pods: list[dict] = []


def latest(repo):
    clusters = {}
    history = []
    pods = defaultdict(list)
    machines = defaultdict(set)
    for obs in repo.compute_history():
        if obs.asset_type == "cluster":
            clusters.setdefault(obs.provider_instance_id, obs)
        elif obs.attributes.get("kind") == "Pod" and obs.attributes.get("node"):
            a = obs.attributes
            pods[
                obs.provider_instance_id, obs.discovery_run_id, a["cluster_uid"], a["node"]
            ].append(
                dict(
                    name=obs.name,
                    observation=obs.id,
                    reason="node assignment",
                    basis="reference",
                    namespace=a["namespace"],
                    asset_id=obs.asset_id,
                    containers=[c["name"] for c in a["containers"]],
                    gpu_resources=[
                        dict(container=c["name"], field=field, resource=k, value=v)
                        for c in a["containers"]
                        for field in ("requests", "limits")
                        for k, v in c.get("spec", {}).get(field, {}).items()
                        if k.endswith("/gpu")
                    ],
                )
            )
        elif obs.asset_type == "compute_node":
            history.append(obs)
            if obs.asset_id and obs.attributes.get("system_uuid"):
                machines[obs.asset_id].add(obs.attributes["system_uuid"])
    names = defaultdict(int)
    for obs in history:
        names[obs.provider_instance_id, obs.discovery_run_id, obs.name] += 1
    addresses = defaultdict(set)
    candidates = {}
    confirmed = defaultdict(list)
    if history:
        for device in project(repo):
            candidates[device.id] = device
            if device.confirmed_address:
                confirmed[device.asset_id].append(
                    dict(key=device.id, scope=device.scope, address=device.confirmed_address)
                )
            for address in device.addresses:
                addresses[address].add(device.id)
    nodes = []
    claims = defaultdict(set)
    for obs in history:
        root = clusters.get(obs.provider_instance_id)
        if (
            not root
            or obs.discovery_run_id != root.discovery_run_id
            or obs.attributes["cluster_uid"] != root.attributes["cluster_uid"]
        ):
            continue
        membership = None
        if obs.asset_id and root.asset_id:
            membership = AssetRelationship(
                id=uuid5(obs.id, "member_of"),
                source_asset_id=obs.asset_id,
                target_asset_id=root.asset_id,
                relationship_type="member_of",
                provider_id=obs.provider_id,
                provider_instance_id=obs.provider_instance_id,
                observed_at=obs.observed_at,
                attributes={"run": str(obs.discovery_run_id), "observation": str(obs.id)},
            )
        row = Node(
            pods=pods[
                obs.provider_instance_id,
                obs.discovery_run_id,
                obs.attributes["cluster_uid"],
                obs.name,
            ]
            if root.asset_id
            and obs.asset_id
            and names[obs.provider_instance_id, obs.discovery_run_id, obs.name] == 1
            else [],
            **obs.attributes,
            name=obs.name,
            instance=obs.provider_instance_id,
            cluster=root.name,
            observed_at=obs.observed_at,
            observation=obs.id,
            run=obs.discovery_run_id,
            asset_id=obs.asset_id,
            membership=membership,
        )
        row.passive_candidates = sorted(
            {
                key
                for group in row.addresses.values()
                for address in group
                for key in addresses[address]
                if not (
                    candidates[key].confirmed_address and candidates[key].asset_id == row.asset_id
                )
            }
        )[:20]
        row.confirmed_links = confirmed[row.asset_id]
        for key in row.passive_candidates:
            device = candidates[key]
            row.candidate_links.append(
                dict(
                    asset_id=inventory_id(device),
                    scope=device.scope,
                    identity=device.identity,
                    addresses=sorted(
                        device.addresses.intersection(
                            ip for values in row.addresses.values() for ip in values
                        )
                    ),
                )
            )
        if row.system_uuid:
            claims[row.system_uuid].add(row.observation)
        nodes.append(row)
    for row in nodes:
        if len(machines[row.asset_id]) > 1:
            row.machine_status = "conflicting"
        elif row.system_uuid:
            candidates = repo.matching(
                AssetIdentifier(identifier_type="system_uuid", value=row.system_uuid)
            )
            if len(claims[row.system_uuid]) > 1 or len(candidates) > 1:
                row.machine_status = "ambiguous"
            elif (
                candidates
                and candidates[0].asset_type in ("physical_host", "virtual_machine", "hypervisor")
                and row.asset_id
            ):
                row.machine = candidates[0].id
                row.machine_status = "matched"
    return clusters, nodes
