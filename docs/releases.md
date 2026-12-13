# Private releases and validation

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
