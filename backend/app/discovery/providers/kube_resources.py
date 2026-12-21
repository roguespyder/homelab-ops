"""Bounded resource lists. Only normalized evidence crosses the provider boundary."""

import re
from datetime import datetime
from ipaddress import ip_address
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
    "Service": CORE + "services",
    "Ingress": "/apis/networking.k8s.io/v1/ingresses",
    "EndpointSlice": "/apis/discovery.k8s.io/v1/endpointslices",
    "PersistentVolume": CORE + "persistentvolumes",
    "PersistentVolumeClaim": CORE + "persistentvolumeclaims",
    "StorageClass": "/apis/storage.k8s.io/v1/storageclasses",
}
GLOBAL = {"Namespace", "StorageClass", "PersistentVolume"}
STORAGE = {"PersistentVolume", "PersistentVolumeClaim", "StorageClass"}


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
        if schedule is not None and not re.fullmatch(r"[\w@*/?, .-]{1,160}", schedule):
            raise ValueError
        return dict(
            schedule=schedule,
            concurrency=word(spec.get("concurrencyPolicy")),
            last_schedule=timestamp(state.get("lastScheduleTime")),
            active=len(state.get("active", [])),
            health="Suspended" if spec.get("suspend") else "Scheduled" if schedule else "Unknown",
        )
    if kind == "Job":
        terminal = {
            c["type"]
            for c in state.get("conditions", [])
            if c.get("type") in ("Complete", "Failed") and c.get("status") == "True"
        }
        return dict(
            health=("Unknown" if len(terminal) > 1 else next(iter(terminal), None))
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
    asset_type = APPLICATIONS.get(kind, "workload" if kind != "Namespace" else "application")
    if kind in APPLICATIONS:
        facts = application(kind, item)
    elif kind in STORAGE:
        facts = storage(kind, item, spec, state)
        asset_type = "storage"
    else:
        facts = pod(spec, state) if kind == "Pod" else workload(kind, spec, state)
        if kind != "Namespace":
            facts["claims"] = claims(kind, spec)
    return AssetObservation(
        **provenance,
        name=name(meta["name"]),
        asset_type=asset_type,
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
            terminating=bool(meta.get("deletionTimestamp")),
            created=timestamp(meta.get("creationTimestamp")),
            **facts,
        ),
    )


def collect(get, root, provenance, errors):
    result = []
    pods = []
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
                        if kind == "Pod":
                            labels = item["metadata"].get("labels", {})
                            if not isinstance(labels, dict):
                                raise ValueError
                            pods.append((obs, labels))
                        if kind == "Service":
                            selector = item.get("spec", {}).get("selector") or {}
                            if selector:
                                if len(selector) > 64 or not all(
                                    isinstance(v, str) for v in selector.values()
                                ):
                                    raise ValueError
                                obs.attributes["matches"] = [
                                    dict(name=p.name, uid=p.attributes["uid"])
                                    for p, labels in pods
                                    if p.attributes["namespace"] == key[0]
                                    and all(labels.get(k) == v for k, v in selector.items())
                                ]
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
            exit_code=count(times.get("exitCode")) if phase == "terminated" else None,
            waiting_reason=times.get("reason")
            if phase == "waiting"
            and times.get("reason")
            in (
                "CrashLoopBackOff",
                "ImagePullBackOff",
                "ErrImagePull",
                "CreateContainerConfigError",
                "CreateContainerError",
            )
            else None,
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
    for condition in state.get("conditions", []):
        key = condition["type"]
        if key in conditions and condition.get("status") != conditions[key]:
            conditions[key] = "Unknown"
    return dict(
        health=word(state.get("phase")) or "Unknown",
        readiness=conditions.get("Ready", "Unknown"),
        conditions=conditions,
        node=name(spec["nodeName"]) if spec.get("nodeName") else None,
        started=timestamp(state.get("startTime")),
        containers=containers,
    )


def port(value):
    if isinstance(value, str):
        return word(value)
    if value is not None and not 1 <= count(value) <= 65535:
        raise ValueError
    return value


def address(ip):
    if "%" in ip:
        raise ValueError
    return str(ip_address(ip))


def application(kind, item):
    spec = item.get("spec", {})
    # Only status reports an assigned load balancer IP. A requested
    # loadBalancerIP, hostname or shared neighbor MAC is not that evidence.
    balancers = []
    virtual = []
    if kind in {"Service", "Ingress"}:
        for entry in item.get("status", {}).get("loadBalancer", {}).get("ingress") or []:
            if entry.get("ip"):
                ip = address(entry["ip"])
                if entry.get("ipMode") == "VIP":
                    virtual.append(ip)
                else:
                    balancers.append(ip)
    if kind == "Ingress":
        routes = []

        def route(backend, host=None, path=None, mode=None):
            service = backend.get("service")
            if not service:
                return
            number = service.get("port", {})
            if path is not None and not re.fullmatch(r"/[A-Za-z0-9._~%/*()+$^|\[\]-]{0,511}", path):
                path = None
            if host:
                name(host.removeprefix("*."))
            routes.append(
                dict(
                    host=host or None,
                    path=path,
                    mode=word(mode),
                    service=name(service["name"]),
                    port=port(number.get("number", number.get("name"))),
                )
            )

        route(spec.get("defaultBackend", {}))
        for rule in spec.get("rules", []):
            for path in rule.get("http", {}).get("paths", []):
                route(path["backend"], rule.get("host"), path.get("path"), path.get("pathType"))
        return dict(
            health="Configured",
            routes=routes,
            tls_hosts=[
                name(host)
                for tls in spec.get("tls", [])
                for host in tls.get("hosts", [])
                if "*" not in host
            ],
            ingress_class=word(spec.get("ingressClassName")),
            load_balancer_ips=balancers,
            virtual_ips=virtual,
        )
    source = spec if kind == "Service" else item
    ports = [
        dict(
            name=word(p.get("name") or None),
            port=port(p.get("port")),
            protocol=word(p.get("protocol", "TCP")),
            target=port(p.get("targetPort")),
            node_port=port(p.get("nodePort")),
        )
        for p in source.get("ports", [])
    ]
    if kind == "Service":
        ips = spec.get("clusterIPs") or ([spec["clusterIP"]] if spec.get("clusterIP") else [])
        return dict(
            health=word(spec.get("type")) or "ClusterIP",
            ports=ports,
            addresses=["None" if ip == "None" else address(ip) for ip in ips],
            external_ips=[address(ip) for ip in spec.get("externalIPs") or []],
            load_balancer_ips=balancers,
            virtual_ips=virtual,
            matches=[],
            selector=bool(spec.get("selector")),
        )
    service = item["metadata"].get("labels", {}).get("kubernetes.io/service-name")
    endpoints = []
    for endpoint in item.get("endpoints", []):
        target = endpoint.get("targetRef", {})
        pod_ref = None
        if (
            target.get("kind") == "Pod"
            and target.get("namespace", item["metadata"]["namespace"])
            == item["metadata"]["namespace"]
        ):
            if target.get("uid") and not uid(target["uid"]):
                raise ValueError
            pod_ref = dict(name=name(target["name"]), uid=uid(target.get("uid")))
        ready = endpoint.get("conditions", {}).get("ready")
        addresses = [
            name(ip) if item.get("addressType") == "FQDN" else address(ip)
            for ip in endpoint.get("addresses", [])
        ]
        endpoints.append(
            dict(ready=ready if type(ready) is bool else None, addresses=addresses, pod=pod_ref)
        )
    return dict(
        health="Observed",
        ports=ports,
        service=name(service) if service else None,
        endpoints=endpoints,
        ready=sum(e["ready"] is True for e in endpoints),
        unknown=sum(e["ready"] is None for e in endpoints),
    )


APPLICATIONS = {"Service": "service", "Ingress": "application", "EndpointSlice": "endpoint"}


def claims(kind, spec):
    if kind == "CronJob":
        spec = spec.get("jobTemplate", {}).get("spec", {})
    template = spec if kind == "Pod" else spec.get("template", {}).get("spec", {})
    return sorted(
        {
            name(v["persistentVolumeClaim"]["claimName"])
            for v in template.get("volumes", [])
            if "persistentVolumeClaim" in v
        }
    )


def capacity(data):
    value = data.get("storage")
    if value is not None:
        return resources({"ephemeral-storage": value})["ephemeral-storage"]


def storage(kind, item, spec, state):
    if kind == "StorageClass":
        driver = item["provisioner"]
        if not re.fullmatch(r"[a-zA-Z0-9._-]+(?:/[a-zA-Z0-9._-]+)?", driver) or len(driver) > 253:
            raise ValueError
        return dict(
            health=word(item.get("volumeBindingMode")) or "Configured",
            provisioner=driver,
            reclaim=word(item.get("reclaimPolicy")),
            expansion=item.get("allowVolumeExpansion") is True,
        )
    result = dict(
        health=word(state.get("phase")) or "Unknown",
        storage_class=name(spec["storageClassName"]) if spec.get("storageClassName") else None,
        volume_mode=word(spec.get("volumeMode")),
        access_modes=[word(v) for v in spec.get("accessModes", [])],
        transitioned=timestamp(state.get("lastPhaseTransitionTime")),
    )
    if kind == "PersistentVolume":
        result.update(
            capacity_bytes=capacity(spec.get("capacity", {})),
            reclaim=word(spec.get("persistentVolumeReclaimPolicy")),
        )
        if ref := spec.get("claimRef"):
            if ref.get("uid") and not uid(ref["uid"]):
                raise ValueError
            result["claim"] = dict(
                namespace=name(ref["namespace"]), name=name(ref["name"]), uid=uid(ref.get("uid"))
            )
    else:
        result.update(
            requested_bytes=capacity(spec.get("resources", {}).get("requests", {})),
            capacity_bytes=capacity(state.get("capacity", {})),
            volume=name(spec["volumeName"]) if spec.get("volumeName") else None,
        )
    return result
