import asyncio
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.discovery.execution import (
    DiscoveryContext,
    DiscoveryError,
    DiscoveryErrorCode,
    DiscoveryResult,
    DiscoveryRunStatus,
    DiscoveryScope,
    ReconciliationCounts,
)
from app.discovery.models import DiscoveryMode, ProviderHealth, ProviderHealthStatus
from app.discovery.orchestrator import DiscoveryOrchestrator
from app.discovery.registry import DiscoveryProviderRegistry
from app.domain.base import DomainModel
from app.inventory.reconcile import Conflict, reconcile
from app.persistence.contracts import Repositories, Store

type Key = tuple[str, str]


class Policy(DomainModel):
    enabled: bool = False
    interval_seconds: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    timeout_seconds: float = Field(default=60, gt=0, allow_inf_nan=False)
    scope: DiscoveryScope = Field(default_factory=DiscoveryScope)
    max_concurrency: int = Field(default=4, ge=1)
    rate_limit_per_second: float | None = Field(default=None, gt=0, allow_inf_nan=False)


class Busy(Exception):
    pass


@dataclass
class _Job:
    context: DiscoveryContext
    state: Literal["requested", "running", "saving"] = "requested"
    execution: asyncio.Task[DiscoveryResult] | None = None
    cancelled: bool = False


def _outcome(context: DiscoveryContext, status: DiscoveryRunStatus) -> DiscoveryResult:
    return DiscoveryResult(
        provider_id=context.provider_id,
        provider_instance_id=context.provider_instance_id,
        discovery_run_id=context.discovery_run_id,
        started_at=context.requested_at,
        status=status,
        errors=[
            DiscoveryError(code=DiscoveryErrorCode.INTERNAL, message="Inventory processing failed")
        ]
        if status == DiscoveryRunStatus.FAILED
        else [],
    )


def _persist(repo: Repositories, result: DiscoveryResult) -> None:
    if result.status in (DiscoveryRunStatus.SUCCESS, DiscoveryRunStatus.PARTIAL):
        reconciled = unresolved = conflicting = 0
        errors = list(result.errors)
        for observation in result.observations:
            resolution = reconcile(repo, observation)
            if resolution.asset_id is not None:
                reconciled += 1
            elif resolution.conflict in (Conflict.WEAK, Conflict.UNRESOLVED):
                unresolved += 1
            else:
                conflicting += 1
                if resolution.conflict == Conflict.REPLAY:
                    errors.append(
                        DiscoveryError(
                            code=DiscoveryErrorCode.INVALID_RESPONSE,
                            message="Observation ID reused with different evidence",
                        )
                    )
        result = DiscoveryResult.model_validate(
            {
                **result.model_dump(),
                "status": DiscoveryRunStatus.PARTIAL if conflicting else result.status,
                "errors": errors,
                "reconciliation": ReconciliationCounts(
                    reconciled=reconciled, unresolved=unresolved, conflicting=conflicting
                ),
            }
        )
    repo.record(result)


class DiscoveryService:
    def __init__(
        self,
        registry: DiscoveryProviderRegistry,
        store: Store,
        policies: Mapping[Key, Policy],
        *,
        slots: int = 4,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self.registry = registry
        self.store = store
        self._policies = {k: Policy.model_validate(p.model_dump()) for k, p in policies.items()}
        self._instances = {
            (p.metadata.provider_id, p.provider_instance_id): p for p in registry.list_providers()
        }
        execution_registry = DiscoveryProviderRegistry()
        for instance in self._instances.values():
            execution_registry.register(instance)
        self._engine = DiscoveryOrchestrator(execution_registry, max_concurrent_providers=slots)
        self._sleep = sleep
        self._jobs: dict[UUID, _Job] = {}
        self._tasks: dict[UUID, asyncio.Task[None]] = {}
        self._busy: set[Key] = set()
        self._timers: list[asyncio.Task[None]] = []
        self._lost: deque[UUID] = deque(maxlen=100)
        self._closed = False

    def enabled(self, key: Key) -> bool:
        provider = self.registry.get(*key)
        policy = self._policies.get(key)
        if not policy or not policy.enabled or self._instances.get(key) is not provider:
            return False
        if DiscoveryMode.ACTIVE in provider.metadata.discovery_modes:
            return policy.scope.active_discovery_enabled and bool(policy.scope.authorized_networks)
        return True

    async def health(self, key: Key) -> ProviderHealthStatus:
        return (await self.health_details(key))[0]

    async def health_details(self, key: Key) -> tuple[ProviderHealthStatus, ProviderHealth | None]:
        if not self.enabled(key):
            return ProviderHealthStatus.DISABLED, None
        try:
            async with asyncio.timeout(self._policies[key].timeout_seconds):
                response = await self.registry.get(*key).check_health()
                health = ProviderHealth.model_validate(response.model_dump())
                if (health.provider_id, health.provider_instance_id) == key:
                    return health.status, health
        except Exception:
            pass
        return ProviderHealthStatus.UNAVAILABLE, None

    def policy(self, key: Key) -> Policy:
        """Return the effective policy only for an authorized, enabled instance."""
        if self._closed or not self.enabled(key):
            raise PermissionError
        return self._policies[key].model_copy(deep=True)

    def request_batch(self, expected: Mapping[Key, Policy]) -> list[UUID]:
        """Preflight all approved targets before scheduling any work on this loop."""
        for key, policy in expected.items():
            if self.policy(key) != policy:
                raise PermissionError
            if key in self._busy:
                raise Busy
        return [self.request(key) for key in expected]

    def request(self, key: Key) -> UUID:
        if self._closed or not self.enabled(key):
            raise PermissionError
        if key in self._busy:
            raise Busy
        policy = self._policies[key]
        context = DiscoveryContext(
            provider_id=key[0],
            provider_instance_id=key[1],
            **policy.model_dump(exclude={"enabled", "interval_seconds"}),
        )
        run = context.discovery_run_id
        self._busy.add(key)
        self._jobs[run] = job = _Job(context)
        self._tasks[run] = asyncio.create_task(self._drive(key, job))
        return run

    def status(self, run: UUID) -> str | None:
        if run in self._lost:
            return "storage_failed"
        return self._jobs[run].state if run in self._jobs else None

    async def wait(self, run: UUID) -> None:
        if task := self._tasks.get(run):
            await asyncio.shield(task)

    def cancel(self, run: UUID) -> bool:
        job = self._jobs.get(run)
        if not job or job.state == "saving" or job.cancelled:
            return False
        job.cancelled = True
        if job.execution:
            job.execution.cancel()
        return True

    async def _drive(self, key: Key, job: _Job) -> None:
        ctx = job.context
        run = ctx.discovery_run_id
        try:
            try:
                if not job.cancelled:
                    job.state = "running"
                    job.execution = asyncio.create_task(self._engine.execute(ctx))
                    result = await job.execution
                if job.cancelled:
                    result = _outcome(ctx, DiscoveryRunStatus.CANCELLED)
            except asyncio.CancelledError:
                result = _outcome(ctx, DiscoveryRunStatus.CANCELLED)
            except Exception:
                result = _outcome(ctx, DiscoveryRunStatus.FAILED)
            job.state = "saving"
            try:
                await self.store.transact(lambda r: _persist(r, result))
            except Exception:
                failed = _outcome(ctx, DiscoveryRunStatus.FAILED)
                try:
                    await self.store.transact(lambda r: r.record(failed))
                except Exception:
                    self._lost.append(run)
        finally:
            self._busy.remove(key)
            self._jobs.pop(run)
            self._tasks.pop(run)

    async def _periodic(self, key: Key, interval: float) -> None:
        while not self._closed:
            await self._sleep(interval)
            try:
                run = self.request(key)
            except (Busy, KeyError, PermissionError):
                continue
            await self.wait(run)

    async def start(self, *, scheduled: bool = False) -> None:
        await self.store.transact(lambda repo: None)
        if scheduled and not self._timers:
            for key, policy in self._policies.items():
                if key in self._instances and policy.interval_seconds and self.enabled(key):
                    self._timers.append(
                        asyncio.create_task(self._periodic(key, policy.interval_seconds))
                    )

    async def close(self) -> None:
        self._closed = True
        for timer in self._timers:
            timer.cancel()
        for run in self._jobs:
            self.cancel(run)
        await asyncio.gather(*self._timers, *self._tasks.values(), return_exceptions=True)
        self._timers.clear()
        await self.store.close()
