"""Explicit Kubernetes connections. Never hand untrusted input to a plugin loader."""

import asyncio
import base64
import json
import os
import re
import ssl
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Event
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

import urllib3
import yaml
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from app.discovery.models import ProviderHealth
from app.discovery.providers.linux import mac as normalize_mac

_pool = ThreadPoolExecutor(4, thread_name_prefix="kubernetes")
_slots = BoundedSemaphore(4)


class NodeLink(BaseModel):
    """An operator assertion scoped to one collector and Kubernetes object lifetime."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    cluster_uid: UUID
    node_uid: UUID
    scope: str = Field(pattern=r"^local/[^/\s]{1,15}$")
    mac: str = Field(pattern=r"^(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")

    @model_validator(mode="after")
    def unicast(self):
        if not normalize_mac(self.mac):
            raise ValueError("Invalid link address")
        return self


class Connection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,47}$")
    name: str = Field(pattern=r"^[\w][\w .()-]{0,63}$")
    mode: Literal["kubeconfig", "in-cluster"]
    node_links: tuple[NodeLink, ...] = Field(default=(), max_length=512)
    file: Path | None = None
    context: str | None = Field(default=None, min_length=1, max_length=256)
    connect: int = Field(default=3, ge=1, le=5, strict=True)
    read: int = Field(default=8, ge=1, le=15, strict=True)

    @model_validator(mode="after")
    def explicit(self):
        if self.mode == "kubeconfig":
            if not (
                self.file and self.file.is_absolute() and self.context and self.context.strip()
            ):
                raise ValueError("Explicit absolute file and context required")
        elif self.file is not None or self.context is not None:
            raise ValueError("Unexpected kubeconfig options")
        return self


def _read(path):
    if not path.is_file():
        raise ValueError
    with path.open("rb") as stream:
        data = stream.read(1048577)
    if len(data) > 1048576:
        raise ValueError
    return data.decode()


def connections(path):
    if not path:
        return []
    try:
        items = TypeAdapter(list[Connection]).validate_json(_read(path))
        if len(items) <= 32 and len({i.id for i in items}) == len(items):
            return items
    except Exception:
        pass
    raise ValueError("Invalid Kubernetes configuration")


class _UniqueLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep)
        if len(result) != len(node.value):
            raise ValueError
        return result


def _credentials(config):
    if config.mode == "in-cluster":
        root = Path("/var/run/secrets/kubernetes.io/serviceaccount")
        host = os.environ["KUBERNETES_SERVICE_HOST"]
        if ":" in host:
            host = f"[{host}]"
        return (
            f"https://{host}:{int(os.environ['KUBERNETES_SERVICE_PORT'])}",
            _read(root / "ca.crt"),
            {"token": _read(root / "token").strip()},
        )
    raw = _read(config.file)
    if any(isinstance(t, yaml.tokens.AliasToken) for t in yaml.scan(raw)):
        raise ValueError
    doc = yaml.load(raw, Loader=_UniqueLoader)

    def select(kind, name):
        if not isinstance(name, str) or not name.strip():
            raise ValueError
        (entry,) = [e[kind] for e in doc[kind + "s"] if e["name"] == name]
        return entry

    context = select("context", config.context)
    # Context namespaces are optional in kubeconfig; absent namespace means
    # the Kubernetes default namespace and must not invalidate the context.
    namespace = context.get("namespace")
    if namespace is not None and (not isinstance(namespace, str) or not namespace.strip()):
        raise ValueError
    cluster = select("cluster", context["cluster"])
    user = select("user", context["user"])
    if set(cluster) - {"server", "certificate-authority-data", "insecure-skip-tls-verify"} or (
        cluster.get("insecure-skip-tls-verify", False) is not False
    ):
        raise ValueError
    ca = (
        base64.b64decode(cluster["certificate-authority-data"], validate=True).decode("ascii")
        if ("certificate-authority-data" in cluster)
        else None
    )
    return cluster["server"], ca, user


@contextmanager
def session(config):
    server, ca, user = _credentials(config)
    if not re.fullmatch(r"https://(?:[a-zA-Z0-9.-]+|\[[a-fA-F0-9:]+\])(?::[0-9]+)?/?", server):
        raise ValueError
    url = urlsplit(server)
    if url.port == 0:
        raise ValueError
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    if ca is None:
        tls.load_default_certs()
    else:
        tls.load_verify_locations(cadata=ca)
    headers = {}
    if set(user) == {"token"} and re.fullmatch(r"[a-zA-Z0-9._~+/=-]+", user["token"]):
        headers["Authorization"] = "Bearer " + user["token"]
    elif set(user) == {"client-certificate-data", "client-key-data"}:
        with TemporaryDirectory() as directory:
            for key in user:
                Path(directory, key).write_bytes(base64.b64decode(user[key], validate=True))
            tls.load_cert_chain(
                Path(directory, "client-certificate-data"),
                Path(directory, "client-key-data"),
                password=lambda: b"",
            )
    else:
        raise ValueError
    with urllib3.HTTPSConnectionPool(
        url.hostname, port=url.port, ssl_context=tls, cert_reqs=ssl.CERT_REQUIRED
    ) as pool:

        def get(path):
            response = pool.request(
                "GET",
                path,
                headers=headers,
                redirect=False,
                retries=False,
                preload_content=False,
                timeout=urllib3.Timeout(connect=config.connect, read=config.read),
            )
            try:
                if response.status in (401, 403):
                    raise PermissionError
                if response.status == 404:
                    raise FileNotFoundError
                if response.status != 200 or response.headers.get("Content-Encoding"):
                    raise ValueError
                body = response.read(4194305)
                if len(body) > 4194304:
                    raise ValueError
                payload = json.loads(body)
                if "token" in user and user["token"] in json.dumps(payload):
                    raise ValueError
                return payload
            finally:
                response.close()
                response.release_conn()

        yield get


_DEADLINE = 30


def _run(config, operation, cancelled):
    deadline = monotonic() + _DEADLINE
    try:
        with session(config) as get:

            def bounded_get(path):
                if cancelled.is_set() or monotonic() >= deadline:
                    raise TimeoutError
                return get(path)

            return operation(bounded_get)
    except Exception:
        return None


async def request(config, operation):
    if not _slots.acquire(False):
        return None
    try:
        cancelled = Event()
        future = _pool.submit(_run, config, operation, cancelled)
    except Exception:
        _slots.release()
        return None
    future.add_done_callback(lambda _: _slots.release())
    try:
        return await asyncio.wait_for(asyncio.wrap_future(future), _DEADLINE)
    except TimeoutError:
        return None
    finally:
        cancelled.set()


async def health(config):
    ok = await request(config, lambda get: bool(get("/version")["gitVersion"]))
    return ProviderHealth(
        provider_id="kubernetes",
        provider_instance_id=config.id,
        status="healthy" if ok else "unavailable",
        message=None if ok else "Kubernetes API unavailable",
    )
