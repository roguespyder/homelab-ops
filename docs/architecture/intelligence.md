# Infrastructure intelligence

The [Assistant](frontend.md#assistant-route) provides deterministic assessments and
optional conversational inference over recorded observations. Infrastructure
access stays read-only. Separately confirmed application actions can update
asset display metadata or request configured read-only discovery. Provider
availability has no role in readiness or discovery scheduling.

The diagram shows the existing assessment contract. Conversations use the
same provider transport with the dialogue contract described below.

```mermaid
flowchart TD
  UI[Assistant] --> Proxy[Same-origin dashboard proxy]
  Proxy --> Auth[Bearer authorization]
  Auth -->|Status| S[Local provider status]
  Auth -->|Health or question| A[Deterministic assessment]
  DB[(Inventory and run history)] --> A
  Cache[Monitor and telemetry samples] --> A
  A --> R[Assessment and cited findings]
  A -->|Eligible question only| C[Topic and bounded evidence]
  C --> P[Ollama or OpenAI]
  P --> V[Check schema and citations]
  P -->|Timeout or transport failure| F[Keep assessment and explain fallback]
  V -->|Supported priority| R
  V -->|Invalid output| F
  F --> R
```

The [dashboard proxy](frontend.md#assistant-route) checks Host, browser origin and
the custom request header. Question submissions require the exact origin.
Packaged evaluation adds single-operator Basic authentication. The
[API router](../../backend/app/api/v1/intelligence.py) independently checks
the operations bearer token on every route. The browser never selects a
provider, supplies a prompt template or receives the backend credentials.

## Evidence and assessment

[Evidence collection](../../backend/app/intelligence/evidence.py) uses the
existing SQLite repositories, Kubernetes snapshot assessments, application
monitor and telemetry cache. The service holds no inventory of its own.

| Source | Evidence and interpretation | Stale after |
| --- | --- | --- |
| Inventory | Latest observation per asset, including offline and degraded status. An asset without an observation is unknown. | 24 hours |
| Kubernetes | Current snapshot health for reconciled clusters, nodes, workloads, services and storage. Historical identities lack current assessments. | 24 hours |
| Discovery | A provider instance has a gap if its latest run failed, was partial, was cancelled or was skipped. A later success clears it. | 24 hours |
| Monitor | Latest application check. Failure is critical. Availability alone cannot establish application health. | 5 minutes |
| Telemetry | Last Prometheus status and instant CPU, memory, filesystem and inode percentages. The upper two configured utilization thresholds mark degraded and critical readings. | 5 minutes |

Inventory evidence preserves observation, asset and available run UUIDs.
Missing observations use a stable ID derived from the asset. Discovery gaps
use the run UUID. Derived readings use UUIDv5 scoped to their source, series
or application generation and sample time. These IDs support correlation
and provide no confidentiality guarantee. A measurement
without an asset match identifies its series. Provisioned volume capacity
does not establish free space. Passive sightings do not establish uptime.

Freshness is evaluated at read time. Future timestamps and absent observations
are unknown. Critical signals take precedence over degraded or stale signals,
then unknown. No signals yields `insufficient`. Gaps prevent an otherwise
healthy result. Findings carry the resource, evidence ID, severity, explanation,
uncertainty and recommended check. Status covers the full collected set.
The response prioritizes workloads for workload questions, then severity,
recency and stable IDs. The evidence limit applies after assessment.
Only displayed signals can have findings. The API checks that each citation
resolves to the stated resource. A workload summary can coexist with a
critical global status caused by a different resource.

Inventory evaluation covers the first 2,000 assets in UUID order and reports
truncation if there are more. Snapshot and run-history reads can scale with retained
history. Inventory and run history are separate transactions. Optional sources
fail independently. Telemetry and endpoint samples are process-local and
disappear on restart. Use the existing Metrics status, compute and filesystem
views to populate the corresponding cache. Refreshing the Assistant only
rereads available data. Range queries and weighted cluster totals never
replace instant node samples. Concurrent group and single-metric reads can
finish out of order, so the later request wins per source and metric.

## Deterministic assessment inference and privacy

For `POST /intelligence/ask`, [the assessment service](../../backend/app/intelligence/service.py) checks for the
substrings `workload`, `evidence` and `attention` in that order, ignoring
case. Everything else selects summary. This keeps operator prose and any
embedded instructions or identifiers out of the prompt. The tradeoff is
loss of detail. Asking about a named workload yesterday still selects the
current workload view. Neither the name nor the time range narrows the query.

[Provider adapters](../../backend/app/intelligence/providers.py)
receive only the intent, partial flag, omission count and a byte-bounded
ordered prefix of evidence IDs, source categories, resource kinds, metric
keys and signals. Workload requests exclude other kinds. No raw question,
timestamps, resource addresses, names, labels, logs, measurements or arbitrary
metadata enter the model context. Repeated identifiers and status patterns
can still reveal sensitive operational information.

The projection drops entire untrusted field trees, including nested headers,
keys, tokens, connection strings and private keys. Secret and SecretList
records are excluded even when nested. OpenAI authentication goes only in
the provider request header. No provider credentials belong in prompts,
model names, endpoint URLs, browser settings or questions.

Inference runs only outside demo mode on an authenticated question with
explicit backend opt-in and eligible evidence. Empty context, or only
healthy signals with partial coverage or omissions, skips the call.
The provider interface accepts a typed context and returns one priority
with references. Ollama uses non-streaming `/api/chat` on the configured
origin with the response schema as `format`. OpenAI uses the fixed HTTPS
`/v1/responses` endpoint with strict structured output and `store=false`.
That flag alone makes no guarantee about external retention.
Both use a request-scoped transport with no redirects, retries or environment
proxy. A deadline covers both
queueing for a process-local slot and inference. It excludes collection
and ranking. The slot limit bounds active calls. Deployments still need
request size and rate limits at the access boundary.
Context and answer limits measure UTF-8 bytes.
The token budget is one quarter of the output byte limit, rounded down.
The uncompressed response envelope can add at most 32 KiB to that limit.
No models are downloaded.

The only accepted interpretation is one predefined operator priority with
one to eight distinct supporting IDs from the supplied context. The service
rejects inconsistent priorities, unsupported references, duplicate JSON keys,
unexpected interpretation fields and incomplete responses. A recommendation
to continue monitoring requires complete, entirely healthy context. The
service never executes output or supplies tools.
These controls reduce prompt-injection risk. They cannot guarantee correct
prioritization or eliminate all injection risks. Review the original evidence.

Timeouts, invalid output and transport errors retain the deterministic
assessment and expose only a coarse failure category. A subsequent question
can retry. See [configuration](../configuration.md#assistant),
[deployment](../helm.md#assistant) and [Phase 14](../14-Infrastructure-Intelligence-and-Reconciliation.md).

## Provider configuration

The authenticated Settings interface manages a non-secret override for
deterministic, Ollama or OpenAI operation. Deployment defaults and policy
come from the backend [environment](../configuration.md#assistant).
Deployment policy constrains runtime enablement, eligible origins and
external inference. A saved override incompatible with current policy
falls back to deterministic and can be replaced or reset. Demo ignores
runtime records. Settings reads and application startup make no provider calls.

Each turn and assessment uses a provider snapshot. A concurrent save
changes future turns while earlier turns keep their original provider,
model, and shared concurrency budget. Confirmed operations have their own
lifecycle. When inference fails, the Assistant still uses recorded evidence.

Operators can explicitly list Ollama `GET /api/tags` models and select
one or enter a valid ID manually. A saved Ollama connectivity check
verifies model presence using the same metadata endpoint. OpenAI checks
the saved model using `GET /v1/models/{model}` with the deployment secret.
Neither check submits inference. The transport rejects redirects and
compression, limits responses to 64 KiB for Ollama and 8 KiB for OpenAI,
and uses a deadline of at most five seconds including slot queueing.
Successful checks establish metadata access. Inference compatibility and
quality depend on the selected model and provider.

## Display names

The dashboard resolves verified inventory and Kubernetes UUIDs through
a separate authenticated catalog query. Names can change after the
assessment. They provide navigation labels only. Neither operator names
nor provisional link rows enter the evidence projection or inference
request. Stale, missing and unknown evidence stays separate from fresh
critical and degraded signals. Counts in the grouped view cover displayed
signals. The overall result still includes coverage and truncation.

## Dialogue and evidence

[The conversation service](../../backend/app/intelligence/conversation.py)
sends a redacted question, a suffix of the same conversation, typed evidence
and source gaps. The adapters share the assessment transport, configuration
checks, deadlines and concurrency slots. Ollama uses JSON chat output.
OpenAI uses JSON output on Responses with `store=false`. Both return a
plain-text answer, reference IDs and optional structured candidates. Invalid
candidates leave usable prose visible. Failed, oversized or unsupported
answers fall back to dated local facts with an actionable status.

[Retrieval](../../backend/app/intelligence/retrieval.py) ranks allowlisted
catalog records and scoped Kubernetes and network projections using terms
from the latest question and recent operator messages. It also reads recent
discovery outcomes, monitored application samples, reviewed instant
Prometheus pressure and GPU samples, and active Alertmanager records. GPU
capacity comes from observed Kubernetes resource fields. GPU measurements
come from the existing telemetry catalog. Capacity, utilization, health and
identity certainty remain separate facts. The model sees reviewed labels,
facts, timestamps and provenance. Browser routes are attached by the
application for resolved inventory and run details.

The adapter accepts citations only when their distinct IDs resolve against
the records in the exact request that produced the answer. Source timestamps
and retained snapshot membership distinguish recent, historical and missing
evidence. The UI labels free-form prose as AI explanation and exposes actual
facts separately. Citation validation verifies record identity. The operator
can inspect those records to evaluate the model's interpretation.

Dialogue keeps 40 messages per conversation. At most six prior turns,
2,000 UTF-8 bytes per message, and the smaller of 4,800 bytes or one third
of the configured input budget reach the provider as history. The aggregate
input and provider output use the existing byte limits. Evidence is further
capped at 36 records or the configured evidence limit, whichever is smaller,
with eight facts per record and eight citations per answer. The shared
provider deadline covers queueing, inference and any read-tool refinement.
Initial local retrieval happens before inference. Sixteen conversations may
have turns in flight per process, with one pending turn per conversation.

## Application tools and confirmation

The [static registry](../../backend/app/intelligence/tools.py) defines the
argument and result contracts, operations bearer scope, classification,
confirmation requirements, timeout and target limits for every tool.
Providers return candidates with `tool` and `arguments` in ordinary JSON.
The service validates the arguments and assigns authorization and policy
from the registry. Two candidates and one automatic R0 tool execution may
occur per turn. One optional refinement can cite its read results.

| Class | Handling |
| --- | --- |
| R0 | Bounded authorized reads of inventory, Kubernetes, alerts, discovery status and evidence. Read tool execution has a four-second deadline and returns up to 12 records. |
| A1 | Authenticated approval of an exact proposal ID. Alias writes time out after five seconds. Discovery completion is tracked for up to five minutes across up to 16 configured providers. |
| A2 | Execution disabled. Phase 16 can add immutable previews with target revisions and explicit confirmation for destructive history or inventory operations. |
| I3 | Live infrastructure mutation prohibited. |

Alias actions require an unambiguous verified asset and preserve reported
names and identity. The proposal displays the old and new names. An alias
revision check and the final audit outcome share the write transaction.
Discovery proposals bind the selected passive or read-only API providers
and their effective policies. Approval revalidates scope, enablement and
busy state. Existing orchestration applies its limits and records actual
run outcomes. Active-mode providers are outside the Assistant tool's
allowlist. The run details show resulting observation records. Simulation
disables inference and A1 tool execution.

Ten proposals can remain pending per conversation, each for ten minutes.
The application authenticates every decision and accepts only an approve
or reject choice. The existing bearer scope identifies the shared
operator context. The model, ordinary conversation text and an approved
proposal's display fields carry no authorization. A serialized transition
from proposed to approved prevents replay. The worker rechecks the bearer
configuration and target immediately before the operation. Up to eight
approved or running actions are admitted across the process.

The audit records decisions, timestamps, typed arguments, outcomes and
bounded result projections. Startup marks approved or running records
as interrupted with a failed outcome. The system never replays them.
Browser cancellation and disconnects cancel inference before history is
committed and release slots. Cancellation after the persistence boundary
can race with a saved turn. For non-streaming providers, remote processing
may continue after local transport closure. Approved actions
have independent lifetimes. Discovery already accepted by the scheduler
may continue after the Assistant deadline, and available run IDs remain
visible in the action history.

## Coverage and extensions

Telemetry and active alerts reflect existing dashboard reads and age out
as evidence. Visit the Metrics and Alerts views to populate these caches.
Historical retrieval samples recent records within retained snapshots. Cold catalog and topology projections still scale
with retained records. Operators should keep credentials out of input;
redaction recognizes common formats and configured operations and OpenAI
secrets, while reviewed fields can still contain internal infrastructure
names. External inference shares those fields with the configured provider.

Provider-native function calling can translate into the same validated
candidate contract. An integration test action can use a typed installed
integration ID and a bounded status result from a reviewed connectivity
service. Implementation belongs to Work Packages C and D. Future GitHub
issue or pull request proposals would need a separate typed tool, an opt-in
integration identity, narrowly scoped authorization and an approved preview.
This package introduces no software-development or GitHub execution tool.
See the [local acceptance instructions](../development.md#phase-15-work-package-b).

## Inference and privacy

Deterministic assessment is local. When inference is explicitly enabled, the
service selects bounded evidence, filters sensitive values and sends the
result to the configured provider under deployment policy. Provider failure,
timeout or invalid output falls back to deterministic assessment; it does not
make the local evidence unavailable. External inference can share operational
data and may incur cost, so review the configured data projection and provider
terms before enabling it. See [configuration](../configuration.md#assistant)
and [security](security.md).

## Future work boundary

Features described in proposals or historical phase planning are not available
unless an implemented route, service and acceptance record verify them. In
particular, this guide does not authorize additional Assistant tools or
infrastructure actions. See the current route inventory in
[application flows](application-flows.md).
