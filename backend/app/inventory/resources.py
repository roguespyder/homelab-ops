"""Project relationships exclusively inside a single instance snapshot."""

from collections import Counter, defaultdict
from datetime import UTC, datetime

from app.discovery.providers.kube_resources import APPLICATIONS
from app.inventory import kube_health as health
from app.inventory.compute import latest


def snapshots(repo):
    roots = {}
    groups = defaultdict(list)
    for obs in repo.compute_history():
        if obs.asset_type == "cluster":
            roots.setdefault(obs.provider_instance_id, obs)
        else:
            groups[obs.provider_instance_id, obs.discovery_run_id].append(obs)
    result = []
    incoming = defaultdict(list)
    slices = defaultdict(list)
    for instance, root in roots.items():
        members = [
            o
            for o in groups[instance, root.discovery_run_id]
            if o.attributes.get("cluster_uid") == root.attributes.get("cluster_uid")
        ]
        coverage = {
            **root.attributes.get("collections", {}),
            "Node": "complete" if root.attributes.get("nodes_complete") else "partial",
        }
        index = defaultdict(list)
        consumers = defaultdict(list)
        for obs in members:
            a = obs.attributes
            index[a.get("kind", "Node"), a.get("namespace"), obs.name].append(obs)
            for claim in a.get("claims", []):
                consumers[a["namespace"], claim].append(obs)
        for obs in members:
            a = obs.attributes
            if "kind" not in a:
                continue
            links = []
            unresolved = []
            ns = a["namespace"]

            def link(reason, kind, namespace, name, uid=None, *, inferred=False):
                targets = index[kind, namespace, name]
                target = targets[0] if len(targets) == 1 else None
                if not (
                    root.asset_id
                    and obs.asset_id
                    and target
                    and target.asset_id
                    and (not uid or uid == target.attributes.get("uid"))
                ):
                    if not inferred:
                        unresolved.append(
                            dict(
                                reason=reason,
                                kind=kind,
                                name=name,
                                complete=coverage.get(kind) == "complete",
                            )
                        )
                    return
                if (
                    a["kind"] == "PersistentVolume"
                    and kind == "PersistentVolumeClaim"
                    and target.attributes.get("volume") not in (None, obs.name)
                ):
                    unresolved.append(
                        dict(reason="conflicting binding", kind=kind, name=name, complete=True)
                    )
                    return
                evidence = dict(
                    reason=reason,
                    basis="inferred" if inferred else "uid" if uid else "reference",
                    run=root.discovery_run_id,
                    instance=instance,
                )
                links.append(
                    dict(
                        **evidence,
                        kind=kind,
                        name=name,
                        namespace=namespace,
                        asset_id=target.asset_id,
                        observation=target.id,
                    )
                )
                incoming[target.id].append(
                    dict(
                        **evidence,
                        kind=a["kind"],
                        name=obs.name,
                        namespace=ns,
                        asset_id=obs.asset_id,
                        observation=obs.id,
                    )
                )
                if a["kind"] == "EndpointSlice" and kind == "Service" and a.get("service") == name:
                    slices[target.id].append(a)
                return target

            def pod_chain(reason, pod, *, inferred=False):
                target = link(reason, "Pod", ns, pod["name"], pod["uid"], inferred=inferred)
                for _ in range(2):
                    if not target:
                        break
                    refs = [r for r in target.attributes.get("owners", []) if r["controller"]]
                    if len(refs) != 1:
                        break
                    ref = refs[0]
                    target = link(
                        reason + " via " + target.name + " owner UID",
                        ref["kind"],
                        ns,
                        ref["name"],
                        ref["uid"],
                        inferred=True,
                    )

            for claim in a.get("claims", []):
                link("claim name", "PersistentVolumeClaim", ns, claim)
            if a["kind"] == "PersistentVolumeClaim":
                for user in consumers[ns, obs.name]:
                    link(
                        "references claim",
                        user.attributes["kind"],
                        ns,
                        user.name,
                        user.attributes["uid"],
                    )
            if claim := a.get("claim"):
                link(
                    "claim reference",
                    "PersistentVolumeClaim",
                    claim["namespace"],
                    claim["name"],
                    claim["uid"],
                )
            if volume := a.get("volume"):
                candidates = index["PersistentVolume", None, volume]
                if len(candidates) != 1:
                    link("volume name", "PersistentVolume", None, volume)
                else:
                    ref = candidates[0].attributes.get("claim")
                    if not ref or (
                        ref["namespace"] == ns
                        and ref["name"] == obs.name
                        and ref["uid"] in (None, a["uid"])
                    ):
                        link("volume name", "PersistentVolume", None, volume)
                    else:
                        unresolved.append(
                            dict(
                                reason="conflicting binding",
                                kind="PersistentVolume",
                                name=volume,
                                complete=True,
                            )
                        )
            waiting_for_consumer = False
            if storage_class := a.get("storage_class"):
                storage = link("storage class", "StorageClass", None, storage_class)
                waiting_for_consumer = bool(
                    storage
                    and storage.attributes["health"] == "WaitForFirstConsumer"
                    and a["kind"] == "PersistentVolumeClaim"
                    and a["health"] == "Pending"
                    and not any(
                        user.attributes["kind"] == "Pod" for user in consumers[ns, obs.name]
                    )
                    and coverage.get("Pod") == "complete"
                )
            for route in a.get("routes", []):
                link("explicit backend", "Service", ns, route["service"])
            owners = [ref for ref in a["owners"] if ref["kind"] == "Service"]
            if a.get("service"):
                if not owners:
                    link("service label", "Service", ns, a["service"])
            for endpoint in a.get("endpoints", []):
                if pod := endpoint["pod"]:
                    pod_chain("explicit endpoint target", pod)
            for pod in a.get("matches", []):
                pod_chain("inferred selector", pod, inferred=True)
            if a.get("node"):
                link("scheduled by node name", "Node", None, a["node"])
            if ns:
                link("namespace", "Namespace", None, ns)
            for ref in a["owners"]:
                if (
                    a["kind"] == "EndpointSlice"
                    and ref["kind"] == "Service"
                    and (len(owners) != 1 or ref["name"] != a.get("service"))
                ):
                    unresolved.append(
                        dict(
                            reason="conflicting service",
                            kind="Service",
                            name=ref["name"],
                            complete=True,
                        )
                    )
                    continue
                link("owner UID", ref["kind"], ns, ref["name"], ref["uid"])
            result.append(
                dict(
                    instance=instance,
                    cluster=root.name,
                    cluster_asset=root.asset_id,
                    run=root.discovery_run_id,
                    observed_at=obs.observed_at,
                    observation=obs.id,
                    asset_id=obs.asset_id,
                    name=obs.name,
                    kind=a["kind"],
                    namespace=ns,
                    health=a["health"],
                    facts=a,
                    waiting_for_consumer=waiting_for_consumer,
                    links=links,
                    unresolved=unresolved,
                    incoming=incoming[obs.id],
                )
            )
    coverage = {key: root.attributes.get("collections", {}) for key, root in roots.items()}
    for row in result:
        row["evidence"] = health.evaluate(
            row, slices[row["observation"]], coverage[row["instance"]]
        )
    return result, coverage, {key: root.name for key, root in roots.items()}


def pod_context(repo):
    """Follow resolved links. Pod names and selector matches cannot prove ownership."""
    rows, _, _ = repo.cached(snapshots)
    index = {r["observation"]: r for r in rows}
    context = {}
    for pod in rows:
        if pod["kind"] != "Pod" or not pod["asset_id"]:
            continue
        child = pod
        parents = []
        visited = {pod["observation"]}
        # Standard chains include Pod → ReplicaSet → Deployment and Pod → Job → CronJob.
        for _ in range(2):
            controllers = [ref for ref in child["facts"]["owners"] if ref["controller"]]
            if len(controllers) != 1:
                break
            matches = [
                link
                for link in child["links"]
                if link["reason"] == "owner UID"
                and link["basis"] == "uid"
                and link["observation"] in index
                and link["observation"] not in visited
                and link["name"] == controllers[0]["name"]
                and link["kind"] == controllers[0]["kind"]
                and index[link["observation"]]["facts"]["uid"] == controllers[0]["uid"]
            ]
            if len(matches) != 1:
                break
            child = index[matches[0]["observation"]]
            visited.add(child["observation"])
            parents.append({k: child[k] for k in ("name", "kind", "asset_id")})
        context[pod["observation"]] = dict(
            owners=parents,
            related=[
                {k: link[k] for k in ("name", "kind", "asset_id")}
                for link in pod["links"]
                if link["reason"] in ("namespace", "claim name")
            ],
            slots=[
                dict(
                    name=c["name"],
                    role=c["role"],
                    requests=c.get("spec", {}).get("requests", {}),
                    limits=c.get("spec", {}).get("limits", {}),
                )
                for c in pod["facts"]["containers"]
            ],
        )
    return context


def health_counts(repo, by_asset=None):
    roots, nodes = repo.cached(latest)
    if not roots:
        return None
    rows, _, _ = repo.cached(snapshots)
    now = datetime.now(UTC)
    counts = {key: Counter() for key in ("clusters", "nodes", "workloads", "applications")}
    members = defaultdict(list)

    def record(group, key, assessment):
        counts[group][assessment.status] += 1
        if key and by_asset is not None:
            by_asset[str(key)] = assessment.status

    for node in nodes:
        members[node.instance].append(node)
        record("nodes", node.asset_id, health.assess(health.node(node), node.observed_at, now))
    for key, obs in roots.items():
        record(
            "clusters",
            obs.asset_id,
            health.assess(health.cluster(obs, members[key]), obs.observed_at, now),
        )
    for row in rows:
        view = "applications" if row["kind"] in APPLICATIONS else "workloads"
        record(view, row["asset_id"], health.assess(row["evidence"], row["observed_at"], now))
    return counts
