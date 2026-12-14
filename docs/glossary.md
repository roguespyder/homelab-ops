# RogueSpyder Ops glossary

Use these definitions when reading the UI, API responses and run records.

| Term | Meaning in this application |
| --- | --- |
| Asset | A durable domain identity in inventory. Its existence may be historical; it does not prove that it is currently reachable. |
| Candidate | A sighting or grouping of evidence that is not yet safe to treat as a verified asset. |
| Observation | A timestamped report from a provider, retained with its source, identifiers, confidence and discovery run where available. |
| Identifier | A typed value used to associate evidence, such as a UUID, MAC address, IP address, hostname or scoped Kubernetes key. |
| Provenance | The source provider, provider instance, observation time, run and supporting facts that explain where evidence came from. |
| Confidence | Provider-supplied strength metadata. It is not a probability unless a specific contract says so. |
| Reconciliation | The process that compares new observation identifiers with existing identities and updates inventory only when evidence supports that decision. |
| Verified identity | An asset association supported by strong, unambiguous identity evidence under the application's matching rules. |
| Ambiguous evidence | Evidence that can match more than one identity or conflicts with existing evidence. It is retained for review rather than forced into one identity. |
| Stale evidence | Previously recorded evidence older than the relevant freshness window. It remains historical evidence but may not describe current health. |
| Measured value | A valid numeric sample with its source, timestamp and unit. A measured zero is distinct from no sample. |
| Missing measurement | No usable sample was returned for the requested resource or time. It must not be converted to zero. |
| Invalid measurement | A sample that violates the expected type, range, denominator or consistency rules. It is displayed as unavailable. |
| Partial telemetry coverage | Some expected resources or samples are available, while others are missing, stale or unusable. |
| Ambiguous telemetry series | A metric series cannot be safely assigned to one inventory identity using scoped identifiers. |
| Historical restart | A cumulative restart count from the observed container history. It is not by itself evidence of current failure. |
| Current health | An assessment based on current or freshness-bounded readiness, lifecycle, endpoint or measurement evidence. |
| Discovery provider | A modular source that returns normalized observations or a scoped provider result. Providers can be enabled independently. |
| Integration | An optional configured external source or capability, such as Kubernetes, Prometheus, Alertmanager or an application health endpoint. |
| Discovery scope | The operator-authorized boundary and limits for a discovery execution. A connected network does not imply permission to scan it. |
| Passive discovery | Agentless collection of already available local or external state, without sending probes to discover unknown hosts. |
| Authorized active discovery | A network or service request explicitly approved for a named target scope with exclusions and limits. |
| Simulation | Deterministic synthetic data for development and automated acceptance. It does not prove live compatibility. |
| Evidence grounding | Linking a finding or answer to retained, timestamped source evidence rather than unsupported model claims. |
| Assistant action proposal | A typed, bounded application operation suggested by the Assistant. It is not executed until eligible confirmation. |
| Confirmation | An explicit operator approval that is revalidated against current policy, authorization, target and revision before execution. |
| Revision | A monotonically advanced version for editable metadata. A stale revision is rejected to avoid overwriting a newer change. |
| Audit record | A durable record of an Assistant proposal/action state and outcome. It is application history, not a substitute for an external compliance audit system. |
| R0 | Authorized read-only operations. |
| A1 | Explicitly confirmed, non-destructive application operations, such as requesting an approved discovery run or changing an eligible display name. |
| A2 | Tightly controlled destructive application operations. The current Assistant does not expose such capability. |
| I3 | Infrastructure mutation is prohibited. RogueSpyder Ops does not authorize the Assistant to change infrastructure. |
| Provider unavailable | The configured provider could not complete its bounded request. This differs from a valid empty result. |
| Snapshot | A point-in-time collection, especially for Kubernetes resource state. It can become stale between collection and display. |
| Scope key | A provider-specific namespace or cluster boundary included in identifiers to avoid joining same-named resources across environments. |

See [discovery](architecture/discovery.md), [telemetry](08-Telemetry-and-Observability.md),
[Assistant](architecture/intelligence.md) and
[security](architecture/security.md) for the contracts behind these terms.
