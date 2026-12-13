"""One explicitly managed application health resource per alias."""

import asyncio
import json
import re
from datetime import datetime
from ipaddress import ip_address
from time import perf_counter
from urllib.parse import urlsplit

import httpx2
from pydantic import BaseModel

from app.core.config import Settings
from app.domain.base import utc_now
from app.inventory.names import hostname


class Sample(BaseModel):
    checked_at: datetime
    latency_ms: int
    available: bool
    status: int | None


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


def endpoints(settings: Settings) -> dict[str, str]:
    if settings.demo_enabled or not settings.monitoring_enabled:
        return {}
    try:
        path = settings.endpoints_file
        if path and path.stat().st_size <= 65536:
            data = json.loads(path.read_text(encoding="utf8"))
            if (
                isinstance(data, dict)
                and 0 < len(data) <= 32
                and all(
                    re.fullmatch("[a-z][a-z0-9_-]{0,39}", key)
                    and isinstance(url, str)
                    and len(url) <= 512
                    and valid_url(url)
                    for key, url in data.items()
                )
            ):
                return data
    except (OSError, ValueError, httpx2.InvalidURL, RecursionError):
        pass
    raise ValueError("Invalid monitoring configuration") from None


class Busy(Exception):
    pass


class Monitor:
    def __init__(self, settings: Settings):
        self._targets = endpoints(settings)
        self.latest: dict[str, Sample | None] = dict.fromkeys(self._targets)
        self._running: set[str] = set()

    async def check(self, key: str) -> Sample:
        url = self._targets[key]
        if key in self._running or len(self._running) >= 4:
            raise Busy
        self._running.add(key)
        start = perf_counter()
        status = None
        try:
            async with asyncio.timeout(5):
                request = httpx2.Request("HEAD", url, headers={"Connection": "close"})
                # Direct transport has no redirect, proxy, cookie or auth middleware.
                async with httpx2.AsyncHTTPTransport(
                    verify=True, trust_env=False, retries=0
                ) as transport:
                    response = await transport.handle_async_request(request)
                    await response.aclose()
                    if sum(len(k) + len(v) for k, v in response.headers.raw) <= 16384:
                        status = response.status_code
        except (TimeoutError, OSError, httpx2.HTTPError):
            status = None
        finally:
            self._running.remove(key)
        result = Sample(
            checked_at=utc_now(),
            latency_ms=round((perf_counter() - start) * 1000),
            available=status is not None and 200 <= status < 300,
            status=status,
        )
        self.latest[key] = result
        return result
