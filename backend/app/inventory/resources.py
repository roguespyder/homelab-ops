"""Project relationships exclusively inside a single instance snapshot."""

from collections import defaultdict


def snapshots(repo):
    roots = {}
    groups = defaultdict(list)
    for obs in repo.compute_history():
        if obs.asset_type == "cluster":
            roots.setdefault(obs.provider_instance_id, obs)
        else:
            groups[obs.provider_instance_id, obs.discovery_run_id].append(obs)
    result = []
    for instance, root in roots.items():
        members = groups[instance, root.discovery_run_id]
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
            ns = a["namespace"]

            def link(reason, kind, namespace, name, uid=None):
                targets = index[kind, namespace, name]
                if len(targets) != 1 or not root.asset_id:
                    return
                target = targets[0]
                if target.asset_id and (not uid or uid == target.attributes.get("uid")):
                    links.append(
                        dict(
                            reason=reason,
                            kind=kind,
                            name=name,
                            asset_id=target.asset_id,
                            observation=target.id,
                        )
                    )

                    return target

            def pod_chain(reason, pod):
                target = link(reason, "Pod", ns, pod["name"], pod["uid"])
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
                if len(candidates) == 1:
                    ref = candidates[0].attributes.get("claim")
                    if not ref or (
                        ref["namespace"] == ns
                        and ref["name"] == obs.name
                        and ref["uid"] in (None, a["uid"])
                    ):
                        link("volume name", "PersistentVolume", None, volume)
            if storage_class := a.get("storage_class"):
                link("storage class", "StorageClass", None, storage_class)
            for route in a.get("routes", []):
                link("explicit backend", "Service", ns, route["service"])
            if a.get("service"):
                owners = [ref for ref in a["owners"] if ref["kind"] == "Service"]
                if not owners:
                    link("service label", "Service", ns, a["service"])
            for endpoint in a.get("endpoints", []):
                if pod := endpoint["pod"]:
                    pod_chain("explicit endpoint target", pod)
            for pod in a.get("matches", []):
                pod_chain("inferred selector", pod)
            if a.get("node"):
                link("scheduled by node name", "Node", None, a["node"])
            if ns:
                link("namespace", "Namespace", None, ns)
            for ref in a["owners"]:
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
                    links=links,
                )
            )
    return result, {key: root.attributes.get("collections", {}) for key, root in roots.items()}
