"""Persistent, installation-scoped dashboard bookmarks."""

import json
import re
from typing import Annotated
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.v1.operations import authorize

router = APIRouter(
    prefix="/dashboard/services", tags=["dashboard"], dependencies=[Depends(authorize)]
)


class DashboardService(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=8, max_length=2048)
    category: str = Field(default="Applications", min_length=1, max_length=64)
    description: str = Field(default="", max_length=240)
    icon: str = Field(default="server", pattern=r"^(server|shield|wifi|cloud|cpu|box)$")
    favorite: bool = False
    pinned: bool = False
    hidden: bool = False
    order: int = Field(default=0, ge=0, le=1000000)
    source: str = "manual"

    @field_validator("name", "category", "description")
    @classmethod
    def clean_text(cls, value: str) -> str:
        if any(ord(char) < 32 for char in value):
            raise ValueError("Control characters are not allowed")
        return value.strip()

    @field_validator("url")
    @classmethod
    def valid_url(cls, value: str) -> str:
        if any(ord(char) < 32 for char in value):
            raise ValueError("Control characters are not allowed")
        parts = urlsplit(value)
        if (
            parts.scheme not in {"http", "https"}
            or not parts.hostname
            or parts.username
            or parts.password
        ):
            raise ValueError("A valid HTTP or HTTPS URL without credentials is required")
        try:
            parts.port
        except ValueError as exc:
            raise ValueError("Invalid URL port") from exc
        return value


async def store(request: Request):
    return request.app.state.discovery.store


Store = Annotated[object, Depends(store)]


@router.get("")
async def list_services(storage: Store) -> list[dict]:
    rows = await storage.transact(lambda repos: repos.dashboard_services())
    return sorted(
        rows, key=lambda row: (not row.get("pinned", False), row.get("order", 0), row["id"])
    )


@router.put("")
async def save_service(service: DashboardService, storage: Store) -> dict:
    data = service.model_dump()
    await storage.transact(lambda repos: repos.save_dashboard_service(service.id, json.dumps(data)))
    return data


@router.delete("/{service_id}", status_code=204)
async def delete_service(service_id: str, storage: Store) -> None:
    if not re.fullmatch(r"[\w-]{1,64}", service_id):
        raise HTTPException(404, "Service not found")
    await storage.transact(lambda repos: repos.delete_dashboard_service(service_id))
