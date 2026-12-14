# Security Architecture

## Security objectives

RogueSpyder Ops must protect infrastructure information,
credentials, application access, and operational integrity.

Security must be incorporated into provider interfaces,
discovery execution, API contracts, deployment configuration,
and AI infrastructure intelligence.

## Default security posture

- Read-only infrastructure access by default.
- Least-privilege permissions.
- Explicit authorization for active discovery.
- No mandatory privileged containers.
- No hardcoded credentials.
- No unrestricted remote shell execution.
- No autonomous infrastructure modifications.
- Isolation of provider failures.

## Network discovery security

Network connectivity does not imply authorization
to discover or administer connected infrastructure.

Discovery providers must support:

- Authorized network ranges.
- Network exclusions.
- Configurable execution timeouts.
- Bounded concurrency.
- Configurable rate limits.
- Explicit provider enablement.
- Structured discovery audit records.

Automatically discovered networks must not automatically
become authorized active scanning targets.

## Assistant authorization

Dialogue metadata and model output are untrusted. The provider receives
a selected projection with bounded fields and cannot supply routes,
credentials, execution policy or authorization. The same-origin proxy
checks the HTTP method, path, body schema, browser origin and operations
header. The backend verifies the operations bearer independently. A1
decisions address the stored action UUID and cannot change its arguments.
Read-only application queries use existing bounded services. A2 execution
and I3 operations are disabled. See the
[assistant registry and confirmation lifecycle](intelligence.md#application-tools-and-confirmation).

Provider changes require the authenticated Settings API. Model tools
have no access to these routes. Runtime choices only use deployment-approved
Ollama origins and the fixed OpenAI service. Restrict backend egress and
use trusted DNS for approved hostnames. Selecting an origin grants no
network access beyond deployment policy. Provider requests use direct
transport without redirects or environment proxies. Model discovery and
connectivity checks return bounded, validated IDs or sanitized status.
OpenAI credentials remain in deployment-managed backend secrets and are
sent only in the fixed service's authorization header.

## Credential management

Credentials must remain external to application source code.

Supported configuration mechanisms should include:

- Environment variables.
- Mounted secret files.
- Kubernetes Secrets.
- External secret management integrations.

Credentials must not be exposed through:

- Application logs.
- API responses.
- Frontend configuration.
- Discovery observations.
- AI model requests.
- Source control.
- Container images.

Provider credentials should be independently configurable
and scoped to the minimum required permissions.

## Kubernetes security

Kubernetes deployments must use:

- Dedicated service accounts.
- Explicitly scoped RBAC permissions.
- Read-only Kubernetes API access where possible.
- Non-root containers where technically feasible.
- Minimal Linux capabilities.
- Restricted filesystem access.
- Explicitly configured network permissions.

Cluster-admin permissions must not be required for
standard infrastructure discovery.

Optional host-network discovery components must be
explicitly enabled and independently permissioned.

Privileged containers must not be enabled by default.

## Container security

Container deployments should support:

- Non-root application processes.
- Minimal runtime images.
- Reproducible dependency installation.
- Read-only root filesystems where feasible.
- Explicit persistent storage mounts.
- Container health checks.
- Dependency and image vulnerability scanning.

Access to container runtime sockets must be optional
and treated as a privileged integration.

## Application access

Production deployments must address:

- Authentication.
- Authorization.
- Transport encryption.
- Session security.
- API request validation.
- Request rate limiting.
- Cross-origin access restrictions.
- Operational audit logging.

Authentication and authorization must be enforced
by the backend rather than relying on frontend controls.

The authentication implementation will be selected
during subsequent development milestones.

## AI security

Infrastructure metadata, provider observations, logs,
and external content must be treated as untrusted data.

The AI assistant must not interpret infrastructure
observations as executable instructions.

Infrastructure tools must independently enforce:

- Input validation.
- Authorization.
- Resource access restrictions.
- Execution timeouts.
- Output limits.
- Credential redaction.

Model-generated instructions must not bypass
application security controls.

External inference providers should receive only
the information necessary for the requested analysis.

## Operational modifications

Initial infrastructure integrations are read-only.

Future modification capabilities must require:

- Explicit operator authorization.
- Validated action contracts.
- Scoped execution permissions.
- Action previews.
- Audit records.
- Appropriate rollback procedures.

## Auditability

Security-relevant events should include:

- Authentication attempts.
- Authorization failures.
- Provider configuration changes.
- Discovery execution requests.
- Discovery scope changes.
- AI infrastructure tool execution.
- Approved operational modifications.

Audit records must not contain credentials or secrets.

## Development environment

The local development environment is not a hardened
production deployment.

Development-only configuration must not silently
become production configuration.

Production deployment documentation must clearly
identify required security controls.

## Implementation status

This document establishes target security requirements.

Authentication, authorization, secret management,
audit persistence, and production hardening remain
subject to subsequent implementation milestones.

For the implemented [development boundary](frontend.md), trust only
local users and processes. The server adds a shared bearer token to a
fixed set of operations. Never publish either listener. Simulation uses
the same authorization checks. Production needs independent browser
identity, authorization, CSRF protection, TLS, auditing and secret rotation.

### Inventory display names

The authenticated [display name write](api.md) changes only local operator
metadata. The same-origin proxy accepts a bounded JSON body with a name
and revision. The backend verifies editability and concurrency independently.
Never use a label as an authorization decision, provider parameter or identity
claim. Treat it as untrusted display text. Labels are visible to all operators
with inventory access. Production still needs individual access and auditing.
