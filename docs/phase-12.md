# Phase 12 — CI, supply chain and image release controls

> Reconstructed from merged PRs #119 and #121, issues #117 and #120, and
> commits `a2ff019` and `22f04da`.

## Overview

Phase 12 added container validation and guarded private image publication with
supply-chain checks. The pull request records distinguish validation from
publishing; private publication is not public release or production approval.

## Implementation history

- PR #119 (`12A–B`) added container acceptance and supply-chain gates.
- PR #121 (`12C–E`) guarded private GHCR publication and verified OCI
  provenance.
- Current workflows are under `.github/workflows/`; release and supply checks
  are implemented under `scripts/ci/`.

## Validation and limitations

This reconstruction does not copy test totals or artifact findings from
incomplete historical metadata. Use current workflow runs and immutable digest
records for release decisions. Private image provenance does not itself prove
that an image is safe for a particular environment. Phase 17 retains final
release and deployment decisions.

## Related records

[Issue #117](https://github.com/roguespyder/homelab-ops/issues/117),
[PR #119](https://github.com/roguespyder/homelab-ops/pull/119),
[PR #121](https://github.com/roguespyder/homelab-ops/pull/121),
[releases](releases.md), [Phase 17 issue #129](https://github.com/roguespyder/homelab-ops/issues/129).
