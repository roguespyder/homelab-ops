# Phase 07 Block 3 — Kubernetes inventory

## Live acceptance by the operator

Use the merged checkpoint in both terminals. Use only the previously
authorized read-only connection and existing private manifest. Keep
credentials outside the checkout. No provisioning or access changes are
part of acceptance.

1. Stop existing launchers. Follow the [launcher prerequisites](development.md#operator-launchers).
   From the repository root in terminal one, confirm the expected nonempty
   passive database and correct manifest. Stop if either is unexpected.
   Run the following, supplying the existing absolute manifest path.

   ```bash
   git rev-parse HEAD
   read -r -p 'Existing private Kubernetes manifest path: ' manifest
   [[ "$manifest" = /* && -s "$manifest" && -s "$HOME/.local/state/roguespyder-passive/inventory.sqlite" ]] &&
     OPS_KUBERNETES_FILE="$manifest" ./run_backend.sh passive
   ```

2. Confirm passive mode, the existing database and loopback listener.
   In terminal two run `git rev-parse HEAD` and `./run_frontend.sh`.
   Open http://127.0.0.1:5173. Leave auto refresh off. Before discovery,
   check previous evidence in Compute and Run history. A snapshot at least
   24 hours old should be stale. Refresh must leave run history unchanged.
3. In Discovery find the intended Kubernetes display name and read-only
   description. Select **Check health**, then **Start discovery** once on
   that provider. Record the terminal status, reconciliation totals, errors,
   conflicts and duration. Check coverage in Workloads and Applications.
   Expect complete lists and no unexplained errors or conflicts. The previous
   276 observations, 276 reconciled, six ready nodes and 414 ms are comparison
   points. Investigate changes against current inventory. If partial, record
   affected kinds and stop acceptance for review without widening permissions.
4. On Overview compare latest health counts with each linked view. In Compute
   check Ready conditions, capacity and allocatable values. Filter nodes by
   cluster, readiness and health. Expand a node, follow a pod and the cluster
   membership, then check the asset history and source execution. Generic
   availability can be unknown on a ready node.
5. In Workloads filter by namespace and kind. Compare controller replicas,
   scheduled pods, container states and restart counts. Check completed Jobs
   and zero-demand controllers where present. Follow owner UID links, then
   inspect a claim, volume, class and consumer. In Applications follow an
   Ingress backend, Service, EndpointSlice and pod where available. Compare
   endpoint totals with recorded readiness. Distinguish inferred selectors
   from direct references. Expand Technical details to verify observations.
6. Try search, descending sort, next and previous pages, keyboard expansion,
   manual refresh and a narrow viewport. Use Run history to confirm no extra
   executions. Repeat discovery once. Compare stable asset links, new run
   identifiers and retained observations. If recreation or absence occurred
   naturally, verify separate identities or historical-only detail. Never
   modify resources to induce a test case.
7. Stop both launchers with Ctrl+C. Repeat steps 1–2 with the same paths.
   Verify the last run, counts, asset links and evidence before discovery.
   Stop both processes. Record discrepancies without sharing private data.

## Offline validation and limits

Run [consolidated validation](development.md#validation). Synthetic transport
and isolated SQLite files cover incomplete lists, conflicting references,
recreation, multi-instance isolation and restart. Chromium exercises 250
completed Jobs and 11 nodes at widths from 390 to 1920 pixels. The dashboard
suite also covers 360 pixels.

One local TestClient run with 1,000 controllers took 117.1 ms for the first
ten-row page and averaged 24.9 ms for 20 filtered reads including response
decoding. The regression checks a single resource history traversal, without
a timing threshold. Cold projections scale with retained history. Warm reads
still scan matching scope. Large relationship lists can increase payloads.
Lazy resource and asset routes reduced the main JavaScript chunk from
504.19 to 496.00 kB minified (153.89 to 152.22 kB gzip).

[Snapshot health](kubernetes.md#snapshot-health) is a point-in-time
interpretation. Lists are bounded and collected sequentially. Historical
inventory persists and a failed connection can leave older data visible.
Cluster status covers collection and nodes. Workload and application counts
include configuration-only objects with unknown runtime health. Missing
counters stay unknown. No physical identity follows from readiness, labels,
hostnames or addresses.

Block 4 owns visual modernization. Phase 08 can consume scoped identities,
run and observation times, coverage and relationship provenance. Measured
utilization, rates, trends, service probes and alerting require independent
data sources and authorization. No automatic discovery, target enrollment,
remediation or AI action is enabled.
