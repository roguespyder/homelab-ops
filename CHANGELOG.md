# Changelog
 
## v0.1.0-alpha.7

- Complete Phase 20 release readiness and guarded LAN discovery (chart 0.1.0-alpha.8).


## Phase 19C.1 — Runtime modernization and security hardening

- Upgrade to Python 3.14 and retain Node 24 LTS.
- Use digest-pinned Alpine images with binary-only Python dependencies.
- Advance chart to 0.1.0-alpha.6 and candidate app version to v0.1.0-alpha.5.

## Phase 19A — Private distribution compatibility

- Permit canonical public-source manual releases with exact-SHA validation.
- Require explicit private package ownership and association for both images.
- Stage checksum-bearing release evidence in a dedicated private repository.
- Advance chart to 0.1.0-alpha.5 and candidate app version to v0.1.0-alpha.4.

## Phase 18B — Dashboard polish

- Launchpad-first layout, visible pin and favorite controls and keyboard-accessible service actions.
- Local application-inspired icons, custom initials and bounded raster image uploads.
- Persistent summary collapse preference and Dashboard navigation label.

## Phase 18 — Dashboard

- Service launchpad with persistent manual bookmarks, favorites, pins, filters and discovered Kubernetes cards.
- Infrastructure summary, readiness drill-down and recent activity.
- Browser URLs remain passive; reachability is not inferred from inventory alone.

## Unreleased

### Added

- Reusable private homelab Helm overlay and guarded deployment entry point for
  the existing persistent release, Traefik TLS, read-only discovery and Ollama.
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

- Homelab deployment preflights K3s Secret encryption and release scan reports;
  HTTPS uses a separately issued certificate and preserves existing policies.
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
