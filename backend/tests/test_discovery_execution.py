from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.discovery.execution import (
    DiscoveryContext,
    DiscoveryError,
    DiscoveryErrorCode,
    DiscoveryResult,
    DiscoveryRunStatus,
    DiscoveryScope,
)
from app.domain.assets import AssetIdentifier, IdentifierType
from app.domain.observations import AssetObservation


def make_context(**overrides):
    values = {
        "provider_id": "example",
        "provider_instance_id": "example-instance",
    }

    values.update(overrides)
    return DiscoveryContext(**values)


def make_observation(context, **overrides):
    values = {
        "provider_id": context.provider_id,
        "provider_instance_id": context.provider_instance_id,
        "discovery_run_id": context.discovery_run_id,
        "identifiers": [
            AssetIdentifier(
                identifier_type=IdentifierType.IPV4,
                value="192.0.2.10",
            ),
        ],
    }

    values.update(overrides)
    return AssetObservation(**values)


def make_error(**overrides):
    values = {
        "code": DiscoveryErrorCode.TIMEOUT,
        "message": "Discovery operation timed out",
        "retryable": True,
    }

    values.update(overrides)
    return DiscoveryError(**values)


def make_result(context=None, **overrides):
    context = context or make_context()

    values = {
        "discovery_run_id": context.discovery_run_id,
        "provider_id": context.provider_id,
        "provider_instance_id": context.provider_instance_id,
        "status": DiscoveryRunStatus.SUCCESS,
        "started_at": datetime.now(UTC),
    }

    values.update(overrides)
    return DiscoveryResult(**values)


def test_scope_denies_active_discovery_by_default():
    scope = DiscoveryScope()

    assert scope.active_discovery_enabled is False
    assert scope.allows_active_address("192.0.2.10") is False


def test_scope_requires_explicit_active_discovery_permission():
    scope = DiscoveryScope(
        authorized_networks=["192.0.2.0/24"],
    )

    assert scope.allows_active_address("192.0.2.10") is False


def test_scope_requires_authorized_networks():
    scope = DiscoveryScope(active_discovery_enabled=True)

    assert scope.allows_active_address("192.0.2.10") is False


def test_scope_allows_authorized_ipv4_address():
    scope = DiscoveryScope(
        active_discovery_enabled=True,
        authorized_networks=["192.0.2.0/24"],
    )

    assert scope.allows_active_address("192.0.2.10") is True
    assert scope.allows_active_address("198.51.100.10") is False


def test_scope_exclusions_override_authorization():
    scope = DiscoveryScope(
        active_discovery_enabled=True,
        authorized_networks=["192.0.2.0/24"],
        excluded_networks=["192.0.2.0/28"],
    )

    assert scope.allows_active_address("192.0.2.10") is False
    assert scope.allows_active_address("192.0.2.20") is True


def test_scope_supports_ipv6():
    scope = DiscoveryScope(
        active_discovery_enabled=True,
        authorized_networks=["2001:db8::/32"],
        excluded_networks=["2001:db8:1::/48"],
    )

    assert scope.allows_active_address("2001:db8:2::10") is True
    assert scope.allows_active_address("2001:db8:1::10") is False
    assert scope.allows_active_address("192.0.2.10") is False


def test_scope_rejects_invalid_network():
    with pytest.raises(ValidationError):
        DiscoveryScope(authorized_networks=["invalid-network"])


def test_context_generates_unique_run_ids():
    assert make_context().discovery_run_id != make_context().discovery_run_id


def test_context_defaults_to_restricted_discovery():
    context = make_context()

    assert context.scope.active_discovery_enabled is False
    assert context.scope.authorized_networks == ()
    assert context.timeout_seconds == 60.0
    assert context.max_concurrency == 4


@pytest.mark.parametrize(
    "field,value",
    [
        ("timeout_seconds", 0),
        ("timeout_seconds", -1),
        ("max_concurrency", 0),
        ("rate_limit_per_second", 0),
        ("rate_limit_per_second", -1),
    ],
)
def test_context_rejects_invalid_execution_limits(field, value):
    with pytest.raises(ValidationError):
        make_context(**{field: value})


def test_context_serialization_roundtrip():
    context = make_context(
        scope=DiscoveryScope(
            active_discovery_enabled=True,
            authorized_networks=["192.0.2.0/24"],
        ),
    )

    restored = DiscoveryContext.model_validate_json(context.model_dump_json())

    assert restored == context


def test_error_requires_nonempty_message():
    with pytest.raises(ValidationError):
        make_error(message="   ")


def test_result_supports_success_without_observations():
    result = make_result()

    assert result.observation_count == 0
    assert result.error_count == 0
    assert result.duration_seconds >= 0


def test_result_supports_successful_observations():
    context = make_context()

    result = make_result(
        context,
        observations=[make_observation(context)],
    )

    assert result.observation_count == 1
    assert result.error_count == 0


def test_result_supports_partial_discovery():
    context = make_context()

    result = make_result(
        context,
        status=DiscoveryRunStatus.PARTIAL,
        observations=[make_observation(context)],
        errors=[make_error()],
    )

    assert result.observation_count == 1
    assert result.error_count == 1


def test_result_supports_failed_discovery():
    result = make_result(
        status=DiscoveryRunStatus.FAILED,
        errors=[make_error()],
    )

    assert result.observation_count == 0
    assert result.error_count == 1


@pytest.mark.parametrize(
    "status",
    [
        DiscoveryRunStatus.PARTIAL,
        DiscoveryRunStatus.FAILED,
    ],
)
def test_unsuccessful_result_requires_errors(status):
    with pytest.raises(ValidationError):
        make_result(status=status)


def test_successful_result_rejects_errors():
    with pytest.raises(ValidationError):
        make_result(errors=[make_error()])


def test_partial_result_requires_observations():
    with pytest.raises(ValidationError):
        make_result(
            status=DiscoveryRunStatus.PARTIAL,
            errors=[make_error()],
        )


@pytest.mark.parametrize(
    "status",
    [
        DiscoveryRunStatus.FAILED,
        DiscoveryRunStatus.SKIPPED,
    ],
)
def test_failed_or_skipped_result_rejects_observations(status):
    context = make_context()

    with pytest.raises(ValidationError):
        make_result(
            context,
            status=status,
            observations=[make_observation(context)],
            errors=[make_error()],
        )


@pytest.mark.parametrize(
    "overrides",
    [
        {"provider_id": "different-provider"},
        {"provider_instance_id": "different-instance"},
        {"discovery_run_id": uuid4()},
        {"discovery_run_id": None},
    ],
)
def test_result_rejects_inconsistent_observation_provenance(overrides):
    context = make_context()

    with pytest.raises(ValidationError):
        make_result(
            context,
            observations=[make_observation(context, **overrides)],
        )


def test_result_rejects_invalid_timestamp_order():
    now = datetime.now(UTC)

    with pytest.raises(ValidationError):
        make_result(
            started_at=now,
            completed_at=now - timedelta(seconds=1),
        )


def test_result_calculates_execution_duration():
    now = datetime.now(UTC)

    result = make_result(
        started_at=now,
        completed_at=now + timedelta(seconds=2.5),
    )

    assert result.duration_seconds == 2.5


def test_result_serialization_roundtrip():
    context = make_context()

    result = make_result(
        context,
        status=DiscoveryRunStatus.PARTIAL,
        observations=[make_observation(context)],
        errors=[make_error()],
    )

    restored = DiscoveryResult.model_validate_json(result.model_dump_json())

    assert restored == result
