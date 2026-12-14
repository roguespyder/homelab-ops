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
[Kubernetes](docs/kubernetes.md), [telemetry](docs/phase-08.md),
[application](docs/phase-09.md) and [network](docs/phase-10.md)
integrations are optional. See [installation](docs/installation.md)
for local evaluation and the Helm chart. Keep access private.

**Assets** starts with infrastructure, including unverified passive devices.
Search across inventory or select **All Assets** for application objects.
See [local host discovery and operator names](docs/configuration.md#local-inventory).

Open **AI Assistant** for [read-only health findings](docs/architecture/intelligence.md)
with dated evidence and recommendations. No model is required. Review the
[configuration](docs/configuration.md#assistant) before opting into Ollama
or OpenAI. See [Phase 14 acceptance](docs/phase-14.md).
