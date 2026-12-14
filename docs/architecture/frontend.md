# Operations dashboard

React Router renders Overview, Assets, Network, Compute, Workloads,
Applications, Topology, Discovery and Run history in the Tailwind shell. [Metrics and Alerts](../phase-08.md) use optional integrations.
Mark future routes Planned and describe unavailable actions. Use local
Lucide icons, semantic colors from themes.css, visible keyboard focus and text
alongside status colors. Respect reduced motion. Reuse Heading, Panel,
MetricCard, Badge, DeviceIcon, Table, Pager and Technical. Give table cells
matching data-column labels for stacked layouts through 900 px. Keep long
evidence wrappable and use React text nodes.

Use display.ts and Time for local calendar dates and times with seconds.
Keep UTC in machine-readable time attributes and technical evidence.
Calendar labels update when rendered. Sort using the original values.
Use asset names and provider names with execution times. Missing or
UUID-only asset names use a short hint. History falls back to the provider
key when metadata is unavailable. Technical details retain copyable full
IDs and scopes. Only full IDs belong in routes, keys and requests.

Overview shows global [API](api.md) counts and up to five recent outcomes.
Assets defaults to infrastructure. All Assets, a type selection or a search
spans the complete catalog, subject to applied filters. Operator names
are edited in Device overview. Successful changes invalidate catalog and
network queries. See [naming rules](../configuration.md#local-inventory).
Primary lists show filtered totals and 10, 25, 50 or 100 rows. Assets
defaults to 25 and other lists to ten. Topology caps relationships at eight.
Evidence lists request five rows plus one lookahead. Concurrent changes
can shift pages. Return to the first page if a refresh empties a later page.

React Query keys reads by path and filters. Zod checks responses. The
fetch client cancels obsolete reads. Most requests time out after five seconds.
Telemetry allows 35 seconds and [Assistant questions](#assistant) allow 70.
Overview and inventory share a read interval (off by default, 15, 30
or 60 seconds). Each panel shows its last successful refresh. Hidden
tabs pause intervals and errors require manual refresh. Only theme, density,
node and topology layouts, interval, row count, panels and sidebar preferences use local storage. API connectivity
retains its separate ten-second check. Provider health remains manual.
Schedules and in-flight timing are unavailable through the API.

Start discovery sends only an enabled provider identity. A 202 opens
the run page. It polls every 1.5 seconds for up to two minutes while
visible, then offers manual refresh. Navigation stops tracking. Cancellation
is cooperative. Terminal results invalidate inventory queries. Check history
before resubmitting after a timeout or conflict. Writes never retry automatically.

## Local trust boundary

Use the [development guide](../development.md). A small Node server serves
only built assets and selected same-origin operations. This keeps Vite
source serving and hot reload outside the bearer boundary. It binds IPv4
loopback, checks Host and Origin, requires a custom request header and
exact Origin on writes, disables framing and provides no CORS grants.
Only the configured loopback API port receives credentials. Redirects,
arbitrary methods, target fields and client headers aren't forwarded.

Every local process and browser user is trusted. Headers prevent browser
cross-site writes but cannot authenticate local clients. Keep both ports
private, never forward them, and use a trusted backend. External deployment
requires TLS, browser authentication, per-user authorization, session and
CSRF controls, audit logs and rate limits. See [security](security.md).

Network presents the [passive projection](persistence.md#network-evidence)
in ten-row pages. Filter by identity or search scoped links, names,
vendors and addresses. Expand a device for dated observation and name
sources. Refresh rereads persisted evidence without initiating collection.
Cached state does not establish
availability. Overview and Assets separate discovery from verification.

Topology uses React SVG and the same paged data for keyboard and table
navigation. Each page draws at most eight relationships grouped by
interface scope. Addresses may repeat across claims and subnet groups.
Select a node or inspect a row to see its supporting records. Solid edges
show observations, dashed edges show prefix membership and unlinked rows
lack a known interface. Drag to pan, zoom with the controls and use Fit to
view to reset. Filter by kind or search across pages. Overview and Network
show inventory-wide counts. Dual-stack candidates count in both families.
The proxy permits topology and device detail GETs only. Application check
results are independent of passive evidence and never start a check.

Compute uses the authenticated cluster and node reads with ten nodes
per page by default. Only explicit Discovery actions contact Kubernetes. Overview counts
verified objects including historical identities. Compute shows the latest
snapshot for each instance. See [operator acceptance](../kubernetes.md).

Overview separates verified asset history from the latest observed Kubernetes
health counts. Follow counts into Compute, Workloads or Applications. Health
filters apply after the other filters and counts span pages. Asset details
show the latest matching snapshot or flag historical identities. Expand a
resource to follow incoming and outgoing logical references, then open
Technical details for identifiers and normalized evidence. These links are
independent of passive topology. See [snapshot rules](../kubernetes.md#snapshot-health).

## Console layout

Use the fluid .ops surface, .bar for wrapping toolbars, .console-grid for
responsive cards and .metadata for detail fields. Use the shared spacing
variables for compact (default), comfortable and expanded density.
Heading sends route context and actions to the persistent header through
RouteSlot. Theme and density persist independently. The entry point applies
RogueSpyder (default), Graphite or Daylight before React mounts.
Keep keyboard focus visible
below the sticky header and provide text for every color indication.

Inventory uses Table with sort fields, useList and Pager. Header buttons
change direction and expose aria-sort. Use the toolbar on small screens.
Desktop filters and column headings stick below the measured header.
Only horizontally overflowing tables use a bounded scroll area. Keep
cached panel content alongside refresh errors and key rows by resource
identity so new observations preserve open evidence.
Filters and sort travel in the query string and sidebar links retain them
in memory. Row counts are local per view. Provider sorting uses registered
instances and manual health results only. Workloads includes dedicated
controller, pod and storage groups. See [API ordering](api.md).

### Panel preferences

[Section](../../frontend/src/features/operations/Section.tsx) uses a native
button with aria-expanded and aria-controls. A fixed route family and panel
title identify preferences across reloads. Avoid using discovered values for
titles or storage keys. Refresh actions stay outside the toggle. A hidden
body keeps its form state and queries mounted. Header controls change all
mounted panels. Per-record disclosures remain independent and closed by
default. The asset history panel also starts closed.

### Compact identity and resource views

Network and Assets preview one address per family plus the remaining count.
Open evidence to page through all addresses and scoped identifiers. A node
tree groups observed pod assignments by namespace and up to two unique
controller links resolved by UID in the same snapshot. Unresolved ownership
stays separate. Container slots retain requests and limits. Capacity columns
give total and allocatable separately. An inconsistent budget gets a warning
and no bar. Only exporter measurements can indicate consumption.
Metrics and Alerts separate missing configuration, inaccessible sources,
partial results and empty successful reads.

## Visual evidence

Use Distribution for counts with linked text legends, Strip for a labelled
part of a known whole, and Readiness for replicas and endpoints. The primary
accent indicates composition or allocatable share. Complete readiness is
green, incomplete readiness amber and uncertain coverage neutral. Omit
bars without a positive denominator or a supported numerator. Show raw
counts even during a replica surge. The reserved Utilization component
accepts measured percentages only, with configurable yellow, orange and
red boundaries at 60, 80 and 90 percent. Telemetry views supply measured percentages.
Requests, limits, claim sizes and provisioned capacity retain their units.
Keep technical fields in disclosures and relationship links next to the
supporting health and configuration evidence.

## AI provider settings

The Settings navigation at `/settings` owns provider selection, model and
enablement controls. It displays the saved selection, effective provider,
source, inference availability and the last explicit connectivity result.
Choose an authorized Ollama origin, request installed models or enter a
model ID manually, then save. Test saved connection checks model metadata.
OpenAI displays only deployment credential status. The Assistant links to
Settings and continues to show stored provider and model attribution for
earlier turns.

## Assistant

The [Assistant](intelligence.md) at `/assistant` reads authenticated provider
status and recorded health. Choose a starter question or type one and submit
once. The proxy accepts only the question field on this route. The backend
classifies the text locally. The model can only suggest a priority for
the selected topic. The browser
allows 70 seconds for an answer and never retries a POST automatically.
Review the dated evidence, severity, recommendations and coverage warnings.
The summary counts displayed signals by severity and freshness. Groups
share recommendations and open to individual findings. Resource names
come from separate authenticated catalog reads of up to 100 IDs each.
Citations open the matching disclosure and focus the supporting record. Resource and run links open existing
detail views for inventory assets and discovery runs. Other resource UUIDs
can represent synthetic series or source identities. Refresh clears the
previous answer and rereads status and health without sending another question.
The conversation panel keeps independent histories in the backend. Each turn
shows provider attribution or fallback, plus expandable recorded evidence
with application-generated links. Action cards show the proposed effect and
target, with explicit confirmation and rejection. The dashboard polls active
outcomes and reports expiry. Cancelling inference or switching conversations
does not change approved operations. Browser credentials and raw provider
replies stay outside browser storage.
