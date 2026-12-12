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
