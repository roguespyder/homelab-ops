"""Phase 14 acceptance using synthetic kernel snapshots and the offline Kubernetes API."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.discovery.execution import DiscoveryContext, DiscoveryScope
from app.discovery.providers import interfaces, neighbors, reverse_dns, routes
from app.main import create_app
from tests.test_catalog import NETWORK
from tests.test_kubernetes import add, discover, fixture, headers, nodes_url, synthetic_node
from tests.test_network import sighting
from tests.test_operations import ASSETS, RUNS, wait


def run(client, key):
    result = client.post(RUNS, json={"provider_id": key, "provider_instance_id": "local"})
    assert wait(client, result.json()["discovery_run_id"]) == "success"


def port(index, kind, *ips, state="UP"):
    return dict(
        ifname=f"fixture{index}",
        ifindex=index,
        operstate=state,
        address=f"02:00:00:00:00:{index:02x}",
        linkinfo=dict(info_kind=kind),
        addr_info=[
            dict(
                family="inet6" if ":" in ip else "inet", local=ip, prefixlen=64 if ":" in ip else 24
            )
            for ip in ips
        ],
    )


def test_interface_ranking_and_history(tmp_path, monkeypatch):
    links = [
        port(1, "bridge", "192.0.2.1"),
        port(2, "device-backed", "198.51.100.15", "fe80::2", "2001:db8::10", "2001:db8::2"),
        port(3, "wireless", "203.0.113.45"),
        port(4, "veth"),
        port(5, "loopback", "127.0.0.1"),
        port(6, "wireguard", "192.0.2.2"),
    ]
    monkeypatch.setattr(interfaces, "collect", AsyncMock(return_value=links))
    monkeypatch.setattr(interfaces, "installation_key", lambda: "fixture-key")
    monkeypatch.setattr(
        interfaces,
        "os",
        SimpleNamespace(
            uname=lambda: SimpleNamespace(nodename="fixture.test", sysname="Test", release="1")
        ),
    )
    monkeypatch.setattr(
        routes,
        "collect",
        AsyncMock(
            side_effect=[
                [
                    {"dst": "default", "dev": "fixture3", "metric": 1},
                    {"dst": "default", "dev": "fixture2", "metric": 50},
                ],
                [],
                [],
                [],
            ]
        ),
    )
    settings = Settings(
        _env_file=None,
        api_token="fixture",
        database_path=tmp_path / "db",
        interfaces_enabled=True,
        local_host_enabled=True,
        routes_enabled=True,
    )
    with TestClient(create_app(settings), headers=headers) as client:
        run(client, "interfaces")
        (row,) = client.get(ASSETS).json()
        path = ASSETS + "/" + row["id"]
        assert row["addresses"] == ["198.51.100.15", "2001:db8::2"]
        assert row["hardware"].endswith(":02")
        run(client, "routes")
        detail = client.get(path).json()
        assert detail["addresses"] == ["203.0.113.45", "2001:db8::2"]
        assert detail["hardware"].endswith(":03")
        ports = {p["name"]: p for p in detail["interfaces"]}
        assert len(ports) == 6
        assert ports["fixture3"]["defaults"] == [4]
        assert len(ports["fixture3"]["route_observations"]) == 1
        assert ports["fixture4"]["addresses"] == []
        assert ports["fixture2"]["category"] == "Physical"
        assert ports["fixture5"]["category"] == "Loopback"
        assert ports["fixture2"]["addresses"] == [
            "198.51.100.15",
            "2001:db8::2",
            "2001:db8::10",
            "fe80::2",
        ]
        assert [i["value"] for i in detail["unassociated"]] == ["fixture.test"]
        assert (
            client.get(ASSETS + "?search=192.0.2.1").json()[0]["addresses"] == detail["addresses"]
        )
        run(client, "routes")
        assert client.get(path).json()["addresses"] == row["addresses"]
        links[:] = [links[0], links[-1]]
        run(client, "interfaces")
        assert client.get(path).json()["addresses"] == ["192.0.2.1"]
        assert client.get(ASSETS + "?search=203.0.113.45").json()[0]["id"] == row["id"]
        assert len(client.get(path + "/observations").json()) == 2


def setup_cluster(tmp_path, monkeypatch, bound=True):
    settings, data = fixture(tmp_path, monkeypatch)
    settings.neighbors_enabled = True
    node = synthetic_node()
    data["/api/v1/nodes?limit=50"]["items"] = [node]
    node["status"]["addresses"].append(dict(type="ExternalIP", address="192.0.2.3"))
    node["status"]["addresses"].append(dict(type="Hostname", address="worker"))
    hardware = "02:00:00:00:00:01"
    if bound:
        config = json.loads(settings.kubernetes_file.read_text())
        config[0]["node_links"] = [
            dict(
                cluster_uid=data["/api/v1/namespaces/kube-system"]["metadata"]["uid"],
                node_uid=node["metadata"]["uid"],
                scope="local/test0",
                mac=hardware,
            )
        ]
        settings.kubernetes_file.write_text(json.dumps(config))
    cache = [
        dict(dst=ip, dev="test0", lladdr=hardware, state="REACHABLE")
        for ip in ["192.0.2.10", "192.0.2.1"]
    ]
    monkeypatch.setattr(neighbors, "collect", AsyncMock(return_value=cache))
    return settings, data, cache


def test_service_overlap_and_reversible_binding(tmp_path, monkeypatch):
    settings, data, cache = setup_cluster(tmp_path, monkeypatch)
    service = add(
        data,
        "Service",
        "web",
        spec=dict(clusterIP="198.51.100.1", externalIPs=["203.0.113.8"]),
        status={
            "loadBalancer": {"ingress": [{"ip": "192.0.2.1", "ipMode": "VIP"}, {"ip": "192.0.2.4"}]}
        },
    )

    def alias(key, name):
        assert client.post(
            ASSETS + "/" + key + "/display-name", json=dict(alias=name, revision=0)
        ).is_success

    with TestClient(create_app(settings), headers=headers) as client:
        run(client, "neighbors")
        (link,) = client.get(ASSETS).json()
        alias(link["id"], "Link label")
        assert discover(client)["status"] == "success"
        (node,) = client.get(ASSETS + "?search=worker").json()
        assert node["addresses"] == ["192.0.2.10"]
        alias(node["id"], "Node label")
        path = ASSETS + "/" + node["id"]
        for _ in range(2):
            run(client, "neighbors")
            assert discover(client)["status"] == "success"
            assert len(client.get(ASSETS + "?view=infrastructure").json()) == 2
            detail = client.get(path).json()
            assert detail["display_name"] == "Node label" and detail["alias_conflict"]
            (association,) = detail["associations"]
            assert association["alias"] == "Link label"
            assert association["binding_source"] == "Operator binding"
            assert association["confirmed_address"] == "192.0.2.10"
            assert {c["role"] for c in association["claims"]} == {"InternalIP", "Load balancer VIP"}
            assert client.get(ASSETS + "?search=Link%20label").json()[0]["id"] == node["id"]
            assert "192.0.2.1" not in [i["value"] for i in client.get(path + "/identifiers").json()]
            (network,) = client.get(NETWORK).json()["items"]
            assert network["inventory_id"] == node["id"]
            assert network["addresses"] == ["192.0.2.10", "192.0.2.1"]
            (member,) = client.get(nodes_url + "?search=Node%20label").json()["items"]
            assert (
                member["representative"] == node["addresses"] and member["passive_candidates"] == []
            )
            assert member["confirmed_links"][0]["key"] == network["id"]
            assert member["membership"]["source_asset_id"] == node["id"]
        (web,) = client.get(ASSETS + "?asset_type=service").json()
        ids = client.get(ASSETS + "/" + web["id"] + "/identifiers").json()
        assert {i["scope"].split(" · ")[1] for i in ids if i["identifier_type"] == "ipv4"} == {
            "ClusterIP",
            "Service external IP",
            "Load balancer",
            "Load balancer VIP",
        }
        # A new empty cache snapshot retires the binding, never the recorded names.
        cache.clear()
        run(client, "neighbors")
        assert client.get(path).json()["display_name"] == "Node label"
        assert client.get(ASSETS + "/" + link["id"]).json()["display_name"] == "Link label"
        service["status"] = {}
        discover(client)
        (network,) = client.get(NETWORK).json()["items"]
        assert set(network["historical"]) == {"192.0.2.1", "192.0.2.10"}
        assert next(c for c in network["claims"] if c["address"] == "192.0.2.1")["historical"]
        assert network["observations"] == 6
        assert all(
            o["historical"]
            for o in client.get(NETWORK + "/" + network["id"] + "/observations").json()
        )
        history = client.get(ASSETS + "/" + web["id"] + "/observations").json()
        assert any(i["value"] == "192.0.2.1" for i in history[1]["reported_addresses"])
        assert not any(i["value"] == "192.0.2.1" for i in history[0]["reported_addresses"])


@pytest.mark.parametrize(
    "case",
    ["unbound", "shared-node", "different-scope", "shared-ip", "service", "failed", "partial"],
)
def test_weak_or_disputed_matches_stay_separate(tmp_path, monkeypatch, case):
    settings, data, cache = setup_cluster(tmp_path, monkeypatch, bound=case != "unbound")
    if case == "shared-node":
        data["/api/v1/nodes?limit=50"]["items"].append(synthetic_node())
    if case == "partial":
        data["/api/v1/nodes?limit=50"]["items"].append({"metadata": {}})
    if case == "different-scope":
        cache[0]["dev"] = "test1"
    if case == "shared-ip":
        cache.append(dict(cache[0], lladdr="02:00:00:00:00:02"))
    if case == "failed":
        cache[0]["state"] = "FAILED"
    if case == "service":
        add(data, "Service", "web", spec=dict(clusterIP="192.0.2.10"))
    with TestClient(create_app(settings), headers=headers) as client:
        run(client, "neighbors")
        discover(client)
        for row in client.get(NETWORK).json()["items"]:
            assert not row["asset_id"] and not row["confirmed_address"]
            assert not any(c["role"].endswith("VIP") for c in row["claims"])
            if "192.0.2.10" in row["addresses"]:
                assert row["possible"]
                assert client.get(ASSETS + "/" + row["inventory_id"]).json()["possible_match"]


@pytest.mark.asyncio
async def test_reverse_budget_and_negative_cache(monkeypatch):
    calls = []
    active = peak = 0

    async def lookup(ip):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        calls.append(ip)
        try:
            if ip.endswith(".1"):
                await asyncio.sleep(10)
            if ip.endswith(".2"):
                raise OSError("private")
            await asyncio.sleep(0)
            return "Unit.Example."
        finally:
            active -= 1

    monkeypatch.setattr(reverse_dns, "lookup", lookup)
    settings = Settings(_env_file=None, reverse_dns_concurrency=4, reverse_dns_timeout_seconds=0.02)
    resolver = reverse_dns.Resolver(settings)
    context = DiscoveryContext(
        provider_id="neighbors", provider_instance_id="local", max_concurrency=2
    )
    events = [sighting("192.0.2." + str(i)) for i in range(1, 35)] + [
        sighting("198.51.100.3"),
        sighting("192.0.2.3"),
    ]
    await resolver.enrich(events, context)
    assert not calls
    context.scope = DiscoveryScope(
        active_discovery_enabled=True,
        authorized_networks=["192.0.2.0/24"],
        excluded_networks=["192.0.2.4/32"],
    )
    await resolver.enrich(events, context)
    assert peak == 2 and len(calls) == len(set(calls)) == 32
    assert "192.0.2.4" not in calls and "198.51.100.3" not in calls
    assert all("reverse_dns" not in event.attributes for event in events[:2])
    assert events[2].attributes["reverse_dns"]["name"] == "unit.example"
    assert events[-1].attributes == events[2].attributes
    await resolver.enrich(events, context)
    assert len(calls) == 33 and active == 0


def test_resolver_is_discovery_only(tmp_path, monkeypatch):
    settings, _, _ = setup_cluster(tmp_path, monkeypatch, bound=False)
    settings.reverse_dns_networks = ("192.0.2.10/32",)
    lookup = AsyncMock(return_value="Worker.")
    monkeypatch.setattr(reverse_dns, "lookup", lookup)
    with TestClient(create_app(settings), headers=headers) as client:
        lookup.assert_not_called()
        run(client, "neighbors")
        discover(client)
        (device,) = client.get(NETWORK).json()["items"]
        assert device["display_name"] == "worker" and not device["asset_id"]
        hint = client.get(NETWORK + "/" + device["id"] + "/names").json()[0]
        assert hint["source"] == "resolver" and hint["address"] == "192.0.2.10"
        run(client, "neighbors")
        assert len(client.get(ASSETS + "?search=worker").json()) == 2
        lookup.assert_awaited_once_with("192.0.2.10")
    settings.demo_enabled = True
    with TestClient(create_app(settings), headers=headers) as client:
        assert client.get(NETWORK).json()["items"] == []
        lookup.assert_awaited_once()


@pytest.mark.asyncio
async def test_reverse_timeout_reaps_process_and_does_not_cache_diagnostics(monkeypatch):
    from unittest.mock import Mock

    child = Mock(returncode=None, wait=AsyncMock())

    async def block():
        await asyncio.Event().wait()

    child.communicate = block
    spawn = AsyncMock(return_value=child)
    monkeypatch.setattr(reverse_dns.asyncio, "create_subprocess_exec", spawn)
    resolver = reverse_dns.Resolver(Settings(_env_file=None, reverse_dns_timeout_seconds=0.02))
    event = sighting("192.0.2.2")
    ctx = DiscoveryContext(
        provider_id="neighbors",
        provider_instance_id="local",
        scope=DiscoveryScope(active_discovery_enabled=True, authorized_networks=["192.0.2.2/32"]),
    )
    await resolver.enrich([event], ctx)
    assert spawn.call_args.kwargs["env"] == {}
    child.kill.assert_called_once()
    child.wait.assert_awaited_once()
    assert "reverse_dns" not in event.attributes


def test_no_mac_cache_overlap_cannot_inherit_installation(tmp_path, monkeypatch):
    link = port(8, "device-backed", "192.0.2.8")
    del link["address"]
    monkeypatch.setattr(interfaces, "collect", AsyncMock(return_value=[link]))
    monkeypatch.setattr(interfaces, "installation_key", lambda: "fixture-only")
    monkeypatch.setattr(
        interfaces,
        "os",
        SimpleNamespace(
            uname=lambda: SimpleNamespace(nodename="fixture.test", sysname="Test", release="1")
        ),
    )
    monkeypatch.setattr(
        neighbors,
        "collect",
        AsyncMock(return_value=[dict(dst="192.0.2.8", dev="fixture8", state="INCOMPLETE")]),
    )
    settings = Settings(
        _env_file=None,
        api_token="fixture",
        database_path=tmp_path / "db",
        interfaces_enabled=True,
        local_host_enabled=True,
        neighbors_enabled=True,
    )
    with TestClient(create_app(settings), headers=headers) as client:
        run(client, "interfaces")
        run(client, "neighbors")
        (row,) = client.get(NETWORK).json()["items"]
        assert row["asset_id"] is None
        assert len(client.get(ASSETS).json()) == 2
