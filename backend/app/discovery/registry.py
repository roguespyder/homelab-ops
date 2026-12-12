from app.discovery.provider import DiscoveryProvider


def _identity(provider_id: str, provider_instance_id: str) -> tuple[str, str]:
    for field, value in (
        ("provider_id", provider_id),
        ("provider_instance_id", provider_instance_id),
    ):
        if not isinstance(value, str) or not value or value != value.strip():
            raise ValueError(f"{field} must be a nonblank string without surrounding whitespace")
    return provider_id, provider_instance_id


class DiscoveryProviderRegistry:
    """Store providers by case-sensitive IDs that must remain stable while registered."""

    def __init__(self) -> None:
        self._providers: dict[tuple[str, str], DiscoveryProvider] = {}

    def register(self, provider: DiscoveryProvider) -> None:
        """Raise ValueError for an invalid or already registered identity."""
        key = _identity(provider.metadata.provider_id, provider.provider_instance_id)
        if key in self._providers:
            raise ValueError("Provider instance already registered")
        self._providers[key] = provider

    def get(self, provider_id: str, provider_instance_id: str) -> DiscoveryProvider:
        """Return the registered instance or raise KeyError if absent."""
        return self._providers[_identity(provider_id, provider_instance_id)]

    def list_providers(self) -> tuple[DiscoveryProvider, ...]:
        """Return a snapshot ordered by provider ID and then instance ID."""
        return tuple(self._providers[key] for key in sorted(self._providers))

    def remove(self, provider_id: str, provider_instance_id: str) -> DiscoveryProvider:
        """Remove and return the registered instance or raise KeyError if absent."""
        return self._providers.pop(_identity(provider_id, provider_instance_id))
