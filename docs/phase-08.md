# Phase 08 operator guide

## Progress

08A (#80) implements source configuration and bounded reads. Track merge
and CI status on each linked issue. Next is 08B target inventory.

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
No endpoint becomes an asset or a destination. Next is 08C correlation.

## Telemetry API

08B merged in #83. 08C (#84) adds Metrics. Next is 08D compute.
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
history keys cpu and memory. Next is 08E filesystem and interfaces.
CPU is non-idle share from five-minute per-counter rates, multiplied by
logical count for cores. Memory uses total minus MemAvailable. No fallback
to MemFree. Cluster figures weight matching measured nodes by cores or
physical bytes and report coverage per source. Inventory capacity and
allocatable values remain distinct.

## Filesystems and interfaces

08D merged in #87. 08E (#88) adds filesystems, disks and network batches.
Next is 08F GPUs. Used bytes exclude free blocks. Utilization measures
unavailable share, including reserved space. Show bind mounts separately
without summing devices. Common pseudo filesystems are filtered by type.
Disk activity and interface counters use five-minute rates per device.
Speed is bit/s, throughput B/s. No link or volume totals are inferred.

## GPUs

08E merged in #89. 08F (#90) adds gpu. Next is 08G workloads.
DCGM framebuffer values use MiB converted to bytes. Total here means
used plus free framebuffer. Selected nvidia_smi alternatives use bytes
and ratios. UUID, index and partition labels distinguish devices.
Unknown readings and sentinel values supply no utilization. Scheduled
pod requests and limits are configuration evidence only. They cannot
prove a specific GPU assignment or activity.

## Workloads

08F merged in #91. 08G (#92) adds workloads. Next is 08H alerts.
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

08G merged in #93. 08H (#94) adds alerts. Next is 08I dashboards.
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
Next is 08J consolidated acceptance. Choose a measurement family in
Metrics or open a resource. Select History on a raw measurement. The
server fetches that metric across the source and shares the response.
SVG uses the current theme, splits lines at missing samples and includes
a text summary. Ranges are 15 minutes, one, six or 24 hours and seven
days. Aggregated snapshots and configured requests have no invented history.
Overview shows peak filesystem and GPU values, measured cluster shares,
successful probes and current alerts by severity. No probes are initiated.
