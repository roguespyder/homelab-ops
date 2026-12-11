from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field, JsonValue, model_validator

from app.domain.assets import NonEmptyString
from app.domain.base import DomainModel, utc_now


class RelationshipType(StrEnum):
    CONNECTED_TO = "connected_to"
    HOSTED_ON = "hosted_on"
    RUNS_ON = "runs_on"
    DEPENDS_ON = "depends_on"
    MEMBER_OF = "member_of"
    MANAGED_BY = "managed_by"
    EXPOSES = "exposes"
    MONITORED_BY = "monitored_by"
    USES_STORAGE = "uses_storage"


class AssetRelationship(DomainModel):
    id: UUID = Field(default_factory=uuid4)

    source_asset_id: UUID
    target_asset_id: UUID

    relationship_type: RelationshipType

    provider_id: NonEmptyString
    provider_instance_id: NonEmptyString

    attributes: dict[str, JsonValue] = Field(default_factory=dict)

    observed_at: AwareDatetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_relationship(self) -> "AssetRelationship":
        if self.source_asset_id == self.target_asset_id:
            raise ValueError("Asset relationships cannot reference themselves")

        return self
