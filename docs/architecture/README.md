# RogueSpyder Ops Architecture

## Project objective

RogueSpyder Ops is a self-hosted infrastructure discovery,
observability, and operations platform with integrated
AI-assisted infrastructure intelligence.

The platform is designed for homelabs, small businesses,
development environments, and self-managed infrastructure.

## Architectural principles

- Discovery-first infrastructure management.
- No hardcoded infrastructure addresses or hostnames.
- Modular, independently configurable providers.
- Agentless discovery wherever technically feasible.
- Kubernetes-optional operation.
- Read-only infrastructure access by default.
- Least-privilege credentials and permissions.
- Graceful degradation when integrations fail.
- Evidence-based AI-assisted infrastructure analysis.
- Reproducible development and deployment environments.

## Application layers

### Presentation

React and TypeScript provide the operations dashboard,
asset inventory, discovery controls, observability views,
infrastructure topology, and integrated AI assistant.

### API

FastAPI provides versioned REST endpoints, request validation,
provider-independent contracts, and application health reporting.

### Discovery

Independent infrastructure providers identify assets,
normalize observations, and report discovery results.

A discovery orchestrator manages provider execution,
scheduling, availability, and failure isolation.

### Persistence

The persistence layer maintains asset identities,
observations, relationships, historical state, discovery
execution history, and operational metadata.

See [SQLite storage and transactions](persistence.md).

### Observability

Observability integrations collect infrastructure metrics,
events, alerts, availability, and performance information.

Existing monitoring systems should be reused where possible.

### Intelligence

The AI assistant uses interchangeable model providers and
controlled infrastructure query tools to analyze operational
data, historical observations, and infrastructure relationships.

The platform remains operational without an AI provider.

## Deployment models

- Native Linux.
- Standalone Docker containers.
- Docker Compose.
- Kubernetes using Helm.

Kubernetes is an integration target and deployment option,
not a mandatory application dependency.

## Architecture documentation

- [Infrastructure discovery](discovery.md)
- [Inventory and discovery REST API](api.md)
- [AI infrastructure intelligence](intelligence.md)
- [Security architecture](security.md)

## Implementation status

This document describes the target architecture.
Not all architectural capabilities are currently implemented.

See the [integrated dashboard](frontend.md) for browser operations.
