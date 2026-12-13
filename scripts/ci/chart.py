"""Offline rendering. Never resolve a cluster context or use deployment credentials."""

import hashlib
import os
import subprocess
import tarfile
import tempfile
from pathlib import Path

import yaml

chart = "deploy/helm/ops"
schema = "https://raw.githubusercontent.com/yannh/kubernetes-json-schema/8f3a9bddccbbf525cf0ec3580f752659011e1fa8/{{.NormalizedKubernetesVersion}}-standalone-strict/{{.ResourceKind}}{{.KindSuffix}}.json"
artifacts = {
    "linux-amd64/helm": (
        "https://get.helm.sh/helm-v3.22.1-linux-amd64.tar.gz",
        "896cf63684a42a723d61c980369d6e588330927deb13676ca0d85006dd6da0ea",
    ),
    "kubeconform": (
        "https://github.com/yannh/kubeconform/releases/download/v0.8.0/kubeconform-linux-amd64.tar.gz",
        "9bc2bffbf71f261128533edaf912153948b7ff238f9a531ae6d34466ec287883",
    ),
}


def install(folder):
    for name, (url, expected) in artifacts.items():
        file = folder / "tool.tar.gz"
        subprocess.run(
            [
                "curl",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                "--retry",
                "2",
                "--max-time",
                "120",
                "-fsSL",
                url,
                "-o",
                file,
            ],
            check=True,
        )
        if hashlib.sha256(file.read_bytes()).hexdigest() != expected:
            raise ValueError("Invalid digest")
        with tarfile.open(file) as tar:
            tar.extract(name, folder, filter="data")


def check(folder):
    helm = folder / "linux-amd64/helm"
    env = {"HOME": str(folder), "KUBECONFIG": "/dev/null", "PATH": os.environ["PATH"]}
    subprocess.run([helm, "lint", "--strict", chart], env=env, check=True)
    template = [
        helm,
        "template",
        "fixture",
        chart,
        "--namespace",
        "synthetic",
        "--kube-version",
        "1.34.0",
    ]
    for bad in [
        "backend.replicas=2",
        "storage.accessMode=ReadWriteMany",
        "demo=false,telemetry=true",
        "discovery.createRBAC=true",
        "ingress.enabled=true,ingress.host=test.invalid,ingress.className=private",
        "credentialsSecret=",
        "backend.image.digest=latest",
        "demo=true,management=true",
    ]:
        assert (
            subprocess.run(
                [*template, "--set", bad], env=env, capture_output=True, check=False
            ).returncode
            != 0
        ), bad
    for profile, args in {
        "default": [],
        "fleet": ["-f", "deploy/fleet/evaluation.yaml"],
        "upgrade": [
            "--is-upgrade",
            "--set",
            "storage.existingClaim=restored,storage.size=10Gi",
        ],
        "integrated": [
            "--set",
            "demo=false,discovery.enabled=true,discovery.createRBAC=true,discovery.instance=fixture,discovery.displayName=Fixture,telemetry=true,applications=true,management=true,configurationSecret=external,networkPolicy.enabled=true,ingress.enabled=true,ingress.className=private,ingress.host=example.invalid,ingress.tlsSecret=external-tls",
        ],
    }.items():
        data = subprocess.check_output([*template, *args], env=env)
        subprocess.run(
            [
                folder / "kubeconform",
                "-strict",
                "-summary",
                "-kubernetes-version",
                "1.34.0",
                "-schema-location",
                schema,
            ],
            input=data,
            env=env,
            check=True,
        )
        docs = list(yaml.safe_load_all(data))
        kinds = [r["kind"] for r in docs]
        integrated = profile == "integrated"
        assert (
            "Secret" not in kinds
            and b"Bearer " not in data
            and b"BEGIN PRIVATE" not in data
        )
        assert ("Ingress" in kinds) == integrated
        assert ("ClusterRole" in kinds) == integrated
        assert kinds.count("NetworkPolicy") == 2 * int(integrated)
        assert kinds.count("PersistentVolumeClaim") == int(profile != "upgrade")
        assert (
            kinds.count("Deployment")
            == kinds.count("Service")
            == kinds.count("ServiceAccount")
            == 2
        )
        for obj in docs:
            kind = obj["kind"]
            if kind == "ClusterRole":
                for rule in obj["rules"]:
                    assert set(rule["verbs"]) <= {"get", "list"}
                    assert not set(rule.get("resources", [])) & {
                        "*",
                        "secrets",
                        "pods/exec",
                    }
            if kind == "ConfigMap" and not integrated:
                assert obj["data"] == {
                    "OPS_DEMO_ENABLED": "true",
                    "OPS_SCHEDULING_ENABLED": "false",
                }
            if kind == "PersistentVolumeClaim":
                assert obj["spec"]["accessModes"] == ["ReadWriteOnce"]
                assert (
                    obj["metadata"]["annotations"]["helm.sh/resource-policy"] == "keep"
                )
            if kind == "Ingress":
                assert obj["spec"]["tls"][0]["secretName"] == "external-tls"
            if kind == "Service":
                assert obj["spec"]["type"] == "ClusterIP"
            if kind != "Deployment":
                continue
            spec = obj["spec"]
            pod = spec["template"]["spec"]
            (container,) = pod["containers"]
            backend = container["name"] == "backend"
            volumes = {v["name"]: v for v in pod["volumes"]}
            assert not pod["automountServiceAccountToken"]
            assert ("identity" in volumes) == (integrated and backend)
            assert (
                pod["securityContext"]["runAsNonRoot"]
                and pod["securityContext"]["runAsUser"] > 0
            )
            assert "@sha256:" in container["image"]
            assert container["securityContext"] == {
                "readOnlyRootFilesystem": True,
                "allowPrivilegeEscalation": False,
                "capabilities": {"drop": ["ALL"]},
            }
            assert {
                "livenessProbe",
                "startupProbe",
                "readinessProbe",
                "resources",
            } <= container.keys()
            if backend:
                assert spec["replicas"] == 1 and spec["strategy"]["type"] == "Recreate"
                assert volumes["data"]["persistentVolumeClaim"]["claimName"] == (
                    "restored" if profile == "upgrade" else "ops-fixture-data"
                )
            else:
                assert "integrations" not in volumes and "data" not in volumes
        print(profile, len(docs), "resources verified")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        install(root)
        check(root)
