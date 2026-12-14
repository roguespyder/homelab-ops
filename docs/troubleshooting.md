# Troubleshooting

Use read-only checks first. The explanations below are possibilities until
confirmed by logs, provider status and a fresh observation. Do not delete the
database, rotate credentials or change infrastructure as a diagnostic step.

| Symptom | Safe investigation | Expected result and recovery check |
| --- | --- | --- |
| Application does not start | Read the launcher output; check required local dependencies and configuration syntax. For containers, inspect `docker compose ps` and `docker compose logs backend frontend`. For Helm, inspect pod events and logs in the approved namespace. | Resolve the reported configuration or image issue, restart only the affected application process when configuration requires it, then confirm health and frontend API status. |
| Backend API unavailable | Check backend process/pod readiness, `/health`, recent backend logs, database path permissions and disk availability. Do not print environment variables. | Health responds and an authenticated inventory read succeeds. Persistence errors require preserving the database and escalating before repair. |
| Frontend cannot reach API | Check frontend logs, backend health, same-origin proxy configuration and deployment service names. Confirm the browser is using the expected origin. | Reload and verify the API status indicator; an API token must remain server-side. |
| Provider disabled or unavailable | Open provider/integration status. Verify the relevant `OPS_*` setting and external service health without exposing credentials. Check provider-specific logs and the last run status. | Enable only if approved and configured; repeat the bounded check/run and verify a new timestamp or a clear unavailable result. A valid empty result is different from a provider failure. |
| Discovery fails or is cancelled | Inspect run status, sanitized error code and provider health. Check whether the provider is busy, disabled, timed out or cancelled. | A terminal run record appears. Retrying creates a new run/observations; confirm the same scope remains authorized before repeating. |
| Evidence is missing or stale | Check source, observed time, configured freshness window and whether the provider completed. For telemetry inspect target status and query history. | A new authorized collection produces a newer timestamp and expected evidence; absence remains unavailable rather than zero. |
| Candidate not promoted to asset | Review candidate identifiers, provenance, confidence and reconciliation outcome. | Strong unambiguous evidence may link it; weak evidence remains provisional. Do not manually merge identities without a verified product workflow. |
| Identity is ambiguous | Inspect all competing identifiers and scopes, including address reuse and hostname reuse. | Additional scoped evidence can resolve ambiguity. Do not use an ambiguous candidate for edits or operational conclusions. |
| Telemetry missing, invalid or partial | Inspect source availability, series labels, timestamp range, units and denominator/component consistency. Check `backend/app/telemetry/metrics.py` and the named catalog function. | Valid samples display with units; missing/invalid values display unavailable and coverage gaps remain visible. Do not substitute zero. |
| Workload shows restarts but appears ready | Compare current container lifecycle/readiness with the historical restart count and observation time. | A ready current snapshot can be healthy while retaining a nonzero historical restart count. Collect a new snapshot if freshness is uncertain. |
| Asset rename rejected | HTTP 409 means the asset disappeared, became ineligible or revision changed. Refresh the detail view and review identity/editability before submitting again. | A successful response returns the saved alias and incremented revision. Operations API and confirmed Assistant rename share `save_display_name()`. |
| Assistant unavailable | Check deterministic assessment status first, then deployment opt-in, selected provider, origin/model configuration and sanitized connectivity state. | Deterministic evidence remains available when inference is disabled or unavailable. Never place a key in frontend variables. |
| Provider fallback or model failure | Inspect provider status and response state; verify an approved model is already available. The application does not download models. | Deterministic findings continue; enable inference only after data sharing and egress approval. |
| Confirmation rejected or expired | Read the action state and reason. Policy, token, target, evidence or revision may have changed since proposal. | Request a fresh proposal and re-review. Do not replay an old confirmation or assume a timeout means the action did not start; inspect action/run history first. |
| Kubernetes access fails | Check configured context/namespace and authorized read-only RBAC using approved `kubectl get` calls. Inspect pod logs and API reachability. Never copy tokens into a report. | Provider health and a fresh snapshot succeed with the expected scope. Credential renewal is a separate authorized process. |
| Integration configuration fails | Validate private JSON/configuration against `docs/configuration.md`, `docs/08-Telemetry-and-Observability.md` and deployment values schema. Check syntax, allowed origins, endpoint form and restart requirements. | The service reports configured/available with a recent check. Do not broaden permissions to silence an error. |
| Persistence problem | Check filesystem space, mount ownership, read-only mount status and backend error logs. Preserve a copy using the approved backup procedure before any repair. | A harmless authenticated read and an approved reversible application write/readback succeed. Escalate before DB replacement or deletion. |
| Validation failure | Read the first failed gate and its exact command/log path. Run the corresponding focused mode (`--backend`, `--frontend` or `--helm`) after diagnosis. | Correct the cause and run the required full validation. A skipped or timed-out gate is not a pass. |
| Container startup failure | Inspect image digest, entrypoint output, health state, mounted configuration and writable data mount. Avoid printing resolved Compose environment. | Correct approved configuration or image reference, restart the affected container and confirm readiness plus a health request. |
| Helm render/install issue | Run `./rs_validate_app.sh --helm`; compare values to `deploy/helm/ops/values.schema.json`. For a live evaluation, inspect release status/events read-only. | Render and schema gates pass; live correction or rollback requires the release authorization and procedure in `docs/helm.md`. |
| Fleet does not reconcile | Inspect Fleet bundle status, source revision, namespace and ownership boundaries using read-only Rancher/Kubernetes views. | Reconciliation reaches the intended reviewed revision. Do not create competing Fleet ownership or manually mutate resources to mask drift. |

## Safe repeat behavior

Health reads and status reads are safe to repeat. A discovery request is not a
read-only repeat: it creates a new run and can persist additional observations.
Integration checks make bounded external requests and should be repeated only
within the configured policy. Assistant inference may send approved, redacted
evidence to the selected provider and may incur provider cost. Assistant action
execution can alter application data or request discovery; inspect its durable
action state before retrying. Configuration changes may require a process
restart or redeployment, as described in the relevant configuration guide.

For system wiring, see [application flows](architecture/application-flows.md).
For operator invocation, see [validation and scripts](development.md#validation)
and the source headers under `scripts/`.

## Discovery fails or is cancelled

Inspect provider health, run status, sanitized error code and current
configuration. Confirm the selected provider remains enabled and any scope is
still approved. Cancellation is cooperative and can finish after the request;
check run history before retrying. A retry creates a new durable run and can
append observations. Recovery is verified by a terminal run result and a fresh
inventory timestamp, not by the button returning to idle.

## Persistence problem

Preserve the database and logs. Check file ownership, mount mode, available
disk and whether another writer is active. Do not remove SQLite files or
sidecars to clear an error. Escalate with sanitized error context and a backup
plan. After an approved correction, verify a read and an authorized,
non-destructive write/readback.
