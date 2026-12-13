# Changelog

## Unreleased

### Added

- Scoped exporter and Blackbox correlation, application inventory,
  manual management observations and grouped network evidence.
- Local single-writer Compose packaging and private image validation.

### Security

- Separate packaged operator and backend credentials. Private release
  manifests include scanner reports and checksums.

### Upgrade

- Back up the stopped SQLite data directory before switching images.
  See [local evaluation](docs/containers.md) and [release policy](docs/releases.md).
  Existing development launchers remain supported.
