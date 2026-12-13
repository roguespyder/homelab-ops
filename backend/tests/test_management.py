import json
from datetime import timedelta

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.discovery.providers.management import Management
from app.domain.base import utc_now
from app.domain.management import Interface, rates
from app.main import create_app


def settings(tmp_path, *rows):
    path = tmp_path / "devices"
    path.write_text(
        json.dumps(
            [
                dict(
                    {
                        "alias": "edge",
                        "role": "router",
                        "generation": "alpha",
                        "private_file": str(tmp_path / "private"),
                    },
                    **r,
                )
                for r in rows
            ]
        )
    )
    return Settings(
        _env_file=None,
        api_token="fixture",
        network_management_file=path,
        database_path=tmp_path / "test.db",
    )


def test_manual(tmp_path, monkeypatch):
    calls = []

    async def mock(self, request):
        calls.append(request)
        assert request.method == "GET" and request.url.path == "/rest/interface"
        assert request.headers["Authorization"] == "Basic fixture-secret"
        return httpx2.Response(
            200,
            json=[
                {
                    "name": "port" if len(calls) == 1 else "fixture-secret",
                    "running": "true",
                    "rx-byte": "13",
                }
            ],
        )

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", mock)
    (tmp_path / "private").write_text("Basic fixture-secret")
    cfg = settings(tmp_path, dict(adapter="routeros", endpoint="https://example.invalid"))
    path = "/api/v1/network/management"
    with TestClient(create_app(cfg)) as api:
        assert api.get(path).status_code == 401
        api.headers["Authorization"] = "Bearer fixture"
        url = path + "/edge/refresh"
        assert api.post(url, json={}).status_code == 422
        assert api.post(url + "?host=changed").status_code == 422
        assert api.get(path).json()[0]["state"] == "unchecked" and not calls
        assert api.post(url).json()["interfaces"][0]["port"]["rx"] == 13
        assert api.post(url).json()["state"] == "unavailable"
        assert all(
            k not in api.get(path).text for k in ["fixture-secret", "example.invalid", "private"]
        )
        assert len(calls) == 2


@pytest.mark.asyncio
async def test_snapshot(tmp_path):
    cfg = settings(
        tmp_path,
        dict(adapter="snapshot"),
        dict(alias="second", adapter="omada"),
        dict(alias="third", adapter="pfsense"),
    )
    manager = Management(cfg)
    assert (await manager.refresh("second"))["state"] == "unsupported"
    assert (await manager.refresh("third"))["state"] == "unsupported"
    port = dict(name="logical", index=2, rx=10, vlans=[1, 2], lldp=["peer", "another"])
    data = dict(alias="edge", generation="alpha", interfaces=[port])

    async def read(age):
        data["observed_at"] = (start - timedelta(seconds=age)).isoformat()
        (tmp_path / "private").write_text(json.dumps(data))
        return await manager.refresh("edge")

    start = utc_now()
    assert (await read(5))["interfaces"][0]["port"].lldp == ["peer", "another"]
    port["rx"] = 20
    assert (await read(3))["interfaces"][0]["rx_bps"] == 40
    data["interfaces"].append(dict(port, name="other"))
    assert (await read(2))["state"] == "unavailable"
    data["generation"] = "replacement"
    data["interfaces"] = []
    assert (await read(1))["state"] == "unavailable"
    cfg.demo_enabled = True
    assert not Management(cfg).inventory()


def test_resets():
    a = Interface(name="test", rx=20, discontinuity=1)
    for change in [dict(rx=2), dict(discontinuity=3), dict(index=3)]:
        assert not rates(a, a.model_copy(update=change), 1)


@pytest.mark.asyncio
async def test_auth_priv_get(tmp_path, monkeypatch):
    from pysnmp.hlapi.v3arch import asyncio as snmp

    async def target(addr, **kw):
        assert addr == ("192.0.2.7", 161) and kw["retries"] == 0
        return object()

    calls = []

    async def get(engine, security, transport, context, *oids, **kwargs):
        calls.append(len(oids))
        assert security.security_level == "authPriv"
        return (
            None,
            0,
            0,
            [
                ("1.3.6.1.2.1." + col + ".3", value)
                for col, value in zip(
                    ["31.1.1.1." + str(i) for i in [1, 6, 10, 15, 19]]
                    + ["2.2.1." + str(i) for i in [7, 8, 13, 14, 19, 20]],
                    [b"port", 1, 2, 100, 0, 1, 1, 0, 0, 0, 0],
                    strict=True,
                )
            ],
        )

    monkeypatch.setattr(snmp.UdpTransportTarget, "create", target)
    monkeypatch.setattr(snmp, "get_cmd", get)
    cfg = settings(tmp_path, dict(adapter="snmpv3", indexes=[3], endpoint="192.0.2.7"))
    (tmp_path / "private").write_text(
        json.dumps(dict(user="test", auth="test-auth", privacy="test-privacy"))
    )
    result = await Management(cfg).refresh("edge")
    assert calls == [11]
    assert result["interfaces"][0]["port"].speed == 100000000
