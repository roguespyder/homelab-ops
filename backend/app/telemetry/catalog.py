"""Fixed PromQL. Rate before aggregation so Prometheus corrects resets per counter."""

from .metrics import CATALOG, Match, Metric, Sample, Series

GROUPS = {}


def register(group, definitions, dimensions=()):
    GROUPS[group] = tuple(definitions)
    for key, (expr, unit) in definitions.items():
        CATALOG[key] = Metric(expression=expr, unit=unit, dimensions=dimensions)


idle = 'node_cpu_seconds_total{mode="idle"}'
busy = f"(1 - avg without(cpu,mode) (rate({idle}[5m])))"
cores = f"count without(cpu,mode) ({idle})"
total = "node_memory_MemTotal_bytes"
available = "node_memory_MemAvailable_bytes"
register(
    "compute",
    {
        "cpu": (f"100 * {busy}", "%"),
        "logical": (cores, "cores"),
        "consumed": (f"{busy} * {cores}", "cores"),
        "load_one": ("node_load1", "count"),
        "load_five": ("node_load5", "count"),
        "load_fifteen": ("node_load15", "count"),
        "memory_total": (total, "bytes"),
        "memory_available": (available, "bytes"),
        "memory_used": (f"{total} - {available}", "bytes"),
        "memory": (f"100 * (1 - {available} / {total})", "%"),
        "swap_total": ("node_memory_SwapTotal_bytes", "bytes"),
        "swap_used": ("node_memory_SwapTotal_bytes - node_memory_SwapFree_bytes", "bytes"),
    },
)


def expression(key):
    if key not in GROUPS:
        return CATALOG[key].expression
    return " or ".join(
        f'label_replace(({CATALOG[k].expression}),"ops_metric","{k}","","")' for k in GROUPS[key]
    )


def weighted(rows):
    groups = {}
    for row in rows:
        m = row.match
        if (
            not m.cluster
            or not m.asset
            or row.metric not in ("cpu", "logical", "memory", "memory_total")
        ):
            continue
        group = groups.setdefault((row.source, m.cluster), {})
        node = group.setdefault(m.asset, {})
        node[row.metric] = row.points[0] if row.metric not in node else Sample()
    for (source, cluster), nodes in groups.items():
        for metric, weight in (("cpu", "logical"), ("memory", "memory_total")):
            pairs = [
                (n[metric], n[weight])
                for n in nodes.values()
                if metric in n
                and weight in n
                and n[metric].value is not None
                and 0 <= n[metric].value <= 100
                and (n[weight].value or 0) > 0
            ]
            if pairs:
                value = sum(v.value * w.value for v, w in pairs) / sum(w.value for _, w in pairs)
                yield Series(
                    source=source,
                    metric=metric,
                    match=Match(asset=cluster, cluster=cluster, evidence="weighted measured nodes"),
                    labels={"coverage": str(len(pairs)), "scope": "cluster"},
                    points=[
                        Sample(
                            timestamp=min(min(v.timestamp, w.timestamp) for v, w in pairs),
                            value=value,
                            state="fresh",
                        )
                    ],
                )
