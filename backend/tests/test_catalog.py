"""Offline inventory acceptance through the real storage and authorization boundary."""

import sqlite3
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.discovery.providers import interfaces
from app.domain.assets import Asset
from app.main import create_app
from tests.passive_fixture import LINKS
from tests.test_kubernetes import add, discover, fixture, headers, nodes_url, synthetic_node
from tests.test_network import sighting
from tests.test_operations import ASSETS, BASE, RUNS, application, submit, wait

NETWORK = BASE + "/network/devices"


def transaction(client, operation):
    return client.portal.call(client.app.state.discovery.store.transact, operation)


def test_scoped_candidates_paging_and_lifecycle(tmp_path):
    app, auth = application(tmp_path / "db")
    events = [
        sighting("fe80::1"),
        sighting("169.254.1.1"),
        sighting("192.0.2.8"),
        *[sighting(f"2001:db8::{n:x}") for n in range(1, 22)],
    ]
    with TestClient(app, headers=auth) as client:
        transaction(client, lambda repo: [repo.append(e) for e in events])
        (row,) = client.get(ASSETS).json()
        assert row["identity"] == "provisional" and row["status"] == "unknown"
        assert row["addresses"] == ["192.0.2.8", "2001:db8::1"]
        assert row["address_count"] == 24 and row["asset_type"] == "network_device"
        path = ASSETS + "/" + row["id"]
        (device,) = client.get(NETWORK).json()["items"]
        assert device["asset_id"] is None and device["inventory_id"] == row["id"]
        assert device["addresses"][:2] == row["addresses"]
        assert client.get(NETWORK + "?device_key=" + device["id"]).json()["items"] == [device]
        assert client.get(NETWORK + "?device_key=bad").status_code == 422
        assert len(client.get(NETWORK + "/" + device["id"] + "/addresses?offset=16").json()) == 8
        assert {i["value"] for i in client.get(path + "/identifiers").json()} >= {
            "fe80::1",
            "2001:db8::15",
        }
        assert client.get(path + "/observations").json()[0]["asset_id"] is None
        for term in ("2001:0db8::0015", "02-00-00-00-00-01", "192.0.2.8", "LOCAL/test0"):
            assert client.get(ASSETS, params={"search": term}).json() == [row]
        change = {"alias": "Office printer", "revision": 0}
        assert client.post(path + "/display-name", json=change).status_code == 200
        assert client.get(NETWORK + "?search=printer").json()["total"] == 1
        transaction(client, lambda r: r.append(sighting("192.0.2.8", dev="test1")))
        assert len(client.get(ASSETS).json()) == 2
        transaction(client, lambda r: r.append(sighting("192.0.2.8", hardware=None)))
        assert client.get(ASSETS + "?search=printer").json() == []
        items = client.get(ASSETS).json()
        assert len(items) == 3 and sum(a["identity"] == "ambiguous" for a in items) == 2
        assert client.get(ASSETS + "?identity=verified").json() == []
        assert client.get(ASSETS + "?identity=ambiguous&paged=true&limit=1").json()["total"] == 2
        assert len(client.get(ASSETS + "?identity=provisional").json()) == 1
        assert (
            client.post(path + "/display-name", json={**change, "revision": 1}).status_code == 409
        )
        assert transaction(client, lambda repo: repo.assets()) == []


def test_v1_upgrade_alias_restart_clear_and_stale_writers(tmp_path):
    path = tmp_path / "db"
    app, auth = application(path)
    with TestClient(app, headers=auth) as client:
        assert wait(client, submit(client)) == "success"
        (row,) = client.get(ASSETS).json()
        url = ASSETS + "/" + row["id"]
        history = client.get(url + "/observations").json()
    # Reproduce a v1 file predating this additive table, with real stored evidence.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TABLE display_names")
    endpoint = url + "/display-name"
    change = {"alias": "  Café west  ", "revision": 0}
    with TestClient(app, headers=auth) as client:
        assert client.get(url + "/observations").json() == history
        assert (
            client.post(
                endpoint, json=change, headers={"Authorization": "Bearer wrong"}
            ).status_code
            == 401
        )
        assert client.post(endpoint + "?scope=x", json=change).status_code == 422
        assert client.post(endpoint, json=change).json() == {"alias": "Café west", "revision": 1}
        assert wait(client, submit(client)) == "success"
    with TestClient(app, headers=auth) as client:
        assert client.post(endpoint, json=change).status_code == 409
        for term in ["CAFÉ", "item"]:
            (match,) = client.get(ASSETS, params={"search": term}).json()
            assert match["display_name"] == "Café west" and match["name"] == "item"
        assert "Café" not in client.get(url + "/observations").text
        assert client.post(endpoint, json={"alias": None, "revision": 1}).json()["revision"] == 2
        assert client.post(endpoint, json=change).status_code == 409
        assert client.get(url).json()["display_name"] == "item"
        assert client.get(ASSETS + "?search=west").json() == []
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (1,)
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)


@pytest.mark.parametrize(
    "invalid",
    [{"alias": v, "revision": 0} for v in (" ", "a\nb", "x" * 81, "a\u202eb", 1)]
    + [
        {"alias": "a", "revision": True},
        {"alias": "a", "revision": 0, "scope": "x"},
        {"alias": "a"},
    ],
)
def test_invalid_alias(tmp_path, invalid):
    app, auth = application(tmp_path / "db")
    with TestClient(app, headers=auth) as client:
        response = client.post(ASSETS + "/" + str(uuid4()) + "/display-name", json=invalid)
        assert response.status_code == 422 and response.json() == {"detail": "Invalid request"}


def test_local_host_filtered_and_reused(tmp_path, monkeypatch):
    monkeypatch.setattr(
        interfaces,
        "os",
        SimpleNamespace(
            uname=lambda: SimpleNamespace(
                nodename="collector.test", sysname="Linux", release="fixture"
            )
        ),
    )
    monkeypatch.setattr(interfaces, "installation_key", lambda: "opaque-installation")
    monkeypatch.setattr(interfaces, "collect", AsyncMock(return_value=LINKS))
    monkeypatch.setattr(interfaces, "SYS_NET", tmp_path)
    settings = Settings(
        _env_file=None,
        database_path=tmp_path / "db",
        api_token="fixture",
        interfaces_enabled=True,
        local_host_enabled=True,
        passive_excluded_networks=["198.51.100.0/24"],
    )
    with TestClient(create_app(settings), headers=headers) as client:
        transaction(client, lambda r: r.append(sighting("192.0.2.5", dev="alpha")))
        (old,) = client.get(ASSETS).json()
        assert client.post(
            ASSETS + "/" + old["id"] + "/display-name", json={"alias": "Old link", "revision": 0}
        ).is_success
        for _ in range(2):
            run = client.post(
                RUNS, json={"provider_id": "interfaces", "provider_instance_id": "local"}
            ).json()
            assert wait(client, run["discovery_run_id"]) == "success"
            (host,) = client.get(ASSETS).json()
            assert host["local_host"] and host["identity"] == "verified"
            assert client.get(ASSETS + "?identity=verified").json() == [host]
            assert host["display_name"] == "collector.test" and host["status"] == "unknown"
            assert host["operating_system"] == "Linux fixture"
            assert host["addresses"] == ["192.0.2.5", "fe80::5"]
            assert client.get(ASSETS + "/" + old["id"]).status_code == 404
            assert client.get(ASSETS + "?search=198.51").json() == []
            assert client.get(NETWORK).json()["items"][0]["asset_id"] == host["id"]
        assert len(client.get(ASSETS + "/" + host["id"] + "/observations").json()) == 2
        assert len(transaction(client, lambda r: r.assets())) == 1
    settings.demo_enabled = True
    with TestClient(create_app(settings), headers=headers) as client:
        assert client.get(ASSETS).json() == [] and client.get(NETWORK).json()["total"] == 0
        assert all(
            p["provider_id"] == "simulated"
            for p in client.get(BASE + "/discovery/providers").json()
        )


def test_search_before_page_and_name_order(tmp_path):
    app, auth = application(tmp_path / "db")
    rows = [
        Asset(name=f"server-{i}", manufacturer="Fixture", asset_type="physical_host")
        for i in range(115)
    ]
    with TestClient(app, headers=auth) as client:
        transaction(client, lambda r: [r.save(a) for a in rows])
        path = ASSETS + "?view=infrastructure&paged=true&sort=name&limit=1"
        assert (
            client.get(path + "&search=fixture&offset=110").json()["items"][0]["name"]
            == "server-110"
        )
        assert client.get(path + "&search=server-108").json()["total"] == 1
        endpoint = ASSETS + "/" + str(rows[-1].id) + "/display-name"
        assert client.post(endpoint, json={"alias": "A", "revision": 0}).is_success
        assert client.get(path).json()["items"][0]["name"] == "server-114"
        assert len(client.get(ASSETS, params={"ids": [str(a.id) for a in rows[:2]]}).json()) == 2


def test_node_reported_addresses_and_verified_chain(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    node = synthetic_node()
    node["status"]["addresses"].append(dict(type="InternalDNS", address="node.test"))
    data["/api/v1/nodes?limit=50"]["items"] = [node]
    add(data, "Namespace", "team")
    deployment = add(data, "Deployment", "web")
    rs = add(data, "ReplicaSet", "web-rs")
    pod = add(data, "Pod", "web-pod", spec=dict(nodeName="worker", containers=[dict(name="web")]))
    for child, parent, kind in [(pod, rs, "ReplicaSet"), (rs, deployment, "Deployment")]:
        child["metadata"]["ownerReferences"] = [
            dict(
                kind=kind,
                name=parent["metadata"]["name"],
                uid=parent["metadata"]["uid"],
                controller=True,
            )
        ]
    with TestClient(create_app(settings), headers=headers) as client:
        transaction(client, lambda r: r.append(sighting("192.0.2.10")))
        assert discover(client)["status"] == "success"
        infra = client.get(ASSETS + "?view=infrastructure").json()
        assert {a["asset_type"] for a in infra} == {"cluster", "compute_node", "network_device"}
        assert len(client.get(ASSETS + "?view=all").json()) == 7
        assert len(client.get(ASSETS + "?search=192.0.2.10").json()) == 2
        (worker,) = client.get(ASSETS + "?search=node.test").json()
        assert worker["addresses"] == ["192.0.2.10"]
        ids = client.get(ASSETS + "/" + worker["id"] + "/identifiers").json()
        assert any(
            i["value"] == "192.0.2.10" and "Kubernetes · InternalIP" in i["scope"] for i in ids
        )
        asset = transaction(client, lambda r: r.asset(UUID(worker["id"])))
        assert all(i.identifier_type != "ipv4" for i in asset.identifiers)
        (member,) = client.get(nodes_url).json()["items"]
        assert member["machine"] is None and len(member["candidate_links"]) == 1
        assert [o["name"] for o in member["pods"][0]["owners"]] == ["web-rs", "web"]
        pod["metadata"]["ownerReferences"][0]["uid"] = str(uuid4())
        assert discover(client)["status"] == "success"
        assert client.get(nodes_url).json()["items"][0]["pods"][0]["owners"] == []


def test_cached_hints_are_scoped_and_provisional_names_survive_restart(tmp_path):
    hosts = tmp_path / "hosts"
    hosts.write_text("192.0.2.1 file.test\n")
    names = tmp_path / "names"
    names.write_text("local/test0 192.0.2.1 scoped.test\n")
    ieee = tmp_path / "ieee"
    ieee.write_text("Registry,Assignment,Organization Name\nMA-L,001122,Fixture Org\n")
    settings = Settings(
        _env_file=None,
        api_token="fixture",
        database_path=tmp_path / "db",
        hosts_file=hosts,
        hostname_mappings=names,
        ieee_file=ieee,
    )
    with TestClient(create_app(settings), headers=headers) as client:
        transaction(client, lambda r: r.append(sighting("192.0.2.1", "00:11:22:00:00:01")))
        (row,) = client.get(ASSETS + "?search=Fixture%20Org").json()
        assert row["display_name"] == "scoped.test"
        endpoint = ASSETS + "/" + row["id"] + "/display-name"
        assert client.post(endpoint, json={"alias": "Printer", "revision": 0}).is_success
    with TestClient(create_app(settings), headers=headers) as client:
        for query in ("Printer", "file.test", "scoped.test", "001122000001"):
            (match,) = client.get(ASSETS, params={"search": query}).json()
            assert match["display_name"] == "Printer"
        names.write_text("local/test0 192.0.2.1 changed.test\n")
        assert client.post(endpoint, json={"alias": None, "revision": 1}).is_success
        assert client.get(ASSETS).json()[0]["display_name"] == "scoped.test"
    with TestClient(create_app(settings), headers=headers) as client:
        assert client.get(ASSETS).json()[0]["display_name"] == "changed.test"


def test_machine_id_is_never_published(tmp_path, monkeypatch):
    path = tmp_path / "machine-id"
    monkeypatch.setattr(interfaces, "Path", lambda _: path)
    assert interfaces.installation_key() is None
    path.write_text("0" * 32)
    assert interfaces.installation_key() is None
    raw = uuid4().hex
    path.write_text(raw + "\n")
    first = interfaces.installation_key()
    assert first and raw not in first and interfaces.installation_key() == first
    path.write_text(uuid4().hex)
    assert first != interfaces.installation_key()
