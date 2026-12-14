"""Keep local assessment independent of provider configuration, latency and failure."""

import asyncio
from typing import Literal
from uuid import UUID, uuid4

from app.domain.base import DomainModel, utc_now
from app.intelligence.evidence import Assessment, Intent, Question, assess, collect
from app.intelligence.providers import (
    HTTPProvider,
    Interpretation,
    Provider,
    bounded,
    configured,
    validate,
)


class Status(DomainModel):
    """Process-local configuration and last completed attempt, without a live probe."""

    provider: Literal["disabled", "openai", "ollama", "invalid"]
    availability: Literal["disabled", "unverified", "available", "unavailable"]
    deterministic: bool = True
    max_question_length: int
    model: str | None = None


class Answer(DomainModel):
    """Keep citations, fallback and the original assessment in one request snapshot."""

    request_id: UUID
    intent: Intent
    assessment: Assessment
    provider: Status
    fallback: bool
    fallback_reason: Literal["configuration", "evidence", "provider"] | None
    context_omitted: int
    interpretation: Interpretation | None = None


class Intelligence:
    """One instance per application lifespan with its own inference concurrency limit."""

    def __init__(self, state, provider: Provider | None = None, *, settings=None, slots=None):
        self.state = state
        self.settings = s = settings or state.settings
        self.provider = provider or HTTPProvider(s)
        self.slots = slots or asyncio.Semaphore(s.intelligence_concurrency)
        name = s.intelligence_provider
        if name not in ("ollama", "openai", "disabled"):
            name = "invalid"
        self.ready = configured(s)
        self.status = Status(
            provider=name,
            model=(s.intelligence_model or None) if name in ("ollama", "openai") else None,
            max_question_length=s.intelligence_max_question_length,
            availability="disabled"
            if s.demo_enabled or not s.intelligence_enabled or name == "disabled"
            else "unverified"
            if self.ready
            else "unavailable",
        )

    async def health(self, intent: Intent = "summary") -> Assessment:
        """Use a common collection time for freshness across independent sources."""
        now = utc_now()
        items, gaps = await collect(self.state, now)
        return assess(items, gaps, now, intent, self.state.settings.intelligence_max_evidence_items)

    async def ask(self, question: Question) -> Answer:
        """Finish the assessment before inference so every fallback can return it intact."""
        s = self.settings
        intent = question.intent()
        assessment = await self.health(intent)
        context = bounded(intent, assessment, s.intelligence_max_context_size)
        interpretation = None
        status = self.status.model_copy()
        # Avoid a request when all possible suggestions would be unsupported.
        eligible = any(i.signal != "healthy" for i in context.evidence) or not (
            context.omitted or context.partial
        )
        reason = None
        if status.availability != "disabled" and not self.ready:
            reason = "configuration"
        elif self.ready and (not context.evidence or not eligible):
            reason = "evidence"
        elif self.ready:
            try:
                # Queueing consumes the same deadline. Cancellation releases
                # the slot and propagates on shutdown instead of becoming fallback.
                async with asyncio.timeout(s.intelligence_timeout_seconds):
                    async with self.slots:
                        result = await self.provider.infer(context)
                        validate(result, context)
                        interpretation = result
                status.availability = "available"
            except Exception:
                reason = "provider"
                status.availability = "unavailable"
            self.status = status
        return Answer(
            request_id=uuid4(),
            intent=intent,
            assessment=assessment,
            provider=status,
            context_omitted=context.omitted if self.ready else 0,
            interpretation=interpretation,
            fallback=reason is not None,
            fallback_reason=reason,
        )
