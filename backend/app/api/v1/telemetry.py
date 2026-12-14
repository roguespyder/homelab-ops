"""Serve authenticated telemetry views and retain recent instant evidence on cache misses."""

import asyncio
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import TypeAdapter

from app.api.v1.operations import Service, authorize, read
from app.domain.base import utc_now
from app.telemetry.alerts import alerts
from app.telemetry.catalog import CATALOG, GROUPS, weighted
from app.telemetry.client import Unavailable
from app.telemetry.metrics import index, measure
from app.telemetry.targets import targets
from app.telemetry.workloads import rollup_history, summaries

encode = TypeAdapter(Any).dump_json
router = APIRouter(prefix="/telemetry", dependencies=[Depends(authorize)])


@router.get("/{view}")
async def telemetry(
    view: str, request: Request, service: Service, metric: str = "scrape", duration: int = 0
):
    """Share source reads across callers without letting cache hits renew sample age."""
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

    async def bounded(client):
        started = time.monotonic_ns()
        try:
            async with asyncio.timeout(31):
                row = await fetch(client)
        except TimeoutError:
            c = client.config
            row = dict(
                id=c.id,
                name=c.name,
                items=[],
                state="unavailable",
                connected=False,
                version=None,
                capabilities=[],
            )
        # Record each source as it finishes. A slow peer mustn't make an
        # earlier status check appear newer. History never replaces an instant.
        if view == "status":
            state.telemetry_cache.status[row["id"]] = (utc_now(), row.get("connected", False))
        elif view == "alerts":
            if row["state"] in ("available", "partial"):
                state.telemetry_cache.alerts[row["id"]] = (
                    utc_now(),
                    [
                        {key: item[key] for key in ("key", "name", "severity", "state", "start")}
                        for item in row["items"][:100]
                    ],
                )
            else:
                state.telemetry_cache.alerts.pop(row["id"], None)
        elif view == "measurements" and not duration:
            state.telemetry_cache.remember(
                row["id"],
                GROUPS.get(metric, (metric,)),
                row["items"],
                row["state"] == "available",
                started=started,
                extra_metrics=GROUPS["gpu"],
            )
        return row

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
                end = int(time.time())
                items, partial = await measure(client, metric, duration, resolve, end=end)
                if duration and metric in GROUPS["workloads"]:
                    items.extend(rollup_history(items))
                if duration and metric in ("cpu", "memory"):
                    weight = "logical" if metric == "cpu" else "memory_total"
                    if any(row.match.cluster and row.match.asset for row in items):
                        try:
                            weights, incomplete = await measure(
                                client, weight, duration, resolve, end=end
                            )
                            items.extend(
                                r
                                for r in rollup_history(items + weights, cluster=True)
                                if r.metric == metric
                            )
                            partial |= incomplete
                        except Unavailable:
                            partial = True
                if metric == "compute":
                    items.extend(list(weighted(items)))
                if metric == "workloads":
                    items.extend(list(summaries(items)))
            return dict(**base, items=items, state="partial" if partial else "available")
        except (Unavailable, ValueError, OverflowError, RecursionError):
            return dict(**base, items=[], state="unavailable")

    async def load():
        results = await asyncio.gather(
            *(
                bounded(c)
                for c in state.telemetry.values()
                if (c.config.kind == "alertmanager") == (view == "alerts")
            )
        )
        # Encode once for concurrent readers, without retaining expanded sample objects.
        return encode(
            {
                "thresholds": state.settings.utilization_thresholds,
                "sources": results,
                "units": {key: v.unit for key, v in CATALOG.items()},
            }
        )

    payload = await state.telemetry_cache.get((view, metric, duration), load)
    return Response(
        content=payload, media_type="application/json", headers={"Cache-Control": "no-store"}
    )
