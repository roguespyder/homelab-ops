import asyncio
import json
import ssl
from datetime import UTC, datetime

import httpx2
import pytest

from app.core.config import Settings
from app.telemetry.client import MAX_BYTES, Unavailable, sources


@pytest.fixture
def clients(tmp_path):
    path = tmp_path / "sources"
    auth = tmp_path / "auth"
    auth.write_text("Bearer synthetic")
    path.write_text(
        json.dumps(
            [
                dict(
                    id=i,
                    name=i,
                    endpoint="https://example.invalid",
                    authorization_file=str(auth),
                    timeout=0.1,
                )
                for i in ("a", "b")
            ]
        )
    )
    assert not sources(Settings(_env_file=None, telemetry_file=None))
    assert not sources(Settings(_env_file=None, telemetry_file=path, demo_enabled=True))
    result = sources(Settings(_env_file=None, telemetry_file=path, demo_enabled=False))
    assert len(result) == 2
    return result


@pytest.mark.asyncio
async def test_read(clients, monkeypatch):
    client = clients["a"]
    assert client.context.verify_mode == ssl.CERT_REQUIRED

    async def handle(self, request):
        assert request.headers["authorization"] == "Bearer synthetic"
        assert request.method == "GET"
        return httpx2.Response(
            200, json={"status": "success", "data": {"version": "3.1.0", "result": []}}
        )

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", handle)
    assert (await client.status())["version"] == "3.1.0"
    with pytest.raises(Unavailable):
        await client.query("x", 0, 604801)


@pytest.mark.asyncio
async def test_supported_short_history_windows(clients, monkeypatch):
    calls = []

    async def query(expr, end, duration):
        calls.append((end, duration))
        return [], False

    monkeypatch.setattr(clients["a"], "query", query)
    from app.telemetry.metrics import Match, measure

    for duration in (900, 3600, 21600, 86400, 604800):
        await measure(clients["a"], "scrape", duration, lambda _: Match(), end=900000)
    assert [duration for _, duration in calls] == [900, 3600, 21600, 86400, 604800]


@pytest.mark.asyncio
async def test_short_historical_window_preserves_measured_zero(clients, monkeypatch):
    from app.telemetry.metrics import Match, measure

    async def query(expr, end, duration):
        assert duration == 900
        return [
            {
                "metric": {"instance": "fixture"},
                "values": [[end - 900, "0"], [end, "1"]],
            }
        ], False

    monkeypatch.setattr(clients["a"], "query", query)
    rows, partial = await measure(clients["a"], "scrape", 900, lambda _: Match(), end=900000)
    assert [point.value for point in rows[0].points] == [0, 1]
    assert not partial


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["timeout", "redirect", "size", "invalid", "cancel"])
async def test_failure(clients, monkeypatch, mode):
    async def handle(self, request):
        if mode in ("timeout", "cancel"):
            await asyncio.sleep(5)
        return httpx2.Response(
            302 if mode == "redirect" else 200,
            content=b"x" * (MAX_BYTES + 1) if mode == "size" else b"synthetic",
        )

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", handle)
    task = asyncio.create_task(clients["a"].read("targets"))
    await asyncio.sleep(0)
    if mode == "cancel":
        task.cancel()
    with pytest.raises(asyncio.CancelledError if mode == "cancel" else Unavailable) as exc:
        await task
    assert "synthetic" not in str(exc.value)


@pytest.mark.asyncio
async def test_targets(clients, monkeypatch):
    from app.telemetry.targets import classify, targets

    client = clients["b"]

    async def read(operation, **params):
        assert operation == "targets" and params == {"state": "any"}
        return {
            "data": {
                "activeTargets": [
                    None,
                    {
                        "health": "down",
                        "lastError": "private",
                        "labels": {
                            "job": "custom",
                            "app": "node-exporter",
                            "instance": "https://u:p@host",
                            "arbitrary": "private",
                        },
                        "lastScrapeDuration": 0,
                        "scrapeInterval": "10s",
                        "scrapeTimeout": "5s",
                        "lastScrape": "2026-03-10T10:00:00Z",
                    },
                ],
                "droppedTargets": [{"discoveredLabels": {"__address__": "fixture:123"}}],
            }
        }

    monkeypatch.setattr(client, "read", read)
    (active, dropped), partial = await targets(client)
    assert partial and active.source == "b" and active.exporter == "Node Exporter"
    assert active.seconds == 0 and active.last_scrape and active.interval == "10s"
    assert active.error and "private" not in str(active) and "instance" not in active.labels
    assert dropped.dropped and dropped.labels == {"instance": "fixture:123"}
    assert (
        len(
            {
                classify({"component": v})
                for v in [
                    "dcgm",
                    "kubelet",
                    "blackbox",
                    "prometheus",
                    "alertmanager",
                    "kube-state-metrics",
                    "x",
                ]
            }
        )
        == 7
    )


def test_samples():
    from app.telemetry.metrics import sample

    assert sample([500, "0"], 500).value == 0
    assert sample([1, "0"], 500).state == "stale"
    assert sample(None, 500).state == "missing"
    for v in ("NaN", "Inf", "-Inf", "bad"):
        assert sample([500, v], 500).state == "invalid"


def test_filesystem_measurements_require_consistent_components():
    from app.telemetry.catalog import expression

    filesystem = expression("filesystem")
    used = expression("fs_used")
    total = expression("fs_total")
    available = expression("fs_available")
    inodes = expression("inode_usage")
    assert "node_filesystem_size_bytes" in filesystem
    assert "node_filesystem_avail_bytes" in filesystem
    assert "> 0" in filesystem and "<= node_filesystem_size_bytes" in filesystem
    assert ">= 0" in used and "<= node_filesystem_size_bytes" in used
    assert "> 0" in total and "> 0" in available
    assert "<= node_filesystem_size_bytes" in available
    assert "node_filesystem_files" in inodes and "> 0" in inodes


@pytest.mark.asyncio
async def test_cache(monkeypatch):
    from app.telemetry.metrics import Cache

    cache = Cache()
    calls = []

    async def load():
        calls.append(1)
        await asyncio.sleep(0)
        return len(calls)

    assert await asyncio.gather(*(cache.get("one", load) for _ in range(30))) == [1] * 30
    cache.values["one"] = (0, 1)
    assert await cache.get("one", load) == 2


def test_auth(tmp_path):
    from fastapi.testclient import TestClient

    from tests.test_operations import application

    app, headers = application(tmp_path / "db")
    with TestClient(app) as api:
        path = "/api/v1/telemetry/measurements"
        assert api.get(path).status_code == 401
        assert api.get(path, headers=headers).json()["sources"] == []
        for q in ("query=x", "metric=unknown", "duration=10"):
            assert api.get(path + "?" + q, headers=headers).status_code == 422


def test_scoped_resolution(clients):
    from types import SimpleNamespace as Row

    from app.telemetry.metrics import index

    config = clients["a"].config.model_copy(update={"cluster_instance": "a", "cluster_uid": "one"})

    def obj(instance, kind, uid):
        return Row(
            observed_at=datetime.now(UTC),
            provider_instance_id=instance,
            asset_type=kind,
            asset_id=uid,
            name="shared",
            discovery_run_id=1,
            attributes={"cluster_uid": "one", "node_uid": uid},
        )

    history = [
        obj("a", "cluster", "root"),
        obj("a", "compute_node", "first"),
        obj("b", "compute_node", "second"),
    ]
    repo = Row(compute_history=lambda: history)
    resolve = index(repo, config)
    assert resolve({"node": "shared"}).asset == "first"
    assert not resolve({"node": "shared", "uid": "second"}).asset
    history.append(obj("a", "compute_node", "third"))
    assert index(repo, config)({"node": "shared"}).evidence == "ambiguous"


@pytest.mark.asyncio
async def test_duplicates(clients, monkeypatch):
    from app.telemetry.metrics import Match, measure

    async def query(expr, now, duration):
        return [
            {"metric": {"instance": "same", "replica": r}, "value": [now, str(v)]}
            for r, v in enumerate([1, 1, 0])
        ], False

    monkeypatch.setattr(clients["a"], "query", query)
    rows, partial = await measure(clients["a"], "scrape", 0, lambda v: Match())
    assert partial and len(rows) == 1 and rows[0].points[0].value is None


def test_compute_catalog():
    from app.telemetry.catalog import expression, weighted
    from app.telemetry.metrics import Match, Series, sample

    assert "avg without(cpu,mode) (rate(node_cpu_seconds_total" in expression("cpu")
    assert "MemAvailable" in expression("memory")
    assert len(expression("compute")) < 4096
    rows = [
        Series(
            source="one",
            metric=k,
            labels={},
            match=Match(asset=node, cluster="cluster"),
            points=[sample([500, v], 500)],
        )
        for node, cpu, cores in [("a", 0, 1), ("b", 100, 3)]
        for k, v in (("cpu", cpu), ("logical", cores))
    ]
    assert list(weighted(rows))[0].points[0].value == 75


def test_io_units():
    from app.telemetry.catalog import CATALOG, expression

    for group in ("network", "disks", "filesystems"):
        assert len(expression(group)) <= 4096
    assert "avail_bytes" in expression("filesystem")
    assert "free_bytes" in expression("fs_used")
    assert "tmpfs" in expression("fs_total")
    assert CATALOG["tx_bytes"].unit == "B/s" and "rate(" in expression("rx_bytes")
    assert CATALOG["interface_speed"].unit == "bit/s" and "8 *" in expression("interface_speed")
    assert "device" in CATALOG["rx_drop"].dimensions


@pytest.mark.asyncio
async def test_gpu(clients, monkeypatch):
    from app.telemetry.metrics import Match, measure

    async def query(expr, now, duration):
        assert "1048576" in expr and "nvidia_smi" in expr
        return [
            {
                "metric": {
                    "instance": "fixture",
                    "UUID": str(i),
                    "ops_metric": "gpu_usage",
                    "modelName": "Fixture",
                    "pod": "exporter",
                },
                "value": [now, v],
            }
            for i, v in enumerate([0, 2**63, 52])
        ], False

    monkeypatch.setattr(clients["a"], "query", query)
    rows, partial = await measure(clients["a"], "gpu", 0, lambda v: Match())
    assert partial and [r.points[0].value for r in rows] == [0, None, 52]
    assert all("pod" not in r.labels for r in rows)


@pytest.mark.asyncio
async def test_leaves(clients, monkeypatch):
    from app.telemetry.metrics import Match, measure
    from app.telemetry.workloads import summaries

    async def query(expr, now, duration):
        assert 'container!="POD"' in expr
        return [
            {
                "metric": {
                    "namespace": "team",
                    "pod": "job",
                    "uid": "abc",
                    "container": c,
                    "ops_metric": "container_cpu",
                    "instance": replica,
                },
                "value": [now, 0.5],
            }
            for c in ("a", "b", "POD")
            for replica in ("x", "y")
        ], False

    monkeypatch.setattr(clients["a"], "query", query)
    rows, partial = await measure(
        clients["a"],
        "workloads",
        0,
        lambda v: Match(
            cluster="a",
            asset="id",
            owner="abc",
            owner_name="controller",
            spec={"requests": {"cpu": "0.25"}},
        ),
    )
    assert partial and len(rows) == 2
    results = list(summaries(rows))
    assert [r.points[0].value for r in results if "vs" in r.metric] == [200, 200]
    assert {r.labels["scope"]: r.points[0].value for r in results if "scope" in r.labels} == {
        "namespace": 1,
        "controller": 1,
        "pod": 1,
    }


@pytest.mark.asyncio
async def test_alerts(clients, monkeypatch):
    from app.telemetry.alerts import alerts
    from app.telemetry.metrics import Match

    client = clients["b"]
    client.config.kind = "alertmanager"

    async def handle(self, request):
        assert request.url.path == "/api/v2/alerts" and request.method == "GET"
        return httpx2.Response(
            200,
            json=[
                {},
                dict(
                    labels=dict(
                        alertname="Down", severity="Critical", service="api", other="private"
                    ),
                    annotations=dict(summary="API down", description="Bearer private"),
                    status=dict(state="suppressed", inhibitedBy=["private"]),
                ),
            ],
        )

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", handle)
    rows, partial = await alerts(client, lambda v: Match(asset=v.get("service")))
    assert partial and rows[0]["flags"] == ["inhibited"] and rows[0]["match"].asset == "api"
    assert "private" not in str(rows) and rows[0]["severity"] == "critical"
    with pytest.raises(Unavailable):
        await client.read("targets")


@pytest.mark.asyncio
async def test_probe(clients, monkeypatch):
    from app.telemetry.metrics import Match, measure

    async def query(expr, now, duration):
        assert expr == "probe_success"
        return [
            {"metric": {"instance": str(i)}, "value": [now, v]} for i, v in enumerate([0, 1, 2])
        ], False

    monkeypatch.setattr(clients["a"], "query", query)
    rows, _ = await measure(clients["a"], "probe", 0, lambda v: Match())
    assert [r.points[0].value for r in rows] == [0, 1, None]


@pytest.mark.asyncio
async def test_limits_and_echo(clients, monkeypatch):
    client = clients["a"]

    async def handle(self, request):
        return httpx2.Response(200, json={"status": "success", "data": {"value": "synthetic"}})

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", handle)
    with pytest.raises(Unavailable):
        await client.read("targets")
    for rows in ([{}] * 2001, [{"values": [[1, "1"]] * 302}], [{"values": [[1, "1"]] * 301}] * 200):

        async def payload(operation, **params):
            assert operation == "query_range" and params["step"] == 2016
            return {"data": {"result": rows}}

        monkeypatch.setattr(client, "read", payload)
        with pytest.raises(Unavailable):
            await client.query("up", 700000, 604800)


@pytest.mark.asyncio
async def test_restart_and_concurrency(clients, monkeypatch):
    active = peak = calls = 0

    async def handle(self, request):
        nonlocal active, peak, calls
        active += 1
        calls += 1
        peak = max(peak, active)
        await asyncio.sleep(0.002)
        active -= 1
        if calls == 1:
            raise httpx2.ConnectError("private")
        return httpx2.Response(200, json={"status": "success", "data": {}})

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", handle)
    with pytest.raises(Unavailable):
        await clients["a"].read("targets")
    await asyncio.gather(*(c.read("targets") for _ in range(10) for c in clients.values()))
    assert peak == 4 and calls == 21


def test_integrated_reads(tmp_path, monkeypatch):
    from time import time

    from fastapi.testclient import TestClient

    from tests.test_operations import application

    app, headers = application(tmp_path / "db")
    config = tmp_path / "config"
    config.write_text(
        json.dumps(
            [
                dict(
                    id=i,
                    name=i,
                    endpoint=f"https://{i}.invalid",
                    kind="alertmanager" if i == "alerts" else "prometheus",
                )
                for i in ("a", "b", "alerts")
            ]
        )
    )
    app.state.settings.telemetry_file = config
    calls = []

    async def handle(self, request):
        calls.append(request.url.path)
        if request.url.host == "b.invalid":
            return httpx2.Response(503)
        if request.url.path.endswith("alerts"):
            return httpx2.Response(200, json=[])
        return httpx2.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "result": [
                        {
                            "metric": {"ops_metric": "cpu", "instance": "unit", "pod": "collector"},
                            "value": [time(), "0"],
                        }
                    ]
                },
            },
        )

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", handle)
    with TestClient(app, headers=headers) as api:
        from tests.test_operations import submit, wait

        assert wait(api, submit(api)) == "success"
        assets = "/api/v1/inventory/assets"
        before = api.get(assets)
        assert before.status_code == 200 and len(before.json()) == 1
        path = "/api/v1/telemetry/measurements?metric=compute"
        a, b = api.get(path).json()["sources"]
        assert a["items"][0]["points"][0]["value"] == 0
        assert "pod" not in a["items"][0]["labels"]
        assert b["state"] == "unavailable"
        assert api.get(path).status_code == 200 and len(calls) == 2
        assert api.get("/api/v1/telemetry/alerts").json()["sources"][0]["id"] == "alerts"
        assert calls[-1] == "/api/v2/alerts"
        assert api.get(assets).json() == before.json()


def test_aggregate_history_gaps():
    from app.telemetry.metrics import Match, Series, sample
    from app.telemetry.workloads import rollup_history

    def row(metric, values):
        return Series(
            source="one",
            metric=metric,
            labels={"namespace": "team", "pod": "job"},
            match=Match(cluster="a", asset="b"),
            points=[sample([stamp, value], stamp) for stamp, value in values],
        )

    cpu = row("cpu", [(1, 50), (2, 60), (3, 70)])
    cores = row("logical", [(1, 2), (3, 4)])
    history = rollup_history([cpu, cores], cluster=True)
    assert [p.timestamp for p in history[0].points] == [1, 3]
    assert len(rollup_history([row("working_set", [(1, 0), (2, 8)])])) == 2


@pytest.mark.asyncio
async def test_exporter_snapshot(clients, monkeypatch):
    from datetime import timedelta
    from types import SimpleNamespace

    from app.telemetry.catalog import weighted
    from app.telemetry.metrics import index, measure

    now = datetime.now(UTC)

    def obs(asset_type, name, **fields):
        return SimpleNamespace(
            provider_instance_id="scope",
            asset_type=asset_type,
            name=name,
            asset_id=name,
            discovery_run_id=1,
            observed_at=now,
            attributes=dict(cluster_uid="cluster", **fields),
        )

    history = [
        obs("cluster", "root"),
        obs("compute_node", "worker", node_uid="id"),
        obs(
            "resource",
            "collector",
            kind="Pod",
            namespace="system",
            uid="pod-id",
            node="worker",
            created=(now - timedelta(seconds=5)).isoformat(),
        ),
    ]
    repo = SimpleNamespace(compute_history=lambda: history)
    client = clients["a"]
    client.config.cluster_instance = "scope"
    client.config.cluster_uid = "cluster"
    client.config.mappings = {"nodename": "host_alias"}
    resolve = index(repo, client.config)
    calls = []
    base = dict(instance="fixture:9100", job="sample", pod="collector")
    info = [dict(base, host_alias="worker")]
    extra = {}

    async def query(expr, end, duration):
        if expr == "node_uname_info":
            calls.append(expr)
            return [{"metric": v, "value": [end, 1]} for v in info], False
        return [{"metric": dict(base, device="dev", **extra), "value": [end, 4]}], False

    monkeypatch.setattr(client, "query", query)

    async def read(metric):
        rows, _ = await measure(client, metric, 0, resolve)
        return rows[0]

    rows = await asyncio.gather(
        *(read(k) for k in ["cpu", "logical", "filesystem", "disk_busy", "rx_bytes"])
    )
    assert len(calls) == 1
    assert all(
        r.match.asset == "worker" and r.match.evidence == "snapshot name candidate" for r in rows
    )
    assert (
        rows[0].labels["scrape_pod"] == "collector"
        and rows[0].labels["instance"] == base["instance"]
    )
    assert next(weighted(rows)).points[0].value == 4
    for bad in [
        info[0],
        dict(base, host_alias="other"),
        dict(base, pod="old", host_alias="worker"),
    ]:
        info.append(bad)
        client.uname_cache.values.clear()
        assert not (await read("cpu")).match.asset
        info.pop()
    extra.update(Hostname="worker", UUID="unit", GPU_I_ID="1")
    assert (await read("gpu_usage")).match.asset == "worker"
    extra.update(node="different")
    assert not (await read("gpu_usage")).match.asset
    extra.clear()
    extra.update(exporter_pod="collector", exporter_namespace="system", exporter_pod_uid="pod-id")
    assert (await read("gpu_usage")).match.asset == "worker"
    extra.update(exporter_pod_uid="old")
    assert not (await read("gpu_usage")).match.asset
    history[0].observed_at -= timedelta(hours=2)
    assert not index(repo, client.config)({"node": "worker"}).asset


@pytest.mark.asyncio
async def test_distinct_probe_evidence(clients, monkeypatch):
    from app.telemetry.metrics import Match, measure

    base = dict(
        job="one",
        instance="https://fixture.invalid",
        module="http",
        endpoint="public",
        namespace="demo",
        protocol="https",
    )
    probes = [base] + [
        dict(base, **{k: v})
        for k, v in dict(
            job="two",
            instance="https://other.invalid",
            module="alternate",
            endpoint="private",
            namespace="other",
            protocol="http",
            target="alias",
        ).items()
    ]

    async def query(expr, now, duration):
        assert "probe_http_duration_seconds" in expr

        def sample(metric, labels, value):
            return dict(metric=dict(labels, ops_metric=metric), value=[now, value])

        return [
            *(sample("probe", v, 1) for v in probes),
            sample("probe", base, 1),
            *(
                sample("http_duration", dict(base, phase=phase), 0.1)
                for phase in ("resolve", "connect", "tls", "processing", "transfer")
            ),
            sample("latency", base, 1),
            sample("latency", base, 2),
            sample("latency", probes[1], 3),
            sample("probe", dict(base, instance="https://user:private@fixture.invalid"), 0),
        ], False

    monkeypatch.setattr(clients["a"], "query", query)
    rows, partial = await measure(clients["a"], "availability", 0, lambda v: Match(asset="same"))
    assert partial and "user:private" not in str(rows)
    assert [r.points[0].value for r in rows if r.metric == "probe"] == [1] * 8
    assert len({r.labels.get("phase") for r in rows if r.metric == "http_duration"}) == 5
    assert [r.points[0].value for r in rows if r.metric == "latency"] == [None, 3]
    assert all(r.metric != "certificate_expiry" for r in rows)
