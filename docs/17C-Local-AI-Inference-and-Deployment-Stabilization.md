# Phase 17C — Local AI inference and deployment stabilization

Phase 17C addresses the conversational inference failure measured after the
private Phase 17B deployment. It changes application configuration and local
validation only. No live deployment, release, or inference acceptance is
claimed by this phase.

## Root cause and evidence

Ollama was reachable and produced valid JSON, but application turns were
cancelled at the configured 60-second ceiling. The optimized application
prompt still needed 14.69 seconds of prompt processing and generated about
13.94 tokens/second; a 604-token response had not completed at cancellation.
The original application request used a 15-second timeout. Cold model startup
could exceed 50 seconds. This identifies the application deadline as the
failure boundary; it does not establish live conversational acceptance.

The model was Qwen 3.5 4B on a 4 GB GTX 1650. Local direct inference improved
after reducing context from 65,536 to 8,192, offloading 19 of 33 layers and
reducing KV cache to 256 MiB. Direct JSON requests with thinking disabled
completed in 3.10–4.37 seconds, but the effect of `think=false` on the full
application prompt was not measured during this phase.

## Configuration contract

The backend accepts inference deadlines above zero through 300 seconds; the
existing 15-second default remains for existing installations. The private
homelab values overlay sets 180 seconds, one concurrent request, `think=false`,
`num_ctx=8192`, `num_predict=512`, and a five-minute Ollama keep-alive. These
settings are configurable and do not contain a homelab endpoint. Ollama-only
fields are sent only to Ollama. OpenAI remains opt-in and is never called by
the local profile.

The deadline bounds queue wait, provider inference, one approved read tool and
its refinement together. Client and same-origin proxy deadlines are 310 seconds
to allow the backend deadline plus response handling. Cancellation continues
to abort the turn before message or action persistence. Health assessment
coverage has its own budget and no longer follows the conversation evidence
limit.

## Evidence and privacy

Compute questions select current compute-node records first, deduplicate by
asset, and leave old sightings out of that focused result. Available names,
roles, readiness, capacity, allocatable values and source provenance remain
in the cited record. Comparisons use recorded capacity; ambiguous "biggest"
questions should state both CPU and memory where evidence does not support one
combined measure. Missing values remain unknown. Generic application logic
does not encode the homelab node names.

Provider logs include a generated request ID, provider/model, prompt byte
count, evidence count, elapsed time, stage and safe failure category. They
must not include prompts, evidence values, credentials, headers, or raw
provider error bodies. Deterministic fallback messages remain visibly marked
in the Assistant.

## Deployment correction checkpoint

The branch retains the reviewed deployment checkpoint: the ISSUE-126
unencrypted-Secret exception is opt-in and restricted to `roguespyder-eval`;
Ollama egress is scoped; Helm history and rollback commands are compatible;
database acceptance permits additive tables while preserving existing rows;
provider connectivity acceptance does not depend on model enumeration; and
readiness is sampled over time while recovered startup/readiness probe warnings
are handled explicitly. These checks do not certify Secret encryption. Issues
#118 and #126 remain open until their actual criteria are met.

## Troubleshooting

1. Check Assistant provider state. `reachable` from Ollama `/api/tags` proves
   endpoint reachability only, not successful generation.
2. Review backend structured inference logs by request ID. `timeout` includes
   a stage. Safe failure values distinguish connectivity, provider HTTP error,
   invalid JSON, incomplete generation, response-size violation, invalid
   evidence citation, invalid interpretation and invalid action proposal.
   Never enable raw prompt or provider-body logging.
3. Check model residency, available GPU memory, configured context and output
   limits, and the deployment's frontend/proxy deadline.
4. Confirm the response completed and passed JSON, citation and action checks.
   Truncated generation is a failure and must use deterministic fallback.

## Validation and acceptance

CI uses synthetic providers only. It must not require the live homelab, GPU,
Ollama, or paid inference. After a reviewed release is deployed by an operator,
human acceptance should verify: configured Ollama endpoint and model; a cold
start within the 180-second budget; a warm compute-node list with all current
nodes and citations; CPU and memory comparisons matching recorded capacity;
one follow-up turn; cancellation with no partial message/action commit; a
deliberately truncated response falling back; and safe correlated logs. This
acceptance is outstanding until performed against that release.

## Recovery and limitations

The phase does not deploy or alter persistent data. Roll back by deploying the
previous private chart/image version through the guarded deployment procedure;
conversation settings can also be restored to their former timeout and limits.
Inference remains optional, and deterministic health evidence remains
available without it. Hardware-dependent latency, output quality, long cold
starts, and exact model behavior remain live acceptance concerns.

The next proposed private application version is `0.1.0-alpha.3`, with Helm
chart `0.1.0-alpha.4`. Neither is published by this phase.
