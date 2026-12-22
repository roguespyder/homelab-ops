import asyncio
import secrets
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.discovery.registry import DiscoveryProviderRegistry
from app.discovery.service import DiscoveryService, Policy
from app.main import create_app
from app.persistence.sqlite import SQLiteStore
from tests.simulated_provider import SimulatedProvider
from tests.test_service import Controlled

BASE = "/api/v1"
ASSETS = BASE + "/inventory/assets"
RUNS = BASE + "/discovery/runs"
PROVIDERS = BASE + "/discovery/providers"
BODY = {"provider_id": "simulated", "provider_instance_id": "one"}


def application(path, provider=None, enabled=True):
    """Keep synthetic API reads independent of operator integrations in the root .env."""
    registry = DiscoveryProviderRegistry()
    registry.register(provider or SimulatedProvider("one"))
    token = secrets.token_urlsafe()

    def factory():
        return DiscoveryService(
            registry, SQLiteStore(path), {("simulated", "one"): Policy(enabled=enabled)}
        )

    settings = Settings(_env_file=None, api_token=token, database_path=path, telemetry_file=None)
    return create_app(settings, factory), {"Authorization": f"Bearer {token}"}


@pytest.fixture
def client(tmp_path):
    app, headers = application(tmp_path / "db")
    with TestClient(app, headers=headers) as client:
        yield client


def wait(client, run):
    from uuid import UUID

    client.portal.call(client.app.state.discovery.wait, UUID(run))
    return client.get(f"{RUNS}/{run}/status").json()["status"]


def submit(client):
    response = client.post(RUNS, json=BODY)
    assert response.status_code == 202 and response.json()["status"] == "requested"
    return response.json()["discovery_run_id"]


def test_durable_flow(tmp_path):
    path = tmp_path / "db"
    provider = SimulatedProvider("one")
    app, headers = application(path, provider)
    with TestClient(app, headers=headers) as c:
        assert c.get(ASSETS).json() == []
        run = submit(c)
        assert wait(c, run) == "success"
        assert str(provider.runs[0].discovery_run_id) == run
        assert not provider.runs[0].scope.active_discovery_enabled
        asset = c.get(ASSETS).json()[0]
        assert asset["name"] == "item"
        run2 = submit(c)
        assert wait(c, run2) == "success"
    with TestClient(
        create_app(Settings(database_path=path, api_token=headers["Authorization"].split()[1])),
        headers=headers,
    ) as c:
        assert c.get(PROVIDERS).json() == []
        assert c.get(BASE + "/inventory/summary").json() == {
            "discovered": 0,
            "total": 1,
            "by_status": {"unknown": 1},
            "by_type": {"unknown": 1},
            "registered": 0,
            "enabled": 0,
            "network_devices": 0,
            "network_new": 0,
            "network_reachable": 0,
        }
        url = ASSETS + "/" + asset["id"]
        assert c.get(url).json()["id"] == asset["id"]
        assert c.get(url + "/identifiers").json()[0]["value"] == "item"
        history = c.get(url + "/observations").json()
        assert [o["discovery_run_id"] for o in history] == [run2, run]


def test_integrations_status_and_batch_discovery(client):
    result = client.get(BASE + "/integrations")
    assert result.status_code == 200
    item = result.json()[0]
    assert item["id"] == "discovery:simulated:one"
    assert item["source"] == "deployment"
    assert item["enabled"] is True
    assert item["scope"] == ["provider-defined passive scope"]
    assert "endpoint" not in item and "credential" not in item

    response = client.post(RUNS + "/batch", json={"selection": "all_eligible"})
    assert response.status_code == 202
    assert len(response.json()["runs"]) == 1
    run = response.json()["runs"][0]["discovery_run_id"]
    assert wait(client, run) == "success"
    history = client.get(BASE + "/integrations").json()[0]
    assert history["last_execution"] is not None
    assert history["history"][0]["status"] == "success"


def test_batch_discovery_preflights_busy_provider(tmp_path):
    provider = Controlled()
    app, headers = application(tmp_path / "db", provider)
    with TestClient(app, headers=headers) as client:
        first = submit(client)
        client.portal.call(asyncio.wait_for, provider.started.wait(), 1)
        response = client.post(RUNS + "/batch", json={"selection": "all_eligible"})
        assert response.status_code == 409
        assert response.json()["detail"] == "An eligible provider is busy"
        client.portal.call(provider.release.set)
        assert wait(client, first) == "success"


def test_existing_observation_pagination_remains_in_durable_flow(tmp_path):
    path = tmp_path / "db"
    app, headers = application(path)
    with TestClient(app, headers=headers) as c:
        run = submit(c)
        assert wait(c, run) == "success"
        run2 = submit(c)
        assert wait(c, run2) == "success"
        asset = c.get(ASSETS).json()[0]
        history = c.get(ASSETS + "/" + asset["id"] + "/observations").json()
        assert (
            c.get(ASSETS + "/" + asset["id"] + "/observations?limit=1&offset=1").json()
            == history[1:]
        )
        result = c.get(RUNS + "/" + run).json()
        assert result["observation_ids"] == [history[1]["id"]]
        assert result["errors"] == []
        assert c.get(RUNS + "?provider_id=simulated&limit=1").json()[0]["discovery_run_id"] == run2
        assert c.get(RUNS + "?provider_id=other").json() == []
        assert c.get(RUNS + "/" + run + "/status").json()["status"] == "success"


def test_filters(client):
    assert wait(client, submit(client)) == "success"
    assert len(client.get(ASSETS + "?asset_type=unknown&status=unknown&search=ITE").json()) == 1
    for query in ["search=missing", "status=online", "asset_type=router", "offset=1"]:
        assert client.get(ASSETS + "?" + query).json() == []


@pytest.mark.parametrize(
    "query", ["limit=101", "offset=-1", "limit=0", "asset_type=invalid", "search=" + "a" * 129]
)
def test_limits(client, query):
    response = client.get(ASSETS + "?" + query)
    assert response.status_code == 422 and response.json() == {"detail": "Invalid request"}


def test_unknown(client):
    for route in [
        ASSETS + "/" + str(uuid4()),
        RUNS + "/" + str(uuid4()),
        PROVIDERS + "/simulated/no",
    ]:
        assert client.get(route).status_code == 404
    assert client.post(RUNS, json={**BODY, "provider_id": "missing"}).status_code == 404


def test_providers(client):
    view = client.get(PROVIDERS).json()[0]
    assert view["enabled"] and view["capabilities"] == ["hardware_inventory"]
    url = PROVIDERS + "/simulated/one"
    assert client.get(url).json() == view
    health = client.get(url + "/health").json()
    assert health["checked_at"]
    assert health == {"status": "healthy", "checked_at": health["checked_at"], "latency_ms": None}
    assert "required_configuration" not in view


def test_disabled(tmp_path):
    app, headers = application(tmp_path / "db", enabled=False)
    with TestClient(app, headers=headers) as c:
        assert not c.get(PROVIDERS).json()[0]["enabled"]
        assert c.post(RUNS, json=BODY).status_code == 403


def test_authentication(tmp_path):
    with TestClient(create_app(Settings(api_token=None, database_path=None))) as c:
        assert c.get(ASSETS).status_code == 403
        assert c.post(RUNS, json=BODY).status_code == 403
        assert c.get(BASE + "/health").status_code == 200
    app, _ = application(tmp_path / "db")
    with TestClient(app) as c:
        assert c.get(ASSETS).status_code == 401
        assert c.post(RUNS, json=BODY, headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert c.get("/openapi.json").json()["paths"][RUNS]["post"]["security"]


def test_scope_rejected(client):
    response = client.post(RUNS, json={**BODY, "scope": {"secret": "sensitive"}})
    assert response.status_code == 422 and "sensitive" not in response.text
    assert client.post(RUNS + "?target=test", json=BODY).status_code == 422
    assert client.get(RUNS).json() == []


def test_busy_cancel(tmp_path):
    provider = Controlled()
    app, headers = application(tmp_path / "db", provider)
    with TestClient(app, headers=headers) as c:
        run = submit(c)
        c.portal.call(asyncio.wait_for, provider.started.wait(), 1)
        url = RUNS + "/" + run
        assert c.get(url + "/status").json()["status"] == "running"
        assert c.get(url).status_code == 409
        assert c.post(RUNS, json=BODY).status_code == 409
        assert c.post(url + "/cancel").status_code == 202
        assert wait(c, run) == "cancelled"
        assert c.post(url + "/cancel").status_code == 409


def test_error_sanitization(tmp_path):
    class Unavailable(SimulatedProvider):
        async def discover(self, context):
            result = await super().discover(context)
            result.errors[0].message = "sensitive"
            return result

    app, headers = application(tmp_path / "db", Unavailable("one", available=False))
    with TestClient(app, headers=headers) as c:
        run = submit(c)
        assert wait(c, run) == "failed"
        result = c.get(RUNS + "/" + run)
        assert "sensitive" not in result.text
        assert result.json()["errors"][0]["code"] == "unavailable"
        health = c.get(PROVIDERS + "/simulated/one/health").json()
        assert health["checked_at"]
        assert health == {
            "status": "unavailable",
            "checked_at": health["checked_at"],
            "latency_ms": None,
        }


def test_persistence_failure(client):
    client.portal.call(client.app.state.discovery.store.close)
    response = client.get(ASSETS)
    assert response.status_code == 503
    assert response.json() == {"detail": "Storage unavailable"}


def test_untrusted_fields_excluded(tmp_path):
    class Extra(SimulatedProvider):
        async def discover(self, context):
            result = await super().discover(context)
            result.observations[0].attributes = {"private": "untrusted marker"}
            return result

    app, headers = application(tmp_path / "db", Extra("one"))
    with TestClient(app, headers=headers) as c:
        run = submit(c)
        assert wait(c, run) == "success"
        url = ASSETS + "/" + c.get(ASSETS).json()[0]["id"]
        assert c.get(url + "/identifiers?offset=1").json() == []
        for path in [ASSETS, url, url + "/observations", RUNS, RUNS + "/" + run]:
            response = c.get(path)
            assert response.status_code == 200
            assert "untrusted marker" not in response.text
            assert "attributes" not in response.text


def test_no_cross_origin_execution(client):
    response = client.options(
        RUNS, headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"}
    )
    assert response.status_code == 400


def test_paged_inventory(client):
    from app.domain.assets import Asset, AssetType

    assets = [Asset(name=name, asset_type=AssetType.ROUTER) for name in ["z", "A", "A", "B"]]
    client.portal.call(
        client.app.state.discovery.store.transact, lambda r: [r.save(a) for a in assets]
    )
    summary = client.get(BASE + "/inventory/summary").json()
    assert summary == dict(
        discovered=0,
        total=4,
        by_type={"router": 4},
        by_status={"unknown": 4},
        registered=1,
        enabled=1,
        network_devices=0,
        network_new=0,
        network_reachable=0,
    )
    url = ASSETS + "?paged=true&sort=name"
    data = client.get(url + "&limit=100&search=a").json()
    assert data["total"] == 2
    assert [a["id"] for a in data["items"]] == sorted(str(a.id) for a in assets[1:3])
    assert client.get(url + "&direction=desc&limit=1&offset=1").json()["items"][0]["name"] == "B"
    assert client.get(url + "&offset=4").json() == {"items": [], "total": 4}
    for param in ("sort=name%20desc", "direction=random", "limit=101"):
        assert client.get(ASSETS + "?paged=true&" + param).status_code == 422


@pytest.mark.parametrize(("latency", "expected"), [(123, 123), (3_600_001, None)])
def test_health_projection(tmp_path, latency, expected):
    class Private(SimulatedProvider):
        metadata = SimulatedProvider.metadata.model_copy(update={"description": "private"})

        async def check_health(self):
            report = await super().check_health()
            report.message = "private"
            report.latency_ms = latency
            return report

    app, headers = application(tmp_path / "private", Private("one", available=False))
    with TestClient(app, headers=headers) as c:
        assert "private" not in c.get(PROVIDERS).text
        data = c.get(PROVIDERS + "/simulated/one/health").json()
        assert data["checked_at"]
        assert data == {
            "status": "unavailable",
            "latency_ms": expected,
            "checked_at": data["checked_at"],
        }


def test_demo_description(tmp_path):
    app = create_app(
        Settings(
            api_token=secrets.token_hex(), demo_enabled=True, demo_database_path=tmp_path / "demo"
        )
    )
    with TestClient(app) as c:
        c.headers["Authorization"] = "Bearer " + app.state.api_token.get_secret_value()
        assert (
            c.get(PROVIDERS).json()[0]["description"]
            == "Six fictional assets with no network access"
        )


def test_network_pages(client):
    from tests.test_network import sighting

    events = [sighting(), sighting(), sighting(dev="test1"), sighting(hardware=None)]
    client.portal.call(
        client.app.state.discovery.store.transact, lambda r: [r.append(e) for e in events]
    )
    path = BASE + "/network/devices"
    assert client.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get(path + "?limit=101").status_code == 422
    assert client.get(path + "?offset=-1").status_code == 422
    assert client.get(path + "?identity=verified").json()["total"] == 0
    assert client.get(path + "?identity=ambiguous").json()["total"] == 2
    assert (
        client.get(path + "?sort=scope&direction=asc&offset=2").json()["items"][0]["scope"]
        == "local/test1"
    )
    result = client.get(path + "?search=TEST0&limit=1&offset=1").json()
    assert result["total"] == 2 and result["discovered"] == 3
    row = result["items"][0]
    assert row["observations"] == 2 and row["states"] == ["STALE"]
    url = path + "/" + row["id"]
    assert client.get(url + "/observations?offset=1").json()[0]["id"] == str(events[0].id)
    assert client.get(url + "/names").json() == []
    assert (
        client.get(url + "/observations", headers={"Authorization": "Bearer wrong"}).status_code
        == 401
    )
    assert client.get(BASE + "/inventory/summary").json()["discovered"] == 3


def test_topology(client):
    from tests.test_network import sighting

    event = sighting(provider="routes")
    event.attributes = {"prefix": "::/0", "gateway": "fe80::1", "dev": "test0", "table": "main"}
    client.portal.call(
        client.app.state.discovery.store.transact,
        lambda r: [r.append(e) for e in [event, sighting()]],
    )
    path = BASE + "/network/topology"
    assert client.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
    data = client.get(path + "?kind=route&search=FE80").json()
    assert data["gateways"] == data["devices"] == data["total"] == 1
    assert data["items"][0]["evidence"][0]["observation"] == str(event.id)
    key = client.get(path + "?kind=neighbor").json()["items"][0]["device"]
    assert client.get(BASE + "/network/devices/" + key).json()["addresses"] == ["fe80::1"]


def test_paged_run_order_and_default_compatibility(client):
    for _ in range(3):
        assert wait(client, submit(client)) == "success"
    original = client.get(RUNS).json()
    assert len(original) == 3
    for field in (
        "provider",
        "duration",
        "observation_count",
        "status",
        "started_at",
        "completed_at",
    ):
        query = f"{RUNS}?paged=true&sort={field}&search=success&direction=asc"
        whole = client.get(query).json()
        assert whole["total"] == 3
        assert client.get(query + "&limit=1&offset=1").json()["items"] == whole["items"][1:2]
        if field == "started_at":
            assert whole["items"] == original[::-1]
    assert client.get(RUNS + "?paged=true&search=failed").json() == {"items": [], "total": 0}
    assert client.get(RUNS + "?sort=unknown").status_code == 422


def test_dashboard_service_persistence(tmp_path):
    path = tmp_path / "dashboard.db"
    route = BASE + "/dashboard/services"
    app, headers = application(path)
    service = {"id": "portal", "name": "Portal", "url": "https://example.com"}
    with TestClient(app, headers=headers) as client:
        assert client.get(route).json() == []
        assert client.put(route, json={**service, "url": "file:///etc/passwd"}).status_code == 422
        assert (
            client.put(route, json={**service, "icon": "<svg/onload=alert(1)>"}).status_code == 422
        )
        assert client.put(route, json={**service, "icon": "png:AAAA"}).status_code == 422
        png = (
            "png:iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwC"
            "AAAAC0lEQVR42mP8/x8AAwMCAO+cN2sAAAAASUVORK5CYII="
        )
        assert client.put(route, json={**service, "icon": png}).status_code == 200
        saved = client.put(route, json={**service, "icon": "custom:AB"})
        assert saved.status_code == 200
        assert client.put(route, json={**saved.json(), "favorite": True}).status_code == 200
    app, headers = application(path)
    with TestClient(app, headers=headers) as client:
        rows = client.get(route).json()
        assert len(rows) == 1
        assert rows[0]["favorite"]
        assert rows[0]["icon"] == "custom:AB"
        assert client.delete(route + "/portal").status_code == 204
        assert client.get(route).json() == []
