"""Exercise provider settings through the authenticated API with synthetic transports."""

import asyncio
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.intelligence.configuration import Configuration, ProviderConfiguration
from app.main import create_app
from tests.test_conversations import create, message
from tests.test_intelligence import BASE, HEADERS, PRIVATE, settings

CONFIG = BASE + "configuration"
ORIGIN = "https://models.example.invalid"
OLLAMA = {"provider": "ollama", "enabled": True, "model": "local:small", "endpoint": ORIGIN}
OPENAI = {"provider": "openai", "enabled": True, "model": "remote-model", "endpoint": None}
LOCAL = {"provider": "deterministic", "enabled": False, "model": "", "endpoint": None}


def test_authentication_and_input_bounds():
    with TestClient(create_app(settings())) as client:
        for method, path in (
            ("GET", CONFIG),
            ("POST", CONFIG),
            ("DELETE", CONFIG),
            ("POST", CONFIG + "/test"),
            ("POST", CONFIG + "/models"),
        ):
            assert client.request(method, path).status_code == 401
        assert client.get(CONFIG, headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert (
            client.post(CONFIG, json=OLLAMA | {"model": "x" * 2048}, headers=HEADERS).status_code
            == 413
        )
        for invalid in (
            OLLAMA | {"key": PRIVATE},
            OLLAMA | {"enabled": 1},
            OLLAMA | {"model": PRIVATE},
            OLLAMA | {"model": "two words"},
        ):
            reply = client.post(CONFIG, json=invalid, headers=HEADERS)
            assert reply.status_code == 422 and PRIVATE not in reply.text
        assert client.get(CONFIG, headers=HEADERS).json()["source"] == "deployment"
    with TestClient(create_app(settings(api_token=None))) as client:
        assert client.get(CONFIG).status_code == 403


def test_precedence_persistence_and_reset(tmp_path):
    config = settings(database_path=tmp_path / "ops.sqlite", ollama_allowed_origins=[ORIGIN])
    with TestClient(create_app(config), headers=HEADERS) as client:
        initial = client.get(CONFIG)
        assert initial.headers["Cache-Control"] == "no-store"
        assert initial.json()["selection"]["model"] == "fixture:small"
        assert initial.json()["openai_credentials_configured"]
        saved = client.post(CONFIG, json=OLLAMA | {"endpoint": ORIGIN + "/"})
        assert saved.status_code == 200 and saved.json()["selection"] == OLLAMA
        assert saved.json()["source"] == "runtime"
        assert client.get(BASE + "status").json()["model"] == OLLAMA["model"]
    changed = config.model_copy(update={"intelligence_model": "another-default"})
    with TestClient(create_app(changed), headers=HEADERS) as client:
        assert client.get(CONFIG).json()["selection"] == OLLAMA
        result = client.delete(CONFIG).json()
        assert result["source"] == "deployment"
        assert result["selection"]["model"] == "another-default"
    with TestClient(create_app(changed), headers=HEADERS) as client:
        assert client.get(CONFIG).json()["source"] == "deployment"
    assert PRIVATE.encode() not in config.database_path.read_bytes()


def test_revoked_policy_blocks_saved_override_after_restart(tmp_path):
    config = settings(database_path=tmp_path / "ops.sqlite", ollama_allowed_origins=[ORIGIN])
    with TestClient(create_app(config), headers=HEADERS) as client:
        assert client.post(CONFIG, json=OLLAMA).status_code == 200
    with TestClient(
        create_app(config.model_copy(update={"ollama_allowed_origins": []})), headers=HEADERS
    ) as client:
        view = client.get(CONFIG).json()
        assert view["source"] == "runtime" and view["effective_provider"] == "deterministic"
        assert view["diagnostic"]
        assert client.post(CONFIG + "/test").status_code == 409
        assert client.delete(CONFIG).json()["effective_provider"] == "ollama"


@pytest.mark.parametrize("demo", [False, True])
def test_deployment_inference_disabled_or_demo_isolated(demo, monkeypatch):
    def forbidden(**kwargs):
        pytest.fail("No provider transport may be opened")

    monkeypatch.setattr(httpx2, "AsyncHTTPTransport", forbidden)
    options = settings(
        demo_enabled=demo,
        intelligence_enabled=demo,
        intelligence_allow_openai=True,
        ollama_allowed_origins=[ORIGIN],
    )
    with TestClient(create_app(options), headers=HEADERS) as client:
        view = client.get(CONFIG).json()
        assert not view["inference_allowed"] and view["effective_provider"] == "deterministic"
        assert client.post(CONFIG, json=OPENAI).status_code == (403 if demo else 422)
        assert client.post(CONFIG, json=OLLAMA).status_code == (403 if demo else 422)
        assert client.post(CONFIG + "/models", json={"endpoint": ORIGIN}).status_code == 403
        assert client.post(CONFIG + "/test").status_code == 403
        if demo:
            assert view["source"] == "demo" and view["ollama_origins"] == []
            assert not view["openai_credentials_configured"]
            assert client.delete(CONFIG).status_code == 403


def test_ollama_discovery_and_connectivity(monkeypatch):
    statuses = iter([200, 200, 200, 302])
    seen = []

    def respond(request):
        seen.append(request)
        status = next(statuses)
        return httpx2.Response(
            status,
            headers={"Location": "https://other.example.invalid"},
            json={
                "models": [
                    {"name": item} for item in ["local:small", PRIVATE, "<tag>", "local:small"]
                ]
            },
        )

    monkeypatch.setattr(httpx2, "AsyncHTTPTransport", lambda **_: httpx2.MockTransport(respond))
    with TestClient(
        create_app(settings(ollama_allowed_origins=[ORIGIN])), headers=HEADERS
    ) as client:
        assert client.post(CONFIG, json=OPENAI).status_code == 422
        for endpoint in (
            ORIGIN + ".example.invalid",
            ORIGIN + "/api",
            ORIGIN + "?x=1",
            ORIGIN.replace("://", "://user@"),
        ):
            assert client.post(CONFIG + "/models", json={"endpoint": endpoint}).status_code == 422
            assert client.post(CONFIG, json=OLLAMA | {"endpoint": endpoint}).status_code == 422
        assert not seen
        results = client.post(CONFIG + "/models", json={"endpoint": ORIGIN})
        assert results.json() == {"status": "reachable", "models": ["local:small"]}
        assert PRIVATE not in results.text
        assert client.post(CONFIG, json=OLLAMA).status_code == 200
        assert client.post(CONFIG + "/test").json()["status"] == "reachable"
        assert client.get(CONFIG).json()["connectivity"] == "reachable"
        assert (
            client.post(CONFIG, json=OLLAMA | {"model": "missing"}).json()["connectivity"]
            == "untested"
        )
        assert client.post(CONFIG + "/test").json()["status"] == "model_missing"
        assert client.post(CONFIG + "/test").json() == {"status": "failed", "models": []}
    assert [(r.method, str(r.url)) for r in seen] == [("GET", ORIGIN + "/api/tags")] * 4
    assert all("authorization" not in r.headers and not r.content for r in seen)


@pytest.mark.parametrize("credential", [None, PRIVATE])
def test_openai_metadata_only_and_sanitized_failures(credential, monkeypatch):
    seen = []

    def respond(request):
        seen.append(request)
        if len(seen) == 1:
            return httpx2.Response(
                200, json={"object": "model", "id": OPENAI["model"], "extra": PRIVATE}
            )
        return httpx2.Response(401, text=PRIVATE)

    monkeypatch.setattr(httpx2, "AsyncHTTPTransport", lambda **_: httpx2.MockTransport(respond))
    config = settings(intelligence_allow_openai=True, openai_api_key=credential)
    with TestClient(create_app(config), headers=HEADERS) as client:
        response = client.post(CONFIG, json=OPENAI)
        assert response.json()["openai_credentials_configured"] == bool(credential)
        assert PRIVATE not in response.text
        if not credential:
            assert response.json()["effective_provider"] == "deterministic"
            assert client.post(CONFIG + "/test").status_code == 409
            assert not seen
            return
        assert client.post(CONFIG + "/test").json()["status"] == "reachable"
        failure = client.post(CONFIG + "/test")
        assert failure.json()["status"] == "failed" and PRIVATE not in failure.text
    for request in seen:
        assert request.method == "GET" and not request.content
        assert str(request.url) == "https://api.openai.com/v1/models/" + OPENAI["model"]
        assert request.headers["authorization"] == "Bearer " + PRIVATE


def test_switch_during_turn_preserves_attribution_and_falls_back(monkeypatch):
    entered = asyncio.Event()
    release = asyncio.Event()

    class SlowProvider:
        async def converse(self, ctx, instructions):
            entered.set()
            await release.wait()
            return {"answer": "Finished", "references": [], "actions": []}

    with TestClient(create_app(settings()), headers=HEADERS) as client:
        state = client.app.state
        old = state.intelligence
        monkeypatch.setattr(old, "provider", SlowProvider())
        path = create(client)

        async def run():
            async def connected():
                return False

            task = asyncio.create_task(
                state.conversations.send(UUID(path.split("/")[-1]), uuid4(), "Health", connected)
            )
            await asyncio.wait_for(entered.wait(), 2)
            result = await state.provider_configuration.update(Configuration(**LOCAL))
            assert result.effective_provider == "deterministic"
            assert old.slots is state.intelligence.slots
            release.set()
            return (await task).messages[-1]

        answer = client.portal.call(run)
        assert (answer.provider, answer.model) == ("ollama", "fixture:small")
        history = message(client, path, "Follow up").json()["messages"]
        assert (history[1]["provider"], history[1]["model"]) == ("ollama", "fixture:small")
        assert (history[-1]["provider"], history[-1]["model"]) == ("deterministic", None)
        assert (
            client.post(BASE + "ask", json={"question": "Health"}).json()["interpretation"] is None
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["oversize", "compressed", "timeout", "disconnect"])
async def test_probe_bounds_and_releases_shared_slot(mode, monkeypatch):
    config = settings(
        intelligence_timeout_seconds=0.04,
        intelligence_concurrency=1,
        ollama_allowed_origins=[ORIGIN],
    )
    state = SimpleNamespace(
        settings=config,
        api_token=config.api_token,
        discovery=SimpleNamespace(store=None),
    )
    manager = ProviderConfiguration(state)
    manager.install(Configuration(**OLLAMA))
    entered = asyncio.Event()

    async def respond(request):
        assert request.url.path == "/api/tags"
        entered.set()
        if mode == "oversize":
            return httpx2.Response(200, content=b"x" * 65537)
        if mode == "compressed":
            return httpx2.Response(200, headers={"Content-Encoding": "gzip"})
        await asyncio.Event().wait()

    async def disconnected():
        if mode != "disconnect":
            return False
        await entered.wait()
        return True

    monkeypatch.setattr(httpx2, "AsyncHTTPTransport", lambda **_: httpx2.MockTransport(respond))
    if mode == "disconnect":
        with pytest.raises(asyncio.CancelledError):
            await manager.probe(disconnected)
    else:
        assert (await manager.probe(disconnected)).status == "failed"
    assert entered.is_set()
    assert not manager.probing and manager.slots._value == 1
