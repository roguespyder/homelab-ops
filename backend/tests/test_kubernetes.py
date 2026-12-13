import json
from contextlib import nullcontext
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.discovery.providers import kube_auth
from app.main import create_app


def fixture(tmp_path, monkeypatch):
    path = tmp_path / "instances"
    path.write_text(json.dumps([dict(id="first", name="First", mode="in-cluster")]))
    data = {
        "/version": dict(gitVersion="v1.34.2+k3s1", platform="linux/amd64"),
        "/api/v1": dict(resources=[dict(name="nodes", verbs=["list"])]),
        "/api/v1/namespaces/kube-system": dict(
            metadata=dict(name="kube-system", uid=str(uuid4()), annotations={"password": "private"})
        ),
    }
    monkeypatch.setattr(kube_auth, "session", lambda _: nullcontext(data.__getitem__))
    return Settings(
        _env_file=None, kubernetes_file=path, database_path=tmp_path / "db", api_token="fixture"
    ), data


headers = {"Authorization": "Bearer fixture"}
url = "/api/v1/inventory/clusters"


def discover(client):
    service = client.app.state.discovery
    run = client.portal.call(service.request, ("kubernetes", "first"))
    client.portal.call(service.wait, run)
    return client.get(f"/api/v1/discovery/runs/{run}", headers=headers).json()


def test_cluster(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    with TestClient(create_app(settings)) as client:
        assert client.get(url).status_code == 401
        assert client.get(url + "?limit=101", headers=headers).status_code == 422
        assert client.get(url, headers=headers).json()[0]["version"] is None
        assert discover(client)["status"] == "success"
        row = client.get(url, headers=headers).json()[0]
        assert row["asset_id"] and row["distribution_hint"] == "k3s"
        assert row["capabilities"] == ["nodes.list"]
        assert row["platform"] == "linux/amd64"
    with TestClient(create_app(settings)) as client:
        assert client.get(url, headers=headers).json() == [row]
        discover(client)
        assert client.get(url, headers=headers).json()[0]["asset_id"] == row["asset_id"]
        del data["/api/v1/namespaces/kube-system"]
        assert discover(client)["reconciliation"]["unresolved"] == 1
        assert client.get(url, headers=headers).json()[0]["asset_id"] is None
    assert b"private" not in settings.database_path.read_bytes()


def test_demo(tmp_path, monkeypatch):
    settings, _ = fixture(tmp_path, monkeypatch)
    settings.demo_enabled = True
    settings.kubernetes_file.unlink()
    with TestClient(create_app(settings)) as client:
        assert client.get(url, headers=headers).json() == []
