# Infrastructure Discovery Architecture

## Objectives

- Automatically identify infrastructure wherever possible.
- Minimize manual configuration.
- Support heterogeneous infrastructure environments.
- Maintain a unified, normalized asset inventory.
- Avoid mandatory agents on monitored infrastructure.
- Operate independently of any specific deployment platform.

## Environment independence

Application source code must not contain environment-specific
IP addresses, hostnames, credentials, or network ranges.

Development-only loopback addresses are permitted.

Infrastructure configuration should be discovered automatically
or supplied through external configuration.

## Planned discovery providers

| Provider | Capabilities |
| --- | --- |
| Local network | Interfaces, routes, connected subnets |
| Network discovery | ARP, neighbor tables, ICMP |
| DNS | Forward and reverse hostname resolution |
| mDNS | Local service discovery |
| SSDP | Advertised network devices |
| Kubernetes | Nodes, workloads, services, endpoints |
| Docker | Containers, networks, runtime metadata |
| Prometheus | Targets, metrics, infrastructure metadata |
| SNMP | Network devices and hardware information |
| pfSense | Firewall and network infrastructure |
| MikroTik | Router and switch infrastructure |
| HTTP | Application endpoints and availability |

Providers are independently configurable and optional.

## Provider contracts

Each discovery provider should expose:

- Stable provider identifier.
- Human-readable name and description.
- Supported discovery capabilities.
- Configuration requirements.
- Availability and health information.
- Discovery execution interface.
- Normalized asset observations.
- Structured errors and execution statistics.

Provider failures must not interrupt unrelated providers.

## Provider registry

Each [DiscoveryProviderRegistry](../../backend/app/discovery/registry.py)
keeps its own in-memory collection of explicitly registered providers.
`register(provider)` captures the pair of metadata provider ID and instance ID.
Keep both IDs stable while registered. Different providers can reuse an
instance ID, and each provider can have multiple configured instances.

Both IDs are case-sensitive. `register`, `get`, and `remove` require nonblank
strings without leading or trailing whitespace. The registry uses IDs exactly
as supplied and never modifies providers. Invalid IDs and duplicate
registrations raise `ValueError` without changing the registry.
`get(provider_id, provider_instance_id)` and `remove(provider_id,
provider_instance_id)` return the instance or raise `KeyError` if absent.
`list_providers()` returns a tuple snapshot sorted by provider ID, then
instance ID. Registry operations never check health or execute discovery.

## Asset identity and reconciliation

Multiple providers may discover the same infrastructure asset.

The inventory must support:

- Stable internal asset identifiers.
- Multiple network addresses.
- Multiple hostnames and aliases.
- Provider-specific identifiers.
- Observation provenance.
- First-seen and last-seen timestamps.
- Historical observations.
- Infrastructure relationships.
- Confidence-aware reconciliation.

IP addresses and hostnames alone must not be treated
as permanent asset identities.

Conflicting observations must retain their provenance.

## Discovery authorization

Automatically identifying a connected network does not
automatically authorize active scanning of that network.

Discovery configuration must support:

- Authorized network ranges.
- Excluded network ranges.
- Discovery intervals.
- Provider enablement.
- Execution timeouts.
- Concurrency and rate limits.

Passive discovery should be preferred where practical.

## Kubernetes deployment

Standard pod networking should be used for Kubernetes API
discovery and routed network access wherever possible.

Layer-2 discovery may require additional network visibility.

Optional discovery components may use:

- Host networking.
- Explicitly scoped Linux capabilities.
- DaemonSets for node-local discovery.

These components must be managed by the application Helm
release and must not require separately installed services
on physical hosts or hypervisors.

Additional network privileges must be explicitly enabled.

Equivalent discovery capabilities should be supported
for native Linux and Docker deployments where feasible.

## Discovery lifecycle

1. Identify available provider capabilities.
2. Validate configuration and authorization.
3. Execute discovery within authorized scope.
4. Normalize provider observations.
5. Reconcile observations with existing assets.
6. Persist inventory and observation history.
7. Record execution statistics and provider health.
8. Expose results through versioned API endpoints.
9. Schedule subsequent discovery executions.

## Failure handling

- Isolate individual provider failures.
- Preserve previously discovered assets.
- Distinguish stale observations from unavailable assets.
- Record structured discovery errors.
- Apply bounded retries and execution timeouts.
- Avoid interpreting missing telemetry as confirmed failure.

## Implementation status

[DiscoveryProvider](../../backend/app/discovery/provider.py) is a typed
protocol. Each configured instance exposes metadata and a provider instance
ID. Callers await `check_health()` for readiness and `discover(context)` for
a single run. Implementations can conform without inheriting from the protocol.

Providers must respect the context's scope and limits, preserve observation
provenance, return structured errors for expected failures, and propagate
task cancellation.

## Execution orchestration

Construct [DiscoveryOrchestrator](../../backend/app/discovery/orchestrator.py)
with an explicit registry and a positive integer `max_concurrent_providers`.
The caller selects enabled instances and supplies authorized contexts.
There is no implicit registry sweep, health check, or scope expansion.

1. Await `execute(context)` for one `DiscoveryResult` or
   `execute_many(contexts)` for a tuple in request order, including an
   empty tuple for no requests. Each request is snapshotted before queuing.
2. Single and batch calls on the same orchestrator share provider slots on
   one event loop. Calls to the same registered instance can overlap when
   slots are available. Providers must be reentrant and isolate per-call
   state. Once admitted, each request resolves the provider and
   instance IDs together and passes an independent context copy to
   `discover`. Providers enforce active authorization, exclusions, internal
   `max_concurrency` and `rate_limit_per_second`, and keep diagnostics and
   observations free of secrets.
3. `timeout_seconds` applies to the provider call and excludes queue time.
   Async timeouts rely on cooperative cancellation. Providers must avoid
   blocking the loop, clean up their own work and re-raise cancellation.
   This is not a hard process-level limit. Cleanup can extend elapsed time.
   If a provider suppresses timeout cancellation and returns, the orchestrator
   discards its result and reports `TIMEOUT` with no observations.
   Caller cancellation propagates after
   the batch task group cancels and awaits its children.
4. The orchestrator rebuilds results through the existing validators,
   checks provider, instance and run IDs against the snapshot, and rejects
   the entire response if any observation is invalid. Valid structured
   outcomes, including partial results, retain their errors and provenance.

Missing registrations, timeouts, unexpected exceptions and invalid results
produce independent failed results with `UNAVAILABLE`, `TIMEOUT`, `INTERNAL`
and `INVALID_RESPONSE` respectively. These results contain no observations
or raw exception text. Other requests continue.

This layer performs no live discovery itself. Concrete integrations, plugin
loading, retries, scheduling, distributed execution, reconciliation, storage,
API endpoints, Kubernetes and AI services are outside its scope.

## Inventory reconciliation

Call ingest(store, observation) or reconcile inside a [transaction](persistence.md).
Observation UUIDs identify retries. Changed payloads under an existing UUID
conflict. Equal evidence with a fresh UUID remains a distinct historical event.

A canonical system UUID (excluding nil and all ones) can correlate providers.
A serial requires a trusted issuer scope. Provider IDs use a JSON tuple of
provider, instance and original scope. All comparisons include exact scope.
Providers must normalize values and omit placeholders. Network addresses,
names, MACs and unqualified serials remain searchable evidence only, even
in a network scope. Weak collisions neither link nor veto a strong match.

All strong evidence must agree on at most one asset and one value per
type and scope. Known types must agree. An incoming asset UUID needs
independent confirmation. Contradictions, ambiguous candidates and weak-only
events are retained unassigned and return a conflict. Retries of unassigned
events remain unresolved. Manual review and merging are deferred.

Unmatched strong evidence creates an asset. Otherwise extend the identifier
union and observation time range atomically with history. Named fields,
known status and each attribute key prefer higher confidence (missing means
0.5), then later observation time, then greater observation UUID. Missing
fields cannot erase values. The initial fallback name uses strong evidence.
Replaying the asset history for precedence costs more than maintaining
field indexes but avoids a second provenance model for small inventories.

## Application lifecycle

FastAPI create_app accepts a factory for a fresh DiscoveryService per
lifespan. Register trusted providers before construction and keep the
registry fixed until shutdown, including while work queues. The default
registry and policy map are empty. Pass Policy by (provider, instance).
Explicitly enable each instance. Active-capable providers also require
active permission and authorized networks. Providers enforce exclusions,
rate and concurrency in the server-supplied context. Health is a separate
bounded readiness call. Never include secrets in provider output.

request returns a new run UUID. Jobs progress through requested, running
(including slot wait) and saving. One job per instance can be outstanding.
The shared orchestrator bounds execution (OPS_PROVIDER_SLOTS defaults to
4, Policy timeout_seconds to 60). Set OPS_SCHEDULING_ENABLED and positive
interval_seconds to opt into periodic requests. Each timer waits one
interval before its first request and after completion. Busy ticks are
discarded. Manual requests use identical policy without needing timers.

Success and partial outcomes reconcile atomically with result storage.
Run history and details expose nullable `reconciliation` counts. Reconciled,
unresolved and conflicting observations sum to the collected total. Counts
are unavailable for older runs and when reconciliation did not run.
Weak evidence and unassigned retries are unresolved. Identity conflicts
yield partial results without provider errors. Reusing an observation ID
for different evidence also records a validation error. Failed, skipped and cancelled
outcomes only enter history. Processing exceptions roll back the batch
and attempt a separate failed record. If storage remains unavailable,
the latest 100 storage_failed IDs stay in memory. No external queue,
crash recovery of pending work or multi-process scheduling coordination
is provided. Use a single process. Shutdown rejects requests, cancels
timers and cooperative provider work, drains saving jobs and closes storage.
Cancellation is refused once saving starts.

## Phase 06 handoff

Use [DemoProvider](../../backend/app/discovery/providers/demo.py) for the
protocol shape. Keep metadata stable, declare precise capabilities and
modes, and check readiness separately without discovery. Register an
explicitly configured instance and per-instance Policy in configured_service.
Use least-privilege credentials only inside the provider.

Treat each DiscoveryContext as an upper bound. Reject missing active
authorization, honor exclusions first and enforce concurrency, rate and
time budgets within the provider. The shared orchestrator limits provider
executions only. Keep per-run state local for reentrancy, propagate task
cancellation and return sanitized structured errors for expected failures.

Return normalized observations with all three provenance IDs and strong,
appropriately scoped identity evidence. Weak or conflicting evidence can
remain unresolved. Let the service reconcile and persist results in one
transaction. The existing API and dashboard list registered instances
automatically. Prefer URL-safe IDs for the local dashboard. Test with
isolated fixtures, including overlap, cancellation and replay. Single-process
coordination and synchronous SQLite transaction callbacks limit scale.

## Passive Linux snapshots

Each enabled instance uses ID `local` and runs only on explicit request,
even when scheduling is enabled. Demo mode ignores these settings.
Health checks Linux and executable availability only. Use iproute2 with
JSON support in a standard system bin or sbin directory. Each fixed read
has five seconds, 1 MiB stdout and 4096 rows. Errors discard the snapshot.
No shell, diagnostics, inherited credentials, probes or privileges are needed.

- `OPS_INTERFACES_ENABLED` registers `interfaces`. Detailed address JSON
  supplies link kind, flags, MTU, state, index, master and scoped addresses.
  Optional sysfs markers distinguish wireless and device-backed links.
  Missing markers leave the reported link type. Interface names are weak
  evidence even on unnumbered links.

`OPS_PASSIVE_EXCLUDED_NETWORKS` is a JSON array of CIDRs. Filtering happens
after local reads and before storage. Omit excluded addresses and links
whose addresses are all excluded. Active grants never control these local
reads. Observed networks never grant active permission. Scope is relative
to this backend namespace. Keep separate databases per collector.
Weak observations persist unassigned without changing a successful run
or creating a verified asset. The [catalog](persistence.md#operator-inventory)
can still show provisional devices. See [operator steps](../development.md).

With `OPS_LOCAL_HOST_ENABLED=true`, an explicit Interfaces run also reads
uname and derives an application-specific HMAC from the Linux machine ID.
Only the derived provider key is recorded. One aggregate observation per run
carries the hostname, OS and permitted non-loopback interface identifiers.
A missing or invalid installation key leaves only weak link and name evidence.
The installation can be virtual or containerized, so its type stays unknown.
Reinstalling can change the key and cloned installations can share one.
Keep a separate database per collector.

A reconciled installation can account for several Network rows. Matching uses
the local interface event in that same provider instance and run, with an
unambiguous scoped MAC. Conflicting historical claims remain visible.
Neither this association nor a neighbor cache state proves reachability.

### Routes

`OPS_ROUTES_ENABLED` registers `routes`. Sequential IPv4 and IPv6 JSON
dumps cover all visible tables. Each normalized path preserves its table
(main if omitted), device, prefix, metric and gateway when reported.
Exact duplicate paths collapse within a run. Network prefixes are weak
evidence. Direct link-scope unicast paths and direct IPv6 kernel unicast
paths count as connected. Other non-default unicast routes count as remote.
Non-unicast paths retain their type. A default is a single /0 record and
never expands into targets. Drop paths with excluded gateways or overlapping
destinations, including defaults for any family with exclusions. Reject
snapshots above 8192 distinct paths.

### Neighbors

`OPS_NEIGHBORS_ENABLED` registers `neighbors`. The JSON neighbor dump
includes all kernel states for IPv4 ARP and IPv6 NDP. Drop excluded IPs.
Record normalized IP and valid unicast Ethernet MAC when available, scoped
to the interface. Missing MACs and failed or incomplete entries remain
cache evidence. No state, including reachable, sets availability.
Deduplicate within a snapshot by interface, IP, MAC and state set.
Repeated runs retain separate observations. No cache refresh is requested.

## Kubernetes

Each [explicit connection](../kubernetes.md) registers an API provider outside
demo mode. Only health and requested discovery contact the selected server.
The kube-system namespace UID is a cluster lifetime proxy scoped by provider
instance. Cloning a control plane can copy this evidence. Changing instance
ID separates histories. Context, endpoint and name never prove identity.
A missing or malformed UID produces a partial run with weak configuration
evidence only. Server version and platform come from /version. Distribution
is inferred from version suffixes. Core API verbs describe advertised support,
independent of the caller's actual permissions.

Node object keys combine provider instance, cluster UID and Node UID.
Recreation produces a separate asset. Missing UIDs leave weak evidence.
Compute projects the latest snapshot per instance from persisted observations.
Verified objects get a logical member_of edge with run, provider, timestamp
and observation provenance. The passive topology remains independent.
A system UUID can associate an existing verified host, VM or hypervisor.
Conflicting UUID histories and duplicate claims suppress the association.
An address overlap yields up to 20 passive candidates across scopes. Neither
names nor addresses merge machines. The catalog reads InternalIP and
ExternalIP directly from recorded node facts, including older snapshots.
New snapshots retain valid reported Hostname, InternalDNS and ExternalDNS
as weak scoped identifiers. No resolver runs. All observations remain in history.
