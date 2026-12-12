"""A fixed, local inventory for exercising the ordinary discovery pipeline."""

import asyncio

from app.discovery.execution import DiscoveryContext, DiscoveryResult, DiscoveryRunStatus
from app.discovery.models import (
    DiscoveryCapability,
    DiscoveryMode,
    ProviderHealth,
    ProviderHealthStatus,
    ProviderMetadata,
)
from app.domain.assets import AssetIdentifier, AssetStatus, AssetType, IdentifierType
from app.domain.base import utc_now
from app.domain.observations import AssetObservation

DEVICES = (
    ("Gateway", AssetType.ROUTER),
    ("Switch", AssetType.SWITCH),
    ("Access point", AssetType.ACCESS_POINT),
    ("Compute", AssetType.COMPUTE_NODE),
    ("Vault", AssetType.STORAGE),
    ("Catalog", AssetType.SERVICE),
)


class DemoProvider:
    provider_instance_id = "example"
    metadata = ProviderMetadata(
        provider_id="simulated",
        name="Simulated inventory",
        version="1",
        description="Six fictional assets with no network access",
        capabilities=frozenset(
            {DiscoveryCapability.HARDWARE_INVENTORY, DiscoveryCapability.SERVICE_DISCOVERY}
        ),
        discovery_modes=frozenset({DiscoveryMode.PASSIVE}),
    )

    async def check_health(self) -> ProviderHealth:
        return ProviderHealth(
            provider_id=self.metadata.provider_id,
            provider_instance_id=self.provider_instance_id,
            status=ProviderHealthStatus.HEALTHY,
        )

    async def discover(self, context: DiscoveryContext) -> DiscoveryResult:
        started = utc_now()
        provenance = dict(
            provider_id=context.provider_id,
            provider_instance_id=context.provider_instance_id,
            discovery_run_id=context.discovery_run_id,
        )
        # Leave a cancellable interval so the running state is visible in the UI.
        await asyncio.sleep(1)
        observations = [
            AssetObservation(
                **provenance,
                name=f"Simulated {name}",
                asset_type=kind,
                status=AssetStatus.ONLINE,
                manufacturer="Example Works",
                model=f"Series {i}",
                identifiers=[
                    AssetIdentifier(
                        identifier_type=IdentifierType.PROVIDER_ID,
                        value=kind.value,
                        scope="demo-v1",
                    )
                ],
            )
            for i, (name, kind) in enumerate(DEVICES, 1)
        ]
        return DiscoveryResult(
            **provenance,
            started_at=started,
            status=DiscoveryRunStatus.SUCCESS,
            observations=observations,
        )
