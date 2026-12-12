from collections.abc import Callable
from typing import Protocol
from uuid import UUID

from app.discovery.execution import DiscoveryResult
from app.domain.assets import Asset, AssetIdentifier, AssetStatus, AssetType
from app.domain.observations import AssetObservation


class Inventory(Protocol):
    def save(self, asset: Asset) -> None: ...
    def asset(self, key: UUID) -> Asset | None: ...
    def matching(self, identifier: AssetIdentifier) -> list[Asset]: ...
    def assets(
        self,
        *,
        kind: AssetType | None = None,
        status: AssetStatus | None = None,
        search: str = "",
        limit: int = 50,
        offset: int = 0,
    ) -> list[Asset]: ...
    def summary(self) -> dict[AssetStatus, int]: ...


class History(Protocol):
    def append(self, observation: AssetObservation) -> None: ...
    def observation(self, key: UUID) -> AssetObservation | None: ...
    def observations(
        self, asset_id: UUID | None = None, *, limit: int = 50, offset: int = 0
    ) -> list[AssetObservation]: ...
    def record(self, result: DiscoveryResult) -> None: ...
    def result(self, key: UUID) -> DiscoveryResult | None: ...
    def results(
        self, provider: str | None = None, *, limit: int = 50, offset: int = 0
    ) -> list[DiscoveryResult]: ...


class Repositories(Inventory, History, Protocol):
    """Valid only inside a transaction callback."""


class Store(Protocol):
    async def transact[T](self, operation: Callable[[Repositories], T]) -> T: ...
    async def close(self) -> None: ...
