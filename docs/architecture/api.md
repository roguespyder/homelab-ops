# API architecture

FastAPI exposes a versioned JSON API under `/api/v1`. Health is available
without the Operations bearer boundary; operational routes require the
server-side `OPS_API_TOKEN` through their router dependency. The same-origin
frontend proxy constrains browser requests and adds credentials server-side.
The API validates inputs before calling services and returns typed responses;
HTTP errors are for request/resource state, while discovery and provider
failures are represented in durable run or integration status where possible.

## Route ownership

| Router | Main responsibility | Consumer |
| --- | --- | --- |
| `health.py` | Application health and simulation marker | Frontend health panel and orchestration checks |
| `operations.py` | Inventory, providers, discovery runs, integrations and display-name edits | Dashboard, inventory and discovery pages |
| `network.py` | Passive device evidence, names, addresses and topology | Network and Topology pages |
| `compute.py` | Kubernetes cluster, node and resource snapshot reads | Compute, Workloads and Applications pages |
| `telemetry.py` | Telemetry status, targets, measurements and alerts | Metrics, Alerts and Overview |
| `intelligence.py` | Evidence assessment, conversations, provider settings and confirmed actions | Assistant and Settings |

For complete route-to-component mapping, data flow and refresh behavior see
[application flows](application-flows.md). OpenAPI is exposed at `/openapi.json`
and interactive documentation at `/docs` in the local API process.

## Authorization and errors

Protected route dependencies return 403 when Operations are disabled because
the token is unset/blank, and 401 when the supplied bearer is missing or
incorrect. Other common statuses are 404 unknown resource, 409 stale/conflicting
state, 422 invalid request, 500 unexpected internal failure and 503 unavailable
storage. Do not parse diagnostic strings for control flow. Provider exception
text is sanitized before it reaches API responses.

The shared development token is not per-user authorization. Production needs
TLS, authenticated users, per-user authorization, audit controls, request size
and rate limits, and CSRF protections for writes. Do not put the token in
frontend build variables. See [security](security.md).

## Display-name result semantics

`POST /inventory/assets/{asset_id}/display-name` accepts exactly `alias` and
`revision`. Null clears the override; a printable trimmed alias is limited to
80 characters. The shared helper runs under the `DiscoveryService` store
transaction. It returns `None` for a missing catalog ID, `False` for an
ineligible identity or stale revision, and `DisplayName` after a repository
write. The route maps either conflict result to HTTP 409; success returns the
accepted alias and incremented revision. A 409 requires a fresh read and user
decision. The confirmed Assistant rename path uses the same helper and
transaction contract. See [persistence](persistence.md#display-name-update-outcomes).

## Pagination and consistency

List endpoints cap page sizes and offsets. Where response totals and rows are
computed together, they use one transaction snapshot. Offset pages can shift
when concurrent writes occur; refresh and return to the first page if expected
rows disappear. API response arrays do not imply that all underlying records
were examined by a single external provider request.

## Safe request behavior

Discovery runs and integration checks can make bounded external reads and
persist new evidence. They are not idempotent status reads. Cancellation is
cooperative. The frontend does not automatically retry writes. After a timeout
or lost response, inspect run/action history before requesting again. See
[troubleshooting](../troubleshooting.md) and [API flow map](application-flows.md).

## Optional endpoint health

Endpoint checks are explicit, manually requested bounded reads configured by
trusted operators. They do not run during passive discovery or page refresh.
See [Phase 09](../09-Application-and-Service-Discovery.md) and the
[configuration guide](../configuration.md).

## Logical topology

The network API exposes a read-only projection of scoped interface, route,
neighbor and membership evidence. Returned relationships include supporting
observations and are not proof of an active path or current reachability. See
[Phase 06](../06-Passive-Network-Evidence.md) and
[application flows](application-flows.md).

## Integration management

Settings displays the integration summary. `/integrations` displays the same
redacted status and allows explicit bounded checks. `/events` consumes
persisted discovery run history and does not claim to show general alerts or
audit events. Deployment configuration remains authoritative for credentials,
endpoint and scope.
See [Phase 15](../15-Conversational-AI-and-Integration-Management.md) and
[application flows](application-flows.md).

## Intelligence API

The intelligence router serves deterministic assessments, optional inference,
conversation history, provider configuration and confirmed action state. It
uses the Operations authorization boundary and returns sanitized provider
status. See [intelligence architecture](intelligence.md) and
[application flows](application-flows.md).
