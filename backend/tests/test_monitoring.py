import asyncio
import json
import secrets

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.monitoring import Busy, Monitor, endpoints


@pytest.fixture
def settings(tmp_path):
    path = tmp_path / "targets"
    path.write_text(json.dumps({"app": "https://example.test/health"}))
    return Settings(
        _env_file=None,
        api_token=secrets.token_urlsafe(),
        monitoring_enabled=True,
        endpoints_file=path,
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://192.0.2.0/24",
        "https://*.test",
        "https://a:b@example.test",
        "ftp://example.test",
        "http://example.test/?token=x",
        "http://example.test:0",
        "http://example.test:1-9",
    ],
)
def test_invalid(settings, url):
    settings.endpoints_file.write_text(json.dumps({"app": url}))
    with pytest.raises(ValueError, match="Invalid monitoring configuration"):
        endpoints(settings)


def test_off(settings):
    assert endpoints(Settings(_env_file=None)) == {}
    settings.demo_enabled = True
    assert endpoints(settings) == {}


def test_health(settings, monkeypatch):
    calls = []

    class Unreadable(httpx2.AsyncByteStream):
        async def __aiter__(self):
            raise AssertionError("body read")
            yield b""

    def handler(request):
        calls.append(str(request.url))
        assert request.method == "HEAD" and "authorization" not in request.headers
        if len(calls) == 3:
            raise httpx2.ReadTimeout("private")
        return httpx2.Response(
            302 if len(calls) == 1 else 204,
            headers={"location": "https://other.test/private"},
            stream=Unreadable(),
        )

    def transport(**kwargs):
        assert kwargs == dict(verify=True, trust_env=False, retries=0)
        return httpx2.MockTransport(handler)

    monkeypatch.setattr(httpx2, "AsyncHTTPTransport", transport)
    path = "/api/v1/monitoring/endpoints"
    check = path + "/app/check"
    with TestClient(create_app(settings)) as client:
        assert client.post(check).status_code == 401
        client.headers["Authorization"] = "Bearer " + settings.api_token.get_secret_value()
        assert client.get(path).json() == {"app": None}
        assert client.post(check + "?target=other").status_code == 422
        assert client.post(check, json={}).status_code == 422
        assert client.post(path + "/unknown/check").status_code == 404
        for code in [302, 204, None]:
            response = client.post(check)
            assert "private" not in response.text and "example" not in response.text
            result = response.json()
            assert result["available"] == (code == 204)
            assert result["status"] == code and result["latency_ms"] >= 0
            assert client.get(path).json()["app"] == result
            graph = client.get("/api/v1/network/topology")
            assert graph.json()["endpoints"] == {"app": result}
            assert "example" not in graph.text and graph.json()["devices"] == 0
        assert calls == ["https://example.test/health"] * 3


@pytest.mark.asyncio
async def test_busy(settings, monkeypatch):
    started = asyncio.Event()

    async def handler(request):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(httpx2, "AsyncHTTPTransport", lambda **kw: httpx2.MockTransport(handler))
    monitor = Monitor(settings)
    job = asyncio.create_task(monitor.check("app"))
    await asyncio.wait_for(started.wait(), 1)
    with pytest.raises(Busy):
        await monitor.check("app")
    job.cancel()
    with pytest.raises(asyncio.CancelledError):
        await job


@pytest.mark.asyncio
async def test_explicit_health_contract(settings, monkeypatch):
    config = dict(
        url="https://example.test/health",
        expected_status=403,
        application="shared",
        environment="test",
        dependencies=["second", "missing", "first"],
    )
    settings.endpoints_file.write_text(
        json.dumps({"first": config, "second": dict(config, generation="new")})
    )

    class Stream:
        def get_extra_info(self, key):
            return self if key == "ssl_object" else ("192.0.2.1", 443)

        def getpeercert(self):
            return dict(
                subject=((("commonName", "secret value"),),),
                issuer=((("commonName", "Fixture CA"),),),
                notBefore="Jan  1 00:00:00 2025 GMT",
                notAfter="Jan  1 00:00:00 2030 GMT",
            )

    outcomes = [403, httpx2.ConnectError("secret"), httpx2.ReadTimeout("secret")]

    def reply(request):
        result = outcomes.pop(0)
        if isinstance(result, Exception):
            raise result
        return httpx2.Response(result, extensions={"network_stream": Stream()})

    monkeypatch.setattr(httpx2, "AsyncHTTPTransport", lambda **kw: httpx2.MockTransport(reply))
    monitor = Monitor(settings)
    sample = await monitor.check("first")
    assert sample.available and sample.tls_verified and sample.peer == "192.0.2.1"
    assert sample.valid_from.year == 2025 and sample.expires.year == 2030
    assert sample.issuer == "Fixture CA" and sample.subject is None
    for error in ["unavailable", "timeout"]:
        assert (await monitor.check("first")).error == error
    evidence = list(monitor.evidence("first"))
    assert [e.availability for e in evidence] == [True, False, False]
    assert all(e.health == "unknown" for e in evidence)
    assert [d.confidence for d in evidence[0].dependencies] == [
        "configured",
        "unresolved",
        "conflict",
    ]
    assert "secret" not in str(monitor.history)
    assert "example.test" not in str(monitor.applications)
    config["generation"] = "replacement"
    settings.endpoints_file.write_text(json.dumps({"first": config}))
    restarted = Monitor(settings)
    assert restarted.applications["first"].generation == "replacement"
    assert not restarted.history["first"]


@pytest.mark.parametrize(
    "raw",
    [
        '{"a":"https://one.test","a":"https://two.test"}',
        '{"a":{"url":"https://one.test","expected_status":true}}',
        '{"a":{"url":"https://one.test","redirect":true}}',
    ],
)
def test_invalid_endpoint_policy(settings, raw):
    settings.endpoints_file.write_text(raw)
    with pytest.raises(ValueError, match="Invalid monitoring configuration"):
        Monitor(settings)


def test_application_inventory(settings, monkeypatch, tmp_path):
    from datetime import timedelta

    from app.domain.base import utc_now
    from app.inventory.applications import configured

    settings.database_path = tmp_path / "fresh.db"
    header = tmp_path / "auth"
    header.write_text("Bearer fixture-secret")
    target = dict(
        application="shared",
        product="grafana",
        url="https://example.test/health",
        health_get=True,
        authorization_file=str(header),
        dependencies=["store"],
    )
    settings.endpoints_file.write_text(
        json.dumps(
            dict(
                primary=target,
                replica=dict(target, environment="qa"),
                store=dict(application="storage", product="postgresql"),
            )
        )
    )
    calls = []

    def reply(request):
        assert (
            request.method == "GET" and request.headers["Authorization"] == "Bearer fixture-secret"
        )
        calls.append(request)
        return httpx2.Response(401 if len(calls) == 1 else 200)

    monkeypatch.setattr(httpx2, "AsyncHTTPTransport", lambda **kw: httpx2.MockTransport(reply))
    path = "/api/v1/inventory/applications"
    with TestClient(create_app(settings)) as api:
        assert api.get(path).status_code == 401
        api.headers["Authorization"] = "Bearer " + settings.api_token.get_secret_value()
        rows = api.get(path).json()["items"]
        assert len(rows) == 3 and rows[2]["availability"] == "unconfigured" and not calls
        assert api.post("/api/v1/monitoring/endpoints/store/check").status_code == 404
        for expected in ["unknown", "healthy"]:
            assert api.post("/api/v1/monitoring/endpoints/primary/check").status_code == 200
            result = api.get(path)
            assert "fixture-secret" not in result.text and "example.test" not in result.text
            assert result.json()["items"][0]["health"] == expected
        rows = list(configured(api.app.state.monitor, utc_now() + timedelta(minutes=6)))
        assert rows[0]["availability"] == "stale" and rows[0]["success"]
        assert len(rows[0]["history"]) == 2 and not rows[1]["history"]
        assert len(calls) == 2
