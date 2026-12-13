import asyncio
import json
import ssl

import httpx2
import pytest

from app.core.config import Settings
from app.telemetry.client import MAX_BYTES, Unavailable, sources


@pytest.fixture
def clients(tmp_path):
    path = tmp_path / "sources"
    auth = tmp_path / "auth"
    auth.write_text("Bearer synthetic")
    path.write_text(
        json.dumps(
            [
                dict(
                    id=i,
                    name=i,
                    endpoint="https://example.invalid",
                    authorization_file=str(auth),
                    timeout=0.1,
                )
                for i in ("a", "b")
            ]
        )
    )
    assert not sources(Settings(_env_file=None, telemetry_file=None))
    assert not sources(Settings(_env_file=None, telemetry_file=path, demo_enabled=True))
    result = sources(Settings(_env_file=None, telemetry_file=path, demo_enabled=False))
    assert len(result) == 2
    return result


@pytest.mark.asyncio
async def test_read(clients, monkeypatch):
    client = clients["a"]
    assert client.context.verify_mode == ssl.CERT_REQUIRED

    async def handle(self, request):
        assert request.headers["authorization"] == "Bearer synthetic"
        assert request.method == "GET"
        return httpx2.Response(
            200, json={"status": "success", "data": {"version": "3.1.0", "result": []}}
        )

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", handle)
    assert (await client.status())["version"] == "3.1.0"
    with pytest.raises(Unavailable):
        await client.query("x", 0, 604801)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["timeout", "redirect", "size", "invalid", "cancel"])
async def test_failure(clients, monkeypatch, mode):
    async def handle(self, request):
        if mode in ("timeout", "cancel"):
            await asyncio.sleep(5)
        return httpx2.Response(
            302 if mode == "redirect" else 200,
            content=b"x" * (MAX_BYTES + 1) if mode == "size" else b"synthetic",
        )

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", handle)
    task = asyncio.create_task(clients["a"].read("targets"))
    await asyncio.sleep(0)
    if mode == "cancel":
        task.cancel()
    with pytest.raises(asyncio.CancelledError if mode == "cancel" else Unavailable) as exc:
        await task
    assert "synthetic" not in str(exc.value)
