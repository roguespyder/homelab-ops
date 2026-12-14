# Phase 16 — Application Hardening

Phase 16 has two work packages. Phase 16A corrected verified application
defects. Phase 16B records documentation and operational supportability work. This
Phase 16B task is limited to phase-record housekeeping and is not a
repository-wide source documentation review. Neither package authorizes production deployment.

## Phase 16A — Application hardening

PR [#142](https://github.com/roguespyder/homelab-ops/pull/142) merged the
Phase 16A corrections on 2026-12-14. The merged changes and issue records
cover:

- **#140 responsive layout:** deterministic Playwright regression coverage for
  `/workloads?status=degraded` at 320, 390, 768, 1024, 1280 and 1600 pixels.
  The full-stack geometry diagnostic remains non-blocking and live UI
  acceptance remains outstanding.
- **#134 filesystem measurements:** invalid or inconsistent measurements are
  unavailable; a measured zero remains a real value.
- **#132 Kubernetes restarts:** historical restart counts no longer alone
  imply current workload degradation.
- **#131 Kubernetes renewal namespace:** an omitted context namespace is
  accepted, while a provided namespace must match the explicitly requested
  namespace.
- **#130 exporter history:** ambiguous historical series are explained rather
  than silently selected; supported windows are 15 minutes, 1 hour, 6 hours,
  24 hours and 7 days.
- **#112 adapter compatibility:** pfSense and Omada remain disabled and make
  no requests. Product versions, public API contracts and least-privilege
  permissions are not established; #112 stays open.

The PR description/checkpoint reports focused checks and required PR checks.
The earlier Phase 16A working note recorded 60 focused backend tests, focused
frontend tests, lint, TypeScript and production build. Those are Phase 16A
results, not Phase 16B results. The merged commit is the starting baseline for
this work package.

## Phase 16B — Documentation and supportability

Phase 16B records verified application behavior for a Delivery Analyst and
future maintainer. Its deliverables are the repository coverage ledger and
report, source contracts, application-flow map, glossary, historical phase
records, operational guides and validation evidence. See the
[coverage report](coverage/report.md) for the actual file and symbol counts,
review boundaries and remaining gaps.

### Current application gaps

Settings supports Assistant provider configuration and an integration
summary/check. `/events` and `/integrations` are placeholder routes; no Events
endpoint or dedicated Integrations page is registered. Issue #138 includes
broader Settings and Events completion requirements. Documentation does not
satisfy those functional requirements, so #138 remains open unless the owner
verifies its full acceptance separately.

### Phase 16B housekeeping checkpoint

This checkpoint renames and indexes the existing phase records, consolidates
the Phase 08R remediation history into Phase 08 and reconciles the coverage
inventory. Comprehensive source documentation and the proposed automated
documentation engine are deferred. Neither is part of this housekeeping task
or a prerequisite for proceeding with release readiness.

## Release boundary

Phase 17 remains the final release phase. It owns release review, private image
and supply-chain evidence, Compose/Helm/Fleet acceptance, backups, credentials,
rollback and any deployment authorization. No Phase 17 release or production
deployment is claimed here. There is no Phase 18.
