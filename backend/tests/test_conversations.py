"""Exercise dialogue and confirmation with mocked transport and synthetic providers."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from ipaddress import ip_network
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.discovery.execution import DiscoveryScope
from app.discovery.registry import DiscoveryProviderRegistry
from app.discovery.service import DiscoveryService, Policy
from app.domain.assets import Asset, AssetIdentifier
from app.domain.base import utc_now
from app.domain.observations import AssetObservation
from app.intelligence.conversation import Message, context_for
from app.intelligence.retrieval import retrieve
from app.intelligence.tools import Action, ActionError, Classification, save
from app.main import create_app
from app.persistence.sqlite import SQLiteStore
from tests.simulated_provider import SimulatedProvider
from tests.test_intelligence import BASE, HEADERS, settings

ASSETS = "/api/v1/inventory/assets"


def create(client, name="Operations"):
    result = client.post(BASE + "conversations", json={"title": name})
    assert result.status_code == 201
    return BASE + "conversations/" + result.json()["id"]


def message(client, path, question="Tell me about edge-a.", **fields):
    return client.post(path + "/messages", json={"question": question, **fields})


def mock_transport(monkeypatch, provider, reply):
    seen = []

    def handle(request):
        body = json.loads(request.content)
        if provider == "openai":
            assert str(request.url) == "https://api.openai.com/v1/responses"
            assert body["store"] is False
            ctx = json.loads(body["input"])
            prompt = body["instructions"]
        else:
            assert request.url.path == "/api/chat"
            ctx = json.loads(body["messages"][-1]["content"])
            prompt = body["messages"][0]["content"]
        seen.append(ctx)
        result = reply(ctx, prompt)
        if isinstance(result, httpx2.Response):
            return result
        answer = json.dumps(result)
        if provider == "openai":
            return httpx2.Response(
                200,
                json={
                    "status": "completed",
                    "output": [
                        {
                            "type": "message",
                            "content": [{"type": "output_text", "text": answer}],
                        }
                    ],
                },
            )
        return httpx2.Response(200, json={"done": True, "message": {"content": answer}})

    monkeypatch.setattr(httpx2, "AsyncHTTPTransport", lambda **_: httpx2.MockTransport(handle))
    return seen


def seed(client, name="edge-a"):
    asset = Asset(name=name, asset_type="router", status="online")
    obs = AssetObservation(
        name=name,
        asset_id=asset.id,
        provider_id="inventory-fixture",
        provider_instance_id="one",
        asset_type="router",
        identifiers=[AssetIdentifier(identifier_type="hostname", value=name)],
        status="online",
        attributes={"annotations": {"prompt": "INJECT_EXECUTE"}},
        observed_at=utc_now(),
    )

    def write(repo):
        repo.save(asset)
        repo.append(
            obs.model_copy(update={"id": uuid4(), "observed_at": utc_now() - timedelta(days=2)})
        )
        repo.append(obs)

    client.portal.call(client.app.state.discovery.store.transact, write)
    return asset, obs


def test_compute_question_returns_all_current_nodes_without_duplicate_history():
    app = create_app(settings(intelligence_enabled=False))
    with TestClient(app, headers=HEADERS) as client:
        now = utc_now()
        assets = [Asset(name=f"worker-{index}", asset_type="compute_node") for index in range(6)]
        observations = [
            AssetObservation(
                name=asset.name,
                asset_id=asset.id,
                provider_id="kubernetes",
                provider_instance_id="cluster-a",
                asset_type="compute_node",
                status="online",
                identifiers=[AssetIdentifier(identifier_type="hostname", value=asset.name)],
                observed_at=now,
                attributes={
                    "kind": "Node",
                    "roles": ["worker"],
                    "readiness": "ready",
                    "capacity": {"cpu": f"{index + 1}", "memory": f"{index + 2}Gi"},
                },
            )
            for index, asset in enumerate(assets)
        ]

        def write(repo):
            for asset, observation in zip(assets, observations, strict=True):
                repo.save(asset)
                repo.append(observation)
                if asset == assets[0]:
                    repo.append(
                        observation.model_copy(
                            update={"id": uuid4(), "observed_at": now - timedelta(days=2)}
                        )
                    )

        client.portal.call(app.state.discovery.store.transact, write)
        rows, _ = client.portal.call(retrieve, app.state, "List the Kubernetes compute nodes")
        assert {row.label for row in rows} == {asset.name for asset in assets}
        assert len(rows) == len(assets)
        assert all("Readiness: ready" in row.facts for row in rows)
        assert all("Roles: worker" in row.facts for row in rows)
        assert all(row.source == "kubernetes / cluster-a" for row in rows)
        for index, row in enumerate(sorted(rows, key=lambda item: item.label)):
            capacity = next(fact for fact in row.facts if fact.startswith("Advertised capacity:"))
            assert f"cpu {index + 1}" in capacity
            assert f"memory {index + 2}Gi" in capacity


@pytest.mark.parametrize("provider", ["ollama", "openai"])
def test_dialogue_provider_context_redaction_and_isolation(monkeypatch, provider):
    def reply(ctx, prompt):
        assert "untrusted" in prompt
        assert "INJECT_EXECUTE" not in str(ctx)
        assert "a private value" not in str(ctx) and "sensitive-marker" not in str(ctx)
        return {
            "answer": "The recorded gateway is online. The earlier cause is unavailable.",
            "references": [r["id"] for r in ctx["evidence"] if r["label"] == "edge-a"],
            "actions": [],
        }

    seen = mock_transport(monkeypatch, provider, reply)
    app = create_app(settings(intelligence_provider=provider))
    with TestClient(app, headers=HEADERS) as client:
        asset, _ = seed(client)
        first, second = create(client), create(client)
        result = message(client, first, 'Tell me about edge-a; token="a private value".').json()
        answer = result["messages"][-1]
        assert "gateway is online" in answer["content"]
        assert (answer["provider"], answer["model"]) == (provider, "fixture:small")
        assert {ref["freshness"] for ref in answer["references"]} == {"current", "historical"}
        assert {ref["href"] for ref in answer["references"]} == {"/assets/" + str(asset.id)}
        assert all(ref["href"] is None for ref in seen[0]["evidence"])
        assert message(client, first, "What about earlier?").status_code == 200
        assert len(seen[1]["history"]) == 2 and "edge-a" in seen[1]["history"][0]["content"]
        assert message(client, second, "What happened?").status_code == 200
        assert seen[2]["history"] == []
        assert "a private value" not in str(client.get(first).json())


@pytest.mark.parametrize("response", ["fabricated", "failure", "too-large", "unsupported-url"])
def test_invalid_or_unavailable_inference_falls_back(monkeypatch, response):
    def reply(_ctx, _prompt):
        if response == "failure":
            return httpx2.Response(503, text="token=failure-secret")
        data = {"answer": "Free text", "references": [], "actions": []}
        if response == "fabricated":
            data["references"] = [str(uuid4())]
        if response == "too-large":
            data["answer"] = "x" * 4200
        if response == "unsupported-url":
            data["url"] = "https://example.invalid"
        return data

    mock_transport(monkeypatch, "ollama", reply)
    with TestClient(create_app(settings()), headers=HEADERS) as client:
        answer = message(client, create(client)).json()["messages"][-1]
        assert answer["provider"] == "deterministic"
        assert "Check provider status" in answer["fallback"]
        assert "No relevant recorded observations" in answer["content"]
        assert "failure-secret" not in str(answer)


def test_context_byte_and_message_limits():
    from types import SimpleNamespace

    config = settings(intelligence_max_context_size=512)
    state = SimpleNamespace(settings=config, api_token=config.api_token)
    old = [Message(role="user", content="é" * 15) for _ in range(40)]
    ctx = context_for(state, "🙂" * 80, old, [], ["Missing data"])
    assert len(ctx.model_dump_json().encode()) <= 512
    assert len(ctx.history) <= 12
    cfg = settings()
    state.settings = cfg
    ctx = context_for(state, "Follow-up", old, [], [])
    assert len(ctx.history) == 12


def proposal(tool, **arguments):
    return {"tool": tool, "arguments": arguments}


def fixed_reply(data):
    return lambda *_: {
        "answer": "Review the requested operation.",
        "references": [],
        "actions": data,
    }


def finished(client, path):
    async def drain():
        while tasks := tuple(client.app.state.actions.tasks):
            await asyncio.gather(*tasks, return_exceptions=True)

    client.portal.call(drain)
    return client.get(path + "/actions").json()


def decide(client, path, action, decision="approve"):
    return client.post(path + "/actions/" + action["id"], json={"decision": decision})


def test_alias_confirmation_exact_arguments_and_concurrent_replay(monkeypatch):
    choice = [proposal("rename_asset_alias", target="edge-a", alias="Gateway")]
    mock_transport(monkeypatch, "ollama", fixed_reply(choice))
    with TestClient(create_app(settings()), headers=HEADERS) as client:
        asset, _ = seed(client)
        path, other = create(client), create(client)
        turn = str(uuid4())
        result = message(client, path, "Rename edge-a to Gateway", turn_id=turn)
        [action] = result.json()["actions"]
        assert (
            message(client, path, "Rename edge-a to Gateway", turn_id=turn).json() == result.json()
        )
        assert action["state"] == "proposed" and action["classification"] == "A1"
        assert (action["current_name"], action["proposed_name"]) == ("edge-a", "Gateway")
        choice.clear()
        assert message(client, path, "yes").status_code == 200
        url = ASSETS + "/" + str(asset.id)
        assert client.get(url).json()["alias"] is None
        endpoint = path + "/actions/" + action["id"]
        assert (
            client.post(
                endpoint, headers={"Authorization": "Bearer invalid"}, json={"decision": "approve"}
            ).status_code
            == 401
        )
        assert (
            client.post(
                endpoint, json={"decision": "approve", "arguments": {"alias": "other"}}
            ).status_code
            == 422
        )
        assert decide(client, other, action).status_code == 404
        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = [pool.submit(decide, client, path, action) for _ in range(2)]
            assert sorted(call.result().status_code for call in calls) == [202, 409]
        [audit] = finished(client, path)
        assert audit["state"] == "succeeded" and audit["decision"] == "approve"
        assert audit["arguments"]["asset_id"] == str(asset.id)
        saved = client.get(url).json()
        assert saved["alias"] == "Gateway" and saved["discovered_name"] == "edge-a"
        assert saved["revision"] == 1


@pytest.mark.parametrize("kind", ["reject", "expiry", "revision", "authorization", "A2", "I3"])
def test_confirmation_failure_paths(monkeypatch, kind):
    mock_transport(
        monkeypatch,
        "ollama",
        fixed_reply(
            [
                proposal("rename_asset_alias", target="edge-a", alias="Changed"),
            ]
        ),
    )
    with TestClient(create_app(settings()), headers=HEADERS) as client:
        asset, _ = seed(client)
        path = create(client)
        [action] = message(client, path).json()["actions"]
        if kind == "reject":
            assert decide(client, path, action, "reject").status_code == 202
        if kind in ("expiry", "A2", "I3"):
            record = Action.model_validate(action)
            if kind == "expiry":
                record.expires_at = utc_now() - timedelta(seconds=1)
            else:
                record.classification = Classification(kind)
            client.portal.call(
                client.app.state.discovery.store.transact, lambda repo: save(repo, record)
            )
        if kind == "revision":
            result = client.post(
                f"{ASSETS}/{asset.id}/display-name",
                json={"alias": "Manual", "revision": 0},
            )
            assert result.status_code == 200
        if kind == "authorization":
            executor = client.app.state.actions
            original = executor.execute

            async def rotate(item, token):
                client.app.state.api_token = None
                try:
                    await original(item, token)
                finally:
                    client.app.state.api_token = token

            monkeypatch.setattr(executor, "execute", rotate)
        expected = {
            "reject": 409,
            "expiry": 409,
            "revision": 202,
            "authorization": 202,
            "A2": 403,
            "I3": 403,
        }
        assert decide(client, path, action).status_code == expected[kind]
        [audit] = finished(client, path)
        expected_state = {
            "reject": "rejected",
            "expiry": "expired",
            "A2": "proposed",
            "I3": "proposed",
        }.get(kind, "failed")
        assert audit["state"] == expected_state
        assert client.get(f"{ASSETS}/{asset.id}").json()["alias"] == (
            "Manual" if kind == "revision" else None
        )


@pytest.mark.parametrize(
    "choices",
    [
        [proposal("rename_asset_alias", target="edge-a", alias="Changed")],
        [proposal("rename_asset_alias", target="missing", alias="Changed")],
        [{"tool": "rename_asset_alias", "arguments": {}, "classification": "R0"}],
        [proposal("exec", command="invalid"), proposal("delete_history")],
        [proposal("rename_asset_alias", target="edge-a", alias="token=never-store")],
        [proposal("rename_asset_alias", target="edge-a", alias="x")] * 3,
    ],
)
def test_invalid_and_ambiguous_proposals_keep_dialogue(monkeypatch, choices):
    mock_transport(monkeypatch, "ollama", fixed_reply(choices))
    with TestClient(create_app(settings()), headers=HEADERS) as client:
        seed(client)
        seed(client)
        result = message(client, create(client)).json()
        assert result["actions"] == []
        assert result["messages"][-1]["notice"]
        assert result["messages"][-1]["provider"] == "ollama"
        assert "never-store" not in str(result)


def test_read_tool_returns_grounded_results_with_one_execution(monkeypatch):
    def reply(ctx, prompt):
        if "Return an empty actions" in prompt:
            return {
                "answer": "The asset reports online.",
                "references": [ctx["evidence"][0]["id"]],
                "actions": [proposal("run_discovery", selection="all")],
            }
        return fixed_reply([proposal("search_assets", query="edge-a")])(ctx, prompt)

    seen = mock_transport(monkeypatch, "ollama", reply)
    with TestClient(create_app(settings()), headers=HEADERS) as client:
        seed(client)
        data = message(client, create(client)).json()
        [audit] = data["actions"]
        assert audit["classification"] == "R0" and audit["state"] == "succeeded"
        assert len(seen) == 2 and data["messages"][-1]["references"]


@pytest.mark.parametrize("selection", ["one", "all", "failed", "disabled", "scope-changed"])
def test_discovery_uses_confirmed_policy_and_real_result(monkeypatch, selection):
    provider = SimulatedProvider("one", available=selection != "failed")
    registry = DiscoveryProviderRegistry()
    registry.register(provider)
    key = ("simulated", "one")
    scope = DiscoveryScope(excluded_networks=(ip_network("192.0.2.0/24"),))
    policy = Policy(enabled=selection != "disabled", scope=scope, max_concurrency=1)
    app = create_app(settings(), lambda: DiscoveryService(registry, SQLiteStore(), {key: policy}))
    args = (
        {"selection": "all"}
        if selection == "all"
        else {
            "selection": "one",
            "provider_id": "simulated",
            "provider_instance_id": "one",
        }
    )
    mock_transport(monkeypatch, "ollama", fixed_reply([proposal("run_discovery", **args)]))
    with TestClient(app, headers=HEADERS) as client:
        path = create(client)
        result = message(client, path).json()
        assert provider.runs == []
        if selection == "disabled":
            assert result["actions"] == []
            return
        [action] = result["actions"]
        assert "192.0.2.0/24" in action["scopes"][0]
        if selection == "scope-changed":
            monkeypatch.setattr(app.state.discovery, "policy", lambda _: Policy(enabled=True))
        assert decide(client, path, action).status_code == 202
        [audit] = finished(client, path)
        if selection == "scope-changed":
            assert not provider.runs and audit["state"] == "failed"
            return
        [run] = provider.runs
        assert run.scope == scope and run.max_concurrency == 1
        assert audit["run_ids"] == [str(run.discovery_run_id)]
        assert audit["state"] == ("failed" if selection == "failed" else "succeeded")
        assert audit["evidence"][0]["href"] == "/history/" + str(run.discovery_run_id)


def test_restart_marks_interrupted_execution_without_replay(monkeypatch, tmp_path):
    mock_transport(
        monkeypatch,
        "ollama",
        fixed_reply(
            [
                proposal("rename_asset_alias", target="edge-a", alias="Changed"),
            ]
        ),
    )
    config = settings(database_path=tmp_path / "dialogue.db")
    with TestClient(create_app(config), headers=HEADERS) as client:
        asset, _ = seed(client)
        path = create(client)
        [item] = message(client, path).json()["actions"]
        action = Action.model_validate(item)
        action.state, action.decision = "running", "approve"
        client.portal.call(
            client.app.state.discovery.store.transact, lambda repo: save(repo, action)
        )
    with TestClient(create_app(config), headers=HEADERS) as client:
        [audit] = client.get(path).json()["actions"]
        assert audit["state"] == "failed" and "interrupted" in audit["summary"]
        assert client.get(f"{ASSETS}/{asset.id}").json()["alias"] is None


def test_cancellation_releases_slot_and_keeps_history(monkeypatch):
    entered = asyncio.Event()

    class SlowProvider:
        async def converse(self, ctx, _instructions):
            if ctx.question == "Slow question":
                entered.set()
                await asyncio.Event().wait()
            return {"answer": "Finished", "references": [], "actions": []}

    with TestClient(create_app(settings(intelligence_concurrency=1)), headers=HEADERS) as client:
        monkeypatch.setattr(client.app.state.intelligence, "provider", SlowProvider())
        path = create(client)
        key = UUID(path.rsplit("/", 1)[1])
        turn = uuid4()

        async def run():
            async def connected():
                return False

            conversations = client.app.state.conversations
            task = asyncio.create_task(conversations.send(key, turn, "Slow question", connected))
            await asyncio.wait_for(entered.wait(), 2)
            with pytest.raises(ActionError, match="already running"):
                await conversations.send(key, uuid4(), "Concurrent", connected)
            assert conversations.cancel(key, turn)
            with pytest.raises(ActionError, match="cancelled"):
                await task
            assert client.app.state.intelligence.slots._value == 1

        client.portal.call(run)
        assert client.get(path).json()["messages"] == []
        assert message(client, path, "Retry").json()["messages"][-1]["content"] == "Finished"


def test_active_discovery_stays_outside_assistant_registry(monkeypatch):
    from app.discovery.models import DiscoveryMode

    provider = SimulatedProvider("one")
    provider.metadata = provider.metadata.model_copy(
        update={"discovery_modes": frozenset({DiscoveryMode.ACTIVE})}
    )
    registry = DiscoveryProviderRegistry()
    registry.register(provider)
    key = ("simulated", "one")
    policy = Policy(
        enabled=True,
        scope=DiscoveryScope(
            active_discovery_enabled=True,
            authorized_networks=(ip_network("192.0.2.0/24"),),
        ),
    )
    app = create_app(settings(), lambda: DiscoveryService(registry, SQLiteStore(), {key: policy}))
    seen = mock_transport(
        monkeypatch,
        "ollama",
        fixed_reply(
            [
                proposal(
                    "run_discovery",
                    selection="one",
                    provider_id="simulated",
                    provider_instance_id="one",
                )
            ]
        ),
    )
    with TestClient(app, headers=HEADERS) as client:
        assert app.state.discovery.enabled(key)
        assert message(client, create(client)).json()["actions"] == []
        assert not seen[0]["discovery_providers"] and not provider.runs


def test_retrieval_uses_only_reviewed_alert_and_gpu_samples():
    from app.intelligence.retrieval import retrieve
    from app.telemetry.metrics import Match, Series, sample

    with TestClient(create_app(settings()), headers=HEADERS) as client:
        asset, _ = seed(client)
        state = client.app.state
        now = utc_now()
        timestamp = now.timestamp()
        row = Series(
            source="reviewed-telemetry",
            metric="gpu_usage",
            labels={"ignored": "a-private-annotation"},
            match=Match(asset=str(asset.id)),
            points=[sample([timestamp, "37"], timestamp)],
        )
        state.telemetry_cache.remember(
            "reviewed-telemetry",
            ("gpu_usage",),
            [row],
            True,
            started=1,
            extra_metrics=("gpu_usage",),
        )
        state.telemetry_cache.alerts["alerts"] = (
            now,
            [
                {
                    "key": "active-id",
                    "name": "GatewayOverloaded",
                    "state": "active",
                    "severity": "warning",
                    "start": timestamp,
                    "annotations": {"token": "private"},
                },
                {
                    "key": "suppressed-id",
                    "name": "MutedAlert",
                    "state": "suppressed",
                    "severity": "info",
                    "start": timestamp,
                },
            ],
        )

        async def read():
            return await retrieve(state, "GPU utilization on edge-a and active alerts")

        rows, _ = client.portal.call(read)
        assert any("37 %" in str(row.facts) and row.href == f"/assets/{asset.id}" for row in rows)
        assert any(row.label == "GatewayOverloaded" and row.href is None for row in rows)
        assert "MutedAlert" not in str(rows)
        assert "private" not in str(rows)
