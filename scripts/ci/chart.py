"""Offline rendering. Never resolve a cluster context or use deployment credentials."""

import hashlib
import os
import re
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


def check_credentials(container, volumes, live, alternate):
    paths = []
    for mount in container["volumeMounts"]:
        # The packaged backend aliases /var/run to /run.
        path = Path(re.sub(r"^/var/run(?=/|$)", "/run", mount["mountPath"]))
        for other in paths:
            assert not (path.is_relative_to(other) or other.is_relative_to(path)), (
                path,
                other,
            )
        paths.append(path)
        if path == Path("/run/secrets"):
            assert mount == {
                "name": "credentials",
                "mountPath": "/run/secrets",
                "readOnly": True,
            }
    assert Path("/run/secrets") in paths
    backend = container["name"] == "backend"
    name = "alternate" if alternate else "ops-access"
    items = [{"key": "api_token", "path": "api_token"}]
    if not backend:
        items.append({"key": "browser_password", "path": "browser_password"})
    assert {key for key, v in volumes.items() if "projected" in v} == (
        {"credentials"} if backend and live else set()
    )
    if backend and live:
        root = "kubernetes.io/serviceaccount/"
        assert volumes["credentials"]["projected"] == {
            "defaultMode": 0o440,
            "sources": [
                {"secret": {"name": name, "items": items}},
                {
                    "serviceAccountToken": {
                        "path": root + "token",
                        "expirationSeconds": 3600,
                    }
                },
                {
                    "configMap": {
                        "name": "kube-root-ca.crt",
                        "items": [{"key": "ca.crt", "path": root + "ca.crt"}],
                    }
                },
            ],
        }
    else:
        assert volumes["credentials"]["secret"] == {
            "defaultMode": 0o440,
            "secretName": name,
            "items": items,
        }


def check(folder):
    """Validate every reviewed render against pinned Kubernetes schemas."""
    helm = folder / "linux-amd64/helm"
    env = {"HOME": str(folder), "KUBECONFIG": "/dev/null", "PATH": os.environ["PATH"]}
    for data in render(helm, env):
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


def render(helm, env):
    """Check chart invariants offline before validating against remote schemas."""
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
    # Keep each rejection independent. A disabled provider alone would
    # otherwise hide a regression in the demo isolation or model check.
    for bad in [
        "networkPolicy.enabled=true,networkPolicy.dnsNamespace=",
        "intelligence.enabled=true",
        "intelligence.enabled=true,intelligence.provider=openai,intelligence.model=fixture,intelligence.openaiSecret=external",
        "demo=false,intelligence.enabled=true,intelligence.provider=openai,intelligence.openaiSecret=external",
        "intelligence.maxContextSize=0",
        "intelligence.timeoutSeconds=301",
        "intelligence.ollamaNumCtx=511",
        "intelligence.ollamaKeepAlive=forever",
        "demo=false,intelligence.enabled=true,intelligence.provider=openai,intelligence.model=fixture",
        "demo=false,intelligence.enabled=true,intelligence.provider=ollama,intelligence.model=fixture",
        "intelligence.ollamaBaseUrl=http://user:pass@example.invalid",
        "intelligence.openaiApiKey=forbidden",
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
        "ollama": [
            "--set",
            "demo=false,intelligence.enabled=true,intelligence.provider=ollama,intelligence.model=fixture,intelligence.ollamaBaseUrl=https://example.invalid",
        ],
        "openai": [
            "--set",
            "demo=false,intelligence.enabled=true,intelligence.provider=openai,intelligence.model=fixture,intelligence.openaiSecret=external",
        ],
        "isolated": [
            "--set",
            "networkPolicy.enabled=true,networkPolicy.dnsNamespace=resolver,networkPolicy.dnsPodLabels.k8s-app=custom",
        ],
        "live": [
            "--set",
            "demo=false,discovery.enabled=true,discovery.instance=fixture,discovery.displayName=Fixture,discovery.createRBAC=true,credentialsSecret=alternate",
        ],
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
        "homelab": [
            "-f",
            "deploy/helm/ops/values-homelab.yaml",
            "--set-string",
            "ingress.host=example.invalid",
            "--set-string",
            "intelligence.ollamaBaseUrl=http://192.0.2.85",
            "--set-json",
            'networkPolicy.frontendFrom=[{"namespaceSelector":{"matchLabels":{"kubernetes.io/metadata.name":"traefik"}},"podSelector":{"matchLabels":{"app.kubernetes.io/name":"traefik"}}}]',
            "--set-json",
            'networkPolicy.backendEgress=[{"to":[{"ipBlock":{"cidr":"192.0.2.85/32"}}],"ports":[{"port":11434,"protocol":"TCP"}]}]',
        ],
    }.items():
        data = subprocess.check_output([*template, *args], env=env)
        docs = list(yaml.safe_load_all(data))
        kinds = [r["kind"] for r in docs]
        integrated = profile == "integrated"
        homelab = profile == "homelab"
        live = integrated or homelab or profile == "live"
        assert (
            "Secret" not in kinds
            and b"Bearer " not in data
            and b"BEGIN PRIVATE" not in data
        )
        assert ("Ingress" in kinds) == (integrated or homelab)
        assert ("ClusterRole" in kinds) == live
        assert ("ClusterRoleBinding" in kinds) == live
        assert kinds.count("NetworkPolicy") == 2 * int(
            integrated or homelab or profile == "isolated"
        )
        assert kinds.count("PersistentVolumeClaim") == int(
            profile not in ("upgrade", "homelab")
        )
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
            if kind == "ClusterRoleBinding":
                assert obj["subjects"] == [
                    {
                        "kind": "ServiceAccount",
                        "namespace": "synthetic",
                        "name": "ops-fixture-backend",
                    }
                ]
            if kind == "NetworkPolicy":
                rules = obj["spec"]["egress"]
                if obj["metadata"]["name"].endswith("-backend"):
                    if homelab:
                        assert rules == [
                            {
                                "to": [{"ipBlock": {"cidr": "192.0.2.85/32"}}],
                                "ports": [{"port": 11434, "protocol": "TCP"}],
                            }
                        ]
                    else:
                        assert rules == []
                else:
                    backend_rule, dns = rules
                    assert backend_rule["ports"] == [{"port": 8000, "protocol": "TCP"}]
                    custom = profile == "isolated"
                    assert dns["to"] == [
                        {
                            "namespaceSelector": {
                                "matchLabels": {
                                    "kubernetes.io/metadata.name": "resolver"
                                    if custom
                                    else "kube-system"
                                }
                            },
                            "podSelector": {
                                "matchLabels": {
                                    "k8s-app": "custom" if custom else "kube-dns"
                                }
                            },
                        }
                    ]
                    assert {(p["port"], p["protocol"]) for p in dns["ports"]} == {
                        (53, "TCP"),
                        (53, "UDP"),
                    }
                    if homelab:
                        assert obj["spec"]["ingress"] == [
                            {
                                "from": [
                                    {
                                        "namespaceSelector": {
                                            "matchLabels": {
                                                "kubernetes.io/metadata.name": "traefik"
                                            }
                                        },
                                        "podSelector": {
                                            "matchLabels": {
                                                "app.kubernetes.io/name": "traefik"
                                            }
                                        },
                                    }
                                ],
                                "ports": [{"port": 8080, "protocol": "TCP"}],
                            }
                        ]
            if kind == "ConfigMap" and not live:
                inference = profile in ("ollama", "openai", "homelab")
                homelab = profile == "homelab"
                expected = {
                    "OPS_INTELLIGENCE_ENABLED": str(inference).lower(),
                    "OPS_INTELLIGENCE_ALLOW_OPENAI": "false",
                    "OPS_OLLAMA_ALLOWED_ORIGINS": "[]",
                    "OPS_INTELLIGENCE_PROVIDER": profile if inference else "disabled",
                    "OPS_INTELLIGENCE_TIMEOUT_SECONDS": "180" if homelab else "15",
                    "OPS_OLLAMA_THINK": "false",
                    "OPS_OLLAMA_NUM_CTX": "8192",
                    "OPS_OLLAMA_NUM_PREDICT": "512",
                    "OPS_OLLAMA_KEEP_ALIVE": "5m",
                    "OPS_INTELLIGENCE_MAX_QUESTION_LENGTH": "500",
                    "OPS_INTELLIGENCE_MAX_EVIDENCE_ITEMS": "100",
                    "OPS_INTELLIGENCE_HEALTH_MAX_EVIDENCE_ITEMS": "500",
                    "OPS_INTELLIGENCE_MAX_CONTEXT_SIZE": "24000",
                    "OPS_INTELLIGENCE_MAX_OUTPUT_SIZE": "4096",
                    "OPS_INTELLIGENCE_CONCURRENCY": "1" if homelab else "2",
                    "OPS_DEMO_ENABLED": str(not inference).lower(),
                    "OPS_SCHEDULING_ENABLED": "false",
                    "OPS_LAN_DISCOVERY_ENABLED": "false",
                    "OPS_LAN_AUTHORIZED_NETWORKS": "[]",
                    "OPS_LAN_EXCLUDED_NETWORKS": "[]",
                }
                if inference:
                    expected["OPS_INTELLIGENCE_MODEL"] = "qwen3.5:4b" if homelab else "fixture"
                if profile == "ollama":
                    expected["OPS_OLLAMA_BASE_URL"] = "https://example.invalid"
                if homelab:
                    expected["OPS_OLLAMA_BASE_URL"] = "https://example.invalid"
                assert obj["data"] == expected
            if kind == "PersistentVolumeClaim":
                assert obj["spec"]["accessModes"] == ["ReadWriteOnce"]
                assert (
                    obj["metadata"]["annotations"]["helm.sh/resource-policy"] == "keep"
                )
            if kind == "Ingress":
                assert obj["spec"]["tls"][0]["secretName"] == (
                    "ops-roguespyder-tls" if homelab else "external-tls"
                )
                if homelab:
                    assert obj["spec"]["rules"][0]["host"] == "example.invalid"
                    assert obj["metadata"]["annotations"] == {
                        "traefik.ingress.kubernetes.io/router.entrypoints": "websecure"
                    }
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
            assert pod["serviceAccountName"] == "ops-fixture-" + container["name"]
            assert ("integrations" in volumes) == (backend and integrated)
            if backend and integrated:
                assert volumes["integrations"]["secret"]["secretName"] == "external"
            check_credentials(container, volumes, live, profile == "live")
            # A ConfigMap must never deliver a provider key to the browser
            # proxy. Only the opted-in backend may reference the external key.
            if backend:
                assert container["envFrom"] == [
                    {"configMapRef": {"name": "ops-fixture"}}
                ]
            else:
                assert "envFrom" not in container
            keys = [
                e for e in container.get("env", []) if e["name"] == "OPS_OPENAI_API_KEY"
            ]
            if backend and profile == "openai":
                assert len(keys) == 1
                assert keys[0]["valueFrom"]["secretKeyRef"] == {
                    "name": "external",
                    "key": "openai_api_key",
                    "optional": True,
                }
            else:
                assert not keys
            if backend:
                assert (
                    pod["securityContext"]["runAsUser"]
                    == pod["securityContext"]["fsGroup"]
                    == 10001
                )
            assert (
                pod["securityContext"]["runAsNonRoot"]
                and pod["securityContext"]["runAsUser"] > 0
            )
            assert re.fullmatch(r"[^@]+@sha256:[0-9a-f]{64}", container["image"])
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
                    "restored"
                    if profile == "upgrade"
                    else "ops-inventory-data"
                    if homelab
                    else "ops-fixture-data"
                )
            else:
                assert "integrations" not in volumes and "data" not in volumes
        print(profile, len(docs), "resources verified")
        yield data


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        install(root)
        check(root)
