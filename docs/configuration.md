# Application Configuration

RogueSpyder Ops uses Pydantic Settings for typed application
configuration.

## Configuration sources

Application settings are resolved in the following order,
from highest to lowest priority:

1. Explicit settings initialization arguments.
2. Process environment variables.
3. Repository-level .env file.
4. Application defaults.

Application settings use the OPS_ environment variable prefix.

## Local development

Copy .env.example to .env in the repository root.

The application resolves the repository-level configuration
file independently of the current working directory.

Existing local configuration files are not overwritten
by setup or validation procedures.

## Supported application settings

| Variable | Purpose |
| --- | --- |
| OPS_APP_NAME | Application display name |
| OPS_APP_DESCRIPTION | Application description |
| OPS_APP_VERSION | Application version |
| OPS_SERVICE_NAME | Backend service identifier |
| OPS_CORS_ORIGINS | JSON array of allowed browser origins |

## Server configuration

Uvicorn server settings are separate from application settings.

UVICORN_HOST and UVICORN_PORT may be supplied through
the process environment before starting Uvicorn.

The application does not export values from its .env file
into the Uvicorn process environment.

## Deployment configuration

Container and Kubernetes deployments should inject
configuration through environment variables or supported
secret management mechanisms.

Infrastructure addresses, credentials, and deployment-specific
settings must not be hardcoded into application source code.

## Configuration lifecycle

Application settings are cached for the lifetime of the
application process.

Restart the backend after modifying configuration.

## Local inventory

The passive [operator launcher](development.md#operator-launchers) enables
`OPS_LOCAL_HOST_ENABLED` unless explicitly exported as false. The application
default is false. It requires `OPS_INTERFACES_ENABLED=true`. Restart and request
**Local interfaces** once to record the execution host. Startup and page
refresh do not collect evidence. Demo ignores both options.

Display order is operator alias, discovered device name or hostname, DNS or
offline name hint, usable IP address, then stable identity. Address selection
prefers non-link-local addresses and numeric order within each family.
Original names remain searchable. Offline [hostname files](development.md#offline-hostname-evidence)
are optional, cached at startup and limited to 1 MiB each. Scope, confidence
and source remain inspectable. No DNS traffic or vendor lookup is required.

Use **Edit display name** in asset details. Clear alias restores the current
discovered label. Names are shared by operators of the same inventory and
survive restarts with a file database. Never put secrets into display names.
Only verified assets and unambiguous MAC-backed candidates are editable.
See [persistence](architecture/persistence.md#operator-inventory).

For monitoring connections, see [telemetry configuration](08-Telemetry-and-Observability.md).
`OPS_TELEMETRY_FILE` points at the private JSON file for optional Prometheus
and Alertmanager sources. Restart after changing it.

## Assistant

[Deterministic assessment](architecture/intelligence.md) is always available
to authorized callers. The following backend settings control optional inference
and request limits. Use [.env.example](../.env.example) for local settings or
[Helm](helm.md#assistant) for packaged deployment.

| Environment variable | Default | Meaning |
| --- | --- | --- |
| OPS_INTELLIGENCE_ENABLED | false | Deployment-wide inference and provider connectivity opt-in |
| OPS_INTELLIGENCE_ALLOW_OPENAI | false | Authorize OpenAI selection when it is not the deployment default |
| OPS_INTELLIGENCE_PROVIDER | disabled | disabled, ollama or openai |
| OPS_INTELLIGENCE_MODEL | empty | Provider model ID, up to 128 characters |
| OPS_INTELLIGENCE_TIMEOUT_SECONDS | 15 | Positive deadline up to 60 seconds |
| OPS_INTELLIGENCE_MAX_QUESTION_LENGTH | 500 | 1–1,000 characters |
| OPS_INTELLIGENCE_MAX_EVIDENCE_ITEMS | 100 | 1–500 returned signals |
| OPS_INTELLIGENCE_MAX_CONTEXT_SIZE | 24000 | 512–256000 context bytes |
| OPS_INTELLIGENCE_MAX_OUTPUT_SIZE | 4096 | 256–16384 model answer bytes |
| OPS_INTELLIGENCE_CONCURRENCY | 2 | 1–8 simultaneous inferences per process |
| OPS_OLLAMA_BASE_URL | empty | Deployment default Ollama origin without user information, path or query |
| OPS_OLLAMA_ALLOWED_ORIGINS | [] | JSON array of up to 32 additional trusted Ollama origins |
| OPS_OPENAI_API_KEY | unset | Private backend environment variable |

Process environment takes precedence over the local `.env`. Compose and
Helm provide the backend environment at deployment. Restart to apply
changes to those settings. **Settings → AI provider settings** saves a
complete runtime selection that overrides the deployment's provider,
enablement, model and Ollama endpoint. The deployment-wide inference
flag, OpenAI opt-in, authorized origins, credentials and network policy
still apply. Selecting OpenAI as the deployment default is also an
explicit OpenAI opt-in. Reset deletes the override and immediately
restores the current deployment defaults. With an ephemeral database,
runtime choices last only until restart.

Demo mode always disables inference. Outside demo mode, set enablement to
true and select a provider and model only after approving
the [data shared](architecture/intelligence.md#inference-and-privacy).
Ollama uses the configured server's /api/chat and requires a locally
provisioned model supporting JSON schemas. Use a protected transport.
OpenAI uses the fixed HTTPS Responses endpoint with structured output and
store=false. Select a compatible model. Requests can incur charges and
are subject to provider data handling. Never put keys in VITE variables.
For [Compose](containers.md#optional-integrations) the integrations overlay
disables demo and adds outbound connectivity. Keep its mounted configuration
free of provider keys. Supply inference settings to the backend service
through private deployment configuration. Exporting a host variable alone
doesn't add it to the service. The packaged backend reads the key from
`OPS_OPENAI_API_KEY` and has no key-file setting. Restrict access to the
container environment and avoid dumping resolved Compose configuration.
Restart after changes. Invalid limit settings fail validation.
Missing model access or credentials leave local assessment usable.

## Security

Never commit actual .env files, credentials, or tokens.

Development CORS defaults are not a substitute for
production authentication and authorization.
