import asyncio
from inspect import iscoroutinefunction
from typing import get_type_hints

import pytest

from app.discovery.execution import (
    DiscoveryContext,
    DiscoveryError,
    DiscoveryErrorCode,
    DiscoveryResult,
    DiscoveryRunStatus,
)
from app.discovery.models import (
    DiscoveryCapability,
    DiscoveryMode,
    ProviderHealth,
    ProviderHealthStatus,
    ProviderMetadata,
)
from app.discovery.provider import DiscoveryProvider
from app.domain.assets import AssetIdentifier, IdentifierType
from app.domain.base import utc_now
from app.domain.observations import AssetObservation


class SimulatedProvider:
    metadata = ProviderMetadata(
        provider_id="simulated",
        name="Simulated inventory",
        description="In-memory inventory for contract tests",
        version="1",
        capabilities=frozenset({DiscoveryCapability.HARDWARE_INVENTORY}),
        discovery_modes=frozenset({DiscoveryMode.PASSIVE}),
    )

    def __init__(self, instance_id: str, *, available: bool = True):
        self.provider_instance_id = instance_id
        self.available = available
        self.runs: list[DiscoveryContext] = []

    async def check_health(self) -> ProviderHealth:
        return ProviderHealth(
            provider_id=self.metadata.provider_id,
            provider_instance_id=self.provider_instance_id,
            status=ProviderHealthStatus.HEALTHY
            if self.available
            else ProviderHealthStatus.UNAVAILABLE,
            message=None if self.available else "Inventory unavailable",
        )

    async def discover(self, context: DiscoveryContext) -> DiscoveryResult:
        self.runs.append(context)
        started_at = utc_now()
        provenance = dict(
            provider_id=self.metadata.provider_id,
            provider_instance_id=self.provider_instance_id,
            discovery_run_id=context.discovery_run_id,
        )
        if not self.available:
            return DiscoveryResult(
                **provenance,
                started_at=started_at,
                status=DiscoveryRunStatus.FAILED,
                errors=[
                    DiscoveryError(
                        code=DiscoveryErrorCode.UNAVAILABLE, message="Inventory unavailable"
                    )
                ],
            )

        observation = AssetObservation(
            **provenance,
            identifiers=[AssetIdentifier(identifier_type=IdentifierType.PROVIDER_ID, value="item")],
        )
        return DiscoveryResult(
            **provenance,
            started_at=started_at,
            status=DiscoveryRunStatus.SUCCESS,
            observations=[observation],
        )


def make_context(provider: DiscoveryProvider) -> DiscoveryContext:
    return DiscoveryContext(
        provider_id=provider.metadata.provider_id,
        provider_instance_id=provider.provider_instance_id,
        max_concurrency=1,
        rate_limit_per_second=2,
    )


def test_protocol_exposes_typed_async_operations():
    assert iscoroutinefunction(DiscoveryProvider.check_health)
    assert get_type_hints(DiscoveryProvider.check_health) == {"return": ProviderHealth}
    assert iscoroutinefunction(DiscoveryProvider.discover)
    assert get_type_hints(DiscoveryProvider.discover) == {
        "context": DiscoveryContext,
        "return": DiscoveryResult,
    }


@pytest.mark.asyncio
async def test_health_is_instance_specific_and_does_not_start_discovery():
    simulated = SimulatedProvider("offline", available=False)
    provider: DiscoveryProvider = simulated
    health = await provider.check_health()

    assert health.provider_id == provider.metadata.provider_id
    assert health.provider_instance_id == "offline"
    assert health.status == ProviderHealthStatus.UNAVAILABLE
    assert health.message
    assert simulated.runs == []


@pytest.mark.asyncio
async def test_discovery_preserves_context_and_observation_provenance():
    simulated = SimulatedProvider("inventory")
    provider: DiscoveryProvider = simulated
    context = make_context(provider)
    original = context.model_copy(deep=True)

    result = await provider.discover(context)

    assert simulated.runs == [original]
    assert result.status == DiscoveryRunStatus.SUCCESS
    assert result.error_count == 0
    (observation,) = result.observations
    assert isinstance(observation, AssetObservation)
    for record in (result, observation):
        assert record.provider_id == original.provider_id
        assert record.provider_instance_id == original.provider_instance_id
        assert record.discovery_run_id == original.discovery_run_id


@pytest.mark.asyncio
async def test_concurrent_instances_report_independent_outcomes():
    offline: DiscoveryProvider = SimulatedProvider("offline", available=False)
    online: DiscoveryProvider = SimulatedProvider("online")
    failed, succeeded = await asyncio.gather(
        offline.discover(make_context(offline)),
        online.discover(make_context(online)),
    )

    assert failed.status == DiscoveryRunStatus.FAILED
    assert failed.provider_instance_id == "offline"
    assert failed.observation_count == 0
    assert failed.errors[0].code == DiscoveryErrorCode.UNAVAILABLE
    assert succeeded.status == DiscoveryRunStatus.SUCCESS
    assert succeeded.provider_instance_id == "online"
    assert succeeded.discovery_run_id != failed.discovery_run_id
    assert (await online.check_health()).status == ProviderHealthStatus.HEALTHY


@pytest.mark.asyncio
async def test_pending_discovery_propagates_cancellation():
    started = asyncio.Event()

    class WaitingProvider(SimulatedProvider):
        async def discover(self, context: DiscoveryContext) -> DiscoveryResult:
            started.set()
            await asyncio.Event().wait()
            return await super().discover(context)

    provider: DiscoveryProvider = WaitingProvider("waiting")
    task = asyncio.create_task(provider.discover(make_context(provider)))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
