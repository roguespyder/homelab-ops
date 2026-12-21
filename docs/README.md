# Documentation index

Use this index to find the operational guide for the task at hand.

| I need to… | Start here |
| --- | --- |
| Understand the product and try a local evaluation | [Root README](../README.md), [installation](installation.md), [simulated walkthrough](05-Discovery-and-Inventory-Foundation.md) |
| Start, stop or routinely operate the application | [Operator guide](operator-guide.md) |
| Investigate a symptom or recover safely | [Troubleshooting](troubleshooting.md) |
| Understand which page calls which API and service | [Application flows](architecture/application-flows.md) |
| Understand domain terms and statuses | [Glossary](glossary.md) |
| Review API routes and response semantics | [API architecture](architecture/api.md) |
| Understand discovery providers and reconciliation | [Discovery architecture](architecture/discovery.md) |
| Understand frontend routing and data loading | [Frontend architecture](architecture/frontend.md) |
| Understand storage, revisions and transactions | [Persistence architecture](architecture/persistence.md) |
| Understand Assistant evidence and action boundaries | [Intelligence architecture](architecture/intelligence.md), [security model](architecture/security.md) |
| Configure application settings | [Configuration reference](configuration.md) |
| Configure containers or Compose | [Container operations](containers.md) |
| Configure Kubernetes discovery | [Kubernetes guide](kubernetes.md), [access guide](kubernetes-access.md) |
| Configure Helm or Fleet | [Helm](helm.md), [installation and Fleet](installation.md) |
| Run tests and validation | [Development guide](development.md#validation), [validation scripts](../rs_validate_app.sh) |
| Review release and production readiness | [Phase 17A release readiness](17-Release-Readiness-and-Production-Deployment.md), [private releases](releases.md) |
| Review local inference stabilization | [Phase 17C](17C-Local-AI-Inference-and-Deployment-Stabilization.md) |
| Review file and symbol coverage | [Coverage report](coverage/report.md), [CSV ledger](coverage/ledger.csv), [coverage tooling](../scripts/docs/coverage.py) |
| Understand implementation history | [Phase documents](#development-phases) |

## Architecture and operations

- [Architecture overview](architecture/README.md)
- [Application flows](architecture/application-flows.md)
- [API](architecture/api.md)
- [Discovery](architecture/discovery.md)
- [Frontend](architecture/frontend.md)
- [Persistence](architecture/persistence.md)
- [Intelligence](architecture/intelligence.md)
- [Security](architecture/security.md)
- [Configuration](configuration.md)
- [Troubleshooting](troubleshooting.md)
- [Operator guide](operator-guide.md)
- [Development and validation](development.md)

## Development phases

Phase records describe implementation history, not a runtime sequence. Phase
17 records release evidence. Phase 18 adds the dashboard launchpad.

- [Phase 01 — Initialization](01-Initialization.md): initial project and application foundation.
- [Phase 02 — Dashboard and Live API Status](02-Dashboard-and-Live-API-Status.md): first dashboard and backend availability display.
- [Phase 03 — Reusable Dashboard Components](03-Reusable-Dashboard-Components.md): shared interface components.
- [Phase 04 — Architecture and Development Foundation](04-Architecture-and-Development-Foundation.md): modular architecture and repeatable setup.
- [Phase 05 — Discovery and Inventory Foundation](05-Discovery-and-Inventory-Foundation.md): provider lifecycle, reconciliation, persistence and API.
- [Phase 06 — Passive Network Evidence](06-Passive-Network-Evidence.md): passive local network snapshots and candidate presentation.
- [Phase 07 — Kubernetes Inventory and Operations](07-Kubernetes-Inventory-and-Operations.md): Kubernetes inventory and operator dashboard acceptance.
- [Phase 08 — Telemetry and Observability](08-Telemetry-and-Observability.md): bounded telemetry, dashboards, operator guide and 08R remediation history.
- [Phase 09 — Application and Service Discovery](09-Application-and-Service-Discovery.md): application health and service inventory.
- [Phase 10 — Network Infrastructure Evidence](10-Network-Infrastructure-Evidence.md): read-only management observations and evidence.
- [Phase 11 — Container Packaging](11-Container-Packaging.md): non-root container and Compose packaging.
- [Phase 12 — CI and Supply Chain Controls](12-CI-and-Supply-Chain-Controls.md): image validation, private publishing and provenance checks.
- [Phase 13 — Helm and Fleet Evaluation Packaging](13-Helm-and-Fleet-Evaluation-Packaging.md): single-writer Helm and Fleet evaluation examples.
- [Phase 14 — Infrastructure Intelligence and Reconciliation](14-Infrastructure-Intelligence-and-Reconciliation.md): read-only intelligence and evidence reconciliation.
- [Phase 15 — Conversational AI and Integration Management](15-Conversational-AI-and-Integration-Management.md): persistent assistant conversations and integration workflows.
- [Phase 16 — Application Hardening](16-Application-Hardening.md): verified corrections and documentation housekeeping; comprehensive source documentation and the proposed automated documentation engine are deferred.
- [Phase 17A — Release readiness](17-Release-Readiness-and-Production-Deployment.md): automated release and deployment evidence, with live acceptance requirements retained for Phase 17B.
- [Phase 17C — Local AI inference and deployment stabilization](17C-Local-AI-Inference-and-Deployment-Stabilization.md): bounded local inference, compute evidence retrieval and retained deployment gates; live acceptance remains outstanding.

- [Phase 18 — Dashboard and UX](18-Dashboard-UX.md): persistent service launchpad and accessible dashboard controls.
