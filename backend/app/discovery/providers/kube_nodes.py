"""Allowlisted fields from core/v1 Node objects."""

import re
from ipaddress import ip_address
from typing import Literal
from urllib.parse import quote
from uuid import UUID

from kubernetes.utils.quantity import parse_quantity
from pydantic import BaseModel, Field

from app.discovery.execution import DiscoveryError
from app.domain.assets import AssetIdentifier
from app.domain.observations import AssetObservation


def uid(value):
    try:
        parsed = UUID(str(value))
        if parsed.int not in (0, 2**128 - 1):
            return str(parsed)
    except ValueError:
        pass
    return None


class NodeFacts(BaseModel):
    cluster_uid: str | None
    node_uid: str | None
    system_uuid: str | None
    roles: list[str]
    readiness: Literal["ready", "not_ready", "unknown"]
    addresses: dict[str, list[str]]
    os: str | None
    image: str | None
    architecture: str | None
    kernel: str | None
    kubelet: str | None
    runtime: str | None
    capacity: dict[str, str]
    allocatable: dict[str, str]
    cordoned: bool = Field(strict=True)
    taints: list[str]


def resources(values):
    result = {}
    for key, value in values.items():
        if key not in ("cpu", "memory", "ephemeral-storage") and not re.fullmatch(
            r"[a-z0-9.-]{1,253}/[a-zA-Z0-9._-]{1,63}", key
        ):
            continue
        if len(result) >= 64 or not re.fullmatch(
            r"\+?(?:\d{1,20}(?:\.\d{0,12})?|\.\d{1,12})(?:[eE][+-]?\d{1,2}|[numkMGTPE]|[KMGTPE]i)?",
            str(value),
        ):
            raise ValueError
        amount = parse_quantity(value)
        if amount > 2**63 - 1:
            raise ValueError
        result[key] = format(amount, "f")
    return result


def node(item, cluster_uid, provenance):
    metadata = item["metadata"]
    name = metadata["name"]
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,252}", name):
        raise ValueError
    node_uid = uid(metadata.get("uid"))
    state = item.get("status", {})
    info = state.get("nodeInfo", {})
    spec = item.get("spec", {})

    def field(key):
        value = info.get(key)
        return (
            value
            if isinstance(value, str) and value.isprintable() and 0 < len(value) <= 160
            else None
        )

    roles = set()
    for key, value in metadata.get("labels", {}).items():
        if key.startswith("node-role.kubernetes.io/"):
            role = key.split("/", 1)[1]
        elif key == "kubernetes.io/role":
            role = value
        else:
            continue
        if re.fullmatch(r"[a-zA-Z0-9._-]{1,63}", role):
            roles.add(role)
    conditions = [c.get("status") for c in state.get("conditions", []) if c.get("type") == "Ready"]
    readiness = (
        "ready" if conditions == ["True"] else "not_ready" if conditions == ["False"] else "unknown"
    )
    addresses = {"InternalIP": [], "ExternalIP": []}
    dns = []
    for address in state.get("addresses", []):
        if address["type"] in {"Hostname", "InternalDNS", "ExternalDNS"}:
            value = address.get("address")
            if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]{0,252}", value):
                dns.append(
                    AssetIdentifier(
                        identifier_type="hostname" if address["type"] == "Hostname" else "fqdn",
                        value=value,
                        scope=f"Kubernetes · {address['type']} · {cluster_uid}",
                    )
                )
        if address["type"] in addresses and "%" not in address["address"]:
            addresses[address["type"]].append(str(ip_address(address["address"])))
    taints = [
        t["key"] + ":" + t["effect"]
        for t in spec.get("taints", [])
        if t.get("effect") in ("NoSchedule", "NoExecute", "PreferNoSchedule")
        and re.fullmatch(r"[a-zA-Z0-9._/-]{1,317}", t["key"])
    ]
    facts = NodeFacts(
        cluster_uid=cluster_uid,
        node_uid=node_uid,
        system_uuid=uid(info.get("systemUUID")),
        roles=sorted(roles)[:32],
        readiness=readiness,
        addresses=addresses,
        os=field("operatingSystem"),
        image=field("osImage"),
        architecture=field("architecture"),
        kernel=field("kernelVersion"),
        kubelet=field("kubeletVersion"),
        runtime=field("containerRuntimeVersion"),
        capacity=resources(state.get("capacity", {})),
        allocatable=resources(state.get("allocatable", {})),
        cordoned=spec.get("unschedulable", False),
        taints=taints[:64],
    )
    key = AssetIdentifier(identifier_type="hostname", value=name, scope=cluster_uid)
    if cluster_uid and node_uid:
        key = AssetIdentifier(
            identifier_type="provider_id", value=node_uid, scope="node:" + cluster_uid
        )
    return AssetObservation(
        **provenance,
        name=name,
        asset_type="compute_node",
        identifiers=[key, *dns],
        operating_system=facts.image or facts.os,
        attributes=facts.model_dump(),
    )


def inventory(get, root, provenance, errors):
    nodes = []
    token = ""
    root.attributes["nodes_complete"] = False
    try:
        for _ in range(10):
            path = "/api/v1/nodes?limit=50"
            if token:
                path += "&continue=" + quote(token, safe="")
            page = get(path)
            if not isinstance(page["items"], list) or len(page["items"]) > 50:
                raise ValueError
            for item in page["items"]:
                try:
                    obs = node(item, root.attributes["cluster_uid"], provenance)
                    nodes.append(obs)
                    if not obs.attributes["node_uid"]:
                        raise ValueError
                except (ValueError, KeyError, TypeError, AttributeError):
                    if not any(e.code == "invalid_response" for e in errors):
                        errors.append(
                            DiscoveryError(
                                code="invalid_response", message="Incomplete node evidence"
                            )
                        )
            token = page.get("metadata", {}).get("continue", "")
            if not token:
                root.attributes["nodes_complete"] = not any(
                    e.code == "invalid_response" for e in errors
                )
                return nodes
            if not isinstance(token, str) or len(token) > 4096:
                raise ValueError
    except Exception:
        pass
    errors.append(DiscoveryError(code="unavailable", message="Incomplete node list"))
    return nodes
