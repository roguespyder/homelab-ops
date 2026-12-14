# Application flows

This guide connects browser pages to the HTTP API and the services that supply
what they show. Routes are client-side React routes served by the frontend
container; the same-origin server forwards `/api/` requests to FastAPI. Query
state is supplied through URL parameters or component state. Most read panels
use React Query through `frontend/src/lib/api/operations.ts`: query keys include
the API path, requests pass React Query's abort signal, retries are disabled,
and data is immediately stale (`staleTime: 0`). Pages generally disable
focus/reconnect refetch and provide explicit refresh. Mutations update or
invalidate related keys after success.

## Browser and service boundary

```mermaid
sequenceDiagram
  actor Operator
  participant Page as React route/component
  participant Query as React Query/API client
  participant Proxy as Same-origin frontend server
  participant API as FastAPI endpoint
  participant Service as Domain/service layer
  participant Store as SQLite repositories
  participant Provider as Optional integration
  Operator->>Page: Open route, filter, refresh or submit
  Page->>Query: Read query key / send mutation
  Query->>Proxy: HTTP request to /api/v1/...
  Proxy->>API: Forward with server-held bearer token
  API->>Service: Validate and invoke service
  Service->>Store: Read or write durable evidence
  Service->>Provider: Bounded optional read when requested
  Provider-->>Service: Evidence or isolated failure
  Service-->>API: Typed result
  API-->>Query: JSON response or HTTP error
  Query-->>Page: Data, loading or error state
  Page-->>Operator: Evidence with source and freshness
```

Infrastructure integrations are optional. Discovery is not dependent on AI,
telemetry, Kubernetes, or network management. Browser write actions require an
authenticated API request; Assistant proposals additionally require explicit
operator confirmation before execution.

## Route map

| Route | Page and client data | Backend path/service | What the operator sees |
| --- | --- | --- | --- |
| `/` | `DashboardPage` → `Panel` | `GET /inventory/summary`, inventory and telemetry summary reads | Counts, recent discovery and snapshot health; each panel has independent loading/error state. |
| `/assets` | `Inventory` and `InventoryList`; URL filters and paging | `GET /inventory/assets`; `app.api.v1.operations` reads the catalog | Historical assets and identity state. Refresh re-reads; filters are encoded in the URL. |
| `/assets/:id` | `AssetDetails`, observations and rename controls | Asset, identifier, observation and display-name endpoints | Identity evidence and history. Rename submits current revision; 409 means refresh and review. |
| `/discovery` | `Discovery` | Provider list and `POST /discovery/runs`; `DiscoveryService` and selected provider | Explicitly requested provider run, progress, then run evidence or error. |
| `/history` | `History` | `GET /discovery/runs` | Durable terminal run summaries, newest first. |
| `/history/:id` | `RunPage` | Run detail/status endpoints and repository | Run result, observations and sanitized errors. |
| `/network` | `NetworkPage` | `/network/devices` and paged address/name/observation reads | Passive device evidence and provenance; links to assets only when identity supports it. |
| `/topology` | `TopologyPage` | `/network/topology`; cached inventory projection | Scoped logical relationships derived from recorded observations. |
| `/compute` | `Compute` | Compute inventory and Kubernetes snapshot endpoints | Cluster and node facts, health and capacity when Kubernetes is configured. |
| `/workloads` | `Workloads` in `Resources.tsx` | Workload/resource reads from operations API | Latest Kubernetes workload snapshot; restart history and current readiness are distinct. |
| `/applications` | `Applications` in `Resources.tsx` | Application inventory and dependency reads | Configured application evidence and relationships. |
| `/metrics` | `Metrics` | `/telemetry/*`; telemetry client and metrics catalog | Measurements, history, coverage and unavailable states. |
| `/alerts` | `Alerts` | Alertmanager endpoint via telemetry client | Alert state when configured; provider errors remain separate from empty results. |
| `/assistant` | `AssistantPage`, `Conversations`, `Evidence` | `/intelligence/*`; conversation, retrieval and provider services | Deterministic evidence summary always when authorized; optional model response with citations. |
| `/settings` | `ProviderSettings` | `/intelligence/configuration`, `/test`, `/models`, `/integrations` | Provider policy, runtime selection and integration status. Demo/deployment policy can make fields read-only. |
| `/events` | `Events` | `/discovery/runs` | Displays persisted discovery run outcomes, explicitly scoped as discovery activity rather than a global event or audit feed. |
| `/integrations` | `Integrations` | `/integrations`, `/integrations/check` | Displays redacted configured status and permits explicit checks through the same-origin proxy allowlist. |

## Discovery and inventory

The operator selects an enabled registered provider on `/discovery`. The API
validates the provider and scope, then `DiscoveryService` creates a run and the
orchestrator executes it with cancellation and concurrency limits. Providers
return normalized observations carrying source IDs, timestamps, confidence and
identifiers. Reconciliation links only sufficiently strong identity evidence;
weaker or conflicting evidence remains provisional or ambiguous. The service
persists observations and run outcomes before the UI refreshes inventory.
Provider failures are recorded per run, so one optional provider does not
invalidate evidence from another. See [discovery contracts](discovery.md).

## Inventory rename

`Inventory` reads the catalog-built view. The Operations API and Assistant's
`rename_asset_alias` action both call
`backend/app/inventory/display_names.py:save_display_name` within their owning
repository transaction. `None` means the asset is absent; `False` means the
identity is not editable or the submitted revision is stale; `DisplayName`
means the alias was saved and the revision advanced. The API returns 409 on
conflict. Refresh the detail view and make a new decision rather than retrying
a stale write. See [persistence](persistence.md#operator-inventory).

## Telemetry and resource health

Metrics pages request bounded source snapshots. The telemetry client validates
source configuration, query bounds and returned series. Metric catalog
functions convert source-specific series to typed measurements; association
uses scoped identifiers and may remain ambiguous. Missing samples are gaps,
invalid measurements are unavailable, and partial coverage is reported rather
than treated as zero. Kubernetes workload health is a snapshot assessment;
restart count is historical evidence and does not alone make a currently ready
container unhealthy. See [Phase 08](../08-Telemetry-and-Observability.md) and
[Phase 08 remediation history](../08-Telemetry-and-Observability.md#correlation-remediation-history).

## Assistant

The Assistant retrieves a bounded set of dated inventory, telemetry and run
evidence. Privacy filtering occurs before optional provider serialization.
Deterministic findings remain available without a model. Model output is
validated and treated as untrusted; authorization and action policy come from
application code. Read-only suggestions need no execution. Eligible A1 actions
are proposals until a human confirms them; confirmation is checked against the
stored action, current policy, revision and authorization. No I3 infrastructure
mutation is available. See [intelligence](intelligence.md) and
[security boundaries](security.md).

## Settings, Events and known product gap

Settings currently exposes Assistant provider selection and an integration
summary. Runtime provider selection is an override bounded by deployment
policy, credential and origin allowlists. `/events` displays persisted
discovery run outcomes from the existing history API; it is not a durable
general event or audit feed. `/integrations` displays the existing redacted
integration summary and explicit checks through the bounded same-origin proxy.
Broader #138 requirements still need acceptance before issue closure.

## Troubleshooting entry points

Start with [the operator guide](../operator-guide.md) and
[troubleshooting](../troubleshooting.md). For API status and response behavior,
see [API contracts](api.md). For request source and frontend error handling,
inspect `frontend/src/lib/api/client.ts`, `frontend/src/lib/api/operations.ts`
and the route component named above. Backend route registration is in
`backend/app/api/v1/router.py`; process wiring is in `backend/app/main.py`.
