import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.v1.operations import Service, authorize, read
from app.telemetry.alerts import alerts
from app.telemetry.catalog import CATALOG, GROUPS, weighted
from app.telemetry.client import Unavailable
from app.telemetry.metrics import index, measure
from app.telemetry.targets import targets
from app.telemetry.workloads import summaries

router = APIRouter(prefix="/telemetry", dependencies=[Depends(authorize)])


@router.get("/{view}")
async def telemetry(
    view: str, request: Request, service: Service, metric: str = "scrape", duration: int = 0
):
    if (
        view not in ("status", "targets", "measurements", "alerts")
        or (
            (metric not in CATALOG or not CATALOG[metric].expression)
            and (metric not in GROUPS or duration)
        )
        or duration not in (0, 900, 3600, 21600, 86400, 604800)
        or set(request.query_params) - ({"metric", "duration"} if view == "measurements" else set())
    ):
        raise HTTPException(422, "Unsupported telemetry request")
    state = request.app.state

    async def fetch(client):
        config = client.config
        base = dict(id=config.id, name=config.name)
        try:
            if view == "status":
                return await client.status()
            resolve = await read(service, lambda repo: index(repo, config))
            if view == "alerts":
                items, partial = await alerts(client, resolve)
            elif view == "targets":
                rows, partial = await targets(client)
                items = [dict(**row.model_dump(), match=resolve(row.labels)) for row in rows]
            else:
                items, partial = await measure(client, metric, duration, resolve)
                if metric == "compute":
                    items.extend(list(weighted(items)))
                if metric == "workloads":
                    items.extend(list(summaries(items)))
            return dict(**base, items=items, state="partial" if partial else "available")
        except Unavailable:
            return dict(**base, items=[], state="unavailable")

    async def load():
        return await asyncio.gather(
            *(
                fetch(c)
                for c in state.telemetry.values()
                if (c.config.kind == "alertmanager") == (view == "alerts")
            )
        )

    return {
        "sources": await state.telemetry_cache.get((view, metric, duration), load),
        "units": {key: v.unit for key, v in CATALOG.items()},
    }
