"""Isolated uvicorn entry point for the Chromium test subprocess only."""

from contextlib import nullcontext
from uuid import uuid4

from app.core.config import Settings
from app.discovery.providers import kube_auth
from app.discovery.providers.kube_resources import PATHS
from app.main import create_app

# Only use the synthetic child process environment from frontend/acceptance.ts.
# Metrics views must never pick up the operator's telemetry sources from .env.
app = create_app(Settings(_env_file=None))

responses = {
    **{path + "?limit=50": {"items": []} for path in PATHS.values()},
    "/version": {"gitVersion": "v1.34.0"},
    "/api/v1": {"resources": [{"name": "nodes", "verbs": ["list"]}]},
    "/api/v1/namespaces/kube-system": {"metadata": {"name": "kube-system", "uid": str(uuid4())}},
    "/api/v1/nodes?limit=50": {
        "items": [
            {
                "metadata": {"name": f"worker-{i:02}", "uid": str(uuid4())},
                "status": {
                    "conditions": [{"type": "Ready", "status": "True" if i else "False"}],
                    "capacity": {"memory": "8Gi", "cpu": "4", "example.invalid/gpu": "1"},
                    "allocatable": {"memory": "7Gi", "cpu": "3500m"},
                    "nodeInfo": {"osImage": "Example Linux", "containerRuntimeVersion": "sample"},
                },
            }
            for i in range(11)
        ]
    },
}
kube_auth.session = lambda _: nullcontext(responses.__getitem__)


def resource(kind, name, **fields):
    meta = dict(name=name, namespace="team", uid=str(uuid4()))
    responses[PATHS[kind] + "?limit=50"]["items"].append(dict(metadata=meta, **fields))
    return meta


resource("Namespace", "team", status=dict(phase="Active"))
for i in range(11):
    deployment = resource(
        "Deployment",
        f"site-{i:02}",
        spec=dict(replicas=2),
        status=dict(replicas=2, readyReplicas=2, availableReplicas=1),
    )


def owner(kind, meta):
    return dict(kind=kind, name=meta["name"], uid=meta["uid"], controller=True)


rs = resource("ReplicaSet", "site-rs", spec=dict(replicas=2))
rs["ownerReferences"] = [owner("Deployment", deployment)]
pod = resource(
    "Pod",
    "web-pod",
    spec=dict(
        nodeName="worker-00",
        volumes=[dict(persistentVolumeClaim=dict(claimName="site-data"))],
        containers=[
            dict(name="web", image="example/web:v1", resources=dict(requests=dict(cpu="200m")))
        ],
    ),
    status=dict(
        phase="Running",
        conditions=[dict(type="Ready", status="True")],
        containerStatuses=[dict(name="web", ready=True, restartCount=0, state=dict(running={}))],
    ),
)
pod["ownerReferences"] = [owner("ReplicaSet", rs)]

pod["labels"] = {"app": "site"}
resource(
    "Service",
    "web-service",
    spec=dict(
        selector={"app": "site"}, ports=[dict(port=80, targetPort=8080)], clusterIP="192.0.2.1"
    ),
)
resource(
    "Ingress",
    "web-route",
    spec=dict(
        rules=[
            dict(
                host="site.invalid",
                http=dict(
                    paths=[
                        dict(
                            path="/",
                            pathType="Prefix",
                            backend=dict(service=dict(name="web-service", port=dict(number=80))),
                        )
                    ]
                ),
            )
        ]
    ),
)
slice_meta = resource(
    "EndpointSlice",
    "web-slice",
    addressType="IPv4",
    endpoints=[
        dict(addresses=["192.0.2.2"], conditions=dict(ready=True), targetRef=owner("Pod", pod))
    ],
)
slice_meta["labels"] = {"kubernetes.io/service-name": "web-service"}

resource(
    "StorageClass", "standard", provisioner="example.invalid/storage", allowVolumeExpansion=True
)
claim = resource(
    "PersistentVolumeClaim",
    "site-data",
    spec=dict(
        storageClassName="standard",
        volumeName="site-volume",
        resources=dict(requests=dict(storage="2Gi")),
    ),
    status=dict(phase="Bound", capacity=dict(storage="2Gi")),
)
resource(
    "PersistentVolume",
    "site-volume",
    spec=dict(storageClassName="standard", capacity=dict(storage="2Gi"), claimRef=claim),
    status=dict(phase="Bound"),
)

# Exercise paging and large reverse namespace relationships without external I/O.
for page in range(5):
    path = PATHS["Job"] + "?limit=50" + (f"&continue={page}" if page else "")
    responses[path] = {
        "items": [
            dict(
                metadata=dict(name=f"batch-{i:03}", namespace="team", uid=str(uuid4())),
                status=dict(conditions=[dict(type="Complete", status="True")]),
            )
            for i in range(page * 50, (page + 1) * 50)
        ],
        "metadata": {"continue": str(page + 1) if page < 4 else ""},
    }
