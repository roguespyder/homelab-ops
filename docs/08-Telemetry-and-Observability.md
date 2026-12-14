# Phase 08 — Telemetry and Observability

Phase 08 delivers the telemetry integration and its operator acceptance guide.
Historical 08R remediation identifiers are retained below to preserve the
separate chronology of offline corrections.

## Progress

08A (#80) implements source configuration and bounded reads. Track merge
and CI status on each linked issue. 08I merged in #97. 08J (#98) covers integration and acceptance.

## Configuration

Leave OPS_TELEMETRY_FILE unset to disable integration. Demo ignores it.
Point it to a private JSON array outside Git and restart after changes.

```json
[{"id":"primary","name":"Primary","endpoint":"https://<approved-host>",
  "timeout":3,"authorization_file":"<private-header-file>","ca_file":"<CA-bundle>"}]
```

Use up to eight unique IDs. The two files are optional. Supply a complete
Bearer or Basic authorization value in a restricted file over verified
HTTPS only. Use trusted DNS, public display names and credential-free
base paths. Allow GET only on /api/v1/status/buildinfo, /api/v1/targets,
/api/v1/query and /api/v1/query_range. Deny writes and admin access.
No scheduled requests. Four shared slots, 0.1–15 seconds per admitted
read, 4 MiB per response, seven days, 301 steps, 2000 series and
60000 samples per query. Configure upstream query cost limits too.

## Target evidence

08A merged in #81. 08B (#82) reads up to 10000 active and dropped
targets combined per source. Exporter hints use job, component, app and
exporter labels. Unrecognized targets remain Other. Only public identifiers
belong in reviewed labels. Raw scrape errors and scrape URLs are withheld.
No endpoint becomes an asset or a destination.

## Telemetry API

08B merged in #83. 08C (#84) adds Metrics.
Authenticated GET /api/v1/telemetry/status and /targets expose public
metadata. GET /api/v1/telemetry/measurements?metric=scrape&duration=900
accepts catalog keys and 0 (instant), 900, 3600, 21600, 86400 or 604800
seconds. The server chooses the step. Sources share a ten-second process
cache. Missing, stale, invalid and conflicting samples never become zero.
Timestamps describe Prometheus evaluation time. Inspect target last scrape
for underlying exporter age.

Set cluster_instance and cluster_uid together on a single-cluster source.
Only the latest matching inventory snapshot participates. A name match
is a scoped candidate. UID conflicts block association. Optional mappings
map standard labels to reviewed public aliases, for example
`"mappings":{"node":"exported_node"}`. Optional assets and devices
map exact instance labels to existing verified asset UUIDs and passive
device keys respectively. Review mappings after recreation. Never map
private labels. Associations do not reconcile or persist observations.

## Compute

08C merged in #85. 08D (#86) adds the compute batch and individual
history keys cpu and memory.
CPU is non-idle share from five-minute per-counter rates, multiplied by
logical count for cores. Memory uses total minus MemAvailable. No fallback
to MemFree. Cluster figures weight matching measured nodes by cores or
physical bytes and report coverage per source. Inventory capacity and
allocatable values remain distinct.

## Filesystems and interfaces

08D merged in #87. 08E (#88) adds filesystems, disks and network batches.
Used bytes exclude free blocks. Utilization measures
unavailable share, including reserved space. Show bind mounts separately
without summing devices. Common pseudo filesystems are filtered by type.
Disk activity and interface counters use five-minute rates per device.
Speed is bit/s, throughput B/s. No link or volume totals are inferred.

## GPUs

08E merged in #89. 08F (#90) adds gpu.
DCGM framebuffer values use MiB converted to bytes. Total here means
used plus free framebuffer. Selected nvidia_smi alternatives use bytes
and ratios. UUID, index and partition labels distinguish devices.
Unknown readings and sentinel values supply no utilization. Scheduled
pod requests and limits are configuration evidence only. They cannot
prove a specific GPU assignment or activity.

## Workloads

08F merged in #91. 08G (#92) adds workloads.
Use container_cpu (five-minute rate), working_set and restarts for
history. Configure a public uid label or mapping for pod UID where
available. Scoped name candidates require snapshot creation time and
exclude earlier points and overlapping rate windows. Without UID,
inventory lag may still obscure recreation. Container ratios use snapshot
specifications, can exceed 100% and are separate from utilization bars.
Pod, highest verified owner and namespace summaries independently sum
available leaf containers. Coverage can be incomplete. Never add these
levels together or combine sources.

## Alerts and availability

08G merged in #93. 08H (#94) adds alerts.
Add a separate entry with kind alertmanager and a unique id using the
same TLS and authorization fields. Permit only GET /api/v2/alerts.
The local API exposes GET /api/v1/telemetry/alerts, up to 5000 current
alerts per source. Never publish secrets in summary, description or
reviewed labels. Filtering cannot recognize every secret. Grouping is
local. Suppressed alerts are distinct from active counts. No event
history or writes. The availability batch reads existing Prometheus
probe metrics. HTTP codes and certificate timestamps are observations.

## Dashboards

08H merged in #95. 08I (#96) integrates Overview and historical charts.
Choose a measurement family in
Metrics or open a resource. Select History on a raw measurement. The
server fetches that metric across the source and shares the response.
SVG uses the current theme, splits lines at missing samples and includes
a text summary. Ranges are 15 minutes, one, six or 24 hours and seven
days. Aggregated snapshots and configured requests have no invented history.
Overview shows peak filesystem and GPU values, measured cluster shares,
successful probes and current alerts by severity. No probes are initiated.

## Runtime boundaries

The backend creates [clients](../backend/app/telemetry/client.py) at
startup without network access. The authenticated [router](../backend/app/api/v1/telemetry.py)
reads only explicitly configured services. Its inventory lookup finishes
before network I/O. No migrations, inserts, polling workers or discovery
changes are required. A configured installation reads telemetry on
dashboard visits and manual refresh. Keep Auto refresh Off unless periodic
reads in the visible browser are authorized.

[Catalog expressions](../backend/app/telemetry/catalog.py) use one batched
instant query per family per source. Range queries request a single metric
and optionally a matching capacity series for cluster weighting. Evaluate
at most 301 points per series with a minimum step of 15 seconds. Repeated
queries share an in-process response cache with a ten-second TTL, 24 keys
and 64 MiB total encoded data. Identical samples for the same identity
collapse. Conflicting samples become unavailable. Separate sources remain
independent. Snapshot membership is used for historical rollups. These
are not historical reconstructions of a cluster or its controller tree.
A source that exceeds limits may be unavailable. Use a narrower authorized
Prometheus view for high cardinality. No automatic retries or fallback
endpoint selection. No browser inputs are embedded in PromQL.

## Live operator acceptance

1. Obtain explicit approval for existing monitoring endpoints and public
   labels. Keep credentials, CA material and configuration outside Git.
   Use separate read-only authorizations. Never grant the console access
   to admin, silence, remote-write or Kubernetes write APIs.
2. Copy the following example into a private JSON file, replace every
   placeholder and remove unused entries or optional fields. Use canonical
   HTTPS base URLs without trailing API paths, credentials, queries or
   fragments. The authorization files contain one complete header value
   without the header name. Use a Basic base64 value or Bearer token.
   Restrict the files to the backend account.

```json
[
  {
    "kind": "prometheus",
    "id": "metrics",
    "name": "Metrics",
    "endpoint": "https://<authorized-prometheus-host>",
    "timeout": 3,
    "ca_file": "<absolute-ca-path>",
    "authorization_file": "<absolute-prometheus-header-path>",
    "cluster_instance": "<inventory-instance>",
    "cluster_uid": "<current-cluster-uid>",
    "cluster_label": "<reviewed-cluster-label-value>",
    "mappings": {"node": "<reviewed-node-label>"}
  },
  {
    "kind": "alertmanager",
    "id": "alerts",
    "name": "Alerts",
    "endpoint": "https://<authorized-alertmanager-host>",
    "authorization_file": "<absolute-alertmanager-header-path>",
    "ca_file": "<absolute-ca-path>",
    "cluster_instance": "<inventory-instance>",
    "cluster_uid": "<current-cluster-uid>",
    "cluster_label": "<reviewed-cluster-label-value>"
  }
]
```

3. Verify instance and UID in the existing Compute snapshot. Omit cluster
   configuration when no verified snapshot exists. On a shared source,
   require cluster_label and map cluster to the appropriate label. Missing
   or mismatched labels then block association. Never assume an exporter
   instance identifies a physical machine. Use one scoped configuration
   per installation boundary.
4. In the backend environment set the following and follow the
   [integrated dashboard instructions](development.md#integrated-dashboard).
   Preserve the existing server-only API token, loopback bindings, storage
   and discovery settings. Set no VITE credentials. Restart the backend.

```sh
export OPS_DEMO_ENABLED=false
export OPS_TELEMETRY_FILE='<absolute-private-json-path>'
export OPS_UTILIZATION_THRESHOLDS='[60,80,90]'
```

5. With Auto refresh Off compare Metrics version, capabilities, active and
   dropped counts, scrape times, exporter hints and errors against each
   authorized source. Check same-name objects across clusters and inspect
   unresolved links. Confirm the verified asset count is unchanged.
6. Compare node utilization, cluster weights, filesystems, disk rates,
   interface units, GPU identity and pod measurements to the same source
   and evaluation window. Check a short and a seven-day chart, including
   missing intervals. Inspect requests, limits and capacity separately.
7. Compare Alerts by severity, source and suppression. Open a resource
   link. Compare existing probe status, latency and certificate expiration
   separately from Applications readiness. Do not trigger probes, silence
   alerts or change infrastructure to exercise a failure.
8. Confirm no credentials appear in responses or browser configuration.
   Record unavailable exporters and actual latencies. To disable, remove
   OPS_TELEMETRY_FILE from the backend environment and restart. Recheck
   inventory and the disabled states.

## Offline reproduction

Use [development validation](development.md#validation), then run the
following from the repository root after building the frontend. The
benchmark uses mocked transports. The browser matrix uses local fixtures.

```sh
(cd backend && .venv/bin/python -m tests.telemetry_benchmark)
(cd frontend && npm run acceptance)
(cd frontend && OPS_CAPTURE_PHASE08="$HOME/roguespyder-acceptance/phase-08" npm test -- -g 'phase 08 synthetic')
```

### Offline checkpoint for #98

336 backend and 36 frontend tests passed locally, plus full-stack Chromium
and the separate responsive matrix. Screenshots cover 360, 390, 768,
1024, 1280, 1440, 1920 and 2560 pixels in three themes with representative
densities. In one synthetic run, 10000 targets parsed in 372 ms, 24
concurrent dashboard reads shared four source GETs for 8000 container
readings and 8004 summaries in 729 ms, and 59700 range points normalized
in 912 ms. Browser navigation through 10000 targets took 647 ms and
selection through SVG rendering took 38 ms. These measurements exclude
live infrastructure. Operator acceptance remains separate.


## Correlation remediation history

The following offline corrections preserve historical 08R issue, branch and
commit identifiers, measurements, decisions and acceptance limitations. The
items describe implementation work, not runtime processing order. Baseline
main `b199d3cf0c8d2b3e2364da09b34c6149183d5ba9` passed both push workflows.
Live revalidation remains outstanding. Follow [development validation](development.md#validation)
before future changes.

### 08R1 · #100 · phase08-r1

Check the linked issue for PR and push CI. Next was 08R2 probe identity, then
08R3 integrated presentation. Configure `cluster_instance` and `cluster_uid`
as in the operator guide. Use a single-cluster source or require
`cluster_label`. Use a recent Kubernetes snapshot. The resolver expires
cluster and node evidence after one hour. Name matches remain logical
candidates.

Compute, filesystem, disk and network queries share a ten-second per-client
`node_uname_info` cache. Compare job, instance and cluster within the source.
Check nodename against inventory and inspect scrape pod evidence. Duplicate
metadata or a changing exporter across a range prevents that join. A missing
series leaves direct labels available. A kube-state-metrics instance
identifies the collector and cannot substitute for a node exporter instance.

For GPU checks compare Hostname, node, UUID, device and GPU_I_ID against the
same window. For collector-based matching, map `exporter_pod`,
`exporter_namespace` and `exporter_pod_uid` to trusted scrape labels using
mappings. Verify the pod UID, creation time and assigned node in inventory.
Avoid workload labels for those mappings. GPU requests and limits do not
establish utilization.

Record asset IDs before and after opening Metrics with a stable discovery run.
Compare discovery run IDs and observation times if the set changes. Telemetry
reads use repository lookups. Discovery and reconciliation can create assets.
The reported 276 to 278 change cannot be attributed from counts alone.

Local checkpoint for #100 passed Ruff, 337 backend tests, lint, types, 36
frontend tests, build, full-stack Chromium and the eight-width matrix.
Synthetic target rendering took 650 ms and chart selection took 38 ms.
Screenshots were recorded under
`~/roguespyder-acceptance/overnight-phases-08R-13/08R1/`.

### 08R2 · #102 · phase08-r2

08R1 merged in #101 as `83046de`. Both push workflows passed and the tree
matched the tested branch. A local in-memory fixture indexed 2000 nodes in
3.2 ms and resolved 2000 CPU readings in 188 ms cold, 123 ms with cached
metadata.

The previous probe key substituted a matched asset for instance and omitted
endpoint, protocol and phase. The new per-source key keeps all reviewed
labels. Eight synthetic probes sharing an asset survive. Exact duplicate
samples coalesce. Disagreeing samples on the same key remain unavailable.
Unsafe identity labels yield partial coverage. The original eight live label
sets are unknown.

Compare the availability family against the operator's existing `probe_success`
series at one evaluation time. Check job, instance, target, namespace,
endpoint, module and protocol. Review each `http_duration` phase separately
from overall latency. The connect history request remains supported. Missing
expiry stays unknown. No probe is initiated. Next was 08R3 presentation.

### 08R3 · #104 · phase08-r3

08R2 merged in #103 as `e7ed300`. Both push workflows passed and the tested
tree matched main. Follow #104 for the presentation PR.

In Metrics, choose Active (default), Dropped or All. Search and sorting apply
within this selection before pagination. Source totals remain independent.
Select a measurement family and use Resource ordering to compare readings.
Expand evidence for technical label values.

On Overview compare weighted CPU and memory coverage separately. Check the
busiest mount, GPU and VRAM peaks. Peaks can belong to different devices.
Unknown probes count toward coverage. On Compute, compare capacity, allocatable
and measured values on the same node. Expand Disk activity and network
interfaces for throughput and errors. Interface names suggest candidates
only. Confirm type independently. Review workload coverage per scope. Never
add container readings to their pod or controller summaries. Inspect grouped
probes on Alerts and Applications. Select an individual metric for its
history.

For live acceptance use the [Phase 08 operator checklist](#live-operator-acceptance)
with these checks. Record the time, source, snapshot, unresolved evidence and
short and seven-day chart gaps. Keep deployment and operator acceptance
separate from offline tests.

Offline #104 passed Ruff, 338 backend tests, lint, typecheck, build, 37
frontend tests, full-stack Chromium and all eight responsive widths. 10000
synthetic targets rendered in 637 ms and history rendered in 99 ms. Evidence
was recorded under
`~/roguespyder-acceptance/overnight-phases-08R-13/08R3/`.
