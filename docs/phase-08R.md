# Offline remediation ledger

The [Phase 08 record](phase-08.md) remains closed. Baseline main
`b199d3cf0c8d2b3e2364da09b34c6149183d5ba9` passed both push workflows.
Follow [development validation](development.md#validation) before merge.

## 08R1 · #100 · phase08-r1

Check the linked issue for PR and push CI. Next is 08R2 probe identity,
then 08R3 integrated presentation. Live revalidation remains outstanding.

Configure cluster_instance and cluster_uid as in the operator guide.
Use a single-cluster source or require cluster_label. Use a recent
Kubernetes snapshot. The resolver expires cluster and node evidence
after one hour. Name matches remain logical candidates.

Compute, filesystem, disk and network queries share a ten-second
per-client node_uname_info cache. Compare job, instance and cluster
within the source. Check nodename against inventory and inspect scrape
pod evidence. Duplicate metadata or a changing exporter across a range
prevents that join. A missing series leaves direct labels available.
A kube-state-metrics instance identifies the collector and cannot
substitute for a node exporter instance.

For GPU checks compare Hostname, node, UUID, device and GPU_I_ID
against the same window. For collector-based matching, map
exporter_pod, exporter_namespace and exporter_pod_uid to trusted
scrape labels using mappings. Verify the pod UID, creation time and
assigned node in inventory. Avoid workload labels for those mappings.
GPU requests and limits do not establish utilization.

Record asset IDs before and after opening Metrics with a stable
discovery run. Compare discovery run IDs and observation times if the
set changes. Telemetry reads use repository lookups. Discovery and
reconciliation can create assets. The reported 276 to 278 change
cannot be attributed from counts alone.

Local checkpoint for #100 passed Ruff, 337 backend tests, lint, types,
36 frontend tests, build, full-stack Chromium and the eight-width matrix.
Synthetic target rendering took 650 ms and chart selection took 38 ms.
Screenshots are under ~/roguespyder-acceptance/overnight-phases-08R-13/08R1/.
