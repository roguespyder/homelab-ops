from typing import Protocol

from app.discovery.execution import DiscoveryContext, DiscoveryResult
from app.discovery.models import ProviderHealth, ProviderMetadata


class DiscoveryProvider(Protocol):
    """One independently configured discovery provider instance.

    metadata.provider_id and provider_instance_id must be nonblank strings
    without surrounding whitespace. Both IDs are case-sensitive and must
    remain stable while the instance is registered.
    """

    @property
    def metadata(self) -> ProviderMetadata:
        """Describe the provider and its capabilities without performing I/O."""
        ...

    @property
    def provider_instance_id(self) -> str:
        """Identify this configuration of the provider."""
        ...

    async def check_health(self) -> ProviderHealth:
        """Report this instance's readiness without starting discovery."""
        ...

    async def discover(self, context: DiscoveryContext) -> DiscoveryResult:
        """Honor the authorized scope and execution limits for this instance.

        Preserve the context's provider, instance and run IDs in the result
        and observations. Report expected failures as structured errors and
        propagate task cancellation.
        """
        ...
