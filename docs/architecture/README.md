# RogueSpyder Ops architecture

RogueSpyder Ops records infrastructure evidence and presents it through a
self-hosted web application. The backend is the system boundary: it owns
provider configuration, reconciliation, authorization, persistence and any
optional outbound requests. The browser never connects directly to
infrastructure providers.

Discovery is the core capability. Kubernetes, monitoring, application checks,
network management and AI are optional integrations. Passive agentless sources
are preferred. Active requests require approved scope and bounded execution;
network presence alone never grants permission.

```mermaid
flowchart LR
  U[Operator] --> B[React dashboard]
  B --> X[Same-origin frontend proxy]
  X --> A[FastAPI API]
  A --> S[Application services]
  S --> D[Discovery orchestration]
  D --> P[Optional discovery providers]
  P -->|Provenanced observations| D
  D --> I[Identity resolution and reconciliation]
  S --> C[Inventory catalog]
  C --> R[Repositories]
  S --> T[Telemetry and health]
  S --> Q[Assistant retrieval]
  Q --> V[Privacy and response validation]
  V --> M[Optional inference provider]
  R --> DB[(SQLite)]
  S -->|bounded read-only request| E[Optional external integrations]
  E --> S
```

The diagram shows current service responsibilities, not a phase sequence.
Detailed browser-to-endpoint paths are in
[application flows](application-flows.md).

## Component responsibilities

| Component | Responsibility | Source |
| --- | --- | --- |
| Frontend | Routes, filters and evidence presentation; uses typed API schemas and explicit refresh/polling | `frontend/src/app/`, `frontend/src/features/`, `frontend/src/lib/api/` |
| Same-origin server | Serves the web application and forwards API requests with server-side authentication | `frontend/server.ts` |
| FastAPI API | Validates requests, authorizes protected routes and maps service results to response models | `backend/app/api/` |
| Discovery | Registers independent providers, applies scope and execution limits, records normalized observations and run outcomes | `backend/app/discovery/` |
| Domain and inventory | Defines assets/evidence and conservatively resolves identity, health and relationships | `backend/app/domain/`, `backend/app/inventory/` |
| Persistence | Stores inventory, runs, observations, conversations and action records in SQLite transactions | `backend/app/persistence/` |
| Telemetry | Makes bounded monitoring queries and maps measurements while preserving gaps and source identity | `backend/app/telemetry/` |
| Assistant | Retrieves evidence, filters privacy-sensitive content, optionally calls a configured provider and validates responses | `backend/app/intelligence/` |

## Canonical guides

- [Application flows](application-flows.md): page, request, service and consumer traceability.
- [API contracts](api.md): authentication, request/response behavior and errors.
- [Discovery](discovery.md): provider contracts, scope, execution and reconciliation.
- [Frontend](frontend.md): routes, component structure and query behavior.
- [Persistence](persistence.md): repositories, transaction ownership and revision behavior.
- [Intelligence](intelligence.md): evidence retrieval, privacy, provider use and action workflow.
- [Security](security.md): trust boundaries, secrets and R0/A1/A2/I3 policy.
- [Glossary](../glossary.md): product-specific terms.
- [Troubleshooting](../troubleshooting.md): safe investigation and verification steps.

## Operating constraints

Infrastructure addresses, credentials and discovery ranges are externally
configured. Use read-only, least-privilege access. Observations, logs and model
responses are untrusted input. Provider failures are isolated, AI is optional,
and deterministic inventory/discovery behavior does not depend on inference.
The Assistant's action authorization is enforced by application code and
cannot be expanded by model output. See [security](security.md).
