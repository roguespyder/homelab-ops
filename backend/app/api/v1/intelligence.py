"""Protect evidence and optional inference with the existing operations bearer check."""

import json
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field, ValidationError

from app.api.v1.operations import authorize
from app.domain.base import DomainModel
from app.intelligence.configuration import (
    Configuration,
    ConfigurationView,
    DiscoveryInput,
    Probe,
)
from app.intelligence.conversation import Conversation
from app.intelligence.evidence import Assessment, Question
from app.intelligence.privacy import safe_text
from app.intelligence.service import Answer, Intelligence, Status
from app.intelligence.tools import Action, ActionError, history, save


async def uncached(response: Response) -> None:
    """Keep operational evidence, dialogue and action history out of caches."""
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/intelligence", dependencies=[Depends(authorize), Depends(uncached)])


async def intelligence(request: Request) -> Intelligence:
    return request.app.state.intelligence


Service = Annotated[Intelligence, Depends(intelligence)]


class ConversationInput(DomainModel):
    title: str = Field(min_length=1, max_length=80)


class TurnInput(DomainModel):
    question: str = Field(min_length=1, max_length=1000)
    turn_id: UUID | None = None


class Decision(DomainModel):
    decision: Literal["approve", "reject"]


def _store(request: Request):
    return request.app.state.discovery.store


def _stamp() -> datetime:
    return datetime.now(UTC)


@router.get("/status")
async def status(service: Service) -> Status:
    """Report local capability without probing a provider on page load."""
    return service.status


async def _configuration_payload(request: Request, limit: int) -> bytearray:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise HTTPException(413, "Request too large")
        body.extend(chunk)
    return body


async def _configuration_body[T: DomainModel](request: Request, schema: type[T]) -> T:
    if request.headers.get("content-type") != "application/json":
        raise HTTPException(415, "Expected JSON")
    body = await _configuration_payload(request, 2048)
    try:
        return schema.model_validate_json(body)
    except ValidationError:
        raise HTTPException(422, "Invalid request") from None


@router.get("/configuration")
async def configuration(request: Request) -> ConfigurationView:
    return request.app.state.provider_configuration.view()


@router.post(
    "/configuration",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": Configuration.model_json_schema()}},
        }
    },
)
async def save_configuration(request: Request) -> ConfigurationView:
    body = await _configuration_body(request, Configuration)
    return await request.app.state.provider_configuration.update(body)


@router.delete("/configuration")
async def reset_configuration(request: Request) -> ConfigurationView:
    await _configuration_payload(request, 0)
    return await request.app.state.provider_configuration.update(None)


@router.post("/configuration/test")
async def test_configuration(request: Request) -> Probe:
    await _configuration_payload(request, 0)
    return await request.app.state.provider_configuration.probe(request.is_disconnected)


@router.post(
    "/configuration/models",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": DiscoveryInput.model_json_schema()}},
        }
    },
)
async def discover_models(request: Request) -> Probe:
    body = await _configuration_body(request, DiscoveryInput)
    return await request.app.state.provider_configuration.probe(
        request.is_disconnected, body.endpoint
    )


@router.get("/health")
async def health(service: Service) -> Assessment:
    """Reassess recorded evidence without requesting inference or new observations."""
    return await service.health()


@router.post("/ask")
async def ask(service: Service, question: Question) -> Answer:
    """Apply the operator's tighter question limit before reading any evidence."""
    if len(question.question) > service.status.max_question_length:
        raise HTTPException(422, "Invalid request")
    return await service.ask(question)


@router.get("/conversations", response_model=list[Conversation])
async def conversations(request: Request) -> list[Conversation]:
    rows = await _store(request).transact(lambda repo: repo.conversations())
    return [Conversation(**row) for row in rows]


@router.post("/conversations", response_model=Conversation, status_code=201)
async def create_conversation(body: ConversationInput, request: Request) -> Conversation:
    key, now = uuid4(), _stamp()
    title = safe_text(body.title, request.app.state)[:80] or "New conversation"
    await _store(request).transact(
        lambda repo: repo.save_conversation(key, title, "[]", now.isoformat())
    )
    return Conversation(id=key, title=title, created_at=now, updated_at=now)


@router.get("/conversations/{key}", response_model=Conversation)
async def get_conversation(key: UUID, request: Request) -> Conversation:
    def read(repo):
        row = repo.conversation(key)
        if row is None:
            raise HTTPException(404, "Conversation not found")
        return Conversation(**row, actions=history(repo, key))

    return await _store(request).transact(read)


@router.patch("/conversations/{key}", response_model=Conversation)
async def rename_conversation(key: UUID, body: ConversationInput, request: Request) -> Conversation:
    def rename(repo):
        row = repo.conversation(key)
        if row is None:
            raise HTTPException(404, "Conversation not found")
        now = _stamp()
        row["title"] = safe_text(body.title, request.app.state)[:80] or "New conversation"
        row["updated_at"] = now
        repo.save_conversation(key, row["title"], json.dumps(row["messages"]), now.isoformat())
        return Conversation(**row, actions=history(repo, key))

    return await _store(request).transact(rename)


@router.delete("/conversations/{key}")
async def delete_conversation(key: UUID, request: Request) -> dict[str, bool]:
    def remove(repo):
        if repo.conversation(key) is None:
            raise HTTPException(404, "Conversation not found")
        actions = history(repo, key)
        if any(a.state in ("approved", "running") for a in actions):
            raise HTTPException(409, "An approved operation is still in progress")
        for action in actions:
            if action.state == "proposed":
                action.state, action.finished_at = "cancelled", _stamp()
                save(repo, action)
        repo.delete_conversation(key)

    await _store(request).transact(remove)
    return {"deleted": True}


@router.post("/conversations/{key}/messages", response_model=Conversation)
async def send_message(
    key: UUID, body: TurnInput, request: Request, service: Service
) -> Conversation:
    question = safe_text(body.question, request.app.state)
    if not question or len(body.question) > service.status.max_question_length:
        raise HTTPException(422, "Invalid request")
    try:
        return await request.app.state.conversations.send(
            key, body.turn_id or uuid4(), question, request.is_disconnected
        )
    except ActionError as exc:
        raise HTTPException(exc.code, str(exc)) from None


@router.post("/conversations/{key}/messages/{turn}/cancel", status_code=202)
async def cancel_message(key: UUID, turn: UUID, request: Request):
    if not request.app.state.conversations.cancel(key, turn):
        raise HTTPException(409, "Turn is no longer cancellable")
    return {"cancelled": True}


@router.get("/conversations/{key}/actions")
async def action_history(key: UUID, request: Request) -> list[Action]:
    return await _store(request).transact(lambda repo: history(repo, key))


@router.post("/conversations/{key}/actions/{action}", status_code=202)
async def decide_action(key: UUID, action: UUID, body: Decision, request: Request) -> Action:
    try:
        return await request.app.state.actions.decide(key, action, body.decision)
    except ActionError as exc:
        raise HTTPException(exc.code, str(exc)) from None
