"""Conservatively match provider observations to durable asset identities.

The discovery service calls ``reconcile`` inside its persistence transaction.
Strong scoped identifiers can update one asset; IPs and hostnames alone remain
weak evidence. Conflicts are retained as unlinked observations so callers can
report partial results without discarding provenance.
"""

import json
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from app.domain.assets import Asset, AssetIdentifier, AssetStatus, AssetType, IdentifierType
from app.domain.observations import AssetObservation
from app.persistence.contracts import Repositories, Store


class Conflict(StrEnum):
    """Why an observation could not safely update a verified asset."""

    UNRESOLVED = "previously_unresolved"
    WEAK = "insufficient_evidence"
    AMBIGUOUS = "multiple_candidates"
    CONTRADICTION = "contradictory_identifiers"
    TYPE = "incompatible_type"
    REPLAY = "observation_id_reused"
    CLAIM = "unverified_asset_id"


@dataclass(frozen=True)
class Resolution:
    """Reconciliation outcome: linked asset, conflict, or identical replay."""

    asset_id: UUID | None = None
    conflict: Conflict | None = None
    repeated: bool = False


def _normalize(obs: AssetObservation) -> list[AssetIdentifier]:
    """Scope provider IDs to their source and normalize valid system UUIDs."""
    result = []
    for raw in obs.identifiers:
        item = raw.model_copy()
        if item.identifier_type == IdentifierType.PROVIDER_ID:
            item.scope = json.dumps([obs.provider_id, obs.provider_instance_id, item.scope])
        elif item.identifier_type == IdentifierType.SYSTEM_UUID:
            try:
                item.value = str(UUID(item.value))
            except ValueError:
                pass
        if item not in result:
            result.append(item)
    return result


def _strong(item: AssetIdentifier) -> bool:
    """Return whether an identifier type may establish durable identity."""
    match item.identifier_type:
        case IdentifierType.SYSTEM_UUID:
            try:
                return UUID(item.value).int not in (0, 2**128 - 1)
            except ValueError:
                return False
        case IdentifierType.SERIAL_NUMBER:
            return item.scope is not None
        case IdentifierType.PROVIDER_ID:
            return True
        case _:
            return False


def _resolve(
    repo: Repositories, obs: AssetObservation, ids: list[AssetIdentifier]
) -> Asset | Conflict:
    """Find one compatible asset or return the precise reason matching failed.

    No strong identifiers returns ``WEAK``. Multiple strong matches are
    ``AMBIGUOUS``; a provider-supplied asset claim must match the unique
    repository match. Type changes and contradictory values under the same
    identifier type/scope are rejected instead of rewriting identity.
    """
    strong = [i for i in ids if _strong(i)]
    if not strong:
        return Conflict.WEAK
    matches = {a.id: a for i in strong for a in repo.matching(i)}
    if len(matches) > 1:
        return Conflict.AMBIGUOUS
    asset = next(iter(matches.values()), None)
    if obs.asset_id is not None and (not asset or obs.asset_id != asset.id):
        return Conflict.CLAIM
    if asset and AssetType.UNKNOWN not in (asset.asset_type, obs.asset_type):
        if asset.asset_type != obs.asset_type:
            return Conflict.TYPE
    evidence = {}
    for i in strong + (asset.identifiers if asset else []):
        if _strong(i) and evidence.setdefault((i.identifier_type, i.scope), i.value) != i.value:
            return Conflict.CONTRADICTION
    return asset or Asset(
        name=obs.name or strong[0].value, first_seen=obs.observed_at, last_seen=obs.observed_at
    )


def _project(repo: Repositories, asset: Asset, obs: AssetObservation) -> None:
    """Rebuild descriptive fields from history so arrival order cannot erase facts."""
    # Recompute per-field winners so missing values and arrival order cannot erase evidence.
    history = [obs]
    while True:
        page = repo.observations(asset.id, offset=len(history) - 1, limit=100)
        history.extend(page)
        if len(page) < 100:
            break
    history.sort(
        key=lambda o: (o.confidence if o.confidence is not None else 0.5, o.observed_at, o.id)
    )
    for source in history:
        for field in ("name", "manufacturer", "model", "operating_system"):
            if value := getattr(source, field):
                setattr(asset, field, value)
        if source.status != AssetStatus.UNKNOWN:
            asset.status = source.status
        asset.attributes.update(source.attributes)
    if asset.asset_type == AssetType.UNKNOWN:
        asset.asset_type = obs.asset_type
    asset.first_seen = min(asset.first_seen, obs.observed_at)
    asset.last_seen = max(asset.last_seen, obs.observed_at)


def reconcile(repo: Repositories, observation: AssetObservation) -> Resolution:
    """Persist one observation and conservatively associate it with an asset.

    The caller owns the transaction. A new conflict is appended with
    ``asset_id=None`` and returned in ``Resolution.conflict``. An identical
    observation replay returns the prior asset (or ``UNRESOLVED`` for a prior
    unresolved observation) without appending a duplicate. Reusing an
    observation ID for different evidence returns ``REPLAY`` and writes
    nothing. A new accepted observation updates the asset and appends linked
    evidence. Repository exceptions propagate so the enclosing transaction
    can roll back.
    """
    obs = AssetObservation.model_validate(observation.model_dump(warnings="error"))
    previous = repo.observation(obs.id)
    if previous:
        if previous != obs.model_copy(update={"asset_id": previous.asset_id}) or (
            obs.asset_id and obs.asset_id != previous.asset_id
        ):
            return Resolution(conflict=Conflict.REPLAY)
        if previous.asset_id is None:
            return Resolution(conflict=Conflict.UNRESOLVED, repeated=True)
        return Resolution(previous.asset_id, repeated=True)
    ids = _normalize(obs)
    decision = _resolve(repo, obs, ids)
    if isinstance(decision, Conflict):
        obs.asset_id = None
        repo.append(obs)
        return Resolution(conflict=decision)
    for identifier in ids:
        if identifier not in decision.identifiers:
            decision.identifiers.append(identifier)
    _project(repo, decision, obs)
    repo.save(decision)
    obs.asset_id = decision.id
    repo.append(obs)
    return Resolution(decision.id)


async def ingest(store: Store, observation: AssetObservation) -> Resolution:
    """Copy caller input and reconcile it in one store-owned transaction."""
    snapshot = observation.model_copy(deep=True)
    return await store.transact(lambda repo: reconcile(repo, snapshot))
