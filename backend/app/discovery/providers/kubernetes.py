"""Read-only snapshots from one explicitly authorized API origin."""

import re

from app.discovery.execution import DiscoveryContext, DiscoveryError, DiscoveryResult
from app.discovery.models import ProviderMetadata
from app.discovery.providers import kube_auth
from app.discovery.providers.kube_nodes import inventory, uid
from app.discovery.providers.kube_resources import collect
from app.domain.assets import AssetIdentifier
from app.domain.base import utc_now
from app.domain.observations import AssetObservation


def cluster(get, config, provenance, errors):
    version = get("/version")
    release = version["gitVersion"]
    if not re.fullmatch(r"v[0-9]+\.[0-9]+[a-zA-Z0-9.+_-]{0,96}", release):
        raise ValueError
    platform = version.get("platform")
    if not isinstance(platform, str) or not re.fullmatch(
        r"[a-z0-9_-]{1,32}/[a-z0-9_-]{1,32}", platform
    ):
        platform = None
    hint = next(
        (
            d
            for d in ("k3s", "rke2", "eks", "gke")
            if re.search(rf"[+-]{d}(?:\d|[-.]|$)", release.lower())
        ),
        None,
    )
    capabilities = []
    try:
        resources = get("/api/v1")["resources"]
        for resource, verb in (("nodes", "list"), ("namespaces", "get")):
            if any(r.get("name") == resource and verb in r.get("verbs", []) for r in resources):
                capabilities.append(f"{resource}.{verb}")
    except Exception:
        errors.append(
            DiscoveryError(code="unavailable", message="Core API capabilities unavailable")
        )
    identity = None
    try:
        metadata = get("/api/v1/namespaces/kube-system")["metadata"]
        if metadata["name"] == "kube-system":
            identity = uid(metadata["uid"])
    except Exception:
        pass
    if identity:
        key = AssetIdentifier(identifier_type="provider_id", value=identity, scope="kube-system")
    else:
        errors.append(DiscoveryError(code="unavailable", message="Cluster identity unavailable"))
        key = AssetIdentifier(identifier_type="configured_instance", value=config.id)
    return AssetObservation(
        **provenance,
        asset_type="cluster",
        name=config.name,
        identifiers=[key],
        attributes=dict(
            cluster_uid=identity,
            version=release,
            platform=platform,
            distribution_hint=hint,
            capabilities=capabilities,
            connected=True,
        ),
    )


class Kubernetes:
    def __init__(self, config: kube_auth.Connection):
        self.config = config
        self.provider_instance_id = config.id
        self.metadata = ProviderMetadata(
            provider_id="kubernetes",
            name=f"Kubernetes · {config.name}",
            description="Reads Kubernetes cluster inventory.",
            version="1",
            capabilities={
                "clusters",
                "compute_nodes",
                "workloads",
                "containers",
                "storage",
                "service_discovery",
                "application_endpoints",
            },
            discovery_modes={"api"},
            requires_credentials=True,
        )

    async def check_health(self):
        return await kube_auth.health(self.config)

    async def discover(self, context: DiscoveryContext):
        started = utc_now()
        provenance = dict(
            provider_id="kubernetes",
            provider_instance_id=self.config.id,
            discovery_run_id=context.discovery_run_id,
        )

        def snapshot(get):
            errors = []
            root = cluster(get, self.config, provenance, errors)
            observations = [
                root,
                *inventory(get, root, provenance, errors),
                *collect(get, root, provenance, errors),
            ]
            # Keep operator testimony distinct from Node status and from
            # identifiers used by durable reconciliation. Removal takes effect
            # on the next snapshot, including an explicitly empty list.
            for event in observations:
                if event.asset_type == "compute_node":
                    event.attributes["operator_links"] = [
                        {"scope": link.scope, "mac": link.mac.lower()}
                        for link in self.config.node_links
                        if str(link.cluster_uid) == event.attributes["cluster_uid"]
                        and str(link.node_uid) == event.attributes["node_uid"]
                    ]
            root.attributes["partial"] = bool(errors)
            return observations, errors

        result = await kube_auth.request(self.config, snapshot)
        if result is None:
            return DiscoveryResult(
                **provenance,
                started_at=started,
                status="failed",
                errors=[DiscoveryError(code="unavailable", message="Kubernetes API unavailable")],
            )
        observations, errors = result
        return DiscoveryResult(
            **provenance,
            started_at=started,
            status="partial" if errors else "success",
            observations=observations,
            errors=errors,
        )
