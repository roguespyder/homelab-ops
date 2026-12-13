# RogueSpyder Ops

A discovery-first inventory application for trusted local development.
FastAPI coordinates providers, reconciles evidence and stores assets in
SQLite. React displays inventory, provider health, run history and
[passive network topology](docs/phase-06.md).

Start with the [simulated walkthrough](docs/phase-05.md), or follow the
[development guide](docs/development.md) for setup, normal operation and
validation. See the [architecture](docs/architecture/README.md) for contracts.

The default registry is empty. Enable simulation or opt into manual Linux
[interface, route and neighbor snapshots](docs/development.md#orion-passive-acceptance).
Active discovery, Kubernetes, Prometheus, AI and packaged deployments
remain planned. The shared development credential is unsuitable for public use.
