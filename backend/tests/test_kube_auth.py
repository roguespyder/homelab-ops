import asyncio
import json
import threading
from unittest.mock import MagicMock

import pytest

from app.discovery.providers import kube_auth as auth


def test_explicit(tmp_path):
    assert auth.connections(None) == []
    path = tmp_path / "settings"
    item = dict(id="one", name="Lab", mode="kubeconfig", file=str(path))
    for invalid in [item, dict(item, mode="in-cluster"), dict(item, context="a", read=99)]:
        path.write_text(json.dumps([invalid]))
        with pytest.raises(ValueError, match="Invalid Kubernetes"):
            auth.connections(path)
    path.write_text(
        json.dumps([dict(item, context="a"), dict(id="two", name="Other", mode="in-cluster")])
    )
    assert len(auth.connections(path)) == 2


@pytest.mark.asyncio
async def test_selected_health(tmp_path, monkeypatch, caplog):
    path = tmp_path / "config"
    config = auth.Connection(id="one", name="Lab", file=path, mode="kubeconfig", context="a")
    pool = MagicMock()
    monkeypatch.setattr(auth.urllib3, "HTTPSConnectionPool", pool)
    call = pool.return_value.__enter__.return_value.request
    call.return_value.status = 200
    call.return_value.headers = {}
    call.return_value.read.return_value = b'{"gitVersion":"v1"}'
    user = {"token": "private"}

    def write():
        path.write_text(
            json.dumps(
                {
                    "current-context": "other",
                    "contexts": [dict(name="a", context=dict(cluster="c", user="u"))],
                    "clusters": [dict(name="c", cluster=dict(server="https://example.invalid"))],
                    "users": [dict(name="u", user=user)],
                }
            )
        )

    write()
    assert (await auth.health(config)).status == "healthy"
    assert call.call_args.kwargs["timeout"].connect_timeout == 3
    assert call.call_args.kwargs["redirect"] is False
    assert pool.call_args.kwargs["ssl_context"].check_hostname
    call.side_effect = Exception("private")
    assert "private" not in str(await auth.health(config)) + caplog.text
    user["exec"] = {"command": "private"}
    write()
    assert (await auth.health(config)).status == "unavailable"
    assert call.call_count == 2


@pytest.mark.asyncio
async def test_workers(monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(auth, "_run", lambda *_: gate.wait(2))
    tasks = [asyncio.create_task(auth.request(None, None)) for _ in range(4)]
    await asyncio.sleep(0)
    try:
        assert await auth.request(None, None) is None
    finally:
        gate.set()
        assert all(await asyncio.gather(*tasks))


@pytest.mark.asyncio
async def test_deadline_stops_followup_reads(monkeypatch):
    from contextlib import nullcontext

    gate = threading.Event()
    reads = []
    finished = threading.Event()

    def read(path):
        reads.append(path)
        gate.wait(2)

    def operation(get):
        try:
            get("/version")
            get("/api/v1")
        finally:
            finished.set()

    monkeypatch.setattr(auth, "_DEADLINE", 0.1)
    monkeypatch.setattr(auth, "session", lambda _: nullcontext(read))
    try:
        assert await auth.request(None, operation) is None
    finally:
        gate.set()
    assert await asyncio.to_thread(finished.wait, 2)
    assert reads == ["/version"]


def test_explicit_service_account(monkeypatch):
    config = auth.Connection(id="local", name="Local", mode="in-cluster")
    monkeypatch.delenv("KUBERNETES_SERVICE_HOST", raising=False)
    with pytest.raises(KeyError):
        auth._credentials(config)
    monkeypatch.setenv("KUBERNETES_SERVICE_HOST", "2001:db8::1")
    monkeypatch.setenv("KUBERNETES_SERVICE_PORT", "443")
    monkeypatch.setattr(auth, "_read", lambda path: path.name)
    assert auth._credentials(config) == ("https://[2001:db8::1]:443", "ca.crt", {"token": "token"})
