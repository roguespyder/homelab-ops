<div align="center">
  
<img src="https://raw.githubusercontent.com/roguespyder/roguespyder/main/assets/roguespyder-logo.png" width="160" alt="RogueSpyder Technology &amp; Engineering">

# RogueSpyder Ops

**Discover. Observe. Understand. Operate.**

![Status](https://img.shields.io/badge/Status-Active%20Development-a78bfa?style=flat-square) ![Python](https://img.shields.io/badge/Python-FastAPI-0891b2?style=flat-square) ![Frontend](https://img.shields.io/badge/Frontend-React-a78bfa?style=flat-square) ![Deployment](https://img.shields.io/badge/Deployment-Kubernetes-0891b2?style=flat-square) ![AI](https://img.shields.io/badge/AI-Optional-a78bfa?style=flat-square)

[Website](https://roguespyder.com) · [Engineering profile](https://github.com/roguespyder)

</div>

---

RogueSpyder Ops is a self-hosted infrastructure intelligence and observability
platform. It brings provider evidence, asset identity, workload state,
measurements and operational history into one explainable view, with optional
AI assistance for evidence-grounded questions. It is designed for platform
engineers, infrastructure administrators, DevOps teams, homelab operators and
analysts who need to understand what was observed, when, and by which source.

[![Backend validation](https://github.com/roguespyder/homelab-ops/actions/workflows/backend-validation.yml/badge.svg)](https://github.com/roguespyder/homelab-ops/actions/workflows/backend-validation.yml)
[![Frontend validation](https://github.com/roguespyder/homelab-ops/actions/workflows/frontend-validation.yml/badge.svg)](https://github.com/roguespyder/homelab-ops/actions/workflows/frontend-validation.yml)
[![Containers](https://github.com/roguespyder/homelab-ops/actions/workflows/containers.yml/badge.svg)](https://github.com/roguespyder/homelab-ops/actions/workflows/containers.yml)

> **Evaluation status:** local and synthetic validation are available. Live
> compatibility, provider acceptance and production readiness are not claimed.
> Keep deployments private and follow the authorization rules below.

## Capabilities

- Discover infrastructure through modular providers, favoring passive,
  agentless evidence.
- Reconcile observations into inventory while preserving source, scope,
  timestamp and uncertainty.
- Review Kubernetes resources, workload health and historical restarts when
  Kubernetes is configured.
- View Prometheus measurements, alerts and application health evidence when
  monitoring integrations are configured.
- Ask evidence-grounded questions with deterministic assessment always
  available and optional Ollama or OpenAI inference.
- Propose limited application actions that require explicit confirmation.

Kubernetes, telemetry, network management and AI are optional. Detection of a
connected network does not authorize scanning it. Active discovery requires an
explicitly approved target scope. Infrastructure access should be read-only
and least privilege. The Assistant cannot mutate infrastructure.

## Architecture & evidence flow

```mermaid
flowchart LR
  Operator --> UI[React dashboard]
  UI --> Proxy[Same-origin frontend server]
  Proxy --> API[FastAPI API]
  API --> Services[Discovery, inventory, telemetry and Assistant services]
  Services --> Providers[Optional passive and read-only providers]
  Providers -->|timestamped observations| Services
  Services --> Identity[Conservative identity reconciliation]
  Services --> Store[(SQLite)]
  Services --> Evidence[Evidence retrieval and privacy filtering]
  Evidence -->|opt-in bounded request| AI[Optional Ollama or OpenAI]
  AI --> Validate[Response validation]
  Validate --> UI
```

The flow shows application responsibilities, not historical phase order. Read
[the architecture](docs/architecture/README.md) and
[page-to-service traceability](docs/architecture/application-flows.md) for
verified details.

## Technology stack

- **Backend:** Python, FastAPI, Pydantic and SQLite.
- **Frontend:** React, TypeScript, Vite and React Query.
- **Packaging:** Docker Compose and a Helm chart with a Fleet evaluation
  example.
- **Validation:** Ruff and pytest, ESLint/TypeScript/Playwright, simulated
  full-stack acceptance, chart rendering and supply-chain workflows.

## Quick start — local evaluation

For local development, prepare the documented Python and Node environments,
then start the backend and frontend in separate terminals:

```sh
./scripts/setup/bootstrap.sh
./run_backend.sh
./run_frontend.sh
```

Open the local address printed by the frontend launcher. The default registry
is empty. Use the deterministic synthetic provider for a safe walkthrough; it
creates synthetic observations and does not verify live infrastructure. See
[installation](docs/installation.md), [development](docs/development.md) and
the [simulated walkthrough](docs/05-Discovery-and-Inventory-Foundation.md) for exact prerequisites and
steps.

## Configuration and deployment

Application settings use `OPS_` variables. Defaults keep optional integrations
and inference off. Review [configuration](docs/configuration.md) before
supplying endpoints, credentials or provider access. Never put secrets in
frontend variables, Git, logs or screenshots.

- **Compose:** [container guide](docs/containers.md) and
  [installation](docs/installation.md).
- **Kubernetes discovery:** [Kubernetes](docs/kubernetes.md) and
  [access provisioning](docs/kubernetes-access.md).
- **Helm:** [chart and values](docs/helm.md).
- **Rancher Fleet:** reviewed evaluation example in `deploy/fleet/`; see
  [installation](docs/installation.md).

The packaged backend uses SQLite and a single writer. Do not scale the backend
as a multi-writer service. Example deployment files are for controlled
evaluation; they do not imply production approval.

## Security and controlled actions

- **R0:** authorized read-only operations.
- **A1:** explicitly confirmed, non-destructive application operations.
- **A2:** tightly controlled destructive application operations; not exposed
  by the current Assistant.
- **I3:** infrastructure mutation is prohibited.

Observations, logs and model output are untrusted. Authorization is enforced by
the application independently of generated text. AI is optional and receives
only bounded evidence after configured privacy filtering. Review the
[security model](docs/architecture/security.md) and
[intelligence guide](docs/architecture/intelligence.md) before enabling a
provider.

## Validate and contribute

Run the repository's full local gate with `./rs_validate_app.sh`. The script
uses synthetic inputs, stores logs outside the checkout and supports focused
`--backend`, `--frontend`, `--helm` and `--quick` modes. See the
[development guide](docs/development.md#validation) for environment setup and
interpretation. Synthetic tests do not establish live device, UI or AI provider
compatibility.

## Documentation & engineering history

Use the [documentation index](docs/README.md) to find a guide by task, the
[operator guide](docs/operator-guide.md) for routine use, and
[troubleshooting](docs/troubleshooting.md) for safe recovery steps. Product
terms are defined in the [glossary](docs/glossary.md).

Historical implementation records: [01](docs/01-Initialization.md) ·
[02](docs/02-Dashboard-and-Live-API-Status.md) · [03](docs/03-Reusable-Dashboard-Components.md) ·
[04](docs/04-Architecture-and-Development-Foundation.md) · [05](docs/05-Discovery-and-Inventory-Foundation.md) ·
[06](docs/06-Passive-Network-Evidence.md) · [07](docs/07-Kubernetes-Inventory-and-Operations.md) ·
[08](docs/08-Telemetry-and-Observability.md) · [09](docs/09-Application-and-Service-Discovery.md) ·
[10](docs/10-Network-Infrastructure-Evidence.md) · [11](docs/11-Container-Packaging.md) ·
[12](docs/12-CI-and-Supply-Chain-Controls.md) · [13](docs/13-Helm-and-Fleet-Evaluation-Packaging.md) ·
[14](docs/14-Infrastructure-Intelligence-and-Reconciliation.md) ·
[15](docs/15-Conversational-AI-and-Integration-Management.md) ·
[16](docs/16-Application-Hardening.md). Phase 17A records current automated
release-readiness evidence in
[the release readiness guide](docs/17-Release-Readiness-and-Production-Deployment.md).

## Current limitations

Settings covers Assistant provider selection and an integration summary.
Events shows persisted discovery run outcomes; Integrations shows configured
provider status and explicit health checks. A general durable event/audit feed
and broader Phase 16 acceptance remain open; see
[application flows](docs/architecture/application-flows.md) and issue
[#138](https://github.com/roguespyder/homelab-ops/issues/138). pfSense and
Omada adapters remain disabled pending verified product versions, API
contracts, least-privilege permissions and acceptance ([#112](https://github.com/roguespyder/homelab-ops/issues/112)). Live UI acceptance
([#140](https://github.com/roguespyder/homelab-ops/issues/140)), live Assistant
provider acceptance ([#128](https://github.com/roguespyder/homelab-ops/issues/128),
[#137](https://github.com/roguespyder/homelab-ops/issues/137)) and release
readiness ([#129](https://github.com/roguespyder/homelab-ops/issues/129)) remain
separate work. The project does not claim production readiness.

---

<div align="center">

**RogueSpyder Technology & Engineering**

*Design / Build / Validate / Iterate*

[ RogueSpyder ](https://roguespyder.com) · [ GitHub ](https://github.com/roguespyder)

</div>

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE).
