from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Literal, Protocol
from uuid import UUID

from app.discovery.execution import DiscoveryResult
from app.domain.assets import Asset, AssetIdentifier, AssetStatus, AssetType
from app.domain.observations import AssetObservation

type Sort = Literal["id", "name", "type", "status"]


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
        sort: Sort = "id",
        descending: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Asset]: ...
    def asset_count(
        self, kind: AssetType | None, status: AssetStatus | None, search: str
    ) -> int: ...
    def type_counts(self) -> dict[AssetType, int]: ...
    def summary(self) -> dict[AssetStatus, int]: ...


class History(Protocol):
    def cached[T](self, build: Callable[[Repositories], T]) -> T: ...
    def network_history(self) -> Iterator[AssetObservation]: ...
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
