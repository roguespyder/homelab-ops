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
