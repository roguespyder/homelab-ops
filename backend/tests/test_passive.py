import asyncio
import json
import secrets
import sqlite3
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.discovery.execution import DiscoveryContext, DiscoveryScope
from app.discovery.providers import interfaces, linux
from app.discovery.providers.neighbors import Neighbors
from app.discovery.providers.routes import Routes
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


def test_busybox_ip_is_unavailable(monkeypatch, tmp_path):
    busybox = tmp_path / "busybox"
    busybox.touch()
    ip = tmp_path / "ip"
    ip.symlink_to(busybox)
    monkeypatch.setattr(linux.shutil, "which", lambda *a, **kw: str(ip))
    assert linux.executable() is None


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
        settings = Settings(
            _env_file=None,
            demo_enabled=demo,
            interfaces_enabled=demo,
            routes_enabled=demo,
            neighbors_enabled=demo,
        )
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
        assert wait(client, run) == "success"
    with TestClient(create_app(settings)) as client:
        service = client.app.state.discovery
        result = client.portal.call(service.store.transact, lambda repo: repo.result(UUID(run)))
        obs = client.portal.call(
            service.store.transact, lambda repo: repo.observation(result.observations[0].id)
        )
        assert obs.asset_id is None and "192.0.2.2" not in obs.model_dump_json()
        assert obs.identifiers[-1].scope == "local/alpha"


@pytest.mark.asyncio
async def test_routes(spawn):
    local = {"dst": "192.0.2.1/24", "dev": "alpha", "scope": "link", "table": 100}
    spawn.side_effect = [
        process(
            [
                local,
                {**local, "dst": "192.0.2.0/24"},
                {**local, "table": 200},
                {**local, "dst": "192.0.2.128/25", "dev": "beta"},
                {"dst": "default", "gateway": "192.0.2.1", "dev": "alpha", "metric": 10},
                {
                    "dst": "198.51.100.1",
                    "nexthops": [
                        {"dev": "alpha", "gateway": "192.0.2.3"},
                        {"dev": "beta", "gateway": "192.0.2.4"},
                    ],
                },
            ]
        ),
        process(
            [
                {"dst": "2001:db8::/64", "dev": "beta", "protocol": "kernel"},
                {"dst": "::/0", "gateway": "fe80::1", "dev": "beta", "metric": 128},
                {"dst": "::1", "type": "local", "table": "local", "dev": "gamma"},
            ]
        ),
    ]
    result = await Routes().discover(context("routes"))
    assert [c.args[2:] for c in spawn.call_args_list] == [
        (f, "route", "show", "table", "all") for f in ("-4", "-6")
    ]
    rows = [o.attributes for o in result.observations]
    assert [r["kind"] for r in rows] == ["connected"] * 3 + [
        "default",
        "remote",
        "remote",
        "connected",
        "default",
        "other",
    ]
    assert [r["table"] for r in rows[:2]] == ["100", "200"]
    assert rows[0]["prefix"] == "192.0.2.0/24" and rows[2]["prefix"] == "192.0.2.128/25"
    assert rows[3]["prefix"] == "0.0.0.0/0" and rows[3]["metric"] == 10
    assert rows[4]["prefix"] == "198.51.100.1/32"
    assert rows[7]["gateway"] == "fe80::1" and rows[7]["dev"] == "beta"
    assert all(o.identifiers[0].identifier_type == "network_prefix" for o in result.observations)


@pytest.mark.asyncio
async def test_route_exclusion(spawn):
    spawn.side_effect = [
        process(
            [
                {"dst": "default"},
                {"dst": "192.0.2.0/24"},
                {"dst": "198.51.100.0/24", "gateway": "192.0.2.2"},
            ]
        ),
        process([{"dst": "default"}]),
    ]
    request = context("routes", ["192.0.2.2/32"])
    result = await Routes().discover(request)
    assert [o.attributes["prefix"] for o in result.observations] == ["::/0"]
    assert not request.scope.allows_active_address("2001:db8::1")


@pytest.mark.asyncio
async def test_bad_route(spawn):
    spawn.side_effect = [process([{"dst": "default"}]), process([{"dst": "192.0.2.0/24"}])]
    result = await Routes().discover(context("routes"))
    assert not result.observations and result.errors[0].code == "invalid_response"


def test_route_lifecycle(spawn):
    spawn.side_effect = [process([{"dst": "default"}]), process([])]
    settings = Settings(_env_file=None, routes_enabled=True)
    with TestClient(create_app(settings)) as client:
        service = client.app.state.discovery
        run = client.portal.call(service.request, ("routes", "local"))
        client.portal.call(service.wait, run)
        result = client.portal.call(service.store.transact, lambda repo: repo.result(run))
        assert result.status == "success"
        assert result.observations[0].attributes["kind"] == "default"
        assert result.observations[0].asset_id is None


NEIGHBOR = {"dst": "fe80::1", "dev": "alpha", "lladdr": "02:00:00:00:00:AA", "state": ["STALE"]}


@pytest.mark.asyncio
async def test_neighbor_scope(spawn):
    spawn.return_value = process(
        [
            NEIGHBOR,
            {**NEIGHBOR, "dst": "fe80:0::1", "lladdr": "02:00:00:00:00:aa", "state": "stale"},
            {**NEIGHBOR, "dev": "beta"},
            {**NEIGHBOR, "lladdr": "02:00:00:00:00:bb"},
            {**NEIGHBOR, "dst": "192.0.2.1"},
            {**NEIGHBOR, "dst": "2001:db8::1"},
        ]
    )
    result = await Neighbors().discover(context("neighbors", ["192.0.2.0/24", "2001:db8::/32"]))
    assert spawn.call_args.args == ("/fixture/ip", "-json", "neighbor", "show", "nud", "all")
    assert [o.identifiers[0].scope for o in result.observations] == [
        "local/alpha",
        "local/beta",
        "local/alpha",
    ]
    assert result.observations[2].identifiers[1].value == "02:00:00:00:00:bb"
    assert all(
        o.attributes
        == {"family": 6, "dev": o.identifiers[0].scope.split("/")[-1], "states": ["STALE"]}
        for o in result.observations
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "state",
    ["FAILED", "INCOMPLETE", "STALE", "REACHABLE", "PERMANENT", "NOARP", "DELAY", "PROBE", "NONE"],
)
async def test_cached_state(spawn, state):
    entry = {"dst": "192.0.2.5", "dev": "beta", "state": [state]}
    if state not in {"INCOMPLETE", "FAILED"}:
        entry["lladdr"] = "02:00:00:00:00:05"
    spawn.return_value = process([entry])
    result = await Neighbors().discover(context("neighbors"))
    (obs,) = result.observations
    assert obs.status == "unknown" and obs.asset_id is None
    assert obs.attributes == {"family": 4, "dev": "beta", "states": [state]}
    assert obs.identifiers[0].identifier_type == "ipv4"
    assert len(obs.identifiers) == (2 if "lladdr" in entry else 1)


def test_neighbor_history(spawn, tmp_path):
    spawn.side_effect = [process([NEIGHBOR, NEIGHBOR]), process([NEIGHBOR])]
    token = secrets.token_urlsafe()
    settings = Settings(
        _env_file=None, api_token=token, database_path=tmp_path / "db", neighbors_enabled=True
    )
    with TestClient(create_app(settings), headers={"Authorization": f"Bearer {token}"}) as client:
        assert [p["provider_id"] for p in client.get(PROVIDERS).json()] == ["neighbors"]
        for _ in range(2):
            response = client.post(
                RUNS, json={"provider_id": "neighbors", "provider_instance_id": "local"}
            )
            run = response.json()["discovery_run_id"]
            assert wait(client, run) == "success"
            detail = client.get(f"{RUNS}/{run}")
            assert len(detail.json()["observation_ids"]) == 1
            assert "fe80" not in detail.text
        assert client.get("/api/v1/inventory/summary").json()["total"] == 0
        history = client.portal.call(
            client.app.state.discovery.store.transact, lambda repo: repo.observations()
        )
        assert len(history) == 2 and history[0].id != history[1].id
        assert all(o.asset_id is None and o.status == "unknown" for o in history)


@pytest.mark.asyncio
async def test_invalid_neighbor_scope(spawn):
    spawn.return_value = process([{"dst": "fe80::1"}])
    result = await Neighbors().discover(context("neighbors"))
    assert result.errors[0].code == "invalid_response"


@pytest.mark.asyncio
async def test_nonzero_exit_discards_output(spawn):
    child = spawn.return_value = process([NEIGHBOR])
    child.wait.return_value = child.returncode = 2
    result = await Neighbors().discover(context("neighbors"))
    assert result.errors[0].code == "unavailable" and not result.observations
    assert spawn.call_args.kwargs["stderr"] == asyncio.subprocess.DEVNULL
    assert spawn.call_args.kwargs["env"] == {"LC_ALL": "C"}


@pytest.mark.parametrize(
    ("provider", "snapshots", "description"),
    [
        ("interfaces", [[LINK]], "assigned addresses"),
        ("routes", [[{"dst": "default"}], []], "routing tables"),
        ("neighbors", [[NEIGHBOR]], "cached ARP"),
    ],
)
def test_passive_counts(spawn, tmp_path, provider, snapshots, description):
    spawn.side_effect = [process(rows) for rows in snapshots]
    token = secrets.token_urlsafe()
    settings = Settings(
        _env_file=None,
        api_token=token,
        database_path=tmp_path / "db",
        **{f"{provider}_enabled": True},
    )
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(create_app(settings), headers=headers) as client:
        assert description in client.get(PROVIDERS).json()[0]["description"]
        body = {"provider_id": provider, "provider_instance_id": "local"}
        run = client.post(RUNS, json=body).json()["discovery_run_id"]
        assert wait(client, run) == "success"
    with TestClient(create_app(settings), headers=headers) as client:
        detail = client.get(f"{RUNS}/{run}").json()
        for row in [detail, client.get(RUNS).json()[0]]:
            assert row["observation_count"] == 1 and row["error_count"] == 0
            assert row["reconciliation"] == {"reconciled": 0, "unresolved": 1, "conflicting": 0}
        assert detail["errors"] == []
        obs = client.portal.call(
            client.app.state.discovery.store.transact,
            lambda repo: repo.observation(UUID(detail["observation_ids"][0])),
        )
        assert obs.asset_id is None and str(obs.discovery_run_id) == run and obs.attributes
        assert client.get("/api/v1/inventory/summary").json()["total"] == 0


def test_legacy_run(spawn, tmp_path):
    spawn.return_value = process([LINK])
    token = secrets.token_urlsafe()
    path = tmp_path / "db"
    settings = Settings(
        _env_file=None, api_token=token, database_path=path, interfaces_enabled=True
    )
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(create_app(settings), headers=headers) as client:
        body = {"provider_id": "interfaces", "provider_instance_id": "local"}
        run = client.post(RUNS, json=body).json()["discovery_run_id"]
        assert wait(client, run) == "success"
    db = sqlite3.connect(path)
    try:
        legacy = json.loads(db.execute("SELECT data FROM runs").fetchone()[0])
        del legacy["reconciliation"]
        legacy.update(
            status="partial",
            errors=[
                dict(
                    code="invalid_response",
                    message="Identity conflict: insufficient_evidence",
                    retryable=False,
                    occurred_at=legacy["completed_at"],
                )
            ],
        )
        db.execute("UPDATE runs SET data=?", (json.dumps(legacy),))
        db.commit()
        with TestClient(create_app(settings), headers=headers) as client:
            for row in [client.get(RUNS).json()[0], client.get(f"{RUNS}/{run}").json()]:
                assert row["status"] == "partial" and row["error_count"] == 1
                assert row["reconciliation"] is None
        assert json.loads(db.execute("SELECT data FROM runs").fetchone()[0]) == legacy
    finally:
        db.close()


def test_integrated_topology(spawn, tmp_path):
    from tests.passive_fixture import LINKS, ROUTES4, ROUTES6, cache

    spawn.side_effect = [
        process(rows) for rows in [LINKS, ROUTES4, ROUTES6, cache(1), cache(2), cache(2)]
    ]
    token = secrets.token_urlsafe()
    aliases = tmp_path / "aliases"
    aliases.write_text("local/alpha fe80::1 gateway.test\n")
    ieee = tmp_path / "registry"
    ieee.write_text("Registry,Assignment,Organization Name\nMA-L,001122,Test Org\n")
    settings = Settings(
        _env_file=None,
        api_token=token,
        database_path=tmp_path / "v1.db",
        interfaces_enabled=True,
        routes_enabled=True,
        neighbors_enabled=True,
        hostname_mappings=aliases,
        ieee_file=ieee,
    )
    headers = {"Authorization": f"Bearer {token}"}
    path = "/api/v1/network/topology"
    devices = "/api/v1/network/devices"
    with TestClient(create_app(settings), headers=headers) as client:
        for provider, count in [
            ("interfaces", 2),
            ("routes", 2),
            ("neighbors", 5),
            ("neighbors", 6),
            ("neighbors", 6),
        ]:
            run = client.post(
                RUNS, json={"provider_id": provider, "provider_instance_id": "local"}
            ).json()["discovery_run_id"]
            assert wait(client, run) == "success"
            result = client.get(f"{RUNS}/{run}").json()
            assert result["reconciliation"]["unresolved"] == result["observation_count"]
            assert client.get(path).json()["devices"] == count
        graph = client.get(path + "?limit=100").json()
        assert graph["ambiguous"] == 2 and graph["gateways"] == 2
        assert graph["interfaces"] == 3 and graph["subnets"] == 4
        assert len([r for r in graph["items"] if r["kind"] == "non-device"]) == 5
        assert any(r["certainty"] == "unknown" for r in graph["items"])
        assert any(r["evidence"][0]["route_type"] == "blackhole" for r in graph["items"])
        assert any(r["evidence"][0]["metric"] == 10 for r in graph["items"])
        assert any(r["identity"] == "ambiguous" for r in graph["items"])
        assert all(r["evidence"][0]["run"] for r in graph["items"])
        assert client.get(devices + "?search=gateway.test").json()["total"] == 1
        assert client.get(devices + "?identity=ambiguous&search=Test%20Org").json()["total"] == 2
        assert client.get("/api/v1/inventory/summary").json()["total"] == 0
    aliases.write_text("local/beta fe80::1 moved.test\n")
    with TestClient(create_app(settings), headers=headers) as client:
        assert client.get(path + "?limit=100").json() == graph
        assert client.get(path + "?search=gateway.test").json()["total"] == 0
        assert (
            client.get(devices + "?search=moved.test").json()["items"][0]["scope"] == "local/beta"
        )
    settings.demo_enabled = True
    with TestClient(create_app(settings), headers=headers) as client:
        assert client.get(path).json()["relationships"] == 0
    assert spawn.call_count == 6
