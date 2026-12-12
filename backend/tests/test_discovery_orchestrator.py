import asyncio
from uuid import uuid4

import pytest

from app.discovery.execution import (
    DiscoveryContext,
    DiscoveryErrorCode,
    DiscoveryRunStatus,
    DiscoveryScope,
)
from app.discovery.orchestrator import DiscoveryOrchestrator
from app.discovery.registry import DiscoveryProviderRegistry
from tests.simulated_provider import SimulatedProvider, make_context


def orchestrator(*providers, limit=2):
    registry = DiscoveryProviderRegistry()
    for provider in providers:
        registry.register(provider)
    return DiscoveryOrchestrator(registry, max_concurrent_providers=limit)


class WaitingProvider(SimulatedProvider):
    def __init__(self, instance_id):
        super().__init__(instance_id)
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.cleaned = asyncio.Event()

    async def discover(self, context):
        self.started.set()
        try:
            await self.release.wait()
            return await super().discover(context)
        finally:
            self.cleaned.set()


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_invalid_limit(limit):
    with pytest.raises(ValueError):
        orchestrator(limit=limit)


@pytest.mark.asyncio
async def test_single_preserves_scope_limits_and_provenance():
    provider = SimulatedProvider("inventory")
    context = make_context(provider)
    context.scope = DiscoveryScope(
        active_discovery_enabled=True,
        authorized_networks=("127.0.0.0/8",),
        excluded_networks=("127.0.0.1/32",),
    )
    context.timeout_seconds = 7
    original = context.model_copy(deep=True)
    result = await orchestrator(provider).execute(context)
    assert provider.runs == [original]
    assert provider.runs[0].scope is not context.scope
    assert result.status == DiscoveryRunStatus.SUCCESS
    (observation,) = result.observations
    for record in (result, observation):
        assert record.provider_id == original.provider_id
        assert record.provider_instance_id == original.provider_instance_id
        assert record.discovery_run_id == original.discovery_run_id


@pytest.mark.asyncio
async def test_shared_limit_and_request_order_across_instances():
    first, second, third = (WaitingProvider(name) for name in ("z", "a", "b"))
    runner = orchestrator(first, second, third)
    async with asyncio.timeout(5):
        batch = asyncio.create_task(runner.execute_many(map(make_context, (first, second))))
        await first.started.wait()
        await second.started.wait()
        request = make_context(third)
        single = asyncio.create_task(runner.execute(request))
        await asyncio.sleep(0)
        assert not third.started.is_set()
        request.scope.active_discovery_enabled = True
        second.release.set()
        await third.started.wait()
        assert second.cleaned.is_set()
        assert not first.cleaned.is_set()
        third.release.set()
        first.release.set()
        results = await batch
        assert [r.provider_instance_id for r in results] == ["z", "a"]
        assert (await single).status == DiscoveryRunStatus.SUCCESS
        assert third.runs[0].scope == DiscoveryScope()


@pytest.mark.asyncio
async def test_isolated_failures_and_structured_provider_error():
    class Broken(SimulatedProvider):
        async def discover(self, context):
            raise RuntimeError("private diagnostic")

    broken = Broken("broken")
    offline = SimulatedProvider("offline", available=False)
    good = SimulatedProvider("good")
    unknown = DiscoveryContext(provider_id="other", provider_instance_id="good")
    results = await orchestrator(broken, offline, good).execute_many(
        [unknown, make_context(broken), make_context(offline), make_context(good)]
    )
    missing, failed, structured, success = results
    assert missing.errors[0].code == DiscoveryErrorCode.UNAVAILABLE
    assert missing.discovery_run_id == unknown.discovery_run_id
    assert failed.errors[0].code == DiscoveryErrorCode.INTERNAL
    assert "private diagnostic" not in failed.model_dump_json()
    assert structured.errors[0].message == "Inventory unavailable"
    assert success.status == DiscoveryRunStatus.SUCCESS
    assert len(good.runs) == 1


@pytest.mark.asyncio
async def test_same_instance_calls_can_overlap():
    barrier = asyncio.Barrier(2)

    class ReentrantProvider(SimulatedProvider):
        async def discover(self, context):
            await barrier.wait()
            return await super().discover(context)

    provider = ReentrantProvider("shared")
    requests = [make_context(provider), make_context(provider)]
    async with asyncio.timeout(5):
        results = await orchestrator(provider, limit=2).execute_many(requests)
    assert all(result.status == DiscoveryRunStatus.SUCCESS for result in results)
    assert [r.discovery_run_id for r in results] == [r.discovery_run_id for r in requests]


@pytest.mark.asyncio
async def test_timeout_discards_result_after_suppressed_cancellation():
    class LateProvider(SimulatedProvider):
        async def discover(self, context):
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                return await super().discover(context)

    provider = LateProvider("late")
    context = make_context(provider)
    context.timeout_seconds = 0.01
    result = await orchestrator(provider).execute(context)
    assert provider.runs
    assert result.status == DiscoveryRunStatus.FAILED
    assert result.errors[0].code == DiscoveryErrorCode.TIMEOUT
    assert not result.observations


@pytest.mark.asyncio
async def test_timeout_cleans_up_and_releases_slot():
    waiting = WaitingProvider("waiting")
    good = SimulatedProvider("good")
    context = make_context(waiting)
    context.timeout_seconds = 0.01
    async with asyncio.timeout(5):
        failed, success = await orchestrator(waiting, good, limit=1).execute_many(
            [context, make_context(good)]
        )
    assert waiting.cleaned.is_set()
    assert failed.status == DiscoveryRunStatus.FAILED
    assert failed.errors[0].code == DiscoveryErrorCode.TIMEOUT
    assert success.status == DiscoveryRunStatus.SUCCESS


@pytest.mark.asyncio
async def test_caller_cancellation_drains_active_and_queued_tasks():
    providers = [WaitingProvider(str(i)) for i in range(3)]
    runner = orchestrator(*providers)
    async with asyncio.timeout(5):
        batch = asyncio.create_task(runner.execute_many(map(make_context, providers)))
        await providers[0].started.wait()
        await providers[1].started.wait()
        batch.cancel()
        with pytest.raises(asyncio.CancelledError):
            await batch
        assert all(provider.cleaned.is_set() for provider in providers[:2])
        assert not providers[2].started.is_set()
        providers[2].release.set()
        await runner.execute(make_context(providers[2]))
        assert len(providers[2].runs) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["provider_id", "provider_instance_id", "discovery_run_id"])
async def test_rejects_internally_consistent_result_for_another_request(field):
    class WrongRequest(SimulatedProvider):
        async def discover(self, context):
            setattr(context, field, uuid4() if field == "discovery_run_id" else "other")
            result = await super().discover(context)
            setattr(result.observations[0], field, getattr(context, field))
            setattr(result, field, getattr(context, field))
            return result

    provider = WrongRequest("wrong")
    request = make_context(provider)
    original = request.model_copy(deep=True)
    result = await orchestrator(provider).execute(request)
    assert request == original
    assert getattr(result, field) == getattr(original, field)
    assert result.errors[0].code == DiscoveryErrorCode.INVALID_RESPONSE
    assert not result.observations


@pytest.mark.asyncio
@pytest.mark.parametrize("corruption", ["run", "identifiers", "type"])
async def test_revalidates_nested_observations(corruption):
    class Invalid(SimulatedProvider):
        async def discover(self, context):
            result = await super().discover(context)
            if corruption == "run":
                result.observations[0].discovery_run_id = uuid4()
            elif corruption == "identifiers":
                result.observations[0].identifiers.clear()
            else:
                result.observations.append(None)
            return result

    provider = Invalid("invalid")
    result = await orchestrator(provider).execute(make_context(provider))
    assert result.errors[0].code == DiscoveryErrorCode.INVALID_RESPONSE
    assert not result.observations


@pytest.mark.asyncio
async def test_empty_batch():
    assert await orchestrator().execute_many([]) == ()
