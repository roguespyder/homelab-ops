"""Opt-in reverse hints for already observed, explicitly authorized addresses."""

import asyncio
import sys
from collections import OrderedDict, defaultdict
from ipaddress import ip_address
from time import monotonic

from app.core.config import Settings
from app.discovery.execution import DiscoveryContext
from app.domain.base import utc_now
from app.domain.hostnames import hostname
from app.domain.observations import AssetObservation


async def lookup(address: str) -> str | None:
    """The OS resolver can block indefinitely in libc. Kill and reap on timeout.

    Isolate it from backend credentials and use only the configured system
    resolver. Never send a shell command or a forward lookup for untrusted text.
    """
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        "-S",
        "-c",
        "import socket,sys; print(socket.gethostbyaddr(sys.argv[1])[0][:254])",
        address,
        env={},
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        data, _ = await process.communicate()
        if not process.returncode:
            return data.decode("ascii").removesuffix("\n")
    finally:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()


class Resolver:
    def __init__(self, settings: Settings):
        self.timeout = settings.reverse_dns_timeout_seconds
        self.ttl = settings.reverse_dns_ttl_seconds
        self.limit = settings.reverse_dns_concurrency
        self.slots = asyncio.Semaphore(self.limit)
        self.cache = OrderedDict()

    async def enrich(self, events: list[AssetObservation], context: DiscoveryContext) -> None:
        # The built-in policy uses a batch cap. Skip optional queries when a
        # caller requests a stricter per-second policy we cannot guarantee.
        if context.rate_limit_per_second is not None:
            return
        groups = defaultdict(list)
        for event in events:
            ip = ip_address(event.identifiers[0].value)
            if context.scope.allows_active_address(ip) and not (
                ip.is_loopback
                or ip.is_multicast
                or ip.is_unspecified
                or ip.is_link_local
                or ip.is_reserved
                or (ip.version == 6 and ip.ipv4_mapped)
            ):
                groups[str(ip)].append(event)
        pending = []
        for key in sorted(groups):
            cached = self.cache.get(key)
            if cached and cached[0] > monotonic():
                self._attach(groups[key], cached[1])
            elif len(pending) < 32:
                pending.append(key)

        async def worker():
            while pending:
                key = pending.pop()
                hint = None
                async with self.slots:
                    try:
                        async with asyncio.timeout(self.timeout):
                            raw = await lookup(key)
                        name = hostname(raw) if raw else None
                        if name and not name.split(".")[-1].isdigit():
                            hint = dict(address=key, name=name, observed_at=utc_now().isoformat())
                    except (OSError, ValueError, RuntimeError):
                        # Cache misses and timeouts too. Never persist diagnostics.
                        pass
                self.cache[key] = (monotonic() + self.ttl, hint)
                self.cache.move_to_end(key)
                if len(self.cache) > 1024:
                    self.cache.popitem(last=False)
                self._attach(groups[key], hint)

        async with asyncio.TaskGroup() as tasks:
            for _ in range(min(self.limit, context.max_concurrency, len(pending))):
                tasks.create_task(worker())

    @staticmethod
    def _attach(events, hint):
        if hint:
            for event in events:
                event.attributes["reverse_dns"] = hint
