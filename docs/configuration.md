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

## Future integrations

Provider-specific settings will be documented when their
corresponding integrations are implemented.

## Security

Never commit actual .env files, credentials, or tokens.

Development CORS defaults are not a substitute for
production authentication and authorization.
