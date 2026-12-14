# Inventory and discovery API

The application serves OpenAPI at /openapi.json and interactive schemas
at /docs. All paths below use /api/v1. GET /health and GET / remain public
(the latter is outside the prefix). New routes require an Authorization
header with Bearer followed by a space and the external OPS_API_TOKEN.
Unset or blank disables them. Generate a high-entropy secret and keep
it server-side. This shared development credential grants all operations.

Keep the service local. For production require TLS, authentication,
per-user authorization, auditing, request size and rate limits. The
[local server](frontend.md) adds credentials only after browser checks.
GET /health includes a boolean simulated flag for the dashboard.
Require CSRF protection on browser writes. Never ship a token in frontend code.
CORS still permits GET only. Render untrusted strings as text.
See [storage](persistence.md) and [provider policies](discovery.md).

| Method and path | Response |
| --- | --- |
| GET /inventory/summary | total, by_status, by_type and provider instance counts registered and enabled |
| GET /inventory/assets | Asset array ordered by UUID, filters view, identity, asset_type, status, search and ids |
| GET /inventory/assets/{id} | UUID, name, type, status, first/last seen, manufacturer, model and OS |
| POST /inventory/assets/{id}/display-name | Set or clear a display name with the current revision |
| GET /inventory/assets/{id}/identifiers | Type, value and nullable scope in evidence order |
| GET /inventory/assets/{id}/observations | Newest first, observation ID, source IDs, run and asset IDs, timestamp, confidence, status and identifiers |
| GET /discovery/providers | Registered instances sorted by provider and instance ID |
| GET /discovery/providers/{provider_id}/{instance} | IDs, name, nullable description, version, capabilities, modes, agentless and enabled flags |
| GET /discovery/providers/{provider_id}/{instance}/health | Status, nullable checked_at and latency_ms |
| POST /discovery/runs | Accept the two IDs below, no query or scope overrides |
| GET /discovery/runs | Terminal summaries newest start first, optional provider_id filter |
| GET /discovery/runs/{run}/status | Run UUID and job or terminal status |
| GET /discovery/runs/{run} | Summary plus observation_ids and errors (code, occurred_at and retryable) |
| POST /discovery/runs/{run}/cancel | Empty request, 202 with run UUID and cancelling if accepted |

Provider descriptions are limited to reviewed built-in copy. Health omits
messages and exceptions, and drops latency outside 0–3600000 ms. Run
summaries, details and observations include nullable provider_name from
the current registry. Original provenance remains authoritative.

GET /inventory/assets accepts sort (id, name, type, status, health, last_seen) and direction
(asc or desc). Defaults are id and asc. Ties use ascending UUID. Name
order uses natural, case-insensitive comparison. Add include_health=true for snapshot health on paged items. Opt into paged=true for items and filtered
total from one transaction. List responses otherwise remain arrays. Use limit (1–100, default 50) and offset
(0–1000000, default 0). Stop on a short page. Result detail applies the
same page independently to both arrays, with observation_count and
error_count totals. Concurrent updates can shift offsets. Search accepts up to 128 characters. The [catalog](persistence.md#operator-inventory)
matches case-folded substrings in display and discovered names, aliases,
network identifiers and scopes, manufacturer, MAC assignee, model, resource
kind, namespace, container names, ingress hosts and provider identifiers.
Asset UUID fragments require at least four characters. Full IPs normalize
before matching. MACs support colon, hyphen and unseparated forms.

The API defaults to `view=all`. The dashboard sends `view=infrastructure`
unless searching, selecting a type or using All Assets. Filter by `identity`
(verified, provisional or ambiguous) in either view. Overview counts link to
verified rows. Repeated `ids`
parameters select up to 100 UUIDs. Filtering and display-name ordering
precede pagination. Summary totals still count reconciled assets only.
Rows keep `name` and add `display_name`, `discovered_name`, nullable `alias`,
`editable`, `revision`, `identity`, `network_key`, `local_host`, representative
addresses, address count, MAC and optional vendor hint. Kubernetes-derived
identifiers have explicit reporting scopes. Original observations retain
their actual assignment, including null for unresolved sightings.

POST a JSON object such as `{"alias":"Lab printer","revision":0}` using
the asset's current revision. Send null for alias to clear it. A successful
200 response returns the trimmed name or null and the next revision.
Names must be printable and nonblank, up to 80 characters. The bearer and
same-origin proxy protections apply. Extra fields and query overrides fail
with 422. A stale revision or disputed or address-only identity returns
409. Refresh before editing again. A retired key returns 404.

Use URL-safe provider IDs up to 128 characters.

For example, GET /inventory/assets?search=fictional&limit=10 returns
an empty array when unmatched. POST /discovery/runs with JSON

    {"provider_id":"simulated","provider_instance_id":"demo"}

returns 202 for a registered, enabled instance

    {"discovery_run_id":"00000000-0000-4000-8000-000000000001","status":"requested"}

Poll status with backoff through requested, running and saving. Fetch
detail on success, partial, failed, cancelled or skipped. Refresh inventory
after success or partial. A provider outage can return a failed run with
an unavailable error. storage_failed means no durable result is available.
In-flight state and cancellation are process-local.

Errors use a detail string, for example HTTP 409 with
`{"detail":"Instance busy"}`. Handle 401 missing/invalid bearer, 403 disabled,
404 unknown resource, 409 busy/pending/too late, 422 invalid input,
500 internal failure and 503 unavailable storage. Never parse diagnostics
for control flow.

### Optional endpoint health

Set `OPS_MONITORING_ENABLED=true` and `OPS_ENDPOINTS_FILE` to a private
JSON object outside Git mapping up to 32 short aliases to individual
canonical HTTP(S) health URLs. Use lowercase alias letters, digits,
underscore and hyphen starting with a letter. Use trusted operator-managed
hosts, DNS and simple paths. Omit credentials, secrets, query strings,
fragments, templates and ranges. Restart after changes. Demo ignores it.

Use authenticated GET /monitoring/endpoints for aliases and latest samples
(null before first check). Send an empty authenticated POST to
/monitoring/endpoints/{alias}/check directly on the backend. Checks are
manual only, independent of discovery, with one outstanding per alias and
four total. HEAD (or explicitly configured health GET) has a five-second deadline, verified TLS, no redirects,
no retries and zero body consumption. Reject headers over 16 KiB after
transport parsing. By default 2xx counts as available. Null status includes
timeouts and transport failures. See [application evidence](../phase-09.md) for overrides and retention.

### Passive device reads

GET /network/devices returns discovered and filtered total counts plus
items. Use search (128 characters), identity, sort (last_seen, first_seen,
scope, identity, hostname, ip, vendor or status), direction (asc or desc), limit (1–100) and offset.
Use `device_key` for an exact link from Assets.
Each row previews up to 16 addresses and eight names. The first address of
each family precedes the rest. `inventory_id` links to Assets even when
the verified `asset_id` is null. Use GET /network/devices/{key}/addresses,
/network/devices/{key}/observations and /network/devices/{key}/names
for paged evidence. Observation previews include up to 64 addresses.
Inventory summary adds discovered separately from verified total.
All device reads use the same bearer boundary as inventory.

### Logical topology

Authenticated GET /network/topology accepts limit, offset, search and kind
(interface, local address, local link, subnet, neighbor, route, membership
or non-device). Counts and latest time cover the whole inventory. total
counts matching relationships. Each item carries interface scope and latest
support with provider instance, timestamp, confidence, observation and run.
A route's via is a gateway and table identifies the routing table. Missing
interface attribution is unknown. Membership via a prefix is inferred from
two inputs which may differ in age. Other records describe observations.
GET /network/devices/{key} returns the associated Network row if present.
Endpoint aliases and latest process-local samples remain separate since
configuration supplies no verified inventory mapping. Reads never run checks.

Device-linked items expose the same identity status as Network. Route
support includes route_type and metric where recorded. A blackhole route
describes a discard rule. Repeated relationships retain the newest support
in this view. Original snapshots remain in storage.

### Kubernetes

Authenticated GET /api/v1/inventory/clusters lists configured and previously
observed instances by ID. Use limit (1–100) and offset (0–1000000).
Null observation fields mean no snapshot. Connectivity describes that snapshot.
Failed attempts appear in discovery runs and leave previous inventory intact.

Authenticated GET /api/v1/inventory/nodes returns items and total. Use the
same pagination bounds, instance, readiness (ready, not_ready, unknown),
search (128 characters), sort (name, cluster, readiness, health, role, cpu, memory, ephemeral-storage, gpu, pods, observed_at) and
direction (asc or desc). Capacity and allocatable values are decimal strings
in cores, bytes or advertised resource units. Membership and machine matches
can be null. Cluster ready and node counts cover the same snapshot. Inspect
nodes_complete before treating counts as exhaustive. Node candidate links
identify possible passive address overlaps with scope and inventory key.
Pods carry resolved controller ancestors, namespace and claim links, and
per-container requests and limits when recorded.

GET /api/v1/inventory/resources accepts the same pagination, search and direction,
plus instance, namespace, kind, view (all, workloads, controllers, pods, storage or applications) and sort
(name, kind, namespace, health, cluster, observed_at, assessment, desired, current, ready, available, restarts, age, service_type, endpoint_readiness, storage_class, requested_bytes or capacity_bytes). The original health
field describes lifecycle. Nodes and resources accept asset_id and assessment
status. Counts cover matches before status filtering and pagination. Cluster,
node, resource and container assessments include status and reason. See
[interpretation and limitations](../kubernetes.md#snapshot-health).

The asset detail kubernetes flag identifies the latest observation's provider.
Use asset_id on clusters, nodes or resources to check snapshot membership.
The optional kubernetes field on inventory/summary counts latest observed
clusters, nodes, workload-view objects (including storage and namespaces)
and application-view objects. It excludes configured instances awaiting
discovery. Container slots are assessed within pods, never counted twice.

GET /discovery/runs keeps its array default. Use paged=true for items and
total, search for provider or outcome, and sort by provider, status,
started_at, completed_at, duration, observation_count or error_count.
All inventory sorts precede pagination. Missing values follow present
values in either direction. IP order uses the lowest address, IPv4 first
in ascending order. GPU sums advertised /gpu keys. Restarts require
counts for every container. Endpoint readiness orders slices by known
ready count divided by total endpoints. Health on assets comes only from
matching snapshot IDs. Historical or unrelated records have no assessment.

### Optional telemetry

See [Phase 08](../phase-08.md) for the authenticated telemetry GET routes,
query catalog, freshness rules and source configuration. No discovery or
monitoring operation is triggered by telemetry reads.

### Intelligence

All routes require the operations bearer token and return JSON with
`Cache-Control: no-store`. Successful responses use HTTP 200 unless specified.

| Route under /api/v1 | Response |
| --- | --- |
| GET /intelligence/status | Provider, model, availability, deterministic capability and maximum question length. No provider probe. |
| GET /intelligence/configuration | Current selection, effective provider, source, allowed origins, deployment policy, credential presence and process-local connectivity. |
| POST /intelligence/configuration | Atomically replace the runtime selection with `{"provider":"ollama","enabled":true,"model":"model:tag","endpoint":"<authorized origin>"}`. OpenAI uses a null endpoint. Deterministic uses false enablement, an empty model and null endpoint. |
| DELETE /intelligence/configuration | Delete the override and return deployment defaults. |
| POST /intelligence/configuration/test | Empty body. Test the saved, enabled and locally configured provider using metadata. |
| POST /intelligence/configuration/models | Explicitly list installed Ollama model IDs from `{"endpoint":"<authorized origin>"}`. Up to 128 valid IDs are returned. |
| GET /intelligence/health | Collection time, status, summary, partial flag, gaps, total and omitted signal counts, evidence and findings. No inference. |
| POST /intelligence/ask | Submit `{"question":"What evidence supports each identified concern?"}`. Returns a request UUID, intent, assessment, provider status, nullable interpretation, context_omitted, fallback and fallback_reason. |
| GET /intelligence/conversations | List conversation IDs, titles and timestamps. |
| POST /intelligence/conversations | Create with `{"title":"New conversation"}` (201). |
| GET /intelligence/conversations/{id} | Read bounded stored messages and recent action history. |
| PATCH /intelligence/conversations/{id} | Rename with a title body. |
| DELETE /intelligence/conversations/{id} | Delete the conversation and its messages. Pending proposals are cancelled and action audit is retained. Approved or running actions block removal. |
| POST /intelligence/conversations/{id}/messages | Submit `{"question":"…","turn_id":"<UUID>"}` and append a user and assistant pair. The optional UUID supports cancellation and retries while the turn is retained. A simultaneous turn in the same conversation returns 409. |
| POST /intelligence/conversations/{id}/messages/{turn_id}/cancel | Cancel pending inference (202). A completed or committing turn returns 409. |
| GET /intelligence/conversations/{id}/actions | Read recent sanitized action records. |
| POST /intelligence/conversations/{id}/actions/{action_id} | Submit only `{"decision":"approve"}` or `{"decision":"reject"}` (202). A stale or replayed decision returns 409. |

Missing or invalid credentials yield 401, disabled operations yield 403 and
invalid questions or extra body fields yield 422. The trimmed question must
be nonempty and within the configured limit. Provider availability is
`disabled`, `unverified` before first use, or `available` / `unavailable`
based on configuration and the last attempt in this process. For `/intelligence/ask`, fallback reasons are `configuration`, `evidence` or `provider`.
Deterministic-only mode returns no interpretation and no fallback.
When a provider is configured and enabled, `context_omitted` includes assessment
truncation, topic filtering and the model byte budget. Otherwise it is zero.
Provider settings require the same operations bearer. Writes and probes
return 403 in demo. Invalid or unauthorized settings return 422. A busy
probe or unavailable saved configuration returns 409. Probe results use
`reachable`, `failed` or `model_missing` and omit upstream response text.
The configuration read includes `untested` until a saved-provider check
finishes. See [provider configuration](intelligence.md#provider-configuration)
and [evidence and interpretation](intelligence.md).

### Integration management

Authenticated `GET /integrations` summarizes registered discovery providers,
configured telemetry sources, manual application checks and supported network
management adapters. It reports source, enablement, sanitized state, applicable
scope and persisted discovery run history. Endpoints and credential references
are omitted. Configuration remains deployment managed.

`POST /integrations/check` accepts `{"id":"discovery:kubernetes:cluster-a"}`
or the corresponding `telemetry:`, `application:` or `network:` identifier.
It runs one bounded health/status/manual refresh through the existing service.
Unsupported pfSense and Omada adapters return 409. Demo checks are unavailable.
`POST /discovery/runs/batch` with `{"selection":"all_eligible"}` requests
all enabled passive/API providers as one preflighted batch. It returns 409 if
any eligible target is already busy. Active discovery remains available only
through its existing explicit per-provider request and authorized scope.

Assistant A1 actions can propose alias updates, eligible discovery, or checks
against explicitly configured application and supported network integrations.
Every write-like UI action requires the existing durable operator confirmation.
No integration settings or credentials can be changed through these routes.

Dialogue replies include provider and model attribution or a deterministic
fallback status. Structured evidence entries contain record and run IDs,
labels, provenance, freshness, facts and an optional application detail path.
Action status and timestamps are available immediately after decision and can
be polled separately from message inference. See the
[dialogue and action contracts](intelligence.md#dialogue-and-evidence).
