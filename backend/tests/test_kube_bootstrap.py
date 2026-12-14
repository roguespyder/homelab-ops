import base64
import json
import os
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

import kube_bootstrap as bootstrap
from app.discovery.providers.kube_auth import connections, session


@pytest.mark.parametrize("prefix,namespace", [("", "roguespyder"), ("blue-", "separate")])
def test_render(tmp_path, prefix, namespace):
    base = Path(__file__).resolve().parents[2] / "deployment/kubernetes/rbac"
    for path in base.glob("*.yaml"):
        (tmp_path / path.name).write_bytes(path.read_bytes())
    if prefix:
        with (tmp_path / "kustomization.yaml").open("a") as stream:
            stream.write(f"namePrefix: {prefix}\nnamespace: {namespace}\n")
    rendered = subprocess.check_output(
        ["kubectl", "kustomize", tmp_path],
        env={**os.environ, "KUBECONFIG": os.devnull, "KUBECTL_KUBERC": "false"},
    )
    docs = list(yaml.safe_load_all(rendered))
    assert len(docs) == 4
    resources = {doc["kind"]: doc for doc in docs}
    name = prefix + "roguespyder-discovery"
    assert resources["Namespace"]["metadata"] == {"name": namespace}
    sa = resources["ServiceAccount"]
    assert sa["metadata"] == {"name": name, "namespace": namespace}
    assert sa["automountServiceAccountToken"] is False
    role = resources["ClusterRole"]
    assert role["metadata"] == {"name": name}
    assert "aggregationRule" not in role
    assert role["rules"] == [
        dict(nonResourceURLs=["/version", "/api/v1"], verbs=["get"]),
        dict(
            apiGroups=[""], resources=["namespaces"], resourceNames=["kube-system"], verbs=["get"]
        ),
        dict(
            apiGroups=[""],
            resources=[
                "nodes",
                "namespaces",
                "pods",
                "services",
                "persistentvolumes",
                "persistentvolumeclaims",
            ],
            verbs=["list"],
        ),
        dict(
            apiGroups=["apps"],
            resources=["deployments", "statefulsets", "daemonsets", "replicasets"],
            verbs=["list"],
        ),
        dict(apiGroups=["batch"], resources=["jobs", "cronjobs"], verbs=["list"]),
        dict(apiGroups=["networking.k8s.io"], resources=["ingresses"], verbs=["list"]),
        dict(apiGroups=["discovery.k8s.io"], resources=["endpointslices"], verbs=["list"]),
        dict(apiGroups=["storage.k8s.io"], resources=["storageclasses"], verbs=["list"]),
    ]
    binding = resources["ClusterRoleBinding"]
    assert binding["metadata"] == {"name": name}
    assert binding["roleRef"] == dict(
        apiGroup="rbac.authorization.k8s.io", kind="ClusterRole", name=name
    )
    assert binding["subjects"] == [dict(kind="ServiceAccount", name=name, namespace=namespace)]


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    # /tmp has a workstation .git marker, so use an isolated /var/tmp root for
    # the bootstrap's intentional refusal to write beneath Git checkouts.
    from tempfile import mkdtemp

    tmp_path = Path(mkdtemp(prefix="rs-kube-bootstrap-", dir="/var/tmp"))
    cert = subprocess.check_output(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            os.devnull,
            "-subj",
            "/CN=synthetic",
        ],
        stderr=subprocess.DEVNULL,
    )
    cluster = {
        "server": "https://example.invalid",
        "certificate-authority-data": base64.b64encode(cert).decode(),
    }
    auth = {"token": "source-secret"}
    doc = dict(
        contexts=[dict(name="selected", context=dict(cluster="c", user="u"))],
        users=[dict(name="u", user=auth)],
        clusters=[dict(name="c", cluster=cluster)],
    )
    source = tmp_path / "source"
    source.touch()
    out = tmp_path / "bundle"
    args = [
        "--source",
        str(source),
        "--context",
        "selected",
        "--account",
        "reader",
        "--namespace",
        "test",
        "--duration",
        "30m",
        "--output",
        str(out),
        "--id",
        "alpha",
        "--name",
        "Alpha",
    ]
    status = dict(token="temporary-secret", expirationTimestamp="2099-01-01T00:00:00Z")
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        assert cmd[:3] == ["kubectl", f"--kubeconfig={source}", "--context=selected"]
        assert kwargs["capture_output"] and kwargs["check"]
        if cmd[3] == "config":
            assert "--minify" in cmd
            result = doc
        else:
            assert cmd[3:] == [
                "--namespace=test",
                "create",
                "token",
                "reader",
                "--duration=30m",
                "-o",
                "json",
            ]
            result = {"status": status}
        return SimpleNamespace(stdout=json.dumps(result).encode())

    monkeypatch.setattr(subprocess, "run", run)
    from contextlib import nullcontext

    from app.discovery.providers import kube_auth

    monkeypatch.setattr(kube_auth, "session", lambda _config: nullcontext())
    return SimpleNamespace(
        args=args, out=out, status=status, auth=auth, cluster=cluster, calls=calls, doc=doc
    )


def test_generate_renew(fixture, capsys):
    f = fixture
    assert bootstrap.main(f.args) == 0
    manifest = f.out / "clusters.json"
    config = f.out / "kubeconfig"
    assert stat.S_IMODE(f.out.stat().st_mode) == 0o700
    for path in (manifest, config):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert "source-secret" not in path.read_text()
    (entry,) = connections(manifest)
    assert (entry.id, entry.name, entry.context, entry.file) == (
        "alpha",
        "Alpha",
        "test/reader",
        config,
    )
    with session(entry):
        pass
    assert "temporary-secret" not in manifest.read_text()
    assert "temporary-secret" in config.read_text()
    inode = config.stat().st_ino
    assert bootstrap.main(f.args) == 1
    f.status["token"] = "new-secret"
    assert bootstrap.main([*f.args, "--renew"]) == 0
    assert config.stat().st_ino != inode
    assert json.loads(config.read_bytes())["users"][0]["user"] == {"token": "new-secret"}
    assert "secret" not in str(capsys.readouterr())


@pytest.mark.parametrize("namespace", [None, "test"])
def test_selected_context_namespace_optional(fixture, namespace):
    context = fixture.doc["contexts"][0]["context"]
    if namespace is not None:
        context["namespace"] = namespace
    assert bootstrap.main(fixture.args) == 0


def test_selected_context_namespace_mismatch_fails_safely(fixture):
    fixture.doc["contexts"][0]["context"]["namespace"] = "other"
    assert bootstrap.main(fixture.args) == 1
    assert not fixture.out.exists()


def test_selected_context_namespace_must_match_renewal_scope(fixture):
    assert bootstrap.main(fixture.args) == 0
    fixture.doc["contexts"][0]["context"]["namespace"] = "other"
    target = fixture.out / "kubeconfig"
    previous = target.read_bytes()
    assert bootstrap.main([*fixture.args, "--renew"]) == 1
    assert target.read_bytes() == previous


@pytest.mark.parametrize(
    "change",
    [
        {"server": "http://example.invalid"},
        {"insecure-skip-tls-verify": True},
        {"certificate-authority-data": "invalid"},
        {"proxy-url": "https://example.invalid"},
    ],
)
def test_untrusted(fixture, change):
    fixture.cluster.update(change)
    assert bootstrap.main(fixture.args) == 1
    assert len(fixture.calls) == 1
    assert not fixture.out.exists()


def test_plugin(fixture):
    fixture.auth.update({"exec": {"command": "unsupported"}})
    assert bootstrap.main(fixture.args) == 1
    assert len(fixture.calls) == 1


@pytest.mark.parametrize(
    "failure", ["expired", "invalid", "replace", "link", "endpoint", "kubectl"]
)
def test_safe_failure(fixture, failure, monkeypatch, capsys):
    f = fixture
    assert bootstrap.main(f.args) == 0
    target = f.out / "kubeconfig"
    old = target.read_bytes()
    f.status["token"] = "other-secret"

    def fail(*args, **kwargs):
        raise OSError("secret")

    if failure == "expired":
        f.status["expirationTimestamp"] = "2000-01-01T00:00:00Z"
    elif failure == "invalid":
        f.status["token"] = "secret\n"
    elif failure == "replace":
        monkeypatch.setattr(Path, "replace", fail)
    elif failure == "link":
        other = target.rename(f.out / "other")
        target.symlink_to(other)
    elif failure == "endpoint":
        f.cluster["server"] = "https://another.invalid"
    else:
        monkeypatch.setattr(subprocess, "run", fail)
    assert bootstrap.main([*f.args, "--renew"]) == 1
    assert target.read_bytes() == old
    assert "secret" not in str(capsys.readouterr())
