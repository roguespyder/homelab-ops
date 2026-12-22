# Discovery architecture

Discovery collects evidence from independently configured providers. A provider
is registered by provider ID and instance ID, checked against deployment policy,
run within an explicit scope and bounded by timeout/concurrency/rate controls.
The result is normalized into observations before identity reconciliation and
persistence. Discovery is usable without Kubernetes, monitoring or AI.

Passive, agentless reads are preferred. Active network work requires explicit
authorization for the exact target scope and must honor exclusions. Merely
seeing a connected network does not authorize a scan. pfSense and Omada are
currently disabled pending verified contracts; see [#112](https://github.com/roguespyder/homelab-ops/issues/112).

## Provider and data flow

```mermaid
sequenceDiagram
  participant Operator
  participant API as Operations API
  participant Service as DiscoveryService
  participant Registry
  participant Provider
  participant Store
  Operator->>API: Request enabled provider instance
  API->>Service: Validate IDs and current policy
  Service->>Registry: Resolve registered instance
  Service->>Provider: Execute bounded DiscoveryContext
  Provider-->>Service: DiscoveryResult and observations
  Service->>Service: Validate provenance and reconcile identities
  Service->>Store: Commit observations and terminal run result
  Store-->>API: Durable summary/detail
  API-->>Operator: Run state, evidence or sanitized failure
```

`backend/app/discovery/` defines provider metadata, execution models, registry,
orchestration and service lifecycle. Built-ins are under
`backend/app/discovery/providers/`. API entry points are in
`backend/app/api/v1/operations.py`; Assistant proposals use
`backend/app/intelligence/tools.py`. Both call the discovery service but the
Assistant route requires a separate proposal and explicit confirmation.

## Contracts and outcomes

- Registry IDs are case-sensitive, stable, nonblank and unique per provider
  instance. Registration never executes a provider. `get` and `remove` raise
  `KeyError` when absent and invalid/duplicate registration raises `ValueError`.
- `DiscoveryScope.allows_active_address()` returns `False` when active
  discovery is disabled or an address falls in an excluded range; otherwise it
  returns `True` only for an explicitly authorized network. Invalid IP text
  raises from the IP parser and is rejected by the caller's validation layer.
- A discovery context carries a run UUID, provider identity, scope, timeout,
  concurrency/rate limits and aware request time. Limits are preconditions for
  provider work, not suggestions.
- Terminal run states are success, partial, failed, cancelled or skipped.
  Success cannot contain errors. Failed requires at least one error. Partial
  requires errors or an identity conflict. Reconciliation counts cover every
  returned observation.
- Provider errors are isolated and sanitized. Failed runs do not erase previous
  observations. Cancellation is cooperative; cancellation during persistence
  may not undo work already running on the store worker.
- The service's in-flight jobs are process-local. Durable terminal records
  survive restart; pending job status does not.

## Identity and provenance

Observations retain provider and instance IDs, time, confidence, identifiers
and run association. Strong identifiers can support a verified match when the
match is unique and consistent. IP addresses and hostnames can be reused and
are not permanent identity by themselves. Weak, conflicting, replayed or
unresolved evidence is preserved as partial/ambiguous rather than silently
merging assets. Review `backend/app/inventory/reconcile.py` and its tests for
current matching precedence. See [glossary](../glossary.md).

## Configuration and troubleshooting

Provider defaults and scope are wired in `backend/app/main.py` and
`backend/app/core/config.py`, with deployment values in `.env.example` and the
Helm chart. Disabled providers make no request. Check configuration, provider
health and the latest run's sanitized error code before retrying. A repeated
run creates a new run and new observations. Use
[troubleshooting](../troubleshooting.md#discovery-fails-or-is-cancelled) and
[application flows](application-flows.md).

## Phase 06 handoff

Phase 06 added passive local interface, route and neighbor observations plus a
network/topology projection. Those reads consume recorded local snapshots;
they do not scan the connected network. Later optional providers use the same
provider contracts and remain independently configured. Phase 20 adds a
separately authorized neighbor-cache capability; see
[Network Discovery](../20-network-discovery.md) for its CIDR boundaries,
sidecar persistence, baseline semantics and routing/container limitations.
