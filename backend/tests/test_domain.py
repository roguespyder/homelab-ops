from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.domain.assets import Asset, AssetIdentifier, IdentifierType
from app.domain.observations import AssetObservation
from app.domain.relationships import AssetRelationship, RelationshipType


def make_identifier():
    return AssetIdentifier(
        identifier_type=IdentifierType.IPV4,
        value="192.0.2.10",
        scope="example-network",
    )


def test_asset_identifiers_are_unique():
    first = Asset(name="example")
    second = Asset(name="example")

    assert first.id != second.id


def test_asset_collection_defaults_are_independent():
    first = Asset(name="first")
    second = Asset(name="second")

    first.identifiers.append(make_identifier())

    assert second.identifiers == []


def test_asset_serialization_roundtrip():
    asset = Asset(
        name="example",
        identifiers=[make_identifier()],
    )

    assert Asset.model_validate_json(asset.model_dump_json()) == asset


def test_asset_rejects_empty_name():
    with pytest.raises(ValidationError):
        Asset(name="   ")


def test_asset_rejects_naive_timestamp():
    with pytest.raises(ValidationError):
        Asset(
            name="example",
            first_seen=datetime(2026, 1, 1),
        )


def test_asset_rejects_invalid_timestamp_order():
    now = datetime.now(UTC)

    with pytest.raises(ValidationError):
        Asset(
            name="example",
            first_seen=now,
            last_seen=now - timedelta(seconds=1),
        )


def test_observation_requires_identifiers():
    with pytest.raises(ValidationError):
        AssetObservation(
            provider_id="example",
            provider_instance_id="example-instance",
        )


def test_observation_rejects_empty_identifiers():
    with pytest.raises(ValidationError):
        AssetObservation(
            provider_id="example",
            provider_instance_id="example-instance",
            identifiers=[],
        )


@pytest.mark.parametrize("confidence", [-0.1, 1.1])
def test_observation_rejects_invalid_confidence(confidence):
    with pytest.raises(ValidationError):
        AssetObservation(
            provider_id="example",
            provider_instance_id="example-instance",
            identifiers=[make_identifier()],
            confidence=confidence,
        )


def test_observation_serialization_roundtrip():
    observation = AssetObservation(
        provider_id="example",
        provider_instance_id="example-instance",
        identifiers=[make_identifier()],
        confidence=0.95,
    )

    restored = AssetObservation.model_validate_json(observation.model_dump_json())

    assert restored == observation


def test_relationship_rejects_self_reference():
    asset = Asset(name="example")

    with pytest.raises(ValidationError):
        AssetRelationship(
            source_asset_id=asset.id,
            target_asset_id=asset.id,
            relationship_type=RelationshipType.MEMBER_OF,
            provider_id="example",
            provider_instance_id="example-instance",
        )


def test_relationship_serialization_roundtrip():
    source = Asset(name="source")
    target = Asset(name="target")

    relationship = AssetRelationship(
        source_asset_id=source.id,
        target_asset_id=target.id,
        relationship_type=RelationshipType.MEMBER_OF,
        provider_id="example",
        provider_instance_id="example-instance",
    )

    restored = AssetRelationship.model_validate_json(relationship.model_dump_json())

    assert restored == relationship
