from enum import StrEnum

from pydantic import AwareDatetime, Field, model_validator

from app.domain.assets import NonEmptyString
from app.domain.base import DomainModel, utc_now


class DiscoveryCapability(StrEnum):
    NETWORK_INTERFACES = "network_interfaces"
    NETWORK_ROUTES = "network_routes"
    NETWORK_NEIGHBORS = "network_neighbors"
    NETWORK_HOSTS = "network_hosts"
    DNS_RESOLUTION = "dns_resolution"
    SERVICE_DISCOVERY = "service_discovery"
    HARDWARE_INVENTORY = "hardware_inventory"
    OPERATING_SYSTEM = "operating_system"
    VIRTUAL_MACHINES = "virtual_machines"
    CONTAINERS = "containers"
    CLUSTERS = "clusters"
    COMPUTE_NODES = "compute_nodes"
    WORKLOADS = "workloads"
    STORAGE = "storage"
    NETWORK_TOPOLOGY = "network_topology"
    APPLICATION_ENDPOINTS = "application_endpoints"
    METRICS = "metrics"
    AVAILABILITY = "availability"


class DiscoveryMode(StrEnum):
    PASSIVE = "passive"
    ACTIVE = "active"
    API = "api"


class ProviderHealthStatus(StrEnum):
    UNKNOWN = "unknown"
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"
    MISCONFIGURED = "misconfigured"
    DISABLED = "disabled"


class ProviderMetadata(DomainModel):
    provider_id: NonEmptyString
    name: NonEmptyString
    description: NonEmptyString
    version: NonEmptyString

    capabilities: frozenset[DiscoveryCapability] = Field(min_length=1)
    discovery_modes: frozenset[DiscoveryMode] = Field(min_length=1)

    agentless: bool = True
    requires_credentials: bool = False
    requires_elevated_privileges: bool = False

    required_configuration: frozenset[NonEmptyString] = Field(
        default_factory=frozenset,
    )


class ProviderHealth(DomainModel):
    provider_id: NonEmptyString
    provider_instance_id: NonEmptyString

    status: ProviderHealthStatus = ProviderHealthStatus.UNKNOWN
    message: NonEmptyString | None = None

    checked_at: AwareDatetime = Field(default_factory=utc_now)
    latency_ms: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_health_message(self) -> "ProviderHealth":
        if (
            self.status
            in {
                ProviderHealthStatus.DEGRADED,
                ProviderHealthStatus.UNAVAILABLE,
                ProviderHealthStatus.MISCONFIGURED,
            }
            and self.message is None
        ):
            raise ValueError("Unhealthy providers must include a diagnostic message")

        return self
