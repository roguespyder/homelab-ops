import asyncio
import json
import secrets
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.discovery.execution import DiscoveryContext, DiscoveryScope
from app.discovery.providers import interfaces, linux
from app.main import create_app
from tests.test_operations import PROVIDERS, RUNS, wait

LINK = {
    "ifname": "alpha",
    "ifindex": 2,
    "link_type": "ether",
    "operstate": "UP",
    "mtu": 1500,
    "address": "02:00:00:00:00:AA",
    "addr_info": [
        {"family": "inet", "local": "192.0.2.2", "prefixlen": 24},
        {"family": "inet6", "local": "fe80::1", "prefixlen": 64, "scope": "link"},
    ],
}


@pytest.fixture(autouse=True)
def spawn(monkeypatch, tmp_path):
    monkeypatch.setattr(linux.shutil, "which", lambda *a, **kw: "/fixture/ip")
    monkeypatch.setattr(interfaces, "SYS_NET", tmp_path)
    mock = AsyncMock()
    monkeypatch.setattr(asyncio, "create_subprocess_exec", mock)
    return mock


def process(rows):
    child = Mock(returncode=0, wait=AsyncMock(return_value=0), communicate=AsyncMock())
    child.stdout.read = AsyncMock(
        side_effect=[rows if isinstance(rows, bytes) else json.dumps(rows).encode(), b""]
    )
    return child


def context(key="interfaces", excluded=()):
    return DiscoveryContext(
        provider_id=key,
        provider_instance_id="local",
        scope=DiscoveryScope(excluded_networks=excluded),
    )


@pytest.mark.asyncio
async def test_links(spawn, tmp_path):
    (tmp_path / "alpha" / "wireless").mkdir(parents=True)
    spawn.return_value = process(
        [
            LINK,
            {"ifname": "beta", "ifindex": 1, "flags": ["LOOPBACK"]},
            *[
                {"ifname": f"test{i}", "ifindex": i, "linkinfo": {"info_kind": kind}}
                for i, kind in enumerate(["bridge", "veth", "vlan", "gre"], 3)
            ],
        ]
    )
    result = await interfaces.Interfaces().discover(context())
    assert spawn.call_args.args == ("/fixture/ip", "-json", "-details", "address", "show")
    assert [o.attributes["kind"] for o in result.observations] == [
        "wireless",
        "loopback",
        "bridge",
        "veth",
        "vlan",
        "gre",
    ]
    obs = result.observations[0]
    assert [i.value for i in obs.identifiers] == [
        "alpha",
        "02:00:00:00:00:aa",
        "192.0.2.2",
        "fe80::1",
    ]
    assert obs.attributes["addresses"][1]["prefixlen"] == 64
    assert obs.attributes["mtu"] == 1500 and obs.attributes["operstate"] == "UP"


@pytest.mark.asyncio
@pytest.mark.parametrize("raw", [b"", b"{", b"{}", b"[null]", b"[{}]", b"\xff"])
async def test_invalid(spawn, raw):
    spawn.return_value = process(raw)
    assert (await interfaces.Interfaces().discover(context())).errors[0].code == "invalid_response"


@pytest.mark.asyncio
async def test_readiness(spawn, monkeypatch):
    provider = interfaces.Interfaces()
    assert (await provider.check_health()).status == "healthy"
    monkeypatch.setattr(linux.shutil, "which", lambda *a, **kw: None)
    assert (await provider.discover(context())).errors[0].code == "unavailable"
    monkeypatch.setattr(linux.sys, "platform", "unsupported")
    monkeypatch.setattr(linux.shutil, "which", Mock(side_effect=AssertionError))
    assert (await provider.check_health()).status == "unavailable"
    spawn.assert_not_called()


@pytest.mark.asyncio
async def test_failures(spawn):
    spawn.side_effect = PermissionError("sensitive")
    result = await interfaces.Interfaces().discover(context())
    assert result.errors[0].code == "authorization" and "sensitive" not in result.model_dump_json()
    spawn.side_effect = None
    spawn.return_value = process([])
    assert (await interfaces.Interfaces().discover(context())).status == "success"


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["timeout", "cancel", "size"])
async def test_cleanup(reason, spawn, monkeypatch):
    child = spawn.return_value = process(b"x" * (linux.MAX_BYTES + 1))
    child.returncode = None
    ready = asyncio.Event()

    async def hang(size):
        ready.set()
        await asyncio.Event().wait()

    if reason != "size":
        child.stdout.read.side_effect = hang
    if reason == "timeout":
        monkeypatch.setattr(linux, "TIMEOUT", 0.01)
    task = asyncio.create_task(interfaces.Interfaces().discover(context()))
    if reason == "cancel":
        await ready.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        assert (await task).errors[0].code == (
            "timeout" if reason == "timeout" else "invalid_response"
        )
    child.kill.assert_called_once()
    child.communicate.assert_awaited_once()


def test_registration(spawn):
    for demo, expected in [(False, []), (True, ["simulated"])]:
        settings = Settings(_env_file=None, demo_enabled=demo, interfaces_enabled=demo)
        with TestClient(create_app(settings)) as client:
            providers = client.app.state.discovery.registry.list_providers()
            assert [p.metadata.provider_id for p in providers] == expected
    spawn.assert_not_called()


def test_manual_run(spawn, tmp_path):
    spawn.return_value = process([LINK])
    token = secrets.token_urlsafe()
    settings = Settings(
        _env_file=None,
        api_token=token,
        interfaces_enabled=True,
        scheduling_enabled=True,
        passive_excluded_networks=["192.0.2.0/24"],
        database_path=tmp_path / "db",
    )
    body = {"provider_id": "interfaces", "provider_instance_id": "local"}
    with TestClient(create_app(settings)) as client:
        assert client.post(RUNS, json=body).status_code == 401
        client.headers["Authorization"] = f"Bearer {token}"
        assert client.get(PROVIDERS + "/interfaces/local/health").json()["status"] == "healthy"
        assert client.post(RUNS, json={**body, "scope": {}}).status_code == 422
        spawn.assert_not_called()
        run = client.post(RUNS, json=body).json()["discovery_run_id"]
        assert wait(client, run) == "partial"
    with TestClient(create_app(settings)) as client:
        service = client.app.state.discovery
        result = client.portal.call(service.store.transact, lambda repo: repo.result(UUID(run)))
        obs = client.portal.call(
            service.store.transact, lambda repo: repo.observation(result.observations[0].id)
        )
        assert obs.asset_id is None and "192.0.2.2" not in obs.model_dump_json()
        assert obs.identifiers[-1].scope == "local/alpha"
