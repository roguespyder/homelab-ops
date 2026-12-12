import asyncio
import secrets

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.persistence.sqlite import SQLiteStore


def test_defaults(monkeypatch):
    for name in ("DEMO_ENABLED", "API_TOKEN", "DATABASE_PATH", "SCHEDULING_ENABLED"):
        monkeypatch.delenv("OPS_" + name, raising=False)
    settings = Settings(_env_file=None)
    assert not settings.demo_enabled and not settings.scheduling_enabled
    with TestClient(create_app(settings)) as client:
        assert not client.app.state.discovery.registry.list_providers()
        assert client.get("/api/v1/discovery/providers").status_code == 403


async def check_storage(path, first_demo):
    for mode in [first_demo, not first_demo]:
        store = SQLiteStore(path, demo=mode)
        try:
            if mode == first_demo:
                await store.transact(lambda r: r.summary())
                before = path.read_bytes()
            else:
                with pytest.raises(ValueError, match="mode mismatch"):
                    await store.transact(lambda r: r.summary())
                assert path.read_bytes() == before
        finally:
            await store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("first_demo", [True, False])
async def test_separate(tmp_path, first_demo):
    await check_storage(tmp_path / "data", first_demo)


@pytest.mark.asyncio
async def test_symlink(tmp_path):
    path = tmp_path / "demo"
    path.symlink_to(tmp_path / "other")
    store = SQLiteStore(path, demo=True)
    try:
        with pytest.raises(ValueError, match="path"):
            await store.transact(lambda r: r.summary())
        assert not path.exists()
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_demo_shutdown(tmp_path):
    normal = tmp_path / "normal"
    app = create_app(
        Settings(
            _env_file=None,
            demo_enabled=True,
            database_path=normal,
            demo_database_path=None,
            api_token=secrets.token_hex(),
        )
    )
    baseline = asyncio.all_tasks()
    async with app.router.lifespan_context(app):
        service = app.state.discovery
        assert await service.store.transact(lambda r: r.results()) == []
        run = service.request(("simulated", "example"))
        await asyncio.sleep(0)
    assert not service.status(run)
    assert not asyncio.all_tasks() - baseline
    assert not normal.exists()
    with pytest.raises(RuntimeError, match="closed"):
        await service.store.transact(lambda r: r.summary())


def test_same_path_rejected(tmp_path):
    path = tmp_path / "inventory.sqlite"
    settings = Settings(
        _env_file=None, demo_enabled=True, database_path=path, demo_database_path=path
    )
    with pytest.raises(ValueError, match="separate"), TestClient(create_app(settings)):
        pytest.fail("Same path accepted")
    assert not path.exists()


def test_disabled_demo_api(tmp_path):
    settings = Settings(
        _env_file=None,
        demo_enabled=True,
        database_path=None,
        demo_database_path=tmp_path / "demo.sqlite",
        api_token=None,
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/health").json()["simulated"]
        assert (
            client.post(
                "/api/v1/discovery/runs",
                json={"provider_id": "simulated", "provider_instance_id": "example"},
            ).status_code
            == 403
        )
