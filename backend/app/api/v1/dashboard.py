"""Persistent, installation-scoped dashboard bookmarks."""

import base64
import binascii
import json
import re
from hashlib import sha256
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.v1.operations import authorize
from app.inventory.compute import latest
from app.inventory.resources import snapshots

router = APIRouter(
    prefix="/dashboard/services", tags=["dashboard"], dependencies=[Depends(authorize)]
)


class DashboardService(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(
        default_factory=lambda: str(uuid4()), min_length=1, max_length=64, pattern=r"^[\w-]+$"
    )
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(default="", max_length=2048)
    category: str = Field(default="Applications", min_length=1, max_length=64)
    description: str = Field(default="", max_length=240)
    icon: str = Field(
        default="auto",
        max_length=4096,
        pattern=r"^(auto|server|shield|wifi|cloud|cpu|box|firewall|router|storage|github|proxmox|n8n|ollama|rancher|grafana|prometheus|roguespyder|custom:[A-Za-z0-9]{1,4}|png:[A-Za-z0-9+/]+={0,2})$",
    )
    favorite: bool = False
    pinned: bool = False
    hidden: bool = False
    order: int = Field(default=0, ge=0, le=1000000)
    source: Literal["manual", "kubernetes"] = "manual"
    hostname: str = Field(default="", max_length=253)
    tags: list[Annotated[str, Field(max_length=64)]] = Field(default_factory=list, max_length=20)
    health_target: str = Field(default="", max_length=128)
    endpoint_type: Literal["browser", "api", "internal"] = "browser"

    @field_validator("icon")
    @classmethod
    def validate_icon(cls, value: str) -> str:
        if value.startswith("png:"):
            try:
                image = base64.b64decode(value[4:], validate=True)
            except binascii.Error as exc:
                raise ValueError("Invalid PNG icon") from exc
            if (
                len(image) < 33
                or image[:16] != bytes.fromhex("89504e470d0a1a0a0000000d49484452")
                or not 1 <= int.from_bytes(image[16:20], "big") <= 48
                or not 1 <= int.from_bytes(image[20:24], "big") <= 48
            ):
                raise ValueError("Expected a PNG icon no larger than 48 pixels")
        return value

    @field_validator("name", "category", "description", "hostname", "health_target")
    @classmethod
    def clean_text(cls, value: str) -> str:
        if any(ord(char) < 32 for char in value):
            raise ValueError("Control characters are not allowed")
        return value.strip()

    @field_validator("url")
    @classmethod
    def valid_url(cls, value: str) -> str:
        if any(ord(char) < 32 or char.isspace() or char == chr(92) for char in value):
            raise ValueError("Invalid URL characters")
        if not value:
            return value
        parts = urlsplit(value)
        if (
            parts.scheme not in {"http", "https"}
            or not parts.hostname
            or parts.username
            or parts.password
        ):
            raise ValueError("A valid HTTP or HTTPS URL without credentials is required")
        try:
            parts.port
        except ValueError as exc:
            raise ValueError("Invalid URL port") from exc
        return value


async def store(request: Request):
    return request.app.state.discovery.store


Store = Annotated[object, Depends(store)]


def web_scheme(port):
    """Recognize conventional web ports and explicit HTTP port names."""
    if port.get("protocol") != "TCP":
        return None
    name = port.get("name") or ""
    if port.get("port") == 443 or name.startswith("https"):
        return "https"
    if port.get("port") == 80 or name.startswith("http"):
        return "http"
    return None


def endpoint_type(name, path=""):
    if re.search(r"(^|[-_.])api($|[-_.])", name) or path == "/api" or path.startswith("/api/"):
        return "api"
    return "browser"


def service_endpoints(row, nodes):
    facts = row["facts"]
    if row["kind"] == "Ingress":
        for route in facts.get("routes", []):
            host = route.get("host")
            path = route.get("path") or "/"
            if (
                host
                and "*" not in host
                and "*" not in path
                and route.get("mode") in {"Exact", "Prefix"}
            ):
                scheme = "https" if host in facts.get("tls_hosts", []) else "http"
                yield (
                    ("ingress", host, path),
                    f"{scheme}://{host}{path}",
                    endpoint_type(route["service"], path),
                )
        return
    targets = []
    for external in facts.get("external_ips", []):
        for port in facts.get("ports", []):
            scheme = web_scheme(port) or (
                "http" if port.get("protocol") == "TCP" and port.get("name") else None
            )
            number = port.get("port")
            if scheme and isinstance(number, int):
                host = f"[{external}]" if ":" in external else external
                suffix = "" if (scheme, number) in {("http", 80), ("https", 443)} else f":{number}"
                yield (
                    ("external", external, port.get("name") or number),
                    f"{scheme}://{host}{suffix}",
                    endpoint_type(port.get("name") or row["name"]),
                )
    if facts.get("health") == "LoadBalancer":
        addresses = facts.get("load_balancer_ips", []) + facts.get("virtual_ips", [])
        if addresses:
            # A stable service-port card uses one deterministic observed address.
            targets.append(("load-balancer", sorted(addresses)[0]))
    elif facts.get("health") == "NodePort":
        for node in nodes:
            if node.instance == row["instance"] and node.run == row["run"]:
                addresses = node.addresses.get("ExternalIP", []) or node.addresses.get(
                    "InternalIP", []
                )
                if addresses:
                    targets.append((node.name, sorted(addresses)[0]))
    for target, address in targets:
        host = f"[{address}]" if ":" in address else address
        for port in facts.get("ports", []):
            scheme = web_scheme(port)
            number = (
                port.get("node_port") if facts.get("health") == "NodePort" else port.get("port")
            )
            if not scheme or not isinstance(number, int):
                continue
            suffix = "" if (scheme, number) in {("http", 80), ("https", 443)} else f":{number}"
            yield (
                (target, port.get("name") or port["port"]),
                f"{scheme}://{host}{suffix}",
                (endpoint_type(port.get("name") or row["name"])),
            )


def display_name(name):
    """Present recognizable workloads by product while retaining source identity in the ID."""
    value = re.sub(r"[-_.]+", " ", name).strip()
    rules = (
        (r"(?i)(^| )ollama($| )", "Ollama"),
        (r"(?i)(^| )n8n($| )", "n8n"),
        (r"(?i)(^| )grafana($| )", "Grafana"),
        (r"(?i)(^| )rancher($| )", "Rancher"),
        (r"(?i)(^| )traefik($| )", "Traefik"),
        (r"(?i)(^| )homepage($| )", "Homepage"),
        (r"(?i)roguespyder.*ops|ops.*roguespyder", "RogueSpyder Ops"),
        (r"(?i)(^| )prometheus($| )", "Prometheus"),
        (r"(?i)(^| )alertmanager($| )", "Alertmanager"),
    )
    for pattern, label in rules:
        if re.search(pattern, value):
            return label
    return " ".join(
        word.upper() if word.lower() == "api" else word.capitalize() for word in value.split()
    )


def discovered_services(repo, include_internal=False):
    rows, _, _ = repo.cached(snapshots)
    entries = {}
    seen_endpoints = {}
    _, nodes = repo.cached(latest)
    for row in sorted(
        rows, key=lambda row: (row["instance"], row["kind"], row["namespace"] or "", row["name"])
    ):
        if row["kind"] not in {"Service", "Ingress"}:
            continue
        endpoints = list(service_endpoints(row, nodes))
        if not endpoints and include_internal:
            endpoints = [(("internal",), "", "internal")]
        for slot, url, kind in endpoints:
            app_name = display_name(row["name"])
            normalized = re.sub(r"(?i)(?:-http|-https)$", "", row["name"])
            app_key = (
                row["instance"],
                row["namespace"],
                normalized,
            )
            prior = None
            if url:
                current = urlsplit(url)
                current_endpoint = (
                    row["instance"],
                    current.hostname,
                    current.path.rstrip("/") or "/",
                )
                prior = next(
                    (
                        key
                        for (seen_app, seen_endpoint), key in seen_endpoints.items()
                        if seen_app[0:2] == app_key[0:2]
                        and seen_app[2].casefold() == app_key[2].casefold()
                        and seen_endpoint == current_endpoint
                    ),
                    None,
                )
            if prior:
                old = entries[prior]
                # HTTPS and explicit host routes win equivalent inferred addresses.
                if url.startswith("https://") or (
                    row["kind"] == "Ingress" and old["url"].startswith("http://")
                ):
                    entries.pop(prior, None)
                    for seen_key, seen_value in list(seen_endpoints.items()):
                        if seen_value == prior:
                            seen_endpoints.pop(seen_key)
                else:
                    continue
            identity = [row["instance"], row["namespace"], row["name"], row["kind"], slot]
            key = sha256(json.dumps(identity).encode()).hexdigest()
            entry = DashboardService(
                id=key,
                name=row["name"][:120],
                url=url,
                endpoint_type=kind,
                source="kubernetes",
                category="Kubernetes",
                icon="auto",
                description="Inferred endpoint; reachability unverified"
                if url
                else "Internal or no browser endpoint observed",
            ).model_dump()
            entry["name"] = app_name[:120]
            if url:
                current = urlsplit(url)
                endpoint_identity = (
                    row["instance"],
                    current.hostname,
                    current.path.rstrip("/") or "/",
                )
                seen_endpoints[(app_key, endpoint_identity)] = key
            entries[key] = entry
    return entries


def reconciled_services(repo, include_internal=False):
    entries = discovered_services(repo, include_internal)
    for row in repo.dashboard_services():
        if row.get("source") == "manual":
            entries[row["id"]] = DashboardService.model_validate(row).model_dump()
        elif row["id"] in entries:
            # Store only fields differing from discovery, so endpoint evidence can change.
            fields = row.get("overrides", row)
            entries[row["id"]] = DashboardService.model_validate(
                {**entries[row["id"]], **fields}
            ).model_dump()
    return sorted(entries.values(), key=lambda row: (not row["pinned"], row["order"], row["id"]))


def persist_service(repo, service):
    data = service.model_dump()
    if service.source == "kubernetes":
        base = discovered_services(repo).get(service.id)
        if base is None:
            raise HTTPException(404, "Discovered service not found")
        data = {
            "id": service.id,
            "source": service.source,
            "overrides": {key: value for key, value in data.items() if value != base[key]},
        }
    repo.save_dashboard_service(service.id, json.dumps(data))


@router.get("/health")
async def health_evidence(request: Request) -> dict:
    return {
        key: None
        if sample is None
        else {"available": sample.available, "checked_at": sample.checked_at}
        for key, sample in request.app.state.monitor.latest.items()
    }


@router.get("")
async def list_services(
    storage: Store, include_internal: bool = Query(default=False)
) -> list[dict]:
    return await storage.transact(lambda repo: reconciled_services(repo, include_internal))


@router.put("")
async def save_service(service: DashboardService, storage: Store) -> dict:
    if not service.name or not service.category or (service.source == "manual" and not service.url):
        raise HTTPException(422, "Name, category and browser URL are required")
    data = service.model_dump()
    await storage.transact(lambda repos: persist_service(repos, service))
    return data


@router.delete("/{service_id}", status_code=204)
async def delete_service(service_id: str, storage: Store) -> None:
    if not re.fullmatch(r"[\w-]{1,64}", service_id):
        raise HTTPException(404, "Service not found")
    await storage.transact(lambda repos: repos.delete_dashboard_service(service_id))
