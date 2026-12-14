# Optional Kubernetes inventory

See [portable access provisioning](kubernetes-access.md) for RBAC, external
credentials, verification, renewal and removal.

Keep both files outside the checkout, owned by the operator and mode 0600.
Set OPS_KUBERNETES_FILE to an absolute path to a JSON array. Omit it to disable.
Each entry authorizes one connection. Use unique stable public IDs and display
names. Never put credentials in either. For example, replace the placeholders
in this template before use.

```json
[
  {"id":"lab","name":"Lab","mode":"kubeconfig","file":"/absolute/private/config","context":"chosen-context","connect":3,"read":8}
]
```

Inside a pod only, an alternative entry is
`{"id":"local","name":"Local","mode":"in-cluster"}`.
This explicitly uses the injected service host and port and mounted service
account CA and token. No authentication fallback. Up to 32 entries.
Invalid manifests fail startup. Credential errors affect only their instance.

Only select trusted files and inspect the selected HTTPS origin and CA before
authorizing it. Use a dedicated restricted credential. Kubeconfig requires
an exact context and inline token or inline client certificate and key data.
Use inline certificate-authority-data or system trust. No path prefixes,
external references, plugins, redirects, proxies or TLS bypasses. A restricted
urllib3 transport avoids Kubernetes loader side effects and payload logging.
Use short-lived credentials and rotate files externally.

Grant only GET /version for health. Inventory additionally needs GET /api/v1,
get on core namespaces restricted by resourceNames to kube-system, and
cluster-wide list on these resources in the dedicated ClusterRole.

| API group | Resources |
| --- | --- |
| core | nodes, namespaces, pods, services, persistentvolumes, persistentvolumeclaims |
| apps | deployments, statefulsets, daemonsets, replicasets |
| batch | jobs, cronjobs |
| networking.k8s.io | ingresses |
| discovery.k8s.io | endpointslices |
| storage.k8s.io | storageclasses |

No other resources or administrative grants are needed.

Connect and read inactivity timeouts are seconds (1–5 and 1–15).
Four shared worker slots reject excess operations. Cancellation or the
30-second caller deadline cannot interrupt blocking DNS, TLS or socket I/O.
Workers retain their slots until completion and may delay process exit.
Each response is limited to 4 MiB.

## Orion acceptance by the operator

Use an existing least-privilege context that meets the requirements above.
Inspect the selected server, CA and user locally. Do not print raw credentials.
From the repository root, enter the absolute path and exact context at the
prompts. This creates a new private manifest without copying credentials.
The launchers require the existing shared token and installed dependencies
described in the [development guide](development.md).

```bash
umask 077
read -r -p 'Absolute kubeconfig path: ' file
read -r -p 'Exact context: ' context
read -r -p 'Stable lowercase instance ID: ' instance
read -r -p 'Public display name: ' display
mkdir -p "$HOME/.config/roguespyder"
manifest=$(mktemp "$HOME/.config/roguespyder/clusters.XXXXXXXX")
jq -n --arg file "$file" --arg context "$context" --arg id "$instance" \
  --arg name "$display" '[{$file,$context,$id,$name,mode:"kubeconfig"}]' > "$manifest" &&
  OPS_KUBERNETES_FILE="$manifest" ./run_backend.sh passive
```

1. In a second terminal at the same checkpoint run `./run_frontend.sh`.
   Open http://127.0.0.1:5173 on Orion. Keep both listeners local.
2. In Compute verify the display name. In Discovery check health for that
   instance, then start discovery once. Check the terminal result and
   reconciliation counts. A partial result warrants checking the read grants
   and identity evidence. Never grant administrator access for this check.
3. Compare version, node counts, readiness, roles, resources and GPU counts
   with the operator's inventory. Expand node evidence. Follow the membership,
   asset and run links. Try search, filters, sorting, paging and narrow layout.
   Check Overview and Run history. Refresh only reloads stored evidence.
4. Repeat discovery. Unchanged UIDs should retain asset links. Stop both
   processes with Ctrl-C. Restart with the same manifest and verify persistence
   before another run. To disable, restart without OPS_KUBERNETES_FILE and
   ensure it is absent from .env. Historical observations remain in SQLite.

Node listing stops at ten pages of 50. A truncated or malformed list is
marked incomplete. Readiness is the last observed Ready condition. Cordon
and taint keys/effects inform scheduling constraints. No workload placement
decision or utilization is inferred. Only node-role.kubernetes.io/* and
kubernetes.io/role labels are read. No annotations or taint values are kept.
Client certificate authentication uses a private temporary directory while
loading the key into TLS. Protect the host and temporary filesystem.

Workloads and authenticated GET /api/v1/inventory/resources project the latest
stored snapshot per instance. Each kind gets ten pages of 50. Forbidden,
unsupported, truncated, unavailable or invalid collections mean partial coverage.
Missing rows never delete historical assets. Identity combines instance,
cluster UID, kind, namespace where applicable and resource UID. Owner links
require same-run scoped name and UID evidence. Compare replica columns and
batch schedules with operator inventory and expand the evidence and run links.
List responses may include sensitive fields in transit. Only allowlisted facts
are retained. Review these grants before [upgrading](kubernetes-access.md#upgrade-discovery-rules-in-place).

Pod evidence includes regular, init and ephemeral container slots scoped
by pod UID, role and name (128 per pod maximum). Compare requested and
limited cores, memory bytes and extended quantities separately from runtime
state. Utilization is unavailable. Runtime ID prefixes are display hints only.
Compute links use node assignment within the same run. Verify owner links
through ReplicaSets to Deployments. No pod subresource is requested.

Applications shows Service configuration, Ingress service routes and
EndpointSlice readiness (unknown stays unknown). Compare backend references,
service labels, endpoint targets and inferred same-namespace pod selector
matches separately. Selectors and pod labels are compared transiently.
Follow pod owners in Workloads. No endpoint probes, monitoring targets,
physical connections or live availability are derived.

In Workloads, filter by PersistentVolume, PersistentVolumeClaim or StorageClass.
Compare requested and provisioned bytes, access modes and binding evidence.
Inspect claim consumers and class links. Template claim names are explicit,
and generated StatefulSet claim names are never guessed. Disk utilization
requires metrics. No volume access or inspection occurs.

## Snapshot health

Assessments use the last stored run with a cluster observation per instance.
A failed connection leaves that snapshot intact. A partial snapshot replaces
the displayed rows without deleting history. Absence does not prove deletion.
At 24 hours the assessment becomes stale on read and retains the previous
reason. Unknown means insufficient or conflicting evidence. No probes,
utilization samples or restart rates are derived.

Cluster health summarizes collection completeness and node Ready conditions,
independent of application health. Partial coverage degrades the cluster.
No ready nodes with all conditions false is unhealthy. Cordon alone is not
a failure. Zero ready replicas against positive demand is unhealthy, partial
deficits degraded. Scaling to zero, completion and suspension are legitimate.
Scheduling failure, failed exits and known container startup errors are
unhealthy. Running containers with recorded restarts warrant review even
after recovery. Pending claims can await a consumer. Service readiness uses
associated EndpointSlices only when collection is complete.

Links and incoming references stay in one instance, cluster lifetime and run.
UID links require compatible scoped names. Name references describe explicit
configuration or labels. Selectors and transitive owner paths are inferred.
Unresolved references retain evidence without linking across missing or
ambiguous targets. Container assessments inherit pod observation provenance.

A pending claim with WaitForFirstConsumer and no observed pod consumer
in a complete pod list remains unknown. Opposing binding references
suppress the relationship. See [Blocks 3 and 4 operator acceptance](07-Kubernetes-Inventory-and-Operations.md).
