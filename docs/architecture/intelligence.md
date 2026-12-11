# AI Infrastructure Intelligence Architecture

## Objectives

The AI assistant is a first-class platform capability,
not an isolated chatbot.

The assistant should analyze infrastructure using actual
inventory, metrics, events, logs, topology, and historical
observations.

## Model provider architecture

The intelligence layer must support interchangeable
model providers through a common interface.

Initial planned providers:

- OpenAI.
- Ollama and locally hosted models.

Model provider configuration must support:

- Provider selection.
- Model selection.
- Configurable endpoints.
- Secure credential management.
- Request timeouts.
- Context limits.
- Provider availability reporting.

The application must remain operational without an AI provider.

## Infrastructure query tools

The assistant must retrieve infrastructure information
through explicitly defined application tools.

Planned tool categories:

- Asset inventory queries.
- Asset relationship queries.
- Infrastructure topology queries.
- Provider health queries.
- Discovery execution history.
- Infrastructure event retrieval.
- Historical observation retrieval.
- Metrics queries.
- Authorized log retrieval.
- Application availability queries.
- Dependency analysis.

Tool execution must be validated and authorized
independently of model-generated instructions.

## Operational use cases

The assistant should support questions such as:

- Why did this compute node become unavailable?
- Which workloads depend on this database?
- What changed before this service stopped responding?
- Which systems are approaching resource capacity?
- Are there correlated infrastructure failures?
- Which assets have stopped reporting telemetry?
- What infrastructure has recently been discovered?
- Which services are affected by this outage?

## Evidence-based analysis

AI responses must distinguish between:

- Directly observed infrastructure facts.
- Historical evidence.
- Correlated events.
- Probable explanations.
- Unverified hypotheses.
- Recommended investigation steps.

Responses should reference supporting assets, observations,
metrics, events, and timestamps wherever available.

Missing telemetry must be identified explicitly.

Correlation must not automatically be presented as causation.

## Historical context

The intelligence layer should support analysis across
current and historical infrastructure observations.

Historical capabilities should include:

- Asset state transitions.
- Availability changes.
- Infrastructure configuration changes.
- Discovery history.
- Resource utilization trends.
- Event correlation.
- Incident timelines.

Historical analysis depends on available retained data.

## User interface integration

The AI assistant should be accessible throughout the platform.

Planned interfaces include:

- Dedicated AI assistant workspace.
- Persistent header-level AI assistant access.
- Context-aware asset investigation.
- Context-aware event investigation.
- Optional assistant side panel.
- Conversation history.
- References to supporting infrastructure evidence.

## Privacy and security

Infrastructure metadata must be treated as potentially sensitive.

External inference providers should receive only the information
necessary to perform the requested analysis.

Credentials, secrets, and authentication tokens must never
be included in model requests.

Local inference must remain available for deployments that
require infrastructure information to remain on-premises.

Infrastructure observations and logs must be treated as
untrusted data rather than executable model instructions.

## Operational permissions

Initial AI capabilities are strictly read-only.

The model must not receive unrestricted access to:

- Shell execution.
- Database administration.
- Kubernetes administration.
- Network device administration.
- Filesystem modification.
- Infrastructure credentials.

Future infrastructure modification capabilities must require:

- Explicit operator authorization.
- Validated action contracts.
- Scoped permissions.
- Action previews.
- Audit logging.
- Appropriate rollback procedures.

## Failure handling

AI provider failures must not interrupt infrastructure
discovery, monitoring, or dashboard functionality.

The assistant must report unavailable providers,
missing telemetry, tool failures, and incomplete evidence.

## Implementation status

This document describes the target intelligence architecture.

Model provider integrations, controlled infrastructure tools,
historical analysis, and conversation persistence will be
implemented in subsequent development milestones.
