"""Fixed expressions only. Each query spans the source, never a browser selector."""

import asyncio
import json
import math
import time
from collections import OrderedDict, defaultdict
from datetime import datetime
from typing import Literal, NamedTuple
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel, Field

from app.inventory.network import project

from .client import Unavailable
from .targets import LABELS, labels


class Metric(BaseModel):
    expression: str
    unit: Literal[
        "state",
        "%",
        "cores",
        "bytes",
        "count",
        "B/s",
        "packets/s",
        "events/s",
        "bit/s",
        "°C",
        "W",
        "s",
        "timestamp",
        "code",
    ]
    dimensions: tuple[str, ...] = ()


CATALOG = {"scrape": Metric(expression="up", unit="state", dimensions=("job",))}


class Sample(BaseModel):
    timestamp: float | None = None
    value: float | None = None
    state: Literal["fresh", "missing", "invalid", "stale", "unavailable"] = "missing"


def sample(pair, now):
    if pair is None:
        return Sample()
    try:
        if (
            not isinstance(pair, (list, tuple))
            or len(pair) != 2
            or any(type(v) is bool for v in pair)
        ):
            raise ValueError
        stamp, value = pair
        stamp, value = float(stamp), float(value)
        if not (0 < stamp <= now + 30 and math.isfinite(value)):
            raise ValueError
        if now - stamp > 300:
            return Sample(timestamp=stamp, state="stale")
        return Sample(timestamp=stamp, value=value, state="fresh")
    except (ValueError, TypeError, OverflowError):
        return Sample(state="invalid")


class Match(BaseModel):
    evidence: str = "unresolved"
    asset: str | None = None
    device: str | None = None
    cluster: str | None = None
    owner: str | None = None
    owner_name: str | None = None
    created: float | None = None
    spec: dict = Field(default_factory=dict, exclude=True)


class Series(BaseModel):
    source: str
    metric: str
    labels: dict[str, str]
    match: Match
    points: list[Sample]


def index(repo, config):
    records = defaultdict(list)
    root = None
    if config.cluster_instance and config.cluster_uid:
        history = [
            o for o in repo.compute_history() if o.provider_instance_id == config.cluster_instance
        ]
        root = next((o for o in history if o.asset_type == "cluster"), None)
        if (
            root
            and root.asset_id
            and abs(time.time() - root.observed_at.timestamp()) <= 3600
            and root.attributes.get("cluster_uid") == config.cluster_uid
        ):
            for o in history:
                a = o.attributes
                if (
                    o.discovery_run_id == root.discovery_run_id
                    and o.asset_id
                    and a.get("cluster_uid") == config.cluster_uid
                    and o != root
                ):
                    records[a.get("kind", "Node"), a.get("namespace") or "", o.name].append(o)
        else:
            root = None
    assets = {k: str(v) for k, v in config.assets.items() if repo.asset(v)}
    devices = {d.id for d in project(repo)} if config.devices else set()

    def resolve(values):
        instance = values.get("instance")
        asset = assets.get(instance)
        device = config.devices.get(instance)
        match = Match(asset=asset, device=device if device in devices else None)
        if asset or match.device:
            match.evidence = "operator mapping"
        if config.cluster_label and config.cluster_label != values.get("cluster"):
            return Match(evidence="cluster label mismatch")
        if not root:
            return match
        match.cluster = str(root.asset_id)
        if values.get("exporter_pod_uid"):
            pods = records["Pod", values.get("exporter_namespace"), values.get("exporter_pod")]
            if len(pods) != 1 or pods[0].attributes.get("uid") != values["exporter_pod_uid"]:
                return Match(evidence="unverified exporter")
            pod = pods[0].attributes
            node = pod.get("node")
            if not node or values.get("node", node) != node or not pod.get("created"):
                return Match(evidence="conflicting exporter")
            match.created = datetime.fromisoformat(pod["created"]).timestamp()
            values["node"] = node
        for field, kind in [
            ("pod", "Pod"),
            ("service", "Service"),
            ("node", "Node"),
            ("namespace", "Namespace"),
        ]:
            if field not in values:
                continue
            ns = values.get("namespace", "") if field in ("pod", "service") else ""
            candidates = records[kind, ns, values[field]]
            if len(candidates) > 1:
                return Match(evidence="ambiguous")
            if not candidates:
                return match
            obs = candidates[0]
            a = obs.attributes
            uid = a.get("node_uid" if field == "node" else "uid")
            if field == "node" and (
                not uid or abs(time.time() - obs.observed_at.timestamp()) > 3600
            ):
                return Match(evidence="unverified node")
            if (asset and asset != str(obs.asset_id)) or (
                values.get("uid") and values["uid"] != uid
            ):
                return Match(evidence="conflicting identity")
            if (
                field == "pod"
                and values.get("container")
                and not any(c["name"] == values["container"] for c in a.get("containers", []))
            ):
                return Match()
            match.asset = str(obs.asset_id)
            if field == "pod":
                if a.get("created"):
                    match.created = datetime.fromisoformat(a["created"]).timestamp()
                match.spec = next(
                    (
                        c.get("spec", {})
                        for c in a.get("containers", [])
                        if c["name"] == values.get("container")
                    ),
                    {},
                )
                parent = obs
                seen = set()
                while len(seen) < 8:
                    refs = [r for r in parent.attributes.get("owners", []) if r["controller"]]
                    if len(refs) != 1 or refs[0]["uid"] in seen:
                        break
                    ref = refs[0]
                    seen.add(ref["uid"])
                    owners = records[ref["kind"], ns, ref["name"]]
                    if len(owners) != 1 or owners[0].attributes.get("uid") != ref["uid"]:
                        break
                    parent = owners[0]
                    match.owner = str(parent.asset_id)
                    match.owner_name = parent.name
            match.evidence = "scoped UID" if values.get("uid") else "snapshot name candidate"
            return match
        return match

    return resolve


def reviewed(config, raw, dimensions=()):
    if not isinstance(raw, dict):
        return {}
    mapped = dict(raw)
    for key, alias in config.mappings.items():
        if (key in LABELS or key in dimensions) and alias in raw:
            mapped.setdefault(key, raw[alias])
    return labels(mapped, LABELS.union(dimensions))


HOST_GROUPS = ("compute", "filesystems", "disks", "network", "gpu")
HOST_LABELS = (
    "nodename",
    "Hostname",
    "hostname",
    "exporter_pod",
    "exporter_namespace",
    "exporter_pod_uid",
)


def exporter_key(values):
    return tuple(values.get(k) for k in ("cluster", "job", "instance"))


async def metadata(client, now, duration):
    # One bounded index per source and evaluation window. A range must
    # show the same exporter throughout, including every evaluation step.
    async def load():
        rows, partial = await client.query("node_uname_info", now, duration)
        if partial:
            raise Unavailable
        result = {}
        step = max(15, (duration + 299) // 300)
        stamps = list(range(now - duration, now + 1, step))
        for row in rows:
            v = reviewed(client.config, row.get("metric"), HOST_LABELS)
            key = exporter_key(v)
            name = v.get("nodename")
            pairs = row.get("values", []) if duration else [row.get("value")]
            valid = len(pairs) == len(stamps) and all(
                (point := sample(pair, stamp)).value == 1
                and (point.timestamp == stamp if duration else point.timestamp <= stamp)
                for pair, stamp in zip(pairs, stamps, strict=True)
            )
            result[key] = (
                v if key not in result and valid and name and v.get("node", name) == name else None
            )
        return result

    if not hasattr(client, "uname_cache"):
        client.uname_cache = Cache()
    return await client.uname_cache.get((duration, now if duration else None), load)


def host_match(values, resolve, lookup):
    # Keep scrape provenance separate from the identity of the resource.
    for label in ("pod", "namespace", "container", "service", "uid"):
        if label in values:
            values["scrape_" + label] = values.pop(label)
    names = {values[k] for k in ("node", "nodename", "Hostname", "hostname") if k in values}
    key = exporter_key(values)
    if all(key[1:]) and key in lookup:
        info = lookup[key]
        if not info or any(
            info.get(k) != values.get("scrape_" + k) for k in ("pod", "namespace", "uid")
        ):
            return Match(evidence="ambiguous exporter metadata")
        names.add(info["nodename"])
        values["nodename"] = info["nodename"]
    if len(names) > 1:
        return Match(evidence="conflicting node labels")
    if names:
        values["node"] = names.pop()
    return resolve(values)


async def measure(client, key, duration, resolve, end=None):
    from .catalog import GROUPS, expression

    now = end or int(time.time())
    rows, partial = await client.query(expression(key), now, duration)
    lookup = {}
    config = client.config
    if (
        rows
        and config.cluster_instance
        and config.cluster_uid
        and any(key == g or key in GROUPS[g] for g in HOST_GROUPS if g != "gpu")
    ):
        try:
            lookup = await metadata(client, now, duration)
        except Unavailable:
            partial = True
    result = {}
    for row in rows:
        metric = key
        if key in GROUPS:
            raw = row.get("metric")
            metric = raw.get("ops_metric") if isinstance(raw, dict) else None
            if metric not in GROUPS[key]:
                partial = True
                continue
        definition = CATALOG[metric]
        host = any(metric in GROUPS[g] for g in HOST_GROUPS)
        values = reviewed(
            config, row.get("metric"), definition.dimensions + (HOST_LABELS if host else ())
        )
        gpu = metric in GROUPS["gpu"]
        if "device" in definition.dimensions and not gpu and not values.get("device"):
            partial = True
            continue
        if gpu:
            if not any(values.get(k) for k in ("UUID", "uuid", "gpu", "device", "index")):
                partial = True
                continue
        match = host_match(values, resolve, lookup) if host else resolve(values)
        workload = metric in GROUPS["workloads"]
        if workload and (
            not all(values.get(k) for k in ("namespace", "pod", "container"))
            or values["container"] == "POD"
        ):
            partial = True
            continue
        identity = (
            metric,
            exporter_key(values)
            if host and values.get("instance")
            else match.asset or (None if workload else values.get("instance")),
            *(
                values.get(d)
                for d in (
                    ("namespace", "pod", "container", "uid")
                    if workload
                    else ("namespace", "pod", "container", "node", "uid", *definition.dimensions)
                )
            ),
        )
        if metric in GROUPS["availability"] or metric == "connect":
            # Inventory associations can be many-to-one. Never substitute
            # the asset for any reviewed probe dimension.
            raw = row.get("metric")
            if not isinstance(raw, dict) or any(
                (label in raw or config.mappings.get(label) in raw) and label not in values
                for label in definition.dimensions + ("namespace",)
            ):
                partial = True
                continue
            identity = (metric, *sorted(values.items()))
        if not any(identity[1:]):
            partial = True
            continue
        if duration:
            points = []
            for pair in row.get("values", []):
                point = sample(pair, now)
                if point.state == "stale":
                    point = sample(pair, point.timestamp)
                if point.timestamp and point.timestamp < now - duration:
                    partial = True
                    continue
                points.append(point)
        else:
            points = [sample(row.get("value"), now)]
        if host and match.created and any((p.timestamp or 0) < match.created for p in points):
            match = Match(evidence="exporter recreated")
        if gpu:
            for point in points:
                if point.value is not None and (
                    abs(point.value) >= 2**62
                    or (definition.unit == "%" and not 0 <= point.value <= 100)
                ):
                    point.value = None
                    point.state = "invalid"
        if workload:
            if (
                not match.cluster
                or not match.asset
                or (not values.get("uid") and not match.created)
            ):
                match = Match(evidence="unverified pod identity")
            elif match.created:
                boundary = match.created + (300 if metric != "working_set" else 0)
                points = [p if (p.timestamp or 0) >= boundary else Sample() for p in points]
        if definition.unit == "%" and not gpu:
            for point in points:
                if point.value is not None and not 0 <= point.value <= 100:
                    point.state = "invalid"
                    point.value = None
        if metric == "probe":
            for p in points:
                if p.value is not None and p.value not in (0, 1):
                    p.value = None
                    p.state = "invalid"
        series = Series(
            source=client.config.id,
            metric=metric,
            labels=values,
            match=match,
            points=points or [Sample()],
        )
        if any(p.state != "fresh" for p in series.points):
            partial = True
        if identity in result:
            previous = result[identity]
            if previous.points != series.points:
                previous.points = [Sample(state="unavailable")]
                previous.match.evidence = "ambiguous series"
                partial = True
        else:
            result[identity] = series
    return list(result.values()), partial


# Only the latest instant readings. Discard names, labels and raw metadata.
PRESSURE = ("cpu", "memory", "filesystem", "inode_usage")


class Reading(NamedTuple):
    """Keep an opaque series identity even when we can't resolve an inventory asset."""

    series: UUID
    asset: str | None
    point: Sample


class Cache:
    """Short-lived query results and the latest instant evidence for this process."""

    def __init__(self):
        self.values = OrderedDict()
        self.status = {}
        self.alerts = {}
        self.readings: dict[tuple[str, str], tuple[bool, list[Reading]]] = {}
        self._started: dict[tuple[str, str], int] = {}
        self.locks = [asyncio.Lock() for _ in range(32)]

    def remember(self, source, metrics, rows, complete, *, started: int, extra_metrics=()):
        """Replace each requested metric, including empty or failed reads that leave gaps."""
        # Group and single-metric requests use different query locks. A slow
        # compute response mustn't overwrite a more recent CPU-only request.
        selected = {
            key: []
            for key in metrics
            if (key in PRESSURE or key in extra_metrics)
            and started >= self._started.get((source, key), 0)
        }
        if not selected:
            return
        for row in rows:
            # Weighted cluster rows summarize these same node samples.
            if row.metric in selected and row.match.evidence != "weighted measured nodes":
                identity = json.dumps(
                    [source, row.metric, row.match.asset, row.labels], sort_keys=True
                )
                selected[row.metric].append(
                    Reading(uuid5(NAMESPACE_URL, identity), row.match.asset, row.points[0])
                )
        for key, values in selected.items():
            self._started[source, key] = started
            self.readings[source, key] = complete, values

    async def get(self, key, load):
        async with self.locks[hash(key) % len(self.locks)]:
            if key in self.values and self.values[key][0] > time.monotonic():
                return self.values[key][1]
            value = await load()
            for item, (expiry, _) in list(self.values.items()):
                if expiry <= time.monotonic():
                    del self.values[item]
            self.values[key] = (time.monotonic() + 10, value)
            while (
                len(self.values) > 24
                or sum(len(v) for _, v in self.values.values() if isinstance(v, bytes))
                > 64 * 1024**2
            ):
                self.values.popitem(last=False)
            return value
