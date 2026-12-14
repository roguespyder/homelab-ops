# Changelog

## Unreleased

### Added

- Infrastructure-first Assets with searchable passive evidence, local Linux
  installation discovery and persistent operator display names.
- Compact address previews, node resource trees, persistent panel controls,
  grouped findings and clearer monitoring coverage states.

- Read-only Assistant with dated findings, evidence citations and optional
  Ollama or OpenAI prioritization. See [Phase 14](docs/14-Infrastructure-Intelligence-and-Reconciliation.md).
- Scoped exporter and Blackbox correlation, application inventory,
  manual management observations and grouped network evidence.
- Local single-writer Compose packaging and private image validation.

### Security

- Inference defaults off. The backend sends a classified topic and selected
  evidence fields only. Demo mode keeps assessment local.
- Separate packaged operator and backend credentials. Private release
  manifests include scanner reports and checksums.

### Upgrade

- SQLite adds a display name table on first use. Existing inventory remains
  in place. See [compatibility](docs/architecture/persistence.md#operator-inventory).
- Keep Phases 14–16 local. The [release sequence](docs/14-Infrastructure-Intelligence-and-Reconciliation.md#deployment-sequence)
  is reserved for Phase 17.
- Back up the stopped SQLite data directory before switching images.
  See [local evaluation](docs/containers.md) and [release policy](docs/releases.md).
  Existing development launchers remain supported.
