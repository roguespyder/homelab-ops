"""Isolated uvicorn entry point for the Chromium test subprocess only."""

from contextlib import nullcontext
from uuid import uuid4

from app.discovery.providers import kube_auth
from app.main import app

__all__ = ["app"]

responses = {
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
