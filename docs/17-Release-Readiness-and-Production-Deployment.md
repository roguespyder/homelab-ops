# Phase 17A — Release readiness and production deployment

Phase 17A records the automated and synthetic readiness increment. It does not
complete Phase 17 or authorize image publication, Fleet reconciliation, or
production deployment. Comprehensive source documentation and the automated
documentation engine remain deferred.

## Completed automated release engineering

- CI runs **Backend Validation**, **Frontend Validation**, and **Container
  Validation** on pull requests and pushes to `main`. Container checks build
  definitions, validate chart profiles, exercise disposable Compose services,
  verify OCI labels and BuildKit provenance, generate SPDX SBOMs, scan images
  and locked dependencies, and retain private reports when the repository is
  private.
- Release builds pin both base image digests, Python/npm lock inputs, scanner
  versions and GitHub Actions. `scripts/ci/release.py` binds OCI labels to the
  source revision and version, checks BuildKit provenance subjects, emits
  digest manifests and checksums, and requires private visibility and matching
  immutable digests before private publication. This phase did not publish.
- Runtime images use non-root users, read-only root filesystems, dropped Linux
  capabilities, no-new-privileges, health checks, and dedicated persistent
  data and externally supplied secrets. Helm defaults to digest-pinned images,
  one backend replica, resource requests and limits, startup/readiness/liveness
  probes, and optional RBAC and NetworkPolicy.
- Persisted discovery run history is now available at `/events`, explicitly
  labeled as discovery activity rather than a general alert or audit stream.
  `/integrations` now presents the existing redacted configured integration
  status and explicit health checks. Both routes preserve API authorization,
  empty states and failure states. They do not synthesize events or claim that
  a provider is connected without a real check.

## Evidence classes

### Verified application functionality

The existing `GET /api/v1/discovery/runs` and `GET /api/v1/integrations` APIs
provide the data displayed by the two completed routes. Integration checks
continue through the authenticated existing endpoint. These pages introduce
no new backend persistence, authorization, or infrastructure operation.
Current CI results for the Phase 16B base commit are green; Phase 17A results
must be taken from this change's PR checks.

Playwright covers the Events and Integrations routes at 360 px and 1280 px;
the existing deterministic Workloads responsive matrix covers 320, 390, 768,
1024, 1280 and 1600 px. The final synthetic full-stack run's separate layout
diagnostic reported `/workloads` at 1280 px with document width 1308 px. That
environment-sensitive diagnostic remains non-blocking under the existing
test policy. Deterministic browser assertions passed, but live UI acceptance
and review of this diagnostic observation remain outstanding.

### Synthetic and isolated deployment validation

`backend/.venv/bin/python scripts/validation/containers.py` builds local
images and uses a unique Compose project, private temporary secret files,
synthetic telemetry, authenticated API requests and disposable named volumes.
It checks startup, non-root/read-only container metadata, unauthenticated
denial, demo inventory persistence after stop/start, demo isolation, and a
synthetic telemetry response. It also copies stopped application data to a
private temporary backup, restores it into a separate project volume with no
overlapping writer, checks both SQLite files with `PRAGMA integrity_check`,
verifies restored inventory, and checks that mounted configuration bytes
survive the recovery flow. It removes only its generated projects, volumes
and local images. Results establish local synthetic behavior, not live
acceptance.

`backend/.venv/bin/python scripts/ci/chart.py` renders and validates demo,
discovery, telemetry, Fleet, storage, credentials and recovery profiles using
pinned offline tools and schemas. These checks do not reconcile Fleet or
contact a Kubernetes cluster. Database schema version 1 is initialized
transactionally; unsupported versions are rejected rather than silently
downgraded. Existing store tests cover restart, additive schema behavior and
corruption handling.

### Busy-provider CI regression

The latest main Backend Validation run (50206547446) collected 472 tests and
failed `test_batch_discovery_preflights_busy_provider`: a fast synthetic
provider completed before the batch request, so the observed 202 response
contradicted the test's assumed busy state. The test now uses the existing
controlled provider and waits for its start event before checking the same 409
response. The targeted regression test and all 472 local backend tests pass;
the post-fix remote PR check is pending.

## Security findings and residual risks

Issue [#118](https://github.com/roguespyder/homelab-ops/issues/118) remains
open. The latest main-branch Container Validation scan (commit
`0b0a523413a0391f0168568e070c9da0c30af675`) found 214 backend and 184
frontend package matches, including two critical and 19 high advisory IDs in
each image. The counts include repeated package matches; locked dependencies
had zero matches. The gate failed on one fixable high advisory, CVE-2026-150246
in Debian `passwd`/`login.defs`. Debian Trixie provides the fixed
`1:4.17.5-0+deb13u1`; both runtime Dockerfiles now request that security
update. A fresh local build of both proposed images scanned with the exact
CI-pinned Grype/Syft versions found 210 backend and 180 frontend matches, two
critical and 18 high advisory IDs in each, and zero fixable high/critical
findings. The private workflow's advisory gate passes on these local images;
the post-fix remote PR check is pending. Reports are retained outside Git in a
mode-0700 private temporary directory; they are not release artifacts.

The two critical matches are CVE-2026-151128 and CVE-2026-151129 in
`perl-base`. Debian still lists the Trixie Perl package as vulnerable without
a fixed version. Their Module::Load paths require attacker-controlled module
names and Perl execution; the application does not invoke Perl. The affected
module was not present at the checked standard module path in either local
image. These source-package matches remain in the image reports, so this
applicability review does not remove the findings or the private-evaluation
restriction. No scanner findings were suppressed.

The high matches include `perl-base` [CVE-2026-148636](https://security-tracker.debian.org/tracker/CVE-2026-148636)
(not-fixed), CVE-2026-82560 and CVE-2026-9538 (wont-fix), plus SQLite
[CVE-2026-119373](https://security-tracker.debian.org/tracker/CVE-2026-119373),
[CVE-2026-119374](https://security-tracker.debian.org/tracker/CVE-2026-119374)
and [CVE-2026-119379](https://security-tracker.debian.org/tracker/CVE-2026-119379)
(wont-fix). Debian currently lists Trixie
perl 5.40.1-6+deb13u1 as vulnerable, with no fixed version, and SQLite
3.46.1-7+deb13u2 as vulnerable; the SQLite advisories are fixed upstream in
3.54.0 and Debian unstable packages. The actual images contain no
`CPAN/Meta/YAML.pm` file and application code has no Perl invocation. Their
SQLite runtime is 3.46.1 with FTS5 and session compile options enabled; the
application source contains no FTS5, changeset or session API use. These
facts reduce identified paths but do not make crafted restored databases
safe, prove package-code unreachability, or justify classifying a match as a
false positive. Keep restored databases trusted and retain both image findings
as unresolved residual risk. Existing compatible libc/OpenSSL upgrades and
runtime package pruning were retained; no broader base or SQLite replacement
was justified. No finding was suppressed. Component reachability review,
vendor status, Secret encryption-at-rest status and credential lifecycle
review remain release gates. Do not promote these image digests beyond the
explicitly authorized private evaluation scope.

## Outstanding live acceptance

- **Compose (#124):** the prior evidence records synthetic persistence and
  separate recovery. Host passive topology still differs (zero endpoint edges
  versus 115 host edges); scope needs an operator decision.
- **Helm (#126):** prior controlled evaluation records authenticated browser
  access, discovery stability, recovery and rollback to a corrected revision.
  Same-pod projected credential rotation and the next discovery remain
  outstanding. Secret encryption-at-rest status needs control-plane operator
  confirmation. Live acceptance is historical evidence and was not repeated
  by this local session.
- **Fleet (#127):** no reconciliation has been performed. Separate private
  environment ownership, credential references, exclusive writer transition,
  Git revert and persistent identity evidence remain required.
- **Application (#138):** Settings remains provider-focused and the new Events
  route covers discovery run outcomes only. A durable cross-system event/audit
  feed, broader Settings acceptance, live UI checks and AI provider acceptance
  remain open requirements. This bounded route work is not full issue closure.
- **Adapters (#112):** pfSense and Omada remain disabled pending product
  versions, authoritative API contracts and least-privilege permissions.

## Phase 17B operator actions

1. Review this branch's source and all three successful PR workflows. Keep
   issue #129 and the Phase 17 milestone open.
2. Rebuild or obtain private release artifacts only through the guarded
   `private-release.yml` workflow after merge to canonical `main`. Follow the [private evidence setup](releases.md#operator-setup-for-private-evidence). Retain
   `manifest.json`, `SHA256SUMS`, all three SBOMs and Grype reports privately;
   verify with `(cd "$PRIVATE_ARTIFACTS" && sha256sum -c SHA256SUMS)` and match
   each registry digest to the manifest. No public release is authorized.
3. Review #118 against exact image digests and Debian vendor status. Confirm
   component presence/reachability, secret encryption at rest and credential
   rotation requirements. Do not change scanner policy to clear findings.
4. For separately approved Compose use, follow [container operations](containers.md):
   use a dedicated private config/secret directory and project name, run
   `docker compose --env-file /dev/null config --quiet`, then
   `docker compose --env-file /dev/null up --build -d --wait`. Stop writers
   before copying `/data` including SQLite sidecars. Restore into a new project
   volume and verify authenticated readiness and inventory before retiring the
   prior copy. Use the same reviewed image revision and matching backup for
   rollback.
5. For separately approved Helm use, follow [Helm deployment](helm.md) and
   [Kubernetes access](kubernetes-access.md). Select the approved context and
   dedicated namespace explicitly; provision least-privilege external
   credentials, verify private image digests and storage, run strict lint and
   render, then upgrade with `--wait --timeout 5m`. Verify probes and the
   bound PVC. Back up and independently restore before any upgrade. Inspect
   history with `helm --kube-context "$CTX" --namespace "$NS" history "$RELEASE"`
   and roll back only to the last known healthy corrected revision with
   `helm --kube-context "$CTX" --namespace "$NS" rollback "$RELEASE" <REVISION> --wait --timeout 5m`.
   Preserve the PVC and single writer. Run
   `scripts/validation/helm-live.sh "$NS" "$RELEASE"` only on the approved
   operator host and context.
6. Keep Fleet reconciliation off until Helm acceptance is complete. Then
   separately review a private environment repository, secret references,
   pruning policy, PVC ownership and tested Git revert before a single-owner
   transition.
7. Update #124, #126, #127, #118 and #129 with actual evidence. Close only
   issues whose full acceptance requirements have been verified. Obtain fresh
   explicit release/deployment authorization before any publication or
   production change.

## Readiness decision

Automated local readiness can be reviewed and merged if its implementation,
full validation and all three PR workflows pass. Production remains **NO-GO**
until the applicable live requirements, artifact review and explicit operator
authorization above are satisfied. Phase 17 is not complete.
