from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.v1.operations import Limit, Offset, Service, authorize, read
from app.discovery.providers.kubernetes import Kubernetes

router = APIRouter(dependencies=[Depends(authorize)])


class Cluster(BaseModel):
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


def latest(repo):
    clusters = {}
    for obs in repo.compute_history():
        if obs.asset_type == "cluster" and obs.provider_instance_id not in clusters:
            clusters[obs.provider_instance_id] = obs
    return clusters


@router.get("/inventory/clusters")
async def clusters(service: Service, limit: Limit = 50, offset: Offset = 0) -> list[Cluster]:
    configured = {
        p.config.id: p.config.name
        for p in service.registry.list_providers()
        if isinstance(p, Kubernetes)
    }
    history = await read(service, lambda repo: repo.cached(latest))
    rows = []
    for key in sorted(configured.keys() | history.keys())[offset : offset + limit]:
        obs = history.get(key)
        row = Cluster(
            instance=key,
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
