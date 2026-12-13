# Installation

RogueSpyder Ops is intended to support multiple installation
and deployment methods.

## Current availability

| Installation method | Status |
|---------------------|--------|
| Development from source | Available |
| Standalone Docker | Planned |
| Docker Compose | [Local evaluation](containers.md) |
| Kubernetes / Helm | [Static validation](helm.md) |
| Rancher Fleet | [Example only](helm.md#fleet) |
| Native systemd service | Planned |
| Automated installer | Planned |

## Development installation

See [Development Environment](development.md).

See [private releases](releases.md) for versioning and security checks.

## Planned automated installation

The installation process will support prerequisite validation,
version selection, configuration, installation, and service
startup.

Upgrade, rollback, and uninstall procedures will be documented.

Installation scripts should not silently overwrite existing
configuration or delete persistent application data.
