# Infrastructure intelligence

The [Assistant](frontend.md) reads recorded observations. It cannot start a
discovery run, contact a monitored endpoint, query Prometheus or change a
resource. The [API](api.md#intelligence) works with inference disabled.
Provider availability has no role in readiness or discovery scheduling.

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

The [dashboard proxy](frontend.md#assistant) checks Host, browser origin and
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

## Inference and privacy

[The service](../../backend/app/intelligence/service.py) checks for the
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
[deployment](../helm.md#assistant) and [Phase 14](../phase-14.md).

## Display names

The dashboard resolves verified inventory and Kubernetes UUIDs through
a separate authenticated catalog query. Names can change after the
assessment. They provide navigation labels only. Neither operator names
nor provisional link rows enter the evidence projection or inference
request. Stale, missing and unknown evidence stays separate from fresh
critical and degraded signals. Counts in the grouped view cover displayed
signals. The overall result still includes coverage and truncation.

## Future work

Richer question interpretation needs a reviewed way to resolve resource
names and time windows locally. Historical correlation depends on retained,
dated evidence. Cross-resource diagnosis needs verified relationships and
a way to distinguish observations, correlations and hypotheses. None of
these capabilities is implied by the current priority selection.
