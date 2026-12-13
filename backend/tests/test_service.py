import asyncio
from uuid import uuid4

import pytest

from app.discovery.execution import DiscoveryError, DiscoveryScope
from app.discovery.models import DiscoveryMode
from app.discovery.registry import DiscoveryProviderRegistry
from app.discovery.service import Busy, DiscoveryService, Policy
from app.main import create_app
from app.persistence.sqlite import SQLiteStore
from tests.simulated_provider import SimulatedProvider

KEY = ("simulated", "one")
pytestmark = pytest.mark.asyncio


def service_for(provider, policy=None, **kwargs):
    registry = DiscoveryProviderRegistry()
    registry.register(provider)
    return DiscoveryService(
        registry, SQLiteStore(), {KEY: policy or Policy(enabled=True)}, **kwargs
    )


async def execute(service):
    run = service.request(KEY)
    assert service.status(run) == "requested"
    await service.wait(run)
    return await service.store.transact(lambda r: r.result(run))


async def test_manual():
    provider = SimulatedProvider("one")
    scope = DiscoveryScope(excluded_networks=["192.0.2.0/24"])
    service = service_for(provider, Policy(enabled=True, scope=scope, timeout_seconds=7))
    try:
        assert await service.health(KEY) == "healthy"
        result = await execute(service)
        assert result.status == "success"
        assert provider.runs[0].scope == scope and provider.runs[0].timeout_seconds == 7
        obs = await service.store.transact(lambda r: r.observations())
        assert obs[0].discovery_run_id == result.discovery_run_id
        assert obs[0].asset_id == (await service.store.transact(lambda r: r.assets()))[0].id
    finally:
        await service.close()


@pytest.mark.parametrize("active", [True, False])
async def test_denied(active):
    provider = SimulatedProvider("one")
    if active:
        provider.metadata = provider.metadata.model_copy(
            update={"discovery_modes": frozenset({DiscoveryMode.ACTIVE})}
        )
    service = service_for(provider, Policy(enabled=active))
    try:
        assert await service.health(KEY) == "disabled"
        with pytest.raises(PermissionError):
            service.request(KEY)
        assert not provider.runs
    finally:
        await service.close()


async def test_isolation():
    registry = DiscoveryProviderRegistry()
    for instance in ("one", "two"):
        registry.register(SimulatedProvider(instance, available=instance == "two"))
    other = ("simulated", "two")
    service = DiscoveryService(
        registry, SQLiteStore(), dict.fromkeys([KEY, other], Policy(enabled=True))
    )
    try:
        ids = [service.request(k) for k in (KEY, other)]
        await asyncio.gather(*(service.wait(run) for run in ids))
        assert await service.store.transact(lambda r: [r.result(i).status for i in ids]) == [
            "failed",
            "success",
        ]
    finally:
        await service.close()


class Controlled(SimulatedProvider):
    def __init__(self):
        super().__init__("one")
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.finished = asyncio.Event()

    async def discover(self, context):
        self.started.set()
        try:
            await self.release.wait()
            return await super().discover(context)
        finally:
            self.finished.set()


@pytest.mark.parametrize("begin", [False, True])
async def test_cancel(begin):
    provider = Controlled()
    service = service_for(provider)
    try:
        run = service.request(KEY)
        if begin:
            await asyncio.wait_for(provider.started.wait(), 1)
            assert service.status(run) == "running"
        assert service.cancel(run)
        assert not service.cancel(run)
        await service.wait(run)
        assert provider.finished.is_set() == begin
        assert (await service.store.transact(lambda r: r.result(run))).status == "cancelled"
    finally:
        await service.close()


async def test_schedule_shutdown(tmp_path):
    provider = Controlled()
    ticks = asyncio.Queue()

    async def sleep(delay):
        assert delay == 5
        await ticks.get()

    service = service_for(provider, Policy(enabled=True, interval_seconds=5), sleep=sleep)
    path = tmp_path / "history"
    service.store = SQLiteStore(path)
    try:
        await service.start(scheduled=True)
        ticks.put_nowait(None)
        await asyncio.wait_for(provider.started.wait(), 1)
        ticks.put_nowait(None)
        await asyncio.sleep(0)
        assert ticks.qsize() == 1
        with pytest.raises(Busy):
            service.request(KEY)
    finally:
        await service.close()
    assert provider.finished.is_set()
    db = SQLiteStore(path)
    try:
        assert [r.status for r in await db.transact(lambda r: r.results())] == ["cancelled"]
    finally:
        await db.close()


async def test_schedule_disabled():
    provider = SimulatedProvider("one")
    service = service_for(provider, Policy(enabled=True, interval_seconds=1))
    try:
        await service.start()
        await asyncio.sleep(0)
        assert not service._timers and not provider.runs
    finally:
        await service.close()


@pytest.mark.parametrize("mode", ["conflict", "partial", "invalid", "skipped"])
async def test_outcomes(mode):
    class Variant(SimulatedProvider):
        async def discover(self, context):
            result = await super().discover(context)
            if mode == "invalid":
                result.observations[0].provider_id = "other"
            if mode == "conflict":
                result.observations[0].asset_id = uuid4()
            if mode == "partial":
                result.errors.append(DiscoveryError(code="timeout", message="limited"))
                result.status = "partial"
            if mode == "skipped":
                result.observations.clear()
                result.status = "skipped"
            return result

    service = service_for(Variant("one"))
    try:
        result = await execute(service)
        assert result.status == {"invalid": "failed", "skipped": "skipped"}.get(mode, "partial")
        if mode == "conflict":
            assert result.reconciliation.conflicting == 1 and result.error_count == 0
        if mode == "partial":
            assert result.reconciliation.reconciled == 1 and result.errors[0].code == "timeout"
        assert len(await service.store.transact(lambda r: r.assets())) == int(mode == "partial")
    finally:
        await service.close()


async def test_storage_failure():
    service = service_for(SimulatedProvider("one"))
    await service.store.close()
    run = service.request(KEY)
    await service.wait(run)
    assert service.status(run) == "storage_failed"
    await service.close()


async def test_lifespan():
    service = service_for(SimulatedProvider("one"))
    application = create_app(service_factory=lambda: service)
    async with application.router.lifespan_context(application):
        assert application.state.discovery is service
        assert (await execute(service)).status == "success"
    with pytest.raises(PermissionError):
        service.request(KEY)


async def test_registration_does_not_inherit_policy():
    service = service_for(SimulatedProvider("one"))
    service.registry.remove(*KEY)
    service.registry.register(SimulatedProvider("one"))
    try:
        with pytest.raises(PermissionError):
            service.request(KEY)
    finally:
        await service.close()


async def test_atomic_processing_failure():
    class Broken(SimulatedProvider):
        async def discover(self, context):
            result = await super().discover(context)
            result.observations[0].attributes["invalid"] = float("inf")
            return result

    service = service_for(Broken("one"))
    try:
        assert (await execute(service)).status == "failed"
        assert not await service.store.transact(lambda r: r.assets() or r.observations())
    finally:
        await service.close()


async def test_periodic_success():
    provider = SimulatedProvider("one")
    again = asyncio.Event()

    async def sleep(delay):
        if provider.runs:
            again.set()
            await asyncio.Event().wait()

    service = service_for(provider, Policy(enabled=True, interval_seconds=1), sleep=sleep)
    try:
        await service.start(scheduled=True)
        await asyncio.wait_for(again.wait(), 1)
        assert (await service.store.transact(lambda r: r.results()))[0].status == "success"
    finally:
        await service.close()


async def test_pending_execution_uses_approved_instance():
    original = SimulatedProvider("one")
    replacement = SimulatedProvider("one")
    service = service_for(original)
    try:
        run = service.request(KEY)
        service.registry.remove(*KEY)
        service.registry.register(replacement)
        await service.wait(run)
        assert len(original.runs) == 1 and not replacement.runs
    finally:
        await service.close()


async def test_mixed_evidence_and_invalid_replay():
    class Mixed(SimulatedProvider):
        async def discover(self, context):
            result = await super().discover(context)
            obs = result.observations[0]
            weak = obs.model_copy(deep=True, update={"id": uuid4()})
            weak.identifiers[0].identifier_type = "hostname"
            result.observations.extend([weak, weak, obs.model_copy(update={"name": "changed"})])
            return result

    service = service_for(Mixed("one"))
    try:
        result = await execute(service)
        assert result.status == "partial"
        assert [error.code for error in result.errors] == ["invalid_response"]
        assert result.reconciliation.model_dump() == {
            "reconciled": 1,
            "unresolved": 2,
            "conflicting": 1,
        }
        assert len(await service.store.transact(lambda r: r.observations())) == 2
    finally:
        await service.close()


async def test_provider_cannot_supply_reconciliation_counts():
    class Forged(SimulatedProvider):
        async def discover(self, context):
            result = await super().discover(context)
            result.reconciliation = {"reconciled": 0, "unresolved": 1, "conflicting": 0}
            return result

    service = service_for(Forged("one"))
    try:
        result = await execute(service)
        assert result.status == "failed" and result.reconciliation is None
        assert result.errors[0].code == "invalid_response"
        assert not await service.store.transact(lambda r: r.observations())
    finally:
        await service.close()
