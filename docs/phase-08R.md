# Phase 08R — Telemetry correlation corrections

Phase 08R records three offline corrections to telemetry identity and
presentation. It preserves the original remediation identifiers, measurements
and acceptance limitations. These entries describe implementation work, not
sequential runtime processing.

## Remediation record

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

## 08R2 · #102 · phase08-r2

08R1 merged in #101 as `83046de`. Both push workflows passed and
the tree matched the tested branch. A local in-memory fixture indexed
2000 nodes in 3.2 ms and resolved 2000 CPU readings in 188 ms cold,
123 ms with cached metadata.

The previous probe key substituted a matched asset for instance and
omitted endpoint, protocol and phase. The new per-source key keeps all
reviewed labels. Eight synthetic probes sharing an asset survive.
Exact duplicate samples coalesce. Disagreeing samples on the same key
remain unavailable. Unsafe identity labels yield partial coverage.
The original eight live label sets are unknown.

Compare the availability family against the operator's existing
probe_success series at one evaluation time. Check job, instance,
target, namespace, endpoint, module and protocol. Review each
http_duration phase separately from overall latency. The connect
history request remains supported. Missing expiry stays unknown.
No probe is initiated. Next is 08R3 presentation.

## 08R3 · #104 · phase08-r3

08R2 merged in #103 as `e7ed300`. Both push workflows passed and
the tested tree matched main. Follow #104 for the presentation PR.

In Metrics, choose Active (default), Dropped or All. Search and sorting
apply within this selection before pagination. Source totals remain
independent. Select a measurement family and use Resource ordering
to compare readings. Expand evidence for technical label values.

On Overview compare weighted CPU and memory coverage separately.
Check the busiest mount, GPU and VRAM peaks. Peaks can belong to
different devices. Unknown probes count toward coverage. On Compute,
compare capacity, allocatable and measured values on the same node.
Expand Disk activity and network interfaces for throughput and errors.
Interface names suggest candidates only. Confirm type independently.
Review workload coverage per scope. Never add container readings to
their pod or controller summaries. Inspect grouped probes on Alerts
and Applications. Select an individual metric for its history.

For live acceptance follow the [Phase 08 checklist](phase-08.md) with
the checks above. Record the time, source, snapshot, unresolved evidence
and short and seven-day chart gaps. Keep deployment and operator
acceptance separate from these offline tests.

Offline #104 passed Ruff, 338 backend tests, lint, typecheck, build,
37 frontend tests, full-stack Chromium and all eight responsive widths.
10000 synthetic targets rendered in 637 ms and history rendered in
99 ms. See ~/roguespyder-acceptance/overnight-phases-08R-13/08R3/.
