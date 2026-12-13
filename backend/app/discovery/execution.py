from enum import StrEnum
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field, model_validator

from app.domain.assets import NonEmptyString
from app.domain.base import DomainModel, utc_now
from app.domain.observations import AssetObservation

IPAddress = IPv4Address | IPv6Address
IPNetwork = IPv4Network | IPv6Network


class DiscoveryScope(DomainModel):
    authorized_networks: tuple[IPNetwork, ...] = ()
    excluded_networks: tuple[IPNetwork, ...] = ()
    active_discovery_enabled: bool = False

    def allows_active_address(self, address: str | IPAddress) -> bool:
        from ipaddress import ip_address

        if not self.active_discovery_enabled:
            return False

        target = ip_address(address)

        if any(target in network for network in self.excluded_networks):
            return False

        return any(target in network for network in self.authorized_networks)


class DiscoveryContext(DomainModel):
    discovery_run_id: UUID = Field(default_factory=uuid4)

    provider_id: NonEmptyString
    provider_instance_id: NonEmptyString

    scope: DiscoveryScope = Field(default_factory=DiscoveryScope)

    timeout_seconds: float = Field(default=60.0, gt=0)
    max_concurrency: int = Field(default=4, ge=1)
    rate_limit_per_second: float | None = Field(default=None, gt=0)

    requested_at: AwareDatetime = Field(default_factory=utc_now)


class DiscoveryErrorCode(StrEnum):
    CONFIGURATION = "configuration"
    AUTHORIZATION = "authorization"
    AUTHENTICATION = "authentication"
    CONNECTION = "connection"
    TIMEOUT = "timeout"
    RATE_LIMIT = "rate_limit"
    INVALID_RESPONSE = "invalid_response"
    UNAVAILABLE = "unavailable"
    INTERNAL = "internal"


class DiscoveryError(DomainModel):
    code: DiscoveryErrorCode
    message: NonEmptyString
    retryable: bool = False

    occurred_at: AwareDatetime = Field(default_factory=utc_now)


class DiscoveryRunStatus(StrEnum):
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


class ReconciliationCounts(DomainModel):
    reconciled: int = Field(ge=0)
    unresolved: int = Field(ge=0)
    conflicting: int = Field(ge=0)


class DiscoveryResult(DomainModel):
    discovery_run_id: UUID

    provider_id: NonEmptyString
    provider_instance_id: NonEmptyString

    status: DiscoveryRunStatus

    started_at: AwareDatetime
    completed_at: AwareDatetime = Field(default_factory=utc_now)

    observations: list[AssetObservation] = Field(default_factory=list)
    errors: list[DiscoveryError] = Field(default_factory=list)

    reconciliation: ReconciliationCounts | None = None

    @property
    def observation_count(self) -> int:
        return len(self.observations)

    @property
    def error_count(self) -> int:
        return len(self.errors)

    @property
    def duration_seconds(self) -> float:
        return (self.completed_at - self.started_at).total_seconds()

    @model_validator(mode="after")
    def validate_result(self) -> "DiscoveryResult":
        if self.completed_at < self.started_at:
            raise ValueError("completed_at cannot precede started_at")

        if self.status == DiscoveryRunStatus.SUCCESS and self.errors:
            raise ValueError("Successful discovery cannot contain errors")

        counts = self.reconciliation
        if counts is not None:
            if counts.reconciled + counts.unresolved + counts.conflicting != self.observation_count:
                raise ValueError("Reconciliation totals must match observations")
            if counts.conflicting and self.status != DiscoveryRunStatus.PARTIAL:
                raise ValueError("Identity conflicts require partial status")

        if self.status == DiscoveryRunStatus.FAILED and not self.errors:
            raise ValueError("Failed discovery requires errors")
        if self.status == DiscoveryRunStatus.PARTIAL and not (
            self.errors or (counts and counts.conflicting)
        ):
            raise ValueError("Partial discovery requires errors or identity conflicts")

        if self.status == DiscoveryRunStatus.PARTIAL and not self.observations:
            raise ValueError("Partial discovery requires observations")

        if (
            self.status
            in {
                DiscoveryRunStatus.FAILED,
                DiscoveryRunStatus.SKIPPED,
            }
            and self.observations
        ):
            raise ValueError("Failed or skipped discovery cannot contain observations")

        for observation in self.observations:
            if observation.provider_id != self.provider_id:
                raise ValueError("Observation provider_id does not match result")

            if observation.provider_instance_id != self.provider_instance_id:
                raise ValueError("Observation provider_instance_id does not match result")

            if observation.discovery_run_id != self.discovery_run_id:
                raise ValueError("Observation discovery_run_id does not match result")

        return self
