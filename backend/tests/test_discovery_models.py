from datetime import datetime

import pytest
from pydantic import ValidationError

from app.discovery.models import (
    DiscoveryCapability,
    DiscoveryMode,
    ProviderHealth,
    ProviderHealthStatus,
    ProviderMetadata,
)


def make_metadata(**overrides):
    values = {
        "provider_id": "example",
        "name": "Example Discovery Provider",
        "description": "Synthetic provider for contract testing",
        "version": "0.1.0",
        "capabilities": {DiscoveryCapability.NETWORK_HOSTS},
        "discovery_modes": {DiscoveryMode.PASSIVE},
    }

    values.update(overrides)
    return ProviderMetadata(**values)


def make_health(**overrides):
    values = {
        "provider_id": "example",
        "provider_instance_id": "example-instance",
    }

    values.update(overrides)
    return ProviderHealth(**values)


def test_provider_metadata_defaults_to_agentless():
    metadata = make_metadata()

    assert metadata.agentless is True
    assert metadata.requires_credentials is False
    assert metadata.requires_elevated_privileges is False
    assert metadata.required_configuration == frozenset()


def test_provider_metadata_supports_multiple_capabilities():
    metadata = make_metadata(
        capabilities={
            DiscoveryCapability.NETWORK_HOSTS,
            DiscoveryCapability.NETWORK_NEIGHBORS,
        },
    )

    assert len(metadata.capabilities) == 2


def test_provider_metadata_supports_multiple_discovery_modes():
    metadata = make_metadata(
        discovery_modes={
            DiscoveryMode.PASSIVE,
            DiscoveryMode.ACTIVE,
        },
    )

    assert len(metadata.discovery_modes) == 2


@pytest.mark.parametrize(
    "field",
    ["provider_id", "name", "description", "version"],
)
def test_provider_metadata_rejects_empty_strings(field):
    with pytest.raises(ValidationError):
        make_metadata(**{field: "   "})


def test_provider_metadata_requires_capabilities():
    with pytest.raises(ValidationError):
        make_metadata(capabilities=set())


def test_provider_metadata_requires_discovery_modes():
    with pytest.raises(ValidationError):
        make_metadata(discovery_modes=set())


def test_provider_metadata_rejects_unknown_capabilities():
    with pytest.raises(ValidationError):
        make_metadata(capabilities={"unsupported-capability"})


def test_provider_metadata_rejects_unknown_discovery_modes():
    with pytest.raises(ValidationError):
        make_metadata(discovery_modes={"unsupported-mode"})


def test_provider_metadata_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        make_metadata(unexpected_field=True)


def test_provider_metadata_serialization_roundtrip():
    metadata = make_metadata(
        requires_credentials=True,
        required_configuration={"credential_reference"},
    )

    restored = ProviderMetadata.model_validate_json(metadata.model_dump_json())

    assert restored == metadata


def test_provider_health_defaults_to_unknown():
    health = make_health()

    assert health.status == ProviderHealthStatus.UNKNOWN
    assert health.message is None
    assert health.latency_ms is None


def test_provider_health_supports_healthy_status():
    health = make_health(
        status=ProviderHealthStatus.HEALTHY,
        latency_ms=12.5,
    )

    assert health.status == ProviderHealthStatus.HEALTHY
    assert health.latency_ms == 12.5


@pytest.mark.parametrize(
    "status",
    [
        ProviderHealthStatus.DEGRADED,
        ProviderHealthStatus.UNAVAILABLE,
        ProviderHealthStatus.MISCONFIGURED,
    ],
)
def test_unhealthy_provider_requires_diagnostic_message(status):
    with pytest.raises(ValidationError):
        make_health(status=status)


def test_unavailable_provider_accepts_diagnostic_message():
    health = make_health(
        status=ProviderHealthStatus.UNAVAILABLE,
        message="Provider endpoint unavailable",
    )

    assert health.status == ProviderHealthStatus.UNAVAILABLE
    assert health.message == "Provider endpoint unavailable"


def test_provider_health_rejects_negative_latency():
    with pytest.raises(ValidationError):
        make_health(latency_ms=-1)


def test_provider_health_rejects_naive_timestamp():
    with pytest.raises(ValidationError):
        make_health(checked_at=datetime(2026, 1, 1))


def test_provider_health_serialization_roundtrip():
    health = make_health(
        status=ProviderHealthStatus.HEALTHY,
        latency_ms=10.0,
    )

    restored = ProviderHealth.model_validate_json(health.model_dump_json())

    assert restored == health
