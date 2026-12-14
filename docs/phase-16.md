# Phase 16 — Application completion and production hardening

Phase 16 is split into two work packages. This file records the 16A
implementation checkpoint; Phase 16B is reserved for the repository-wide
documentation and operational consolidation. Neither work package authorizes
production deployment.

## Phase 16A implementation checkpoint

- **#140 Workloads responsive layout:** the earlier `adee0e7` change was not
  present at this starting checkpoint. Its proposed unconditional desktop
  scrolling conflicts with the current table frame's sticky-header behavior.
  The existing frame already classifies wide tables and constrains long cell
  contents. A deterministic Playwright regression now checks the degraded
  Workloads route at 320, 390, 768, 1024, 1280 and 1600 pixels. Full-stack
  viewport geometry remains diagnostic; live UI acceptance is still required.
- **#134 filesystem measurements:** capacity, available/free bytes, filesystem
  utilization, used bytes and inode measurements now require positive
  denominators and consistent, nonnegative component values. Invalid
  percentage values render unavailable, while a measured zero remains visible.
  These checks do not replace validating exporter data against a live source.
- **#132 container restarts:** restart counts remain in Kubernetes facts and
  the Workloads restart column. Running, ready containers are assessed by
  current lifecycle/readiness; restart history alone no longer makes them
  degraded.
- **#131 renewal namespace:** an omitted kubeconfig context namespace is
  accepted. A provided namespace must match the explicitly requested renewal
  namespace. Synthetic fixtures retain identity, TLS and file-permission
  checks; no live credential was read or renewed.
- **#130 exporter history:** historical lookup requires one identity match;
  ambiguous matches are explained instead of silently selecting a series.
  Missing samples remain chart gaps. Supported history windows include 15
  minutes, 1 hour, 6 hours, 24 hours and 7 days; unavailable/partial source
  state continues to come from the telemetry contract. No live telemetry was
  used for acceptance.
- **#112 pfSense and Omada:** both adapters remain disabled and issue no
  requests. Public documentation, exact installed product versions,
  documented API schemas and least-privilege permissions have not been
  established for an authorized target. Remaining acceptance requires those
  version-specific contracts, synthetic authenticated/read-only fixtures,
  and separately authorized live acceptance. Keep #112 open.
- **#138 application completion:** this package covers verified defects
  above. Settings and Events, broad security/performance review, full source
  documentation, history cleanup and identity reconciliation remain in the
  Phase 16B review scope. No destructive Assistant capability was added.

The fixed-fixture responsive browser test passed all six widths. Focused
backend checks passed 60 tests; focused frontend checks, lint, TypeScript and
production build passed. The independent `./rs_validate_app.sh` result and
required PR checks are recorded with the pull request before merge. Automated
synthetic acceptance does not establish live UI, provider, credential or
infrastructure acceptance.

## Phase 16B handoff

The next package must reconstruct `docs/phase-01.md` through `phase-04.md`
from verified history, complete Phase 05 and backfill missing Phase 11, 12,
13 and 15 records. Review historical consistency and complete Phase 16 records
without inventing dates or validation evidence. Create `docs/README.md` as the
documentation index and reserve Phase 17 documentation for release work.

Overhaul the root README with accurate product positioning, badges, capability
and architecture diagrams, stack, quick start, supported deployment guidance,
configuration, testing, phase navigation, release status and real screenshots
when available. Review all first-party Python, TypeScript, shell, CI, chart and
infrastructure files for useful human documentation of responsibilities,
contracts, algorithms, security, configuration, persistence, cancellation and
failure handling. Consolidate reusable operator entry points with backward
compatibility and no machine-specific settings or generated artifacts.

## Phase 17 remains

Phase 17 owns final release readiness, disposable container acceptance, review
of private image provenance and vulnerability results, approved chart/Fleet
values, backup and recovery preparation, live deployment, rollout/credential
rotation checks and rollback evidence. No image was published or production
deployment performed in Phase 16A.
