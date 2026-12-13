"""One explicitly managed application health resource per alias."""

import asyncio
import json
import re
import ssl
from collections import deque
from datetime import UTC, datetime
from ipaddress import ip_address
from pathlib import Path
from time import perf_counter
from typing import Literal
from urllib.parse import urlsplit

import httpx2
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from app.core.config import Settings
from app.discovery.providers.applications import dependencies
from app.domain.applications import Alias, Application, Product, ServiceEvidence
from app.domain.base import utc_now
from app.inventory.names import hostname


class Endpoint(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, strict=True)
    url: str | None = Field(default=None, max_length=512, repr=False, exclude=True)
    health_get: bool = False
    authorization_file: str | None = Field(default=None, repr=False, exclude=True, max_length=1024)
    expected_status: int | None = Field(default=None, ge=100, le=599)
    application: Alias | None = None
    product: Product = "http"
    environment: Alias = "unspecified"
    owner: Alias | None = None
    generation: Alias = "initial"
    dependencies: list[Alias] = Field(default_factory=list, max_length=32)

    def identity(self, alias):
        return Application(
            instance=alias,
            application=self.application or alias,
            **self.model_dump(exclude={"expected_status", "application", "health_get"}),
        )


class Connection(BaseModel):
    peer: str | None = None
    tls_verified: bool | None = None
    valid_from: datetime | None = None
    expires: datetime | None = None
    subject: str | None = None
    issuer: str | None = None


def common_name(groups):
    for group in groups:
        for k, v in group:
            if (
                k == "commonName"
                and re.fullmatch(r"[a-zA-Z0-9.* -]{1,100}", v)
                and not re.search("token|secret|password|bearer|basic ", v, re.I)
            ):
                return v
    return None


def connection(response, https):
    result = Connection(tls_verified=True if https else None)
    stream = response.extensions.get("network_stream")
    if stream is None:
        return result
    try:
        peer = stream.get_extra_info("server_addr")
        if peer:
            result.peer = str(ip_address(peer[0]))
        tls = stream.get_extra_info("ssl_object") if https else None
        if tls and (cert := tls.getpeercert()):
            for key, field in [("notBefore", "valid_from"), ("notAfter", "expires")]:
                if key in cert:
                    setattr(
                        result,
                        field,
                        datetime.fromtimestamp(ssl.cert_time_to_seconds(cert[key]), UTC),
                    )
            result.subject = common_name(cert.get("subject", ()))
            result.issuer = common_name(cert.get("issuer", ()))
    except (AttributeError, TypeError, ValueError, IndexError, OSError, OverflowError, KeyError):
        pass
    return result


class Sample(Connection):
    checked_at: datetime
    latency_ms: int
    available: bool
    status: int | None
    error: Literal["timeout", "unavailable", "headers", "unexpected status"] | None = None


def valid_url(value: str) -> bool:
    if not re.fullmatch(r"https?://[a-zA-Z0-9.\[\]:-]+(?:/[\w./~-]*)?", value, re.ASCII):
        return False
    url = urlsplit(value)
    host = url.hostname
    if not host or url.port == 0 or url.netloc.endswith(":") or ".." in url.path:
        return False
    try:
        ip_address(host)
    except ValueError:
        if not hostname(host) or host.rstrip(".").split(".")[-1].isdigit():
            return False
    else:
        if url.path.strip("/").isdigit():
            return False
    return str(httpx2.URL(value)) == value


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def endpoints(settings: Settings) -> dict[str, Endpoint]:
    if settings.demo_enabled or not settings.monitoring_enabled:
        return {}
    try:
        path = settings.endpoints_file
        if path and path.stat().st_size <= 65536:
            data = json.loads(path.read_text(encoding="utf8"), object_pairs_hook=unique)
            if isinstance(data, dict) and 0 < len(data) <= 32:
                targets = TypeAdapter(dict[Alias, Endpoint]).validate_python(
                    {k: {"url": v} if isinstance(v, str) else v for k, v in data.items()}
                )
                if all(
                    (
                        valid_url(v.url)
                        if v.url
                        else v.url is None
                        and v.application
                        and not v.health_get
                        and v.expected_status is None
                    )
                    and (
                        v.authorization_file is None
                        or v.url
                        and v.url.startswith("https://")
                        and Path(v.authorization_file).is_absolute()
                    )
                    for v in targets.values()
                ):
                    return targets
    except (OSError, ValueError, httpx2.InvalidURL, RecursionError):
        pass
    raise ValueError("Invalid monitoring configuration") from None


def authorization(path):
    with Path(path).open("rb") as stream:
        header = stream.read(8193)
    if len(header) > 8192:
        raise OSError
    value = header.decode("ascii").strip()
    if not re.fullmatch(r"(Bearer|Basic) [A-Za-z0-9._~+/=-]{1,8000}", value):
        raise OSError
    return value


class Busy(Exception):
    pass


class Monitor:
    def __init__(self, settings: Settings):
        self._targets = endpoints(settings)
        self.applications = {k: v.identity(k) for k, v in self._targets.items()}
        self.history: dict[str, deque[Sample]] = {k: deque(maxlen=64) for k in self._targets}
        self.latest: dict[str, Sample | None] = dict.fromkeys(
            k for k, v in self._targets.items() if v.url
        )

        self._running: set[str] = set()

    def health_resource(self, key: str) -> bool:
        return self._targets[key].health_get

    def evidence(self, key: str):
        for sample in self.history[key]:
            yield ServiceEvidence(
                provider="endpoint",
                source=key,
                identity=self.applications[key].generation,
                observed_at=sample.checked_at,
                protocol=urlsplit(self._targets[key].url).scheme,
                endpoint=key,
                availability=sample.available,
                dependencies=list(dependencies(self.applications[key], self.applications)),
            )

    async def check(self, key: str) -> Sample:
        target = self._targets[key]
        url = target.url
        if not url:
            raise KeyError(key)
        if key in self._running or len(self._running) >= 4:
            raise Busy
        self._running.add(key)
        start = perf_counter()
        status = None
        facts = Connection()
        error = None
        try:
            async with asyncio.timeout(5):
                headers = {"Connection": "close"}
                if target.authorization_file:
                    headers["Authorization"] = await asyncio.to_thread(
                        authorization, target.authorization_file
                    )
                request = httpx2.Request(
                    "GET" if target.health_get else "HEAD", url, headers=headers
                )
                # Direct transport has no redirect, proxy, cookie or auth middleware.
                async with httpx2.AsyncHTTPTransport(
                    verify=True, trust_env=False, retries=0
                ) as transport:
                    response = await transport.handle_async_request(request)
                    try:
                        if sum(len(k) + len(v) for k, v in response.headers.raw) <= 16384:
                            status = response.status_code
                            facts = connection(response, url.startswith("https://"))
                        else:
                            error = "headers"
                    finally:
                        await response.aclose()
        except (TimeoutError, httpx2.TimeoutException):
            error = "timeout"
        except (OSError, UnicodeError, httpx2.HTTPError):
            error = "unavailable"
        finally:
            self._running.remove(key)
        if error:
            status = None
        elif status is not None and not (
            status == target.expected_status if target.expected_status else 200 <= status < 300
        ):
            error = "unexpected status"
        result = Sample(
            **facts.model_dump(),
            error=error,
            checked_at=utc_now(),
            latency_ms=round((perf_counter() - start) * 1000),
            available=status is not None and error is None,
            status=status,
        )
        self.history[key].append(result)
        self.latest[key] = result
        return result
