"""Persistent, installation-scoped dashboard bookmarks."""

import json
import re
from hashlib import sha256
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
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
    icon: str = Field(default="server", pattern=r"^(server|shield|wifi|cloud|cpu|box)$")
    favorite: bool = False
    pinned: bool = False
    hidden: bool = False
    order: int = Field(default=0, ge=0, le=1000000)
    source: Literal["manual", "kubernetes"] = "manual"
    hostname: str = Field(default="", max_length=253)
    tags: list[Annotated[str, Field(max_length=64)]] = Field(default_factory=list, max_length=20)
    health_target: str = Field(default="", max_length=128)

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


def discovered_services(repo):
    rows, _, _ = repo.cached(snapshots)
    entries = {}
    seen_urls = set()
    _, nodes = repo.cached(latest)
    for row in sorted(
        rows, key=lambda row: (row["instance"], row["kind"], row["namespace"] or "", row["name"])
    ):
        facts = row["facts"]
        if row["kind"] not in {"Service", "Ingress"}:
            continue
        endpoints = []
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
                    endpoints.append(f"{scheme}://{host}{path}")
        elif facts.get("health") == "LoadBalancer":
            for address in facts.get("load_balancer_ips", []) + facts.get("virtual_ips", []):
                host = f"[{address}]" if ":" in address else address
                for port in facts.get("ports", []):
                    if port.get("protocol") == "TCP" and port.get("port") in (80, 443):
                        scheme = "https" if port["port"] == 443 else "http"
                        endpoints.append(f"{scheme}://{host}")
        elif facts.get("health") == "NodePort":
            for node in nodes:
                if node.instance != row["instance"] or node.run != row["run"]:
                    continue
                for address in node.addresses.get("ExternalIP", []) or node.addresses.get(
                    "InternalIP", []
                ):
                    host = f"[{address}]" if ":" in address else address
                    for port in facts.get("ports", []):
                        if (
                            port.get("protocol") == "TCP"
                            and port.get("port") in (80, 443)
                            and port.get("node_port")
                        ):
                            scheme = "https" if port["port"] == 443 else "http"
                            endpoints.append(f"{scheme}://{host}:{port['node_port']}")
        for url in sorted(set(endpoints)) or [""]:
            endpoint_key = (row["instance"], url.rstrip("/"))
            if url and endpoint_key in seen_urls:
                continue
            if url:
                seen_urls.add(endpoint_key)
            identity = [row["instance"], row["namespace"], row["name"], row["kind"], url]
            key = sha256(json.dumps(identity).encode()).hexdigest()
            entry = DashboardService(
                id=key,
                name=row["name"][:120],
                url=url,
                source="kubernetes",
                category="Kubernetes",
                icon="cloud",
                description="Inferred endpoint; reachability unverified"
                if url
                else "Internal or no browser endpoint observed",
            ).model_dump()
            entries[key] = entry
    return entries


def reconciled_services(repo):
    entries = discovered_services(repo)
    for row in repo.dashboard_services():
        if row.get("source") == "manual" or row["id"] in entries:
            entries[row["id"]] = DashboardService.model_validate(row).model_dump()
    return sorted(entries.values(), key=lambda row: (not row["pinned"], row["order"], row["id"]))


@router.get("/health")
async def health_evidence(request: Request) -> dict:
    return {
        key: None
        if sample is None
        else {"available": sample.available, "checked_at": sample.checked_at}
        for key, sample in request.app.state.monitor.latest.items()
    }


@router.get("")
async def list_services(storage: Store) -> list[dict]:
    return await storage.transact(reconciled_services)


@router.put("")
async def save_service(service: DashboardService, storage: Store) -> dict:
    if not service.name or not service.category or (service.source == "manual" and not service.url):
        raise HTTPException(422, "Name, category and browser URL are required")
    data = service.model_dump()
    await storage.transact(lambda repos: repos.save_dashboard_service(service.id, json.dumps(data)))
    return data


@router.delete("/{service_id}", status_code=204)
async def delete_service(service_id: str, storage: Store) -> None:
    if not re.fullmatch(r"[\w-]{1,64}", service_id):
        raise HTTPException(404, "Service not found")
    await storage.transact(lambda repos: repos.delete_dashboard_service(service_id))
