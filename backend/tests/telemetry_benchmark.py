"""Offline exercise. Run with .venv/bin/python -m tests.telemetry_benchmark."""

import asyncio
import time
from unittest.mock import patch

import httpx2

from app.telemetry.client import Client, Source
from app.telemetry.metrics import Cache, Match, measure
from app.telemetry.targets import targets
from app.telemetry.workloads import summaries


async def run():
    slots = asyncio.Semaphore(4)
    clients = [
        Client(Source(id=f"s{i}", name="Synthetic", endpoint="https://example.invalid"), slots)
        for i in range(4)
    ]
    now = int(time.time())
    inventory = {
        "activeTargets": [
            {
                "labels": {"instance": f"node-{i}", "job": "node-exporter"},
                "health": "up",
                "lastScrapeDuration": 0.002,
            }
            for i in range(10000)
        ]
    }
    workload = {
        "result": [
            {
                "metric": {
                    "ops_metric": "container_cpu",
                    "namespace": "team",
                    "pod": f"job-{i}",
                    "container": "worker",
                    "uid": str(i),
                },
                "value": [now, "0.2"],
            }
            for i in range(2000)
        ]
    }
    matrix = {
        "result": [
            {
                "metric": {"instance": str(i)},
                "values": [[now - j * 2016, "25"] for j in reversed(range(301))],
            }
            for i in range(199)
        ]
    }
    calls = 0

    async def handle(self, request):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.001)
        data = {"targets": inventory, "query": workload, "query_range": matrix}
        return httpx2.Response(
            200, json={"status": "success", "data": data[request.url.path.split("/")[-1]]}
        )

    def resolve(v):
        return Match(asset=v.get("uid"), cluster="group")

    with patch.object(httpx2.AsyncHTTPTransport, "handle_async_request", handle):
        start = time.perf_counter()
        items, _ = await targets(clients[0])
        print(len(items), "targets", round((time.perf_counter() - start) * 1000, 1), "ms")
        start = time.perf_counter()
        calls = 0
        cache = Cache()

        async def dashboard():
            return await asyncio.gather(*(measure(c, "workloads", 0, resolve) for c in clients))

        responses = await asyncio.gather(*(cache.get("batch", dashboard) for _ in range(24)))
        rows = [r for batch, _ in responses[0] for r in batch]
        totals = list(summaries(rows))
        print(
            len(rows),
            "leaves",
            len(totals),
            "summaries",
            calls,
            "upstream GETs",
            round((time.perf_counter() - start) * 1000, 1),
            "ms",
        )
        start = time.perf_counter()
        history, _ = await measure(clients[0], "cpu", 604800, resolve)
        print(
            sum(len(s.points) for s in history),
            "points",
            round((time.perf_counter() - start) * 1000, 1),
            "ms",
        )
        assert calls == 5 and len(items) == 10000 and len(rows) == 8000 and len(history) == 199


if __name__ == "__main__":
    asyncio.run(run())
