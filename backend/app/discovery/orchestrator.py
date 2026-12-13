import asyncio
from collections.abc import Iterable
from datetime import datetime

from app.discovery.execution import (
    DiscoveryContext,
    DiscoveryError,
    DiscoveryErrorCode,
    DiscoveryResult,
    DiscoveryRunStatus,
)
from app.discovery.registry import DiscoveryProviderRegistry
from app.domain.base import utc_now


def _failure(
    context: DiscoveryContext, started_at: datetime, code: DiscoveryErrorCode, message: str
) -> DiscoveryResult:
    return DiscoveryResult(
        provider_id=context.provider_id,
        provider_instance_id=context.provider_instance_id,
        discovery_run_id=context.discovery_run_id,
        started_at=started_at,
        status=DiscoveryRunStatus.FAILED,
        errors=[DiscoveryError(code=code, message=message)],
    )


class DiscoveryOrchestrator:
    """Execute explicit requests on one event loop with a shared provider limit."""

    def __init__(self, registry: DiscoveryProviderRegistry, *, max_concurrent_providers: int):
        if type(max_concurrent_providers) is not int or max_concurrent_providers < 1:
            raise ValueError("max_concurrent_providers must be a positive integer")
        self._registry = registry
        self._slots = asyncio.Semaphore(max_concurrent_providers)

    async def execute(self, context: DiscoveryContext) -> DiscoveryResult:
        """Snapshot authorization before waiting for a provider slot."""
        return await self._execute(context.model_copy(deep=True))

    async def execute_many(
        self, contexts: Iterable[DiscoveryContext]
    ) -> tuple[DiscoveryResult, ...]:
        """Drain all child tasks and return results in request order."""
        requests = [context.model_copy(deep=True) for context in contexts]
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(self._execute(request)) for request in requests]
        return tuple(task.result() for task in tasks)

    async def _execute(self, request: DiscoveryContext) -> DiscoveryResult:
        async with self._slots:
            started_at = utc_now()
            try:
                provider = self._registry.get(request.provider_id, request.provider_instance_id)
            except KeyError:
                return _failure(
                    request, started_at, DiscoveryErrorCode.UNAVAILABLE, "Provider not registered"
                )

            try:
                async with asyncio.timeout(request.timeout_seconds) as deadline:
                    result = await provider.discover(request.model_copy(deep=True))
                if deadline.expired():
                    raise TimeoutError
            except TimeoutError:
                return _failure(
                    request, started_at, DiscoveryErrorCode.TIMEOUT, "Provider timed out"
                )
            except Exception:
                # Provider exception text may contain credentials or raw responses.
                return _failure(
                    request, started_at, DiscoveryErrorCode.INTERNAL, "Provider execution failed"
                )

            try:
                if not isinstance(result, DiscoveryResult):
                    raise TypeError
                # Rebuild mutable nested models and run the observation provenance validator.
                validated = DiscoveryResult.model_validate(result.model_dump(warnings="error"))
                if (
                    validated.reconciliation is not None
                    or validated.provider_id != request.provider_id
                    or validated.provider_instance_id != request.provider_instance_id
                    or validated.discovery_run_id != request.discovery_run_id
                ):
                    raise ValueError
            except Exception:
                return _failure(
                    request,
                    started_at,
                    DiscoveryErrorCode.INVALID_RESPONSE,
                    "Invalid provider result",
                )
            return validated
