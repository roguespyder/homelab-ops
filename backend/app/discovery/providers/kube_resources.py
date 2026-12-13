"""Bounded resource lists. Only normalized evidence crosses the provider boundary."""

import re
from datetime import datetime
from urllib.parse import quote

from app.discovery.execution import DiscoveryError
from app.discovery.providers.kube_nodes import resources, uid
from app.domain.assets import AssetIdentifier
from app.domain.observations import AssetObservation

CORE = "/api/v1/"
APPS = "/apis/apps/v1/"
BATCH = "/apis/batch/v1/"
PATHS = {
    "Namespace": CORE + "namespaces",
    "Pod": CORE + "pods",
    "Deployment": APPS + "deployments",
    "StatefulSet": APPS + "statefulsets",
    "DaemonSet": APPS + "daemonsets",
    "ReplicaSet": APPS + "replicasets",
    "Job": BATCH + "jobs",
    "CronJob": BATCH + "cronjobs",
}
GLOBAL = {"Namespace"}


def name(value):
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,252}", value):
        raise ValueError
    return value


def timestamp(value):
    if value is not None:
        date = datetime.fromisoformat(value)
        if not date.tzinfo:
            raise ValueError
        return date.isoformat()


def count(value):
    if value is not None and (type(value) is not int or not 0 <= value <= 2**53 - 1):
        raise ValueError
    return value


def word(value):
    if value is not None and not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", value):
        raise ValueError
    return value


def workload(kind, spec, state):
    if kind == "Namespace":
        return dict(health=word(state.get("phase")) or "Unknown")
    if kind == "CronJob":
        schedule = spec.get("schedule")
        if schedule and not re.fullmatch(r"[\w@*/?, .-]{1,160}", schedule):
            raise ValueError
        return dict(
            schedule=schedule,
            concurrency=word(spec.get("concurrencyPolicy")),
            last_schedule=timestamp(state.get("lastScheduleTime")),
            active=len(state.get("active", [])),
            health="Suspended" if spec.get("suspend") else "Scheduled" if schedule else "Unknown",
        )
    if kind == "Job":
        terminal = next(
            (
                c["type"]
                for c in state.get("conditions", [])
                if c.get("type") in ("Complete", "Failed") and c.get("status") == "True"
            ),
            None,
        )
        return dict(
            health=terminal
            or (
                "Suspended"
                if spec.get("suspend")
                else "Active"
                if state.get("active")
                else "Unknown"
            ),
            parallelism=count(spec.get("parallelism")),
            completions=count(spec.get("completions")),
            **{key: count(state.get(key)) for key in ("active", "failed", "succeeded", "ready")},
        )
    daemon = kind == "DaemonSet"
    desired = count(state.get("desiredNumberScheduled") if daemon else spec.get("replicas", 1))
    current = count(state.get("currentNumberScheduled" if daemon else "replicas"))
    available = count(state.get("numberAvailable" if daemon else "availableReplicas"))
    ready = count(state.get("numberReady" if daemon else "readyReplicas"))
    health = (
        "Unknown"
        if desired is None or ready is None
        else "Ready"
        if ready == desired
        else "Reconciling"
    )
    return dict(desired=desired, current=current, available=available, ready=ready, health=health)


def normalize(kind, item, cluster, provenance):
    meta = item["metadata"]
    namespace = None if kind in GLOBAL else name(meta["namespace"])
    key = uid(meta["uid"])
    if not key or item.get("kind", kind) != kind:
        raise ValueError
    refs = []
    for owner in meta.get("ownerReferences", []):
        if not uid(owner["uid"]):
            raise ValueError
        refs.append(
            dict(
                kind=word(owner["kind"]),
                name=name(owner["name"]),
                uid=uid(owner["uid"]),
                controller=owner.get("controller") is True,
            )
        )
    spec = item.get("spec", {})
    state = item.get("status", {})
    facts = pod(spec, state) if kind == "Pod" else workload(kind, spec, state)
    return AssetObservation(
        **provenance,
        name=name(meta["name"]),
        asset_type="workload" if kind != "Namespace" else "application",
        identifiers=[
            AssetIdentifier(
                identifier_type="provider_id" if cluster else "configured_instance",
                value=key,
                scope=f"{cluster}:{kind}:{namespace or ''}",
            )
        ],
        attributes=dict(
            kind=kind,
            cluster_uid=cluster,
            namespace=namespace,
            uid=key,
            owners=refs,
            created=timestamp(meta.get("creationTimestamp")),
            **facts,
        ),
    )


def collect(get, root, provenance, errors):
    result = []
    coverage = root.attributes["collections"] = {}
    for kind, path in PATHS.items():
        token = ""
        seen = set()
        status = "complete"
        try:
            for _ in range(10):
                page = get(
                    path + "?limit=50" + ("&continue=" + quote(token, safe="") if token else "")
                )
                if not isinstance(page["items"], list) or len(page["items"]) > 50:
                    raise ValueError
                for item in page["items"]:
                    try:
                        obs = normalize(kind, item, root.attributes["cluster_uid"], provenance)
                        key = (obs.attributes["namespace"], obs.attributes["uid"])
                        if key in seen:
                            raise ValueError
                        seen.add(key)
                        result.append(obs)
                    except Exception:
                        status = "invalid"
                token = page.get("metadata", {}).get("continue", "")
                if not isinstance(token, str) or len(token) > 4096:
                    raise ValueError
                if not token:
                    break
            else:
                status = "truncated"
        except PermissionError:
            status = "forbidden"
        except FileNotFoundError:
            status = "unsupported"
        except Exception:
            status = "unavailable"
        coverage[kind] = status
        if status != "complete":
            errors.append(
                DiscoveryError(
                    code={"forbidden": "authorization", "invalid": "invalid_response"}.get(
                        status, "unavailable"
                    ),
                    message=f"{kind} list {status}",
                )
            )
    return result


def container(role, definition, status):
    image = definition.get("image")
    if image is not None and not re.fullmatch(
        r"[A-Za-z0-9._:/-]{1,400}(?:@sha256:[a-fA-F0-9]{64})?", image
    ):
        image = None
    config = definition.get("resources", {})
    spec = dict(
        image=image,
        requests=resources(config.get("requests", {})),
        limits=resources(config.get("limits", {})),
    )
    runtime = None
    if status:
        identifier = status.get("containerID", "")
        match = re.fullmatch(r"(containerd|cri-o|docker)://([a-f0-9]{12,128})", identifier)
        state = status.get("state", {})
        phase = next((k for k in ("running", "waiting", "terminated") if k in state), "unknown")
        times = state.get(phase, {})
        ready = status.get("ready")
        runtime = dict(
            identifier=match[1] + "://" + match[2][:12] if match else None,
            state=phase,
            ready=ready if type(ready) is bool else None,
            restarts=count(status.get("restartCount")),
            started=timestamp(times.get("startedAt")),
            finished=timestamp(times.get("finishedAt")),
        )
    return dict(role=role, name=name(definition["name"]), spec=spec, runtime=runtime)


def pod(spec, state):
    containers = []
    for role, key, status_key in (
        ("regular", "containers", "containerStatuses"),
        ("init", "initContainers", "initContainerStatuses"),
        ("ephemeral", "ephemeralContainers", "ephemeralContainerStatuses"),
    ):
        statuses = {s["name"]: s for s in state.get(status_key, [])}
        for definition in spec.get(key, []):
            if len(containers) >= 128:
                raise ValueError
            containers.append(container(role, definition, statuses.get(definition["name"])))
    conditions = {
        c["type"]: c["status"]
        for c in state.get("conditions", [])
        if c.get("type")
        in ("Ready", "ContainersReady", "Initialized", "PodScheduled", "PodReadyToStartContainers")
        and c.get("status") in ("True", "False", "Unknown")
    }
    return dict(
        health=word(state.get("phase")) or "Unknown",
        readiness=conditions.get("Ready", "Unknown"),
        conditions=conditions,
        node=name(spec["nodeName"]) if spec.get("nodeName") else None,
        started=timestamp(state.get("startTime")),
        containers=containers,
    )
