# Installation

RogueSpyder Ops is intended to support multiple installation
and deployment methods.

## Current availability

| Installation method | Status |
|---------------------|--------|
| Development from source | Available |
| Standalone Docker | Planned |
| Docker Compose | Planned |
| Kubernetes / Helm | Planned |
| Rancher Fleet | Planned |
| Native systemd service | Planned |
| Automated installer | Planned |

## Development installation

See [Development Environment](development.md).

## Planned container distribution

Container images will be published to GitHub Container Registry.

The application will support versioned releases, configurable
ports, health checks, and automatic container restarts.

Production users should not need to install Python, Node.js,
npm, or application build tools.

## Planned Kubernetes distribution

A Helm chart will provide configurable Kubernetes deployments,
services, ingress, resource limits, health probes, and optional
integration permissions.

## Planned automated installation

The installation process will support prerequisite validation,
version selection, configuration, installation, and service
startup.

Upgrade, rollback, and uninstall procedures will be documented.

Installation scripts should not silently overwrite existing
configuration or delete persistent application data.

For isolated evaluation see [local containers](containers.md).
