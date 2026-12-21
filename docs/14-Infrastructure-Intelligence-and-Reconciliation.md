# Phase 14 — Infrastructure Intelligence and Reconciliation

Baseline `c46451801b94a63b3e46b3f555277115670411ff`. This record covers
the original implementation, pre-commit review and final local consolidation.
The original intelligence checkpoint required no migration. Consolidation
adds one compatible SQLite table. No deployment, live inference or new
dependencies.

## Delivered

- [Read-only intelligence](architecture/intelligence.md) with bounded responses,
  deterministic assessment, provenance, freshness and coverage gaps. Indexed
  asset history reads and compact process-local telemetry samples reuse
  existing repositories and services.
- [Authenticated API](architecture/api.md#intelligence-api) and
  [Assistant](architecture/frontend.md#assistant-route) with four starter questions,
  severity, uncertainty, recommendations, citations and fallback explanations.
- [Optional Ollama and OpenAI](configuration.md#assistant) with scoped data
  projection, strict response validation and bounded requests. Default mode
  is local and deterministic. [Helm](helm.md#assistant) keeps secrets external.

## Review scope

| Area | Files within the indicated directory |
| --- | --- |
| New under backend/app | api/v1/intelligence.py, intelligence/{__init__,evidence,providers,service}.py |
| Changed under backend/app | api/v1/{router,telemetry}.py, core/config.py, main.py, persistence/sqlite.py, telemetry/metrics.py |
| New tests | backend/tests/test_intelligence.py, frontend/src/features/assistant/AssistantPage.spec.tsx, frontend/tests/intelligence-proxy.spec.ts |
| Changed test fixtures | backend/tests/{kube_acceptance,test_operations}.py |
| Changed under frontend | server.ts, src/lib/api/client.ts, src/components/layout/Sidebar.tsx, src/features/assistant/AssistantPage.tsx, tests/dashboard.spec.ts, acceptance.ts, README.md |
| Configuration and checks | .env.example, deploy/helm/ops/{values.yaml,values.schema.json,templates/config.yaml,templates/services.yaml}, scripts/ci/chart.py |
| Guides | README.md, CHANGELOG.md, docs/{configuration,helm,phase-14}.md, docs/architecture/{README,api,frontend,intelligence}.md |
| Validation and conventions | rs_validate_app.sh, scripts/validation/{validate.sh,test_validator.py}, .github/workflows/backend-validation.yml, AGENTS.md, docs/development.md |

## Native acceptance on Orion, December 13, 2026

**PASS** in 3 minutes, 43 seconds. The native run reported 15 stages passed,
zero failed and zero skipped. All backend and frontend failures from the
sandbox below cleared in the native development environment.

| Check | Native result |
| --- | --- |
| asyncio and loopback sockets | PASS |
| Standard repository validation | PASS |
| Backend tests | 379 passed, zero failed, including all 31 intelligence tests |
| Frontend Playwright | 44 passed |
| Simulated full-stack acceptance | 1 passed |
| Backend dependency consistency | PASS |
| Ruff lint and formatting | Both passed, 96 files checked for formatting |
| Frontend ESLint, TypeScript and production build | All passed |
| Helm strict lint and rendering | PASS across 8 rendered profiles |
| Kubernetes resource schema validation | 74 valid resources |
| Shell syntax and Git whitespace (unstaged and staged) | All passed |

These are the original acceptance results. The [reusable validator](development.md#validation)
groups checks differently and runs each suite once. This run did not verify
live Ollama, live OpenAI, container acceptance or live Kubernetes deployment.

## Final consolidated validation

The final native run reported in
`$HOME/logs/roguespyder-ops/validation-20261214T021347Z-icJ0yp.log` passed all
15 validation stages in 144 seconds, with zero failures and zero skipped
stages. It included 412 backend tests, 57 Playwright tests, one simulated
full-stack acceptance test, 74 Kubernetes resources, and eight Helm profiles.
This supersedes the earlier implementation counts above. Persistent asset
renaming was accepted by a human. Follow-up address selection, interface
grouping, VIP and service address semantics, reconciliation, and responsive
corrections passed this run. The local validation log is not committed.

Final live UI re-verification and real Ollama or OpenAI provider acceptance
remain pending. Cross-provider identities require further independent
discovery evidence in some cases. No production deployment was performed.

## Historical sandbox validation on 2026-12-13

Run from the repository root using the [development environment](development.md).
Commands below were run independently so failures did not suppress later checks.

```sh
(cd backend && .venv/bin/python -m ruff check .)
(cd backend && .venv/bin/python -m ruff format --check .)
(cd backend && timeout 60s .venv/bin/python -m pytest -v)
(cd backend && PYTHONPATH=/tmp/ops14 timeout 180s .venv/bin/python -m pytest -p poll -v)
(cd frontend && npm run lint)
(cd frontend && npm run typecheck)
(cd frontend && npm run build)
(cd frontend && npm test)
(cd frontend && npm test -- AssistantPage.spec.tsx intelligence-proxy.spec.ts)
(cd frontend && npm run acceptance)
(cd frontend && timeout 20s node --test --test-isolation=none acceptance.ts)
backend/.venv/bin/python -m unittest scripts.ci.test_release
backend/.venv/bin/python -m ruff check scripts/ci/chart.py
backend/.venv/bin/python -m ruff format --check scripts/ci/chart.py
backend/.venv/bin/python scripts/ci/chart.py
backend/.venv/bin/python scripts/validation/containers.py
./scripts/validation/validate.sh
git diff --check
```

- Ruff passed for 96 backend files and the chart script. Standard pytest
  and repository validation timed out in test_demo.py::test_defaults.
  Shell syntax and pip check passed before the timeout. The sandbox denies
  asyncio socket-pair writes. A temporary test-only poll plugin capped
  EpollSelector.select waits at 2 ms to service queued callbacks. It changed
  no assertions, application code or socket permissions. This diagnostic run
  passed 367 of 379 tests, including all 31 intelligence tests. The 12 failures
  were in test_kube_bootstrap.py. Both writable roots have a .git ancestor
  marker, including /tmp/.git. The bootstrap intentionally refuses such paths.
- ESLint, type checking and production build passed. Seven of 44 Playwright
  tests passed, including three new rendering and proxy checks. All 37
  listener-based cases failed at setup with loopback listen EPERM. The single
  full-stack acceptance test stopped at Uvicorn startup with no listener.
  Container validation also stopped at socket creation. Both release unit
  tests passed.
- Chart downloads failed at DNS resolution for get.helm.sh. A locally
  available Helm 3.22.1 passed strict lint, rendering and the chart's
  security assertions across eight profiles and 74 resources. All 15
  negative cases were rejected. PyYAML parsed 12 non-template files and
  all rendered documents. Remote Kubernetes schema validation was still open
  in this environment and passed later on Orion.

Local Helm and YAML checks used a temporary directory and no kubeconfig.
With Helm on PATH the equivalent offline checks are reproducible as follows.

```sh
export KUBECONFIG=/dev/null
helm lint --strict deploy/helm/ops
helm template fixture deploy/helm/ops --namespace synthetic
backend/.venv/bin/python - <<'PY'
import os, subprocess, yaml
from pathlib import Path
from scripts.ci.chart import render
for p in subprocess.check_output(["git", "ls-files"], text=True).splitlines():
    if p.endswith((".yml", ".yaml")) and "/templates/" not in p:
        list(yaml.safe_load_all(Path(p).read_bytes()))
list(render("helm", dict(os.environ)))
PY
```

## Validator and pre-commit review

Phase 14.12 introduced the [shared validator](development.md#validation).
Seven regression tests and two native quick runs passed at that checkpoint.
The original native acceptance predates the wrapper and the changes below.
The next native baseline is recorded below.

Phase 14.13 keeps demo inference disabled, rejects ambiguous or incomplete
OpenAI answers and protects newer telemetry from late responses. Synthetic
API and Kubernetes fixtures isolate telemetry from the local configuration.
The existing Backend Validation job now runs the validator regression suite.

| Review check | Local result |
| --- | --- |
| Quick wrapper from outside the checkout | 10 passed, zero failures or skips |
| Backend suite before the final fixture edits | 372 passed, 12 Kubernetes bootstrap failures. Both writable roots have a Git marker. |
| Intelligence, operations, telemetry and storage after fixture changes | 97 passed with the temporary polling workaround described above, including 36 intelligence cases |
| Listener-free Assistant and proxy tests | 3 passed |
| Validator and release unit tests | 9 and 2 passed respectively |
| Offline Helm 3.22.1 | Strict lint and assertions passed for 8 profiles and 74 resources. All 17 negative cases rejected. Remote schemas were outside this check. |

## Inventory and UI consolidation

### Acceptance testing architecture

Frontend Playwright responsive regressions remain blocking and use deterministic
fixtures. Full-stack acceptance preserves its viewport matrix, but document-width
overflow is reported as a non-blocking diagnostic with route, viewport width and
measured document width. Its runtime data and environment can affect geometry;
the diagnostic does not resolve or waive the known Workloads layout defect.
Functional, security, authentication, discovery, persistence, navigation,
accessibility and browser interaction assertions remain blocking. See the
[validation guide](development.md#validation).

The operator reported a later native baseline of 384 backend tests, 44
Playwright tests, one simulated full-stack test, nine validator regressions
and 15 stages with zero failures or skips. These results predate consolidation.

| Orion finding | Change |
| --- | --- |
| Network showed 19 devices but IPv4 searches in Assets were empty | The name-only verified query missed unassigned passive observations. The [catalog](architecture/persistence.md#operator-inventory) combines the projections before filtering and paging. |
| The collector was difficult to identify | Local interfaces can record one scoped installation and its filtered links. Run once after restart. No hostname is assumed. |
| Kubernetes objects dominated the inventory | Infrastructure is the landing view. Search, specific types and All Assets include logical resources. The identity filter keeps Overview drill-downs aligned with verified counts. |
| Operators needed stable device names | [Revision-checked display names](architecture/api.md) are independent of identity and evidence. |
| IPv6 lists filled rows and some node identity panels were empty | Deterministic dual-stack previews, paged evidence and explicitly reported Kubernetes addresses. Address overlap remains a candidate. |
| Node cards obscured workloads and storage looked over capacity | A compact matrix separates total and allocatable. The old total-first fraction inverted the visual relationship. Only valid allocatable shares get bars. A namespace and controller tree exposes assignments, containers, requests, limits and claim links. |
| Repeated diagnostics obscured operational status | [Shared panels](architecture/frontend.md#panel-preferences) retain preferences. Assistant groups severity and uncertainty separately and keeps raw IDs in disclosures. Monitoring pages explain coverage and configuration. |

### Consolidation checks

Focused sandbox runs passed 175 backend cases with the previously described
temporary poll workaround. The 47-case rerun after adding the identity filter
also passed. These backend counts overlap. All 13 listener-free Playwright
checks passed. Ruff,
ESLint, TypeScript, production build to a temporary directory, launcher
syntax, ShellCheck and Git whitespace checks passed. Loopback listen failed
with EPERM and Chromium exited at sandbox host startup. The browser matrix,
simulated end-to-end acceptance and full native validator remain pending.
No running process or operator database was used for these checks.

### Human acceptance after native validation

1. Follow the [restart instructions](development.md#restart-after-the-phase-14-update).
   Compare Network and Assets. Verified interfaces can share one installation
   and ambiguous links remain distinct. Check IPv4, IPv6, vendor and MAC search.
2. Repeat Local interfaces. Confirm the host does not multiply. Rename a
   provisional MAC-backed link, reload, search both names and clear the alias.
3. Switch to All Assets. Inspect a node, its reported addresses, passive
   candidates, capacity labels and verified workload links. Compare readings
   with source availability.
4. Test panel keyboard controls, reload, narrow windows and zoom in each
   density. Check monitoring guidance and Assistant groups, coverage and
   evidence links without sending a provider question.

Follow the [remaining roadmap](development.md#remaining-roadmap). Keep
consolidation and Phases 15–16 local.

## Deployment sequence

Release and deployment steps are reserved for Phase 17 and require separate
authorization. Nothing in the validation
wrapper publishes images or deploys to a cluster.

1. Run `./rs_validate_app.sh` natively on the reviewed tree. Check the log
   and complete [disposable container acceptance](containers.md#disposable-acceptance)
   with `backend/.venv/bin/python scripts/validation/containers.py` on an
   authorized Docker host. It builds both services, checks access, restart,
   isolation and synthetic telemetry, then removes its disposable project.
2. Follow [phase closeout](development.md#phase-closeout) through review
   and an issue-linked PR. Require Backend checks, Frontend checks and
   Container and supply-chain checks on the reviewed revision. Verify all
   three push workflows on the merged canonical `main` SHA.
3. Follow [Private distribution](releases.md#private-distribution) to dispatch
   [private-release.yml](../.github/workflows/private-release.yml) on that
   SHA using an unused pre-1.0 feature version. The workflow rebuilds
   Linux amd64 OCI layouts, verifies revision and version labels and
   BuildKit provenance subjects, then scans the layouts before copying
   them to private GHCR. Check the Gitleaks result, Syft inventories and
   Grype reports. Fixable high or critical findings block publication.
   Retain the private evidence archive, verify `SHA256SUMS`
   and compare the manifest revision, version, repositories and registry
   digests. Provenance subject checks do not independently sign the images.
4. In private values, use the index `digest` for each service under
   `manifest.json` → `images`. Match `ghcr.io/roguespyder/homelab-ops-backend`
   to `backend.image.digest` and `ghcr.io/roguespyder/homelab-ops-frontend`
   to `frontend.image.digest`. The `linux_amd64` fields identify platform
   manifests. Leave tags empty. Both chart defaults and Fleet evaluation
   values still pin earlier images.
5. [Chart.yaml](../deploy/helm/ops/Chart.yaml) is version `0.1.0-alpha.2`
   with appVersion `v0.1.0-alpha.1`. Image publication does not version or
   publish the chart. For a versioned chart update, review a new chart
   version, the verified appVersion and matching pins together in a follow-up
   PR. Check the Fleet example separately because it overrides both digests.
6. Use the [Helm preparation](helm.md#prepare) commands with the approved
   context, namespace, release and private values. Review the rendered images,
   Secret references, PVC and egress before installation. For an upgrade
   first follow [offline backup and recovery](helm.md#storage-upgrade-and-recovery).
   Keep one SQLite writer. For [Fleet](helm.md#fleet) use the approved
   environment repository as the sole release manager.
7. Verify rollout, one ready backend, bound storage, authenticated private
   access and the deployed image references. If discovery is enabled, confirm
   the current kubectl context matches the approved one before running
   `bash scripts/validation/helm-live.sh "$NS" "$RELEASE"`. The script uses
   the current context and checks pod credentials and readiness. Verify
   discovery again after projected token rotation. On failure, use the
   prior compatible Helm revision or revert the Fleet environment commit.
   Restore data only with writers stopped and a fresh claim.

## Acceptance still required

For the manual [simulated walkthrough](05-Discovery-and-Inventory-Foundation.md), record a discovery run.
Open Assistant and verify six dated signals, partial coverage, resource links
and deterministic answers with inference disabled. Use mocks for failures.
On a private live deployment start with inference off. Compare evidence
IDs, sample ages and gaps with recorded assets, runs and available metrics.
Verify that opening, refreshing and asking leave run history unchanged.
For each separately approved [provider](helm.md#assistant), check the model,
egress and backend-only configuration first. Use a known non-healthy signal
to exercise a real request. Confirm the priority cites displayed evidence
and no credential appears in the browser or logs. An unverified provider
status or a deterministic fallback alone does not establish connectivity.
Record actual deployment, rollback and provider results separately.

## Deferred work

Inference only selects a supported priority from a classified topic.
[Richer interpretation, historical correlation and cross-resource diagnosis](architecture/intelligence.md#future-work-boundary)
remain future objectives, alongside conversation storage, logs, topology
reasoning and additional metrics. The [repository-wide documentation sprint](development.md#planned-sprint-for-architecture-and-source-documentation)
is separate from this Phase 14 source review.
