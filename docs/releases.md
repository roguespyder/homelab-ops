# Private releases and validation

Phase 17A records the current release-readiness increment, local image scan
and live acceptance boundaries in
[the release readiness guide](17-Release-Readiness-and-Production-Deployment.md).
Private publication remains guarded by the workflow below and is not
authorized by local validation alone.

## Progress

Phase 20 readiness targets application `v0.1.0-alpha.7` and Helm chart
`0.1.0-alpha.8`. The launchpad filters internal-only services by default,
supports an optional temporary internal filter, consolidates equivalent
application routes, and places infrastructure health above the cards. Kubernetes
health staleness still reflects the existing 24-hour assessment window and the
age of the last stored snapshot.

Phase 11 merged as `d078f43` in #116. Both push checks passed.
Follow #117 on phase12-ci for the supply-chain gates.

## Checks and trust boundaries

Require Backend checks, Frontend checks and Container and supply-chain
checks on the latest PR head. Recommend protected main, review by a
maintainer for workflow changes, no force pushes and no bypass. No
branch policy is changed here.

The container job has contents read only. It checks both Dockerfiles,
validates Compose, performs [disposable acceptance](containers.md)
and rebuilds using the same runner's BuildKit cache. No shared writable
cache or deployment credential crosses the PR boundary. Existing backend
and frontend checks run separately. Action commits, scanner archives and
base images are pinned. Review upstream releases and hashes before updates.

Gitleaks scans the tracked snapshot with redaction. Syft creates SPDX
JSON for the locked Python and npm dependency sets and both runtime
images. Grype records all advisory matches. A high or critical finding
with an available fix blocks merge. Review every other finding for
reachability, exploitability and compensating controls. Track unresolved
risks in private issues with owner and review date. A scanner failure,
empty SBOM or missing database fails validation independently of findings.
Private-source CI retains reports for 14 days. Public-source CI does not
upload reports. Do not publish reports publicly.

No blanket exception is permitted. For disputed matches provide the
exact component, version, advisory, vendor evidence and independent
review in an issue. Any narrowly scoped policy change requires a reviewed
PR with a named owner, rationale and expiration. Re-scan on each release.

Local Trixie re-scan for #117 matched zero locked dependency advisories
and no leaked secrets. Runtime matches numbered 204 backend and 174
frontend with zero critical and no fixable highs. Track remaining highs
in #118. Rebuilt images were 359825587 and 266760344 bytes respectively.
Security updates for selected Debian libraries follow signed package
repositories at build time. Exact reproduction requires retained digests
and SBOMs since upstream patch versions can change.

## Private distribution

#119 merged in `a2ff019` after three green checks. All push checks
passed. Track publishing in #120 on phase12-release. Use semantic
versions before 1.0. Increase minor for features or breaking changes,
patch for compatible fixes and append -alpha.N, -beta.N or -rc.N
for evaluation builds. Record changes under Added, Changed, Fixed,
Security and Upgrade in CHANGELOG.md. Include compatibility and
rollback instructions whenever persistent state changes.

Choose an unused version on the latest validated canonical main of
`roguespyder/homelab-ops`, whether public or private. The manual workflow
requires successful push runs of all three workflows for the exact main SHA,
verifies OCI labels and BuildKit provenance subjects, and scans the layouts.
Both existing GHCR packages must be private, owned by the canonical repository
owner and explicitly associated with its repository ID and name. Missing or
conflicting metadata blocks publication. Only the workflow token writes images.
Tags are sha- followed by the full commit and the version including v.
Existing different digests fail validation. Deploy by digest. Registry tags
remain mutable to other authorized principals.

### Operator setup for private evidence

- Create a dedicated **private** repository under `roguespyder` with an
  initialized default branch, restricted membership and no automation that
  republishes assets. Keep it private for the entire evidence lifetime.
- Set the source repository Actions variable `RELEASE_EVIDENCE_REPOSITORY`
  to its exact owner/name, and the Actions secret `RELEASE_EVIDENCE_TOKEN`
  to a fine-grained PAT restricted to that repository with Contents
  read/write and Metadata read permissions.
- If the workflow token omits package association metadata or cannot read
  it, set `RELEASE_PACKAGE_METADATA_TOKEN` to a classic PAT with
  `read:packages` from a principal authorized to read both private packages.
  It must return explicit owner and repository identity for both. The
  workflow still needs its existing package write authorization.
- Restrict dispatch and secret administration to trusted maintainers.
  Confirm the evidence repository remains private before downloading or
  retaining reports. Review access and rotate credentials per operator policy.

The workflow checks the private destination and stages one checksum-bearing
archive as a draft prerelease there before copying either image. It finalizes
the draft only after both image tags and digests are verified. No source
repository Actions artifact contains release reports. Missing destination
configuration, inaccessible metadata or failed evidence upload blocks the
release. Use only evidence from a successful source release workflow;
a failed run may leave a draft and partially published immutable tags.
Inspect both tags and the draft before an authorized retry. Remove a failed
draft and its evidence-repository tag if necessary before retrying, after
confirming its contents and preserving any required records.

```sh
gh workflow run private-release.yml --ref main -f version="<unused-version>"
gh run list --workflow private-release.yml
gh run watch "<run-id>" --exit-status
gh release download "<version>" --repo "<private-evidence-repository>" \
  --pattern release-evidence.tar.gz --dir "<private-output>"
tar -xzf "<private-output>/release-evidence.tar.gz" -C "<private-output>"
(cd "<private-output>" && sha256sum -c SHA256SUMS)
```

Retain manifest.json, SHA256SUMS, notes.md and all three SPDX documents and
Grype reports in restricted storage. The evidence repository has one archive
per version. Review retention after 30 days, retaining deployed and rollback
versions and deleting obsolete evidence only after operator review. OCI indexes
contain BuildKit provenance. Subject binding is checked but is not an independent
signature. Compare registry digests with manifest.json before upgrades.
Keep previous private digests and use [backup and rollback](containers.md).

### Vulnerability policy and issue #166

The scanner and deployment preflight both block every Critical finding
regardless of fix state, and every High except `wont-fix` and `not-fixed`.
Review exact-digest reports under #166 before
each release and by 2027-01-13. The existing deployment preflight requires
#166 to remain open and blocks deployment after that date. Resolve findings
through vendor fixes or a separately reviewed risk-policy decision, preserving
the current gates in this phase.

Historical issue #118 is closed. Its successor #166 must contain the
current-release reassessment. Alpha.6 remains immutable.
