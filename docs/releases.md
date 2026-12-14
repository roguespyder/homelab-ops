# Private releases and validation

Phase 17A records the current release-readiness increment, local image scan
and live acceptance boundaries in
[the release readiness guide](17-Release-Readiness-and-Production-Deployment.md).
Private publication remains guarded by the workflow below and is not
authorized by local validation alone.

## Progress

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
Retain private reports for 14 days. Do not publish reports publicly.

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

Choose an unused version on the latest validated private main.
The manual workflow checks all three push workflows, verifies OCI
labels and BuildKit provenance subjects, scans the layouts and uses
only the job's repository package grant. Tags are sha- followed by
the full commit and the version including v. Existing different
digests fail validation. Use digests for deployments. Registry tags
remain mutable to other authorized principals.

```sh
gh workflow run private-release.yml --ref main -f version="<unused-version>"
gh run list --workflow private-release.yml
gh run watch "<run-id>" --exit-status
gh run download "<run-id>" -n "private-release-<commit>" -D "<private-output>"
(cd "<private-output>" && sha256sum -c SHA256SUMS)
```

Retain manifest.json, SHA256SUMS, notes.md, SPDX documents and Grype
reports before the 30-day private artifact expires. OCI indexes also
contain BuildKit provenance. Subject binding is checked but is not a
signature from an independent authority. No public GitHub Release is
created. Compare the registry digest with manifest.json before upgrades.
Keep previous private digests and use [backup and rollback](containers.md).
Do not retry a partially published version without inspecting both tags.
