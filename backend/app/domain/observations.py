from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field, JsonValue

from app.domain.assets import (
    AssetIdentifier,
    AssetStatus,
    AssetType,
    NonEmptyString,
)
from app.domain.base import DomainModel, utc_now


class AssetObservation(DomainModel):
    id: UUID = Field(default_factory=uuid4)

    provider_id: NonEmptyString
    provider_instance_id: NonEmptyString
    discovery_run_id: UUID | None = None

    asset_id: UUID | None = None

    name: NonEmptyString | None = None
    asset_type: AssetType = AssetType.UNKNOWN
    status: AssetStatus = AssetStatus.UNKNOWN

    identifiers: list[AssetIdentifier] = Field(min_length=1)

    manufacturer: NonEmptyString | None = None
    model: NonEmptyString | None = None
    operating_system: NonEmptyString | None = None

    attributes: dict[str, JsonValue] = Field(default_factory=dict)

    confidence: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
    )

    observed_at: AwareDatetime = Field(default_factory=utc_now)
