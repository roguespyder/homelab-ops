"""Protect evidence and optional inference with the existing operations bearer check."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.api.v1.operations import authorize
from app.intelligence.evidence import Assessment, Question
from app.intelligence.service import Answer, Intelligence, Status

router = APIRouter(prefix="/intelligence", dependencies=[Depends(authorize)])


async def intelligence(request: Request, response: Response) -> Intelligence:
    """Keep time-sensitive infrastructure assessments out of HTTP caches."""
    response.headers["Cache-Control"] = "no-store"
    return request.app.state.intelligence


Service = Annotated[Intelligence, Depends(intelligence)]


@router.get("/status")
async def status(service: Service) -> Status:
    """Report local capability without probing a provider on page load."""
    return service.status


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
