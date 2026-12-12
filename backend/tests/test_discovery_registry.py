from unittest.mock import AsyncMock

import pytest

from app.discovery.models import DiscoveryCapability, DiscoveryMode, ProviderMetadata
from app.discovery.provider import DiscoveryProvider
from app.discovery.registry import DiscoveryProviderRegistry


class StubProvider:
    def __init__(self, provider_id: str, instance_id: str):
        self.metadata = ProviderMetadata(
            provider_id=provider_id,
            name="Stub",
            description="Registry test provider",
            version="1",
            capabilities=frozenset({DiscoveryCapability.HARDWARE_INVENTORY}),
            discovery_modes=frozenset({DiscoveryMode.PASSIVE}),
        )
        self.provider_instance_id = instance_id
        self.check_health = AsyncMock()
        self.discover = AsyncMock()


def test_composite_lookup_sorted_snapshot_and_independent_removal():
    registry = DiscoveryProviderRegistry()
    first = StubProvider("alpha", "one")
    second = StubProvider("alpha", "two")
    third = StubProvider("beta", "one")
    assert registry.list_providers() == ()
    for provider in (third, second, first):
        registry.register(provider)

    snapshot = registry.list_providers()
    for provider in snapshot:
        assert (
            registry.get(provider.metadata.provider_id, provider.provider_instance_id) is provider
        )

    assert registry.remove("alpha", "one") is first
    assert registry.list_providers() == (second, third)
    assert snapshot == (first, second, third)
    replacement = StubProvider("alpha", "one")
    registry.register(replacement)
    assert registry.get("alpha", "one") is replacement
    for provider in (*snapshot, replacement):
        provider.check_health.assert_not_called()
        provider.discover.assert_not_called()


def test_duplicate_rejection_preserves_original():
    registry = DiscoveryProviderRegistry()
    original: DiscoveryProvider = StubProvider("alpha", "one")
    registry.register(original)
    for duplicate in (original, StubProvider("alpha", "one")):
        with pytest.raises(ValueError, match="already registered"):
            registry.register(duplicate)
    assert registry.list_providers() == (original,)
    assert registry.get("alpha", "one") is original
    assert registry.remove("alpha", "one") is original


def test_registries_are_independent():
    left = DiscoveryProviderRegistry()
    right = DiscoveryProviderRegistry()
    provider = StubProvider("alpha", "one")
    left.register(provider)
    assert right.list_providers() == ()
    right.register(provider)
    left.remove("alpha", "one")
    assert right.get("alpha", "one") is provider


@pytest.mark.parametrize("key", [("Alpha", "one"), ("alpha", "One")])
def test_missing_identity_raises_key_error_without_mutation(key):
    registry = DiscoveryProviderRegistry()
    provider = StubProvider("alpha", "one")
    registry.register(provider)
    for operation in (registry.get, registry.remove):
        with pytest.raises(KeyError) as error:
            operation(*key)
        assert error.value.args == (key,)
    assert registry.list_providers() == (provider,)


@pytest.mark.parametrize(
    "invalid", [None, 42, "", " \t\n", " alpha", "alpha ", "\talpha", "alpha\n"]
)
@pytest.mark.parametrize("field", ["provider_id", "provider_instance_id"])
def test_invalid_identity_rejected_by_all_operations(field, invalid):
    registry = DiscoveryProviderRegistry()
    original = StubProvider("alpha", "alpha")
    registry.register(original)
    provider = StubProvider("alpha", "alpha")
    if field == "provider_id":
        # Simulate a provider bypassing metadata validation.
        provider.metadata = provider.metadata.model_copy(update={field: invalid})
    else:
        provider.provider_instance_id = invalid

    key = (provider.metadata.provider_id, provider.provider_instance_id)
    with pytest.raises(ValueError, match=field):
        registry.register(provider)
    assert (provider.metadata.provider_id, provider.provider_instance_id) == key
    for operation in (registry.get, registry.remove):
        with pytest.raises(ValueError, match=field):
            operation(*key)
    assert registry.list_providers() == (original,)
