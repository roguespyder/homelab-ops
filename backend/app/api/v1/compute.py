from collections import Counter
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.api.v1.operations import Limit, Offset, Service, authorize, read
from app.discovery.providers.kube_resources import APPLICATIONS
from app.discovery.providers.kubernetes import Kubernetes
from app.inventory import kube_health as health
from app.inventory.compute import Node, latest
from app.inventory.resources import snapshots

router = APIRouter(dependencies=[Depends(authorize)])


class Cluster(BaseModel):
    assessment: health.Assessment
    observation: UUID | None
    instance: str
    name: str
    configured: bool
    asset_id: UUID | None = None
    observed_at: datetime | None = None
    run: UUID | None = None
    cluster_uid: str | None = None
    version: str | None = None
    platform: str | None = None
    distribution_hint: str | None = None
    capabilities: list[str] = []
    connected: bool | None = None
    nodes: int = 0
    ready: int = 0
    nodes_complete: bool = False


@router.get("/inventory/clusters")
async def clusters(
    service: Service, asset_id: UUID | None = None, limit: Limit = 50, offset: Offset = 0
) -> list[Cluster]:
    configured = {
        p.config.id: p.config.name
        for p in service.registry.list_providers()
        if isinstance(p, Kubernetes)
    }
    history, nodes = await read(service, lambda repo: repo.cached(latest))
    rows = []
    keys = sorted(configured.keys() | history.keys())
    if asset_id:
        keys = [k for k in keys if k in history and history[k].asset_id == asset_id]
    for key in keys[offset : offset + limit]:
        obs = history.get(key)
        members = [n for n in nodes if n.instance == key]
        row = Cluster(
            observation=obs.id if obs else None,
            assessment=health.assess(
                health.cluster(obs, members), obs.observed_at if obs else None
            ),
            instance=key,
            nodes=len(members),
            ready=sum(n.readiness == "ready" for n in members),
            nodes_complete=bool(obs and obs.attributes.get("nodes_complete")),
            name=configured.get(key) or obs.name,
            configured=key in configured,
            asset_id=obs.asset_id if obs else None,
            run=obs.discovery_run_id if obs else None,
            observed_at=obs.observed_at if obs else None,
            **(
                {
                    k: v
                    for k, v in obs.attributes.items()
                    if k
                    in (
                        "cluster_uid",
                        "version",
                        "platform",
                        "distribution_hint",
                        "capabilities",
                        "connected",
                    )
                }
                if obs
                else {}
            ),
        )
        rows.append(row)
    return rows


class NodePage(BaseModel):
    counts: dict[str, int]
    items: list[Node]
    total: int


@router.get("/inventory/nodes")
async def nodes(
    service: Service,
    limit: Limit = 10,
    offset: Offset = 0,
    status: health.Status | None = None,
    asset_id: UUID | None = None,
    search: Annotated[str, Query(max_length=128)] = "",
    instance: Annotated[str, Query(max_length=48)] = "",
    readiness: Literal["ready", "not_ready", "unknown"] | None = None,
    sort: Literal["name", "cluster", "observed_at", "readiness"] = "name",
    direction: Literal["asc", "desc"] = "asc",
) -> NodePage:
    def select(repo):
        _, rows = repo.cached(latest)
        now = datetime.now(UTC)
        matches = [
            row.model_copy(
                update={"assessment": health.assess(health.node(row), row.observed_at, now)}
            )
            for row in rows
            if (not instance or row.instance == instance)
            and (not asset_id or row.asset_id == asset_id)
            and (not readiness or row.readiness == readiness)
            and search.casefold()
            in " ".join(
                [
                    row.name,
                    row.cluster,
                    *row.roles,
                    row.image or "",
                    row.runtime or "",
                    *row.addresses["InternalIP"],
                    *row.addresses["ExternalIP"],
                ]
            ).casefold()
        ]
        matches.sort(
            key=lambda row: (getattr(row, sort), row.name, row.instance, row.observation),
            reverse=direction == "desc",
        )
        counts = Counter(r.assessment.status for r in matches)
        if status:
            matches = [r for r in matches if r.assessment.status == status]
        return NodePage(counts=counts, items=matches[offset : offset + limit], total=len(matches))

    return await read(service, select)


@router.get("/inventory/resources")
async def resources(
    service: Service,
    limit: Limit = 10,
    offset: Offset = 0,
    status: health.Status | None = None,
    asset_id: UUID | None = None,
    search: Annotated[str, Query(max_length=128)] = "",
    instance: str = "",
    namespace: str = "",
    kind: str = "",
    view: Literal["all", "workloads", "applications"] = "all",
    sort: Literal["name", "kind", "namespace", "health", "cluster", "observed_at"] = "name",
    direction: Literal["asc", "desc"] = "asc",
):
    def select(repo):
        rows, coverage, names = repo.cached(snapshots)
        if view != "all":
            rows = [r for r in rows if (r["kind"] in APPLICATIONS) == (view == "applications")]
        scope = [r for r in rows if not instance or r["instance"] == instance]
        now = datetime.now(UTC)
        matches = [
            dict(r, assessment=health.assess(r["evidence"], r["observed_at"], now))
            for r in scope
            if (
                not namespace
                or r["namespace"] == namespace
                or (r["kind"] == "Namespace" and r["name"] == namespace)
            )
            and (not asset_id or r["asset_id"] == asset_id)
            and (not kind or r["kind"] == kind)
            and (
                not search
                or search.casefold()
                in f"{r['name']} {r['kind']} {r['namespace']} {r['facts']}".casefold()
            )
        ]
        matches.sort(
            key=lambda r: (r[sort] or "", r["name"], r["instance"], r["observation"]),
            reverse=direction == "desc",
        )
        counts = Counter(r["assessment"].status for r in matches)
        if status:
            matches = [r for r in matches if r["assessment"].status == status]
        page = matches[offset : offset + limit]
        for row in page:
            del row["evidence"]
            facts = row["facts"]
            if "containers" in facts:
                row["facts"] = dict(
                    facts,
                    containers=[
                        dict(
                            c,
                            assessment=health.assess(
                                health.container(c, row["health"]), row["observed_at"], now
                            ),
                        )
                        for c in facts["containers"]
                    ],
                )
        storage_counts = {
            k: sum(r["kind"] == k for r in scope)
            for k in ("PersistentVolume", "PersistentVolumeClaim", "StorageClass")
        }
        storage_counts["bound"] = sum(
            r["kind"] == "PersistentVolumeClaim" and r["health"] == "Bound" for r in scope
        )
        return dict(
            items=page,
            counts=counts,
            storage=storage_counts,
            total=len(matches),
            coverage=coverage,
            clusters=names,
            kinds=sorted({r["kind"] for r in scope}),
            namespaces=sorted(
                {
                    r["namespace"] or r["name"]
                    for r in scope
                    if r["namespace"] or r["kind"] == "Namespace"
                }
            ),
        )

    return await read(service, select)
