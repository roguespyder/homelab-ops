# RogueSpyder Ops architecture

The implemented application runs locally with one backend process. Discovery
is agentless and passive by preference. Linux passive providers are opt-in.
No detected network grants permission for active discovery.

```mermaid
flowchart TD
  B[Browser] --> F[React dashboard]
  F --> N[Same-origin Node dashboard proxy]
  N --> A[FastAPI REST API]
  A --> S[Application services]
  S --> D[Discovery service and optional scheduler]
  S --> H[Read-only Assistant]
  H --> R
  H --> M[Recorded monitoring and telemetry]
  H -->|Opt-in topic and selected signals| PAI[Inference provider]
  PAI -->|Structured priority and citations| V[Response validation]
  V --> H
  S --> CATALOG[Asset catalog and operator names]
  CATALOG --> R[Inventory and history repositories]
  CATALOG --> T
  S --> T[Logical topology and passive device projection]
  T --> R
  D --> G[Provider registry]
  D --> O[Discovery orchestrator]
  O --> G
  O --> P[Discovery providers]
  P -->|Normalized observations| O
  O -->|Result| D
  D --> I[Identity resolution]
  I --> C[Asset reconciliation]
  C --> R
  D -->|Run history| R
  R --> Q[(SQLite)]
```

- [Dashboard](frontend.md) and [REST API](api.md)
- [Provider contracts and discovery lifecycle](discovery.md)
- [SQLite and transaction boundaries](persistence.md)
- [Security](security.md) and [Phase 05 acceptance](../phase-05.md)
- [Phase 06 completion and limitations](../phase-06.md)
- [Phase 07 Blocks 3 and 4 validation and operator acceptance](../phase-07.md)

[Kubernetes inventory](../kubernetes.md), [observability](../phase-08.md),
[applications](../phase-09.md) and [management reads](../phase-10.md)
are optional. [Packaged evaluation](../installation.md) preserves the
single-writer design. The [Assistant](intelligence.md) assesses recorded evidence locally. Inference is opt-in.
