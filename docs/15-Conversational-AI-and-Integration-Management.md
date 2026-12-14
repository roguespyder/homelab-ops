# Phase 15 — Conversational AI and Integration Management

> Reconstructed from issue #137 and merged PR #141. Implementation is
> historical; remaining live acceptance is still open.

## Overview

Phase 15 added persistent Assistant conversations, evidence-grounded
follow-ups, optional Ollama/OpenAI configuration and integration status/check
workflows. Discovery remains useful without AI. Provider selection is bounded
by deployment policy and providers remain disabled unless explicitly enabled.

## Verified implementation and data flow

`backend/app/intelligence/` retrieves bounded evidence, applies privacy
filtering, calls an optional configured inference provider and validates the
response. Conversations and action records use the persistence layer. Frontend
workflows are `AssistantPage`, `Conversations` and `ProviderSettings`. Discovery
and eligible integration operations are proposed actions and require explicit
confirmation. The API and exact consumer paths are in
[application flows](architecture/application-flows.md).

The PR #141 checkpoint comment records local validation of 461 backend tests,
61 Playwright tests, simulated full-stack acceptance and eight Helm profiles
across 15 gates; it also says human/live acceptance and merge were pending at
that checkpoint. PR #141 later merged on 2026-12-14. That checkpoint result is
historical, not Phase 16B validation.

## Safety and limitations

The Assistant cannot grant itself authorization. Model responses and
observations are untrusted. Inference is optional and can disclose approved,
redacted evidence to an external provider; OpenAI use can incur charges. No
model download or provider call is part of this documentation phase. Actual
live Ollama/OpenAI acceptance remains outstanding per issue #137 and related
issue #128.

## Related records

[Issue #137](https://github.com/roguespyder/homelab-ops/issues/137),
[PR #141](https://github.com/roguespyder/homelab-ops/pull/141),
[intelligence architecture](architecture/intelligence.md),
[configuration](configuration.md#assistant).
