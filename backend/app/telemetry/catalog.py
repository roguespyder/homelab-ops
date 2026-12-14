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


pseudo = (
    '{fstype!~"tmpfs|devtmpfs|proc|sysfs|cgroup2?|overlay|squashfs|debugfs|tracefs|'
    'ramfs|nsfs|autofs|devpts|securityfs|fusectl|configfs|pstore|bpf|mqueue|hugetlbfs"}'
)
size = "node_filesystem_size_bytes" + pseudo
free = "node_filesystem_free_bytes" + pseudo
avail = "node_filesystem_avail_bytes" + pseudo
files = "node_filesystem_files" + pseudo
unused = "node_filesystem_files_free" + pseudo
raw_size = "node_filesystem_size_bytes"
raw_free = "node_filesystem_free_bytes"
raw_avail = "node_filesystem_avail_bytes"
raw_files = "node_filesystem_files"
raw_unused = "node_filesystem_files_free"
register(
    "filesystems",
    {
        # Return no ratio when capacity or free-space evidence is invalid.
        "filesystem": (
            f"(100 * (1 - {avail} / {size})) and ({size} > 0) "
            f"and ({raw_avail} >= 0) and ({raw_avail} <= {raw_size})",
            "%",
        ),
        "fs_total": (f"({size}) and ({raw_size} > 0)", "bytes"),
        "fs_available": (
            f"({avail}) and ({raw_size} > 0) and ({raw_avail} >= 0) "
            f"and ({raw_avail} <= {raw_size})",
            "bytes",
        ),
        "fs_used": (
            f"({size} - {free}) and ({raw_size} > 0) and ({raw_free} >= 0) "
            f"and ({raw_free} <= {raw_size})",
            "bytes",
        ),
        "inode_used": (
            f"({files} - {unused}) and ({raw_files} > 0) "
            f"and ({raw_unused} >= 0) and ({raw_unused} <= {raw_files})",
            "count",
        ),
        "inode_usage": (
            f"(100 * (1 - {unused} / {files})) and ({files} > 0) "
            f"and ({raw_unused} >= 0) and ({raw_unused} <= {raw_files})",
            "%",
        ),
    },
    ("device", "fstype", "mountpoint"),
)
register(
    "disks",
    {
        "disk_read": ("rate(node_disk_read_bytes_total[5m])", "B/s"),
        "disk_write": ("rate(node_disk_written_bytes_total[5m])", "B/s"),
        "disk_busy": ("100 * rate(node_disk_io_time_seconds_total[5m])", "%"),
    },
    ("device",),
)
register(
    "network",
    {
        **{
            f"{short}_{key}": (f"rate(node_network_{direction}_{key}_total[5m])", unit)
            for short, direction in [("rx", "receive"), ("tx", "transmit")]
            for key, unit in [
                ("bytes", "B/s"),
                ("packets", "packets/s"),
                ("errs", "events/s"),
                ("drop", "packets/s"),
            ]
        },
        "interface_speed": ("8 * node_network_speed_bytes", "bit/s"),
        "interface_up": ("node_network_up", "state"),
    },
    ("device",),
)

fb = "DCGM_FI_DEV_FB_USED"
fb_total = f"({fb} + DCGM_FI_DEV_FB_FREE)"
register(
    "gpu",
    {
        "gpu_usage": ("DCGM_FI_DEV_GPU_UTIL or nvidia_smi_utilization_gpu_ratio * 100", "%"),
        "gpu_memory": (
            f"100 * {fb} / {fb_total} or nvidia_smi_memory_used_bytes"
            " / nvidia_smi_memory_total_bytes * 100",
            "%",
        ),
        "vram_used": (f"{fb} * 1048576 or nvidia_smi_memory_used_bytes", "bytes"),
        "vram_total": (f"{fb_total} * 1048576 or nvidia_smi_memory_total_bytes", "bytes"),
        "temperature": ("DCGM_FI_DEV_GPU_TEMP or nvidia_smi_temperature_gpu", "°C"),
        "power": ("DCGM_FI_DEV_POWER_USAGE or nvidia_smi_power_draw_watts", "W"),
        "power_limit": ("DCGM_FI_DEV_POWER_MGMT_LIMIT or nvidia_smi_power_limit_watts", "W"),
    },
    ("UUID", "gpu", "device", "modelName", "uuid", "index", "name", "GPU_I_ID"),
)

containers = '{namespace!="",pod!="",container!="",container!="POD"}'
register(
    "workloads",
    {
        "container_cpu": (f"rate(container_cpu_usage_seconds_total{containers}[5m])", "cores"),
        "working_set": (f"container_memory_working_set_bytes{containers}", "bytes"),
        "restarts": (f"rate(kube_pod_container_status_restarts_total{containers}[5m])", "events/s"),
    },
)
for metric in ("container_cpu", "working_set"):
    for suffix in ("requests", "limits"):
        CATALOG[metric + "_" + suffix] = Metric(expression="", unit=CATALOG[metric].unit)
        CATALOG[metric + "_vs_" + suffix] = Metric(expression="", unit="%")

register(
    "availability",
    {
        "probe": ("probe_success", "state"),
        "latency": ("probe_duration_seconds", "s"),
        "http_status": ("probe_http_status_code", "code"),
        "certificate_expiry": ("probe_ssl_earliest_cert_expiry", "timestamp"),
        "dns": ("probe_dns_lookup_time_seconds", "s"),
        "http_duration": ("probe_http_duration_seconds", "s"),
    },
    (
        "instance",
        "cluster",
        "job",
        "target",
        "module",
        "probe_module",
        "endpoint",
        "service",
        "phase",
        "protocol",
        "ip_protocol",
        "prober",
    ),
)

# Preserve the previously supported single-metric history request.
CATALOG["connect"] = Metric(
    expression='probe_http_duration_seconds{phase="connect"}',
    unit="s",
    dimensions=CATALOG["http_duration"].dimensions,
)
