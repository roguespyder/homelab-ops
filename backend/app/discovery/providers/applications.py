"""Project already authorized observations. No I/O or new discovery targets."""

from app.domain.applications import Dependency, ServiceEvidence
from app.domain.observations import AssetObservation


def dependencies(app, instances):
    for alias in dict.fromkeys(app.dependencies):
        yield Dependency(
            target=alias,
            source=app.instance,
            confidence="conflict"
            if alias == app.instance
            else "configured"
            if alias in instances
            else "unresolved",
        )


def inventory_service(obs: AssetObservation) -> ServiceEvidence | None:
    if obs.asset_type not in ("application", "service", "endpoint", "workload", "database"):
        return None
    attrs = obs.attributes if obs.provider_id == "kubernetes" else {}
    return ServiceEvidence(
        provider=obs.provider_id,
        source=obs.provider_instance_id,
        identity=str(obs.asset_id or obs.id),
        observed_at=obs.observed_at,
        cluster=attrs.get("cluster_uid"),
        node=attrs.get("node"),
        workload=obs.name if obs.asset_type == "workload" else None,
        endpoint=obs.name if obs.asset_type == "endpoint" else None,
    )


def telemetry_service(source, labels, observed_at, available, *, probe):
    # A target scrape observes the exporter, not the monitored application's health.
    import json

    return ServiceEvidence(
        provider="blackbox" if probe else "prometheus",
        source=source,
        identity=json.dumps(labels, sort_keys=True),
        observed_at=observed_at,
        protocol=labels.get("protocol"),
        endpoint=labels.get("target") or labels.get("instance"),
        cluster=labels.get("cluster"),
        node=labels.get("node"),
        workload=labels.get("pod"),
        availability=available if probe else None,
    )
