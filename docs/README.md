# Documentation index

Use this index to find the operational guide for the task at hand.

| I need to… | Start here |
| --- | --- |
| Understand the product and try a local evaluation | [Root README](../README.md), [installation](installation.md), [simulated walkthrough](phase-05.md) |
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
17 is reserved for release evidence; no Phase 18 is defined.

- [Phase 01 — Initial application foundation](phase-01.md)
- [Phase 02 — Dashboard and live API status](phase-02.md)
- [Phase 03 — Reusable dashboard components](phase-03.md)
- [Phase 04 — Architecture and development foundation](phase-04.md)
- [Phase 05 — Discovery and inventory foundation](phase-05.md)
- [Phase 06 — Passive local network evidence](phase-06.md)
- [Phase 07 — Kubernetes inventory and dashboard](phase-07.md)
- [Phase 08 — Telemetry and observability](phase-08.md)
- [Phase 08R — Telemetry correlation corrections](phase-08R.md)
- [Phase 09 — Application inventory and health](phase-09.md)
- [Phase 10 — Read-only network management evidence](phase-10.md)
- [Phase 11 — Container packaging](phase-11.md)
- [Phase 12 — CI, supply chain and image release controls](phase-12.md)
- [Phase 13 — Helm and Fleet evaluation packaging](phase-13.md)
- [Phase 14 — Infrastructure intelligence and reconciliation](phase-14.md)
- [Phase 15 — Conversational AI and integration management](phase-15.md)
- [Phase 16 — Application completion and supportability](phase-16.md)
- Phase 17 — final release documentation is created only after release evidence exists.
