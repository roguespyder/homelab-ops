from enum import StrEnum
from typing import Annotated
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field, JsonValue, model_validator

from app.domain.base import DomainModel, utc_now

NonEmptyString = Annotated[str, Field(min_length=1)]


class AssetType(StrEnum):
    UNKNOWN = "unknown"
    PHYSICAL_HOST = "physical_host"
    VIRTUAL_MACHINE = "virtual_machine"
    HYPERVISOR = "hypervisor"
    COMPUTE_NODE = "compute_node"
    ROUTER = "router"
    SWITCH = "switch"
    FIREWALL = "firewall"
    ACCESS_POINT = "access_point"
    STORAGE = "storage"
    CONTAINER = "container"
    WORKLOAD = "workload"
    CLUSTER = "cluster"
    SERVICE = "service"
    APPLICATION = "application"
    DATABASE = "database"
    NETWORK_DEVICE = "network_device"
    IOT_DEVICE = "iot_device"
    CAMERA = "camera"
    PRINTER = "printer"
    ENDPOINT = "endpoint"


class AssetStatus(StrEnum):
    UNKNOWN = "unknown"
    ONLINE = "online"
    OFFLINE = "offline"
    DEGRADED = "degraded"
    STALE = "stale"


class IdentifierType(StrEnum):
    CONFIGURED_INSTANCE = "configured_instance"
    IPV4 = "ipv4"
    IPV6 = "ipv6"
    MAC_ADDRESS = "mac_address"
    INTERFACE = "interface"
    NETWORK_PREFIX = "network_prefix"
    HOSTNAME = "hostname"
    FQDN = "fqdn"
    SERIAL_NUMBER = "serial_number"
    SYSTEM_UUID = "system_uuid"
    PROVIDER_ID = "provider_id"


class AssetIdentifier(DomainModel):
    identifier_type: IdentifierType
    value: NonEmptyString
    scope: NonEmptyString | None = None


class Asset(DomainModel):
    id: UUID = Field(default_factory=uuid4)

    name: NonEmptyString
    asset_type: AssetType = AssetType.UNKNOWN
    status: AssetStatus = AssetStatus.UNKNOWN

    identifiers: list[AssetIdentifier] = Field(default_factory=list)
    aliases: list[NonEmptyString] = Field(default_factory=list)
    tags: list[NonEmptyString] = Field(default_factory=list)

    manufacturer: NonEmptyString | None = None
    model: NonEmptyString | None = None
    operating_system: NonEmptyString | None = None

    attributes: dict[str, JsonValue] = Field(default_factory=dict)

    first_seen: AwareDatetime = Field(default_factory=utc_now)
    last_seen: AwareDatetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_observation_times(self) -> "Asset":
        if self.last_seen < self.first_seen:
            raise ValueError("last_seen cannot precede first_seen")

        return self
