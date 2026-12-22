import json
from contextlib import nullcontext
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.discovery.providers import kube_auth
from app.discovery.providers.kube_resources import PATHS
from app.main import create_app


def fixture(tmp_path, monkeypatch):
    path = tmp_path / "instances"
    path.write_text(json.dumps([dict(id="first", name="First", mode="in-cluster")]))
    data = {
        **{path + "?limit=50": {"items": []} for path in PATHS.values()},
        "/api/v1/nodes?limit=50": {"items": []},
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


nodes_url = "/api/v1/inventory/nodes"


def synthetic_node():
    return dict(
        metadata=dict(
            name="worker",
            uid=str(uuid4()),
            labels={"node-role.kubernetes.io/worker": "", "custom": "private"},
        ),
        spec=dict(taints=[dict(key="dedicated", effect="NoSchedule", value="private")]),
        status=dict(
            nodeInfo=dict(
                systemUUID=str(uuid4()),
                kernelVersion="example",
                containerRuntimeVersion="containerd://2",
            ),
            addresses=[dict(type="InternalIP", address="192.0.2.10")],
            conditions=[dict(type="Ready", status="True", message="private")],
            capacity={
                "memory": "2Gi",
                "cpu": "2500m",
                "nvidia.com/gpu": "2",
                "ephemeral-storage": "1G",
            },
            allocatable={"memory": "1000Mi", "cpu": "1e0"},
        ),
    )


def test_node_identity(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    item = synthetic_node()
    data["/api/v1/nodes?limit=50"]["items"] = [item]

    def row():
        return client.get(nodes_url, headers=headers).json()["items"][0]

    with TestClient(create_app(settings)) as client:
        assert client.get(nodes_url).status_code == 401
        assert client.get(nodes_url + "?limit=101", headers=headers).status_code == 422
        assert discover(client)["reconciliation"]["reconciled"] == 2
        first = row()
        assert (
            first["membership"]["target_asset_id"]
            == client.get(url, headers=headers).json()[0]["asset_id"]
        )
        assert first["membership"]["attributes"]["run"] == first["run"]
        assert first["capacity"] == {
            "memory": "2147483648",
            "cpu": "2.500",
            "nvidia.com/gpu": "2",
            "ephemeral-storage": "1000000000",
        }
        assert first["allocatable"]["memory"] == "1048576000"
        assert first["roles"] == ["worker"] and first["readiness"] == "ready"
        assert "private" not in str(first)
    with TestClient(create_app(settings)) as client:
        assert row() == first
        item["status"]["nodeInfo"]["systemUUID"] = str(uuid4())
        item["status"]["conditions"][0]["status"] = "False"
        discover(client)
        assert row()["asset_id"] == first["asset_id"]
        assert row()["machine_status"] == "conflicting"
        assert row()["readiness"] == "not_ready"
        item["metadata"]["uid"] = str(uuid4())
        discover(client)
        recreated = row()
        assert recreated["asset_id"] != first["asset_id"]
        data["/api/v1/namespaces/kube-system"]["metadata"]["uid"] = str(uuid4())
        discover(client)
        assert row()["asset_id"] != recreated["asset_id"]
        del data["/api/v1/namespaces/kube-system"]
        assert discover(client)["reconciliation"]["unresolved"] == 2
        assert row()["asset_id"] is None and row()["membership"] is None


def test_paging_and_partial(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    item = synthetic_node()
    second = synthetic_node()
    second["metadata"]["name"] = "another"
    second["status"]["conditions"] = []
    second["status"]["nodeInfo"] = item["status"]["nodeInfo"]
    data["/api/v1/nodes?limit=50"] = {"items": [item], "metadata": {"continue": "a/b"}}
    data["/api/v1/nodes?limit=50&continue=a%2Fb"] = {"items": [second]}
    with TestClient(create_app(settings)) as client:
        assert discover(client)["status"] == "success"
        page = client.get(nodes_url + "?limit=1", headers=headers).json()
        assert page["total"] == 2 and len(page["items"]) == 1
        assert page["items"][0]["machine_status"] == "ambiguous"
        assert page["items"][0]["readiness"] == "unknown"
        assert (
            client.get(nodes_url + "?readiness=ready&search=worker", headers=headers).json()[
                "total"
            ]
            == 1
        )
        second["status"]["capacity"]["cpu"] = "NaN"
        assert discover(client)["status"] == "partial"
        assert not client.get(url, headers=headers).json()[0]["nodes_complete"]


def test_machine_and_passive_evidence(tmp_path, monkeypatch):
    from app.domain.observations import AssetObservation
    from app.inventory.reconcile import ingest

    settings, data = fixture(tmp_path, monkeypatch)
    item = synthetic_node()
    data["/api/v1/nodes?limit=50"]["items"] = [item]
    with TestClient(create_app(settings)) as client:
        store = client.app.state.discovery.store
        machine = client.portal.call(
            ingest,
            store,
            AssetObservation(
                provider_id="fixture",
                provider_instance_id="local",
                asset_type="physical_host",
                identifiers=[
                    dict(
                        identifier_type="system_uuid",
                        value=item["status"]["nodeInfo"]["systemUUID"],
                    )
                ],
            ),
        )
        client.portal.call(
            ingest,
            store,
            AssetObservation(
                provider_id="neighbors",
                provider_instance_id="local",
                identifiers=[dict(identifier_type="ipv4", value="192.0.2.10", scope="example")],
            ),
        )
        discover(client)
        row = client.get(nodes_url, headers=headers).json()["items"][0]
        assert row["machine"] == str(machine.asset_id) != row["asset_id"]
        assert len(row["passive_candidates"]) == 1


def test_independent_instances(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    settings.kubernetes_file.write_text(
        json.dumps([dict(id=key, name=key, mode="in-cluster") for key in ("first", "second")])
    )

    def session(config):
        if config.id == "second":
            raise RuntimeError("private")
        return nullcontext(data.__getitem__)

    monkeypatch.setattr(kube_auth, "session", session)
    with TestClient(create_app(settings)) as client:
        service = client.app.state.discovery
        run = client.portal.call(service.request, ("kubernetes", "second"))
        client.portal.call(service.wait, run)
        assert discover(client)["status"] == "success"
        results = client.get("/api/v1/discovery/runs", headers=headers).json()
        assert {r["status"] for r in results} == {"failed", "success"}
        assert "private" not in str(results)


resource_url = "/api/v1/inventory/resources"


def add(data, kind, name, ns="team", **fields):
    item = dict(
        metadata=dict(name=name, namespace=ns, uid=str(uuid4()), annotations={"x": "private"}),
        **fields,
    )
    data[PATHS[kind] + "?limit=50"]["items"].append(item)
    return item


def resources(client, query=""):
    result = client.get(resource_url + query, headers=headers)
    assert result.status_code == 200
    return result.json()


def test_workloads(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    add(data, "Namespace", "team")
    deployment = add(
        data,
        "Deployment",
        "web",
        spec=dict(replicas=4, template=dict(password="private")),
        status=dict(replicas=3, readyReplicas=2, availableReplicas=1),
    )
    for ns in ("team", "other"):
        rs = add(data, "ReplicaSet", "web-rs", ns)
        rs["metadata"]["ownerReferences"] = [
            dict(kind="Deployment", name="web", uid=deployment["metadata"]["uid"])
        ]
    with TestClient(create_app(settings)) as client:
        assert client.get(resource_url).status_code == 401
        discover(client)
        page = resources(client)
        assert page["total"] == 4 and "private" not in str(page)
        row = resources(client, "?kind=Deployment")["items"][0]
        assert [row["facts"][k] for k in ("desired", "current", "ready", "available")] == [
            4,
            3,
            2,
            1,
        ]
        assert resources(client, "?namespace=other")["items"][0]["links"] == []
        assert (
            resources(client, "?kind=ReplicaSet&namespace=team")["items"][0]["links"][-1][
                "asset_id"
            ]
            == row["asset_id"]
        )
    with TestClient(create_app(settings)) as client:
        assert resources(client) == page
        discover(client)
        assert resources(client, "?kind=Deployment")["items"][0]["asset_id"] == row["asset_id"]
        deployment["metadata"]["uid"] = str(uuid4())
        discover(client)
        assert resources(client, "?kind=Deployment")["items"][0]["asset_id"] != row["asset_id"]
        assert len(resources(client, "?kind=ReplicaSet&namespace=team")["items"][0]["links"]) == 1


def test_resource_bounds(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    add(data, "Job", "backup")
    calls = []

    def get(path):
        calls.append(path)
        if "cronjobs" in path:
            raise FileNotFoundError
        if "deployments" in path:
            raise PermissionError
        if "daemonsets" in path:
            return {"items": [], "metadata": {"continue": "a/b"}}
        return data[path]

    monkeypatch.setattr(kube_auth, "session", lambda _: nullcontext(get))
    with TestClient(create_app(settings)) as client:
        assert discover(client)["status"] == "partial"
        page = resources(client)
        assert page["total"] == 1
        c = page["coverage"]["first"]
        assert (c["CronJob"], c["Deployment"], c["DaemonSet"]) == (
            "unsupported",
            "forbidden",
            "truncated",
        )
        assert sum("continue=a%2Fb" in p for p in calls) == 9


def test_pod_slots(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    data["/api/v1/nodes?limit=50"]["items"] = [synthetic_node()]
    definition = dict(
        name="app",
        image="example/web:v1",
        env=[dict(value="private")],
        args=["private"],
        resources=dict(
            requests={"cpu": "100m", "example.invalid/card": "2"}, limits={"memory": "1Gi"}
        ),
    )
    add(
        data,
        "Pod",
        "site",
        spec=dict(
            nodeName="worker",
            containers=[definition],
            initContainers=[dict(name="init", command=["private"])],
            ephemeralContainers=[dict(name="debug")],
        ),
        status=dict(
            phase="Running",
            conditions=[dict(type="Ready", status="True", message="private")],
            containerStatuses=[
                dict(
                    name="app",
                    ready=True,
                    restartCount=2,
                    state=dict(running={}),
                    containerID="containerd://" + "a" * 64,
                )
            ],
        ),
    )
    with TestClient(create_app(settings)) as client:
        assert discover(client)["status"] == "success"
        row = resources(client)["items"][0]
        assert "private" not in str(row)
        regular, init, debug = row["facts"]["containers"]
        assert regular["runtime"]["identifier"] == "containerd://" + "a" * 12
        assert regular["runtime"]["restarts"] == 2
        assert regular["spec"]["requests"] == {"cpu": "0.100", "example.invalid/card": "2"}
        assert regular["spec"]["limits"]["memory"] == "1073741824"
        assert init["runtime"] is None and debug["role"] == "ephemeral"
        node = client.get(nodes_url, headers=headers).json()["items"][0]
        assert row["links"][0]["asset_id"] == node["asset_id"]
        assert node["pods"][0]["asset_id"] == row["asset_id"]


def test_application_evidence(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    for ns in ("other", "team"):
        pod = add(data, "Pod", "web", ns)
        pod["metadata"]["labels"] = {"app": "private"}
    add(
        data,
        "Service",
        "web",
        spec=dict(
            selector={"app": "private"},
            ports=[dict(port=80, targetPort="http")],
            clusterIP="192.0.2.8",
        ),
    )
    add(
        data,
        "Ingress",
        "route",
        spec=dict(
            tls=[dict(secretName="private")],
            defaultBackend=dict(service=dict(name="web", port=dict(number=80))),
        ),
    )
    endpoints = add(
        data,
        "EndpointSlice",
        "web-v1",
        endpoints=[
            dict(
                addresses=["192.0.2.9"],
                conditions=dict(ready=True),
                targetRef=dict(kind="Pod", name="web", uid=pod["metadata"]["uid"]),
            ),
            dict(addresses=["192.0.2.11"]),
        ],
    )
    endpoints["metadata"]["labels"] = {"kubernetes.io/service-name": "web"}
    with TestClient(create_app(settings)) as client:
        assert discover(client)["status"] == "success"
        page = resources(client, "?view=applications")
        apps = client.get("/api/v1/inventory/applications", headers=headers).json()["items"]
        assert len(apps) == page["total"] and all(a["availability"] == "unknown" for a in apps)
        assert page["total"] == 3 and "private" not in str(resources(client))
        rows = {r["kind"]: r for r in page["items"]}
        assert rows["Ingress"]["links"][0]["reason"] == "explicit backend"
        service = rows["Service"]
        assert len(service["links"]) == 1 and service["links"][0]["reason"] == "inferred selector"
        ep = rows["EndpointSlice"]
        assert ep["facts"]["ready"] == ep["facts"]["unknown"] == 1
        assert ep["links"][0]["asset_id"] == service["asset_id"]
        assert ep["links"][1]["asset_id"] == service["links"][0]["asset_id"]
        assert resources(client, "?view=workloads")["total"] == 2
        rs = add(data, "ReplicaSet", "owner")
        pod["metadata"]["ownerReferences"] = [
            dict(kind="ReplicaSet", name="owner", uid=rs["metadata"]["uid"], controller=True)
        ]
        discover(client)
        links = resources(client, "?kind=Service")["items"][0]["links"]
        assert links[1]["reason"] == "inferred selector via web owner UID"


def test_storage_evidence(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    add(
        data,
        "StorageClass",
        "local-class",
        provisioner="example.invalid/storage",
        allowVolumeExpansion=True,
        parameters=dict(key="private"),
    )
    claim = add(
        data,
        "PersistentVolumeClaim",
        "data",
        spec=dict(
            volumeName="disk",
            storageClassName="local-class",
            resources=dict(requests=dict(storage="1Gi")),
        ),
        status=dict(phase="Bound"),
    )
    add(
        data,
        "PersistentVolume",
        "disk",
        spec=dict(
            claimRef=dict(name="data", namespace="team", uid=claim["metadata"]["uid"]),
            capacity=dict(storage="2Gi"),
            csi=dict(volumeHandle="private", volumeAttributes=dict(key="private")),
            hostPath=dict(path="/private"),
            volumeMode="Filesystem",
            accessModes=["ReadWriteOnce"],
            persistentVolumeReclaimPolicy="Retain",
        ),
    )
    spec = dict(
        volumes=[
            dict(persistentVolumeClaim=dict(claimName="data")),
            dict(secret=dict(secretName="private")),
        ]
    )
    add(data, "Pod", "consumer", spec=spec)
    add(data, "Deployment", "consumer", spec=dict(template=dict(spec=spec)))
    add(data, "Pod", "unrelated", "other", spec=spec)
    with TestClient(create_app(settings)) as client:
        assert discover(client)["status"] == "success"
        page = resources(client)
        assert page["storage"]["bound"] == 1
        assert "private" not in str(page)
        rows = {r["kind"]: r for r in page["items"]}
        pvc = rows["PersistentVolumeClaim"]
        assert pvc["facts"]["requested_bytes"] == "1073741824"
        assert {link["kind"] for link in pvc["links"]} == {
            "StorageClass",
            "PersistentVolume",
            "Pod",
            "Deployment",
        }
        assert rows["PersistentVolume"]["facts"]["capacity_bytes"] == "2147483648"
        assert rows["StorageClass"]["facts"]["expansion"] is True
        claim["metadata"]["uid"] = str(uuid4())
        discover(client)
        rows = {r["kind"]: r for r in resources(client)["items"]}
        assert rows["PersistentVolume"]["links"] == []
        assert all(
            link["kind"] != "PersistentVolume" for link in rows["PersistentVolumeClaim"]["links"]
        )
    assert b"private" not in settings.database_path.read_bytes()


def test_two_cluster_scopes(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    settings.kubernetes_file.write_text(
        json.dumps([dict(id=key, name=key, mode="in-cluster") for key in ("first", "second")])
    )
    add(data, "StatefulSet", "db", spec=dict(replicas=2))
    with TestClient(create_app(settings)) as client:
        discover(client)
        service = client.app.state.discovery
        run = client.portal.call(service.request, ("kubernetes", "second"))
        client.portal.call(service.wait, run)
        first, second = resources(client)["items"]
        assert first["asset_id"] != second["asset_id"]
        assert first["cluster_asset"] != second["cluster_asset"]
        del data["/api/v1/namespaces/kube-system"]
        assert discover(client)["status"] == "partial"
        assert resources(client, "?instance=first")["items"][0]["asset_id"] is None


def test_schedules_and_batch_status(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    add(
        data,
        "DaemonSet",
        "agent",
        status=dict(
            desiredNumberScheduled=5, currentNumberScheduled=4, numberAvailable=3, numberReady=2
        ),
    )
    add(
        data,
        "CronJob",
        "nightly",
        spec=dict(schedule="0 1 * * *", concurrencyPolicy="Forbid"),
        status=dict(lastScheduleTime="2026-01-01T01:00:00Z"),
    )
    add(
        data,
        "Job",
        "nightly-run",
        status=dict(
            conditions=[dict(type="Complete", status="True", message="private")], succeeded=1
        ),
    )
    add(data, "StatefulSet", "db", spec=dict(replicas=2), status=dict(replicas=2, readyReplicas=1))
    with TestClient(create_app(settings)) as client:
        assert discover(client)["status"] == "success"
        rows = {r["kind"]: r["facts"] for r in resources(client)["items"]}
        assert [rows["DaemonSet"][k] for k in ("desired", "current", "available", "ready")] == [
            5,
            4,
            3,
            2,
        ]
        assert rows["CronJob"]["schedule"] == "0 1 * * *"
        assert rows["CronJob"]["last_schedule"] == "2026-01-01T01:00:00+00:00"
        assert rows["Job"]["health"] == "Complete"
        assert rows["StatefulSet"]["health"] == "Reconciling"
        assert "private" not in str(rows)


def test_snapshot_health_and_missing_identity(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    data["/api/v1/nodes?limit=50"]["items"] = [synthetic_node()]
    service = add(data, "Service", "site", spec=dict(selector={"app": "site"}))
    slice_item = add(data, "EndpointSlice", "site-1", endpoints=[dict(conditions=dict(ready=True))])
    slice_item["metadata"].update(
        labels={"kubernetes.io/service-name": "site"},
        ownerReferences=[dict(kind="Service", name="site", uid=service["metadata"]["uid"])],
    )
    path = PATHS["EndpointSlice"] + "?limit=50"

    def status():
        return resources(client, "?kind=Service")["items"][0]["assessment"]["status"]

    with TestClient(create_app(settings)) as client:
        assert discover(client)["status"] == "success"
        assert status() == "healthy"
        summary = client.get("/api/v1/inventory/summary", headers=headers).json()["kubernetes"]
        assert summary["clusters"] == summary["nodes"] == {"healthy": 1}
        assert summary["applications"] == {"healthy": 2}
        row = resources(client, "?kind=EndpointSlice")["items"][0]
        edge = row["links"][0]
        assert edge["basis"] == "uid" and edge["run"] == row["run"]
        assert (
            resources(client, "?kind=Service")["items"][0]["incoming"][0]["observation"]
            == row["observation"]
        )
        previous = data.pop(path)
        assert discover(client)["status"] == "partial"
        assert status() == "unknown"
        assert client.get(url, headers=headers).json()[0]["assessment"]["status"] == "degraded"
        assert resources(client, "?asset_id=" + row["asset_id"])["total"] == 0
        old = "/api/v1/inventory/assets/" + row["asset_id"]
        assert client.get(old, headers=headers).json()["kubernetes"]
        assert (
            client.get(old + "/observations", headers=headers).json()[0]["id"] == row["observation"]
        )
        data[path] = {"items": []}
        assert discover(client)["status"] == "success"
        assert status() == "degraded"
        data[path] = previous
        service["metadata"]["uid"] = str(uuid4())
        discover(client)
        assert status() == "degraded"
        restored = resources(client, "?kind=EndpointSlice")["items"][0]
        assert restored["asset_id"] == row["asset_id"]
        assert not restored["links"] and restored["unresolved"][0]["complete"]
    with TestClient(create_app(settings)) as client:
        assert status() == "degraded"
        assert len(client.get(old + "/observations", headers=headers).json()) == 2


def test_scoped_health_filters_and_provenance(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    settings.kubernetes_file.write_text(
        json.dumps([dict(id=k, name=k, mode="in-cluster") for k in ("first", "second")])
    )
    item = add(
        data,
        "Pod",
        "site",
        status=dict(phase="Running", conditions=[dict(type="Ready", status="True")]),
    )
    item["metadata"]["labels"] = {"app": "site"}
    add(data, "Service", "site", spec=dict(selector={"app": "site"}))
    with TestClient(create_app(settings)) as client:
        for path in (nodes_url, resource_url, url):
            assert client.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
        for query in ("?limit=101", "?offset=-1", "?status=ready", "?asset_id=bad"):
            assert client.get(resource_url + query, headers=headers).status_code == 422
        service = client.app.state.discovery
        discover(client)
        item["status"]["conditions"].append(dict(type="Ready", status="False"))
        run = client.portal.call(service.request, ("kubernetes", "second"))
        client.portal.call(service.wait, run)
        page = resources(client, "?kind=Pod&status=unknown&namespace=team")
        assert page["counts"] == {"healthy": 1, "unknown": 1}
        assert page["total"] == 1 and page["items"][0]["instance"] == "second"
        for instance in ("first", "second"):
            pod, svc = resources(client, "?instance=" + instance + "&sort=kind")["items"]
            edge = svc["links"][0]
            assert edge["basis"] == "inferred"
            assert edge["asset_id"] == pod["asset_id"]
            assert edge["observation"] == pod["observation"]
            assert edge["run"] == pod["run"] == svc["run"]
            assert edge["instance"] == instance


def test_container_lifecycle_and_conflicts(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    runtime = dict(
        name="main",
        state=dict(waiting=dict(reason="CrashLoopBackOff", message="private")),
        restartCount=3,
        ready=False,
    )
    pod = add(
        data,
        "Pod",
        "sample",
        spec=dict(containers=[dict(name="main")]),
        status=dict(
            phase="Running",
            conditions=[dict(type="Ready", status="True")],
            containerStatuses=[runtime],
        ),
    )
    add(
        data,
        "Job",
        "conflict",
        status=dict(conditions=[dict(type=k, status="True") for k in ("Failed", "Complete")]),
    )
    with TestClient(create_app(settings)) as client:
        for expected in ("unhealthy", "healthy", "healthy"):
            discover(client)
            row = resources(client, "?kind=Pod")["items"][0]
            assert "private" not in str(row)
            assert row["assessment"]["status"] == expected
            assert row["facts"]["containers"][0]["assessment"]["status"] == expected
            if expected == "unhealthy":
                runtime.update(state=dict(running={}), ready=True)
            else:
                runtime.update(state=dict(terminated=dict(exitCode=0)), ready=False)
                pod["status"]["phase"] = "Succeeded"
        assert resources(client, "?kind=Job")["counts"] == {"unknown": 1}


def test_large_snapshot_paging_and_cache(tmp_path, monkeypatch):
    from time import perf_counter

    from app.persistence import sqlite

    settings, data = fixture(tmp_path, monkeypatch)
    for kind in ("Deployment", "StatefulSet"):
        for page in range(10):
            key = PATHS[kind] + "?limit=50" + (f"&continue={page}" if page else "")
            data[key] = {
                "items": [
                    dict(
                        metadata=dict(name=f"site-{i:04}", namespace="team", uid=str(uuid4())),
                        spec=dict(replicas=2),
                        status=dict(replicas=2, readyReplicas=i % 2 + 1),
                    )
                    for i in range(page * 50, (page + 1) * 50)
                ],
                "metadata": {"continue": str(page + 1) if page < 9 else ""},
            }
    calls = 0
    history = sqlite._Session.compute_history

    def counted(repo):
        nonlocal calls
        calls += 1
        return history(repo)

    monkeypatch.setattr(sqlite._Session, "compute_history", counted)
    with TestClient(create_app(settings)) as client:
        assert discover(client)["status"] == "success"
        start = perf_counter()
        page = resources(client, "?limit=10&offset=990")
        cold = perf_counter() - start
        assert page["total"] == 1000 and len(page["items"]) == 10
        assert page["counts"] == {"healthy": 500, "degraded": 500}
        start = perf_counter()
        for i in range(20):
            page = resources(
                client,
                f"?limit=10&offset={10 * i}&status=degraded&direction=desc"
                "&kind=Deployment&search=site-",
            )
            assert page["total"] == 250
            assert page["items"][0]["name"] == f"site-{498 - 20 * i:04}"
        print(
            f"1000 resources, cold {cold * 1000:.1f} ms, "
            f"warm filtered mean {(perf_counter() - start) * 50:.1f} ms"
        )
        assert calls == 1


def test_delayed_binding_and_opposing_volume_references(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    add(
        data,
        "StorageClass",
        "local",
        provisioner="example.invalid/local",
        volumeBindingMode="WaitForFirstConsumer",
    )
    claim = add(
        data,
        "PersistentVolumeClaim",
        "files",
        spec=dict(storageClassName="local"),
        status=dict(phase="Pending"),
    )
    with TestClient(create_app(settings)) as client:
        discover(client)

        def pvc():
            return resources(client, "?kind=PersistentVolumeClaim")["items"][0]

        assert pvc()["assessment"]["status"] == "unknown"
        add(
            data,
            "Pod",
            "one",
            spec=dict(volumes=[dict(persistentVolumeClaim=dict(claimName="files"))]),
        )
        discover(client)
        assert pvc()["assessment"]["status"] == "degraded"
        claim["spec"]["volumeName"] = "other"
        claim["status"]["phase"] = "Bound"
        add(
            data,
            "PersistentVolume",
            "disk",
            spec=dict(claimRef=claim["metadata"]),
            status=dict(phase="Bound"),
        )
        discover(client)
        volume = resources(client, "?kind=PersistentVolume")["items"][0]
        assert volume["assessment"]["status"] == "degraded"
        assert not volume["links"] and pvc()["incoming"]
        assert all(link["kind"] != "PersistentVolume" for link in pvc()["incoming"])


def test_cached_health_ages_on_read(tmp_path, monkeypatch):
    from datetime import timedelta

    from app.inventory import kube_health

    settings, data = fixture(tmp_path, monkeypatch)
    data["/api/v1/nodes?limit=50"]["items"] = [synthetic_node()]
    add(data, "Job", "ok", status=dict(conditions=[dict(type="Complete", status="True")]))
    with TestClient(create_app(settings)) as client:
        discover(client)
        row = resources(client)["items"][0]
        assert row["assessment"]["status"] == "healthy"
        assert client.get(nodes_url + "?status=healthy", headers=headers).json()["total"] == 1
        monkeypatch.setattr(kube_health, "FRESHNESS", timedelta(0))
        stale = resources(client, "?status=stale")["items"][0]
        assert stale["observation"] == row["observation"]
        assert "Job Complete" in stale["assessment"]["reason"]
        assert client.get(nodes_url + "?status=healthy", headers=headers).json()["total"] == 0
        assert client.get(url, headers=headers).json()[0]["assessment"]["status"] == "stale"
        assert client.get("/api/v1/inventory/summary", headers=headers).json()["kubernetes"][
            "workloads"
        ] == {"stale": 1}


def test_dashboard_discovery_reconciliation(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    add(data, "Service", "internal", spec=dict(clusterIP="192.0.2.8", ports=[dict(port=80)]))
    ingress = add(
        data,
        "Ingress",
        "portal",
        spec=dict(
            tls=[dict(hosts=["portal.example.test"])],
            rules=[
                dict(
                    host="portal.example.test",
                    http=dict(
                        paths=[
                            dict(
                                path="/",
                                pathType="Prefix",
                                backend=dict(service=dict(name="internal", port=dict(number=80))),
                            )
                        ]
                    ),
                )
            ],
        ),
    )
    route = "/api/v1/dashboard/services"
    with TestClient(create_app(settings), headers=headers) as client:
        assert discover(client)["status"] == "success"
        rows = {row["name"]: row for row in client.get(route).json()}
        assert "internal" not in rows
        internal_rows = client.get(route + "?include_internal=true").json()
        assert any(row["name"] == "Internal" and row["url"] == "" for row in internal_rows)
        assert rows["Portal"]["url"] == "https://portal.example.test/"
        override = {**rows["Portal"], "name": "My portal", "hidden": True}
        assert client.put(route, json=override).status_code == 200
        assert discover(client)["status"] == "success"
        assert override in client.get(route).json()
        ingress["spec"]["tls"] = []
        assert discover(client)["status"] == "success"
        updated = {**override, "url": "http://portal.example.test/"}
        assert updated in client.get(route).json()
        explicit = {**updated, "url": "https://override.example.test/"}
        assert client.put(route, json=explicit).status_code == 200
        ingress["spec"]["tls"] = [dict(hosts=["portal.example.test"])]
        assert discover(client)["status"] == "success"
        assert explicit in client.get(route).json()


def test_dashboard_deduplicates_transport_routes_but_keeps_shared_ingress_apps(
    tmp_path, monkeypatch
):
    settings, data = fixture(tmp_path, monkeypatch)
    balancer = {"loadBalancer": {"ingress": [{"ip": "192.0.2.10"}]}}
    add(
        data,
        "Service",
        "traefik-http",
        spec=dict(type="LoadBalancer", ports=[dict(port=80)]),
        status=balancer,
    )
    add(
        data,
        "Service",
        "traefik-https",
        spec=dict(type="LoadBalancer", ports=[dict(port=443)]),
        status=balancer,
    )
    for name, host in (("grafana", "grafana.example.test"), ("rancher", "rancher.example.test")):
        route_spec = dict(
            tls=[dict(hosts=[host])],
            rules=[
                dict(
                    host=host,
                    http=dict(
                        paths=[
                            dict(
                                path="/",
                                pathType="Prefix",
                                backend=dict(service=dict(name=name, port=dict(number=80))),
                            )
                        ]
                    ),
                )
            ],
        )
        add(data, "Ingress", name, spec=route_spec, status=balancer)
    route = "/api/v1/dashboard/services"
    with TestClient(create_app(settings), headers=headers) as client:
        assert discover(client)["status"] == "success"
        rows = client.get(route).json()
        names = [row["name"] for row in rows]
        assert names.count("Traefik") == 1
        assert {row["name"] for row in rows} >= {"Grafana", "Rancher"}
        assert {row["url"] for row in rows if row["name"] in {"Grafana", "Rancher"}} == {
            "https://grafana.example.test/",
            "https://rancher.example.test/",
        }
        assert not any(row["url"] == "http://192.0.2.10" for row in rows)


def test_dashboard_includes_external_ip_web_endpoint(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    add(
        data,
        "Service",
        "external-app",
        spec=dict(
            type="ClusterIP",
            externalIPs=["192.0.2.20"],
            ports=[dict(name="http-web", port=8080)],
        ),
    )
    route = "/api/v1/dashboard/services"
    with TestClient(create_app(settings), headers=headers) as client:
        assert discover(client)["status"] == "success"
        assert any(row["url"] == "http://192.0.2.20:8080" for row in client.get(route).json())


def test_dashboard_preserves_manual_service_when_internal_filter_changes(tmp_path, monkeypatch):
    settings, data = fixture(tmp_path, monkeypatch)
    add(data, "Service", "only-internal", spec=dict(clusterIP="192.0.2.30", ports=[dict(port=80)]))
    route = "/api/v1/dashboard/services"
    with TestClient(create_app(settings), headers=headers) as client:
        assert discover(client)["status"] == "success"
        manual = dict(id="bookmark", name="Manual Portal", url="https://manual.example.test/")
        assert client.put(route, json=manual).status_code == 200
        assert any(row["id"] == "bookmark" for row in client.get(route).json())
        assert any(
            row["id"] == "bookmark" for row in client.get(route + "?include_internal=true").json()
        )
        assert not client.get(route).json()[0].get("hidden", False)
