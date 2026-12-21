# Frontend architecture

The browser application uses React Router for pages, React Query for request
state and Zod schemas to reject unexpected API responses. The frontend server
serves built assets and acts as a same-origin proxy. It keeps the Operations
token outside browser bundles and allowlists routes, methods and request shapes.
The browser never calls infrastructure providers directly.

## Routes and consumers

`frontend/src/app/router.tsx` registers dashboard, inventory, discovery,
network, topology, Kubernetes, telemetry, Assistant, Settings, Events and
Integrations pages. Routes are lazy-loaded where configured. Events renders
persisted discovery run outcomes, not a general audit feed. Integrations
renders the existing redacted provider status and bounded explicit checks.
Settings implements Assistant provider selection and an integration summary.
See
[application flows](application-flows.md) for each route's backend endpoint,
service and persistence path.

## Query, cache and refresh behavior

`frontend/src/lib/api/operations.ts:read()` creates a query key from the
operation path, passes React Query's abort signal to the API request, disables
automatic retry and makes data immediately stale (`staleTime: 0`). Most reads
disable focus/reconnect refetch and are refreshed by an explicit control or a
page-specific interval. Query components keep their own loading/error states.
Mutations set or invalidate relevant query keys on success. Discovery and
Assistant conversation flows use bounded polling and stop tracking when the
user leaves or the operation terminates; writes are not automatically retried.

Check the consuming page before assuming a shared cache policy: telemetry,
Assistant, inventory, discovery, and settings have different request bounds and
refresh triggers. Empty successful results, errors and unavailable status are
presented separately where the API contract supplies those distinctions.

## Failure and security boundary

`frontend/src/lib/api/client.ts` adds request headers required by the same-origin
proxy, applies request deadlines and surfaces transport/API errors. Zod schema
failure becomes an invalid API response error; it is not treated as empty data.
`frontend/server.ts` validates route, method, query and body allowlists, origin,
host and packaged authentication before forwarding. It binds local development
to loopback. A loopback deployment is a trusted-user boundary, not multi-user
authentication. Never expose it through port forwarding without a reviewed
production authentication design.

Render provider/model strings as text. Do not convert Assistant text to HTML.
Use full UUIDs for API requests and route identity, not truncated display labels.
See [security](security.md) and [troubleshooting](../troubleshooting.md).

## Console layout

The shared shell owns navigation, header and theme preferences. Feature pages
compose shared panels, evidence tables and detail disclosures. On narrow
screens tables use the documented responsive layout and long evidence remains
wrappable. Deterministic responsive Playwright tests cover supported viewports;
the synthetic full-stack geometry diagnostic remains environment-sensitive.

## Assistant route

`AssistantPage` combines local question state with authenticated status,
conversation and evidence queries. It submits a single bounded question and
presents citations as links to application records. Conversation mutations are
not automatically retried. Provider settings are on `/settings`; changing a
provider does not rewrite attribution on prior turns. See
[intelligence](intelligence.md) and [application flows](application-flows.md).

## Panel preferences

Panels can collapse while retaining their mounted query/form state. Page-level
refresh and panel toggles are independent. Query invalidation after a mutation
is component-specific; consult the feature hook before assuming all panels are
reloaded.

## Theme and density

Theme, density and selected layout preferences are client-side presentation
settings. They do not change backend collection, persisted evidence or API
configuration. Clearing browser storage resets these preferences only.

## Dashboard launchpad

The root route includes a compact infrastructure summary, inventory drill-downs
and recent discovery runs. The launchpad reads and writes installation
bookmarks through the authenticated same-origin dashboard service API. SQLite
stores manual entries and overrides independently of inventory observations.
Browser-local bookmarks from the earlier dashboard can be imported explicitly.

Discovery cards project the latest Kubernetes snapshots. Ingress hosts and
paths, HTTP/HTTPS LoadBalancer ports and NodePort addresses are inferred browser
endpoints. ClusterIP and services without usable browser endpoints remain
non-clickable. The discovery provider does not currently collect Gateway API
resources. Card changes never write to Kubernetes. Optional monitor aliases
display timestamps and existing health samples from explicitly configured
endpoints. Dashboard input cannot configure new backend probes.

### Service card presentation

The launchpad comes first on the Dashboard route. Infrastructure summary
collapse state continues to use the existing persistent panel preference.
Card actions use a native popover with keyboard focus and dismissal support.
Pin and favorite controls remain visible.

Automatic and named icons use bundled Lucide symbols (ISC and MIT license
notices in [the frontend assets](../../frontend/public/licenses/lucide-react.txt)).
They are application-inspired symbols, not vendor logos. Operators can choose
initials or upload a small raster image they have permission to use. Uploads
are converted to a bounded PNG and validated before persistence. The UI draws
the stored raster on a canvas, without remote icon requests or SVG uploads.
