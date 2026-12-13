"""Explicit, read-only sources. No cookies, redirects or environmental auth."""

import asyncio
import json
import re
import ssl
import time
from pathlib import Path
from typing import Literal
from uuid import UUID

import httpx2
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from app.monitoring import valid_url

MAX_BYTES = 4 * 1024**2


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    kind: Literal["prometheus", "alertmanager"] = "prometheus"
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")
    name: str = Field(min_length=1, max_length=80)
    endpoint: str = Field(max_length=512, repr=False)
    timeout: float = Field(default=3, ge=0.1, le=15)
    authorization_file: Path | None = Field(default=None, repr=False)
    ca_file: Path | None = Field(default=None, repr=False)
    cluster_instance: str | None = None
    cluster_uid: str | None = None
    cluster_label: str | None = None
    mappings: dict[str, str] = {}
    assets: dict[str, UUID] = {}
    devices: dict[str, str] = {}


class Unavailable(Exception):
    pass


class Client:
    def __init__(self, config: Source, slots: asyncio.Semaphore):
        self.config = config
        self.slots = slots
        if not valid_url(config.endpoint) or (
            config.authorization_file and not config.endpoint.startswith("https://")
        ):
            raise ValueError("Invalid telemetry endpoint")
        self.context = ssl.create_default_context(cafile=config.ca_file)
        self._headers = {"Accept-Encoding": "identity"}
        if path := config.authorization_file:
            with path.open("rb") as stream:
                auth = stream.read(8193).decode("ascii").strip()
            if not re.fullmatch(r"(Bearer|Basic) [A-Za-z0-9._~+/=-]{1,8000}", auth):
                raise ValueError("Invalid authorization")
            self._headers["Authorization"] = auth

    async def read(
        self,
        operation: Literal["status/buildinfo", "targets", "query", "query_range", "alerts"],
        **params,
    ):
        if operation not in (
            {"alerts"}
            if self.config.kind == "alertmanager"
            else {"status/buildinfo", "targets", "query", "query_range"}
        ):
            raise Unavailable
        url = (
            self.config.endpoint.rstrip("/")
            + ("/api/v2/" if operation == "alerts" else "/api/v1/")
            + operation
        )
        try:
            async with self.slots, asyncio.timeout(self.config.timeout):
                request = httpx2.Request("GET", url, params=params, headers=self._headers)
                async with httpx2.AsyncHTTPTransport(
                    verify=self.context, trust_env=False, retries=0
                ) as transport:
                    response = await transport.handle_async_request(request)
                    try:
                        if (
                            response.status_code != 200
                            or response.headers.get("content-encoding", "identity") != "identity"
                        ):
                            raise Unavailable
                        body = bytearray()
                        async for chunk in response.aiter_bytes():
                            if len(body) + len(chunk) > MAX_BYTES:
                                raise Unavailable
                            body.extend(chunk)
                    finally:
                        await response.aclose()
                payload = json.loads(body)
                auth = self._headers.get("Authorization")
                if auth and auth.split(" ", 1)[1] in json.dumps(payload, ensure_ascii=False):
                    raise Unavailable
                if operation == "alerts":
                    if isinstance(payload, list) and len(payload) <= 5000:
                        return payload
                    raise Unavailable
                if (
                    isinstance(payload, dict)
                    and payload.get("status") == "success"
                    and isinstance(payload.get("data"), dict)
                ):
                    return payload
        except (ValueError, RecursionError, httpx2.HTTPError, OSError, TimeoutError):
            pass
        raise Unavailable

    async def query(self, expression: str, end: int, duration: int = 0):
        if not 0 <= duration <= 604800 or len(expression) > 4096:
            raise Unavailable
        params = {"query": expression, "limit": 2001}
        if duration:
            params.update(start=end - duration, end=end, step=max(15, (duration + 299) // 300))
        else:
            params.update(time=end)
        result = await self.read("query_range" if duration else "query", **params)
        rows = result["data"].get("result")
        if (
            not isinstance(rows, list)
            or len(rows) > 2000
            or any(
                not isinstance(r, dict)
                or not isinstance(r.get("values", []), list)
                or len(r.get("values", [])) > 301
                for r in rows
            )
            or sum(len(r.get("values", [None])) for r in rows) > 60000
        ):
            raise Unavailable
        return rows, bool(result.get("warnings"))

    async def status(self):
        capabilities = []
        version = None
        try:
            value = (await self.read("status/buildinfo"))["data"].get("version")
            if isinstance(value, str) and re.fullmatch(r"v?\d+\.\d+\.\d+[.\w-]{0,32}", value):
                version = value
                capabilities.append("buildinfo")
        except Unavailable:
            pass
        for duration in (0, 15):
            try:
                await self.query("vector(1)", int(time.time()), duration)
                capabilities.append("range" if duration else "instant")
            except Unavailable:
                pass
        return dict(
            id=self.config.id,
            name=self.config.name,
            version=version,
            capabilities=capabilities,
            connected=bool(capabilities),
        )


def sources(settings):
    if settings.demo_enabled or not (path := settings.telemetry_file):
        return {}
    try:
        if path.stat().st_size <= 65536:
            entries = TypeAdapter(list[Source]).validate_json(path.read_bytes())
            if len(entries) <= 8 and len({s.id for s in entries}) == len(entries):
                slots = asyncio.Semaphore(4)
                return {s.id: Client(s, slots) for s in entries}
    except (OSError, ValueError, httpx2.InvalidURL, RecursionError):
        pass
    raise ValueError("Invalid telemetry configuration") from None
