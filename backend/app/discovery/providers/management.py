"""Explicit manual management reads. No learned address can become a target."""

import asyncio
import json
import re
from datetime import datetime
from pathlib import Path

import httpx2
from pydantic import TypeAdapter

from app.domain.base import utc_now
from app.domain.management import Device, Interface, rates
from app.monitoring import authorization, unique


def load(path):
    with Path(path).open("rb") as stream:
        data = stream.read(262145)
    if len(data) > 262144:
        raise ValueError
    return json.loads(data, object_pairs_hook=unique)


async def routeros(device):
    auth = await asyncio.to_thread(authorization, device.private_file)
    request = httpx2.Request(
        "GET",
        device.endpoint.rstrip("/") + "/rest/interface",
        headers={"Authorization": auth, "Accept-Encoding": "identity"},
    )
    async with httpx2.AsyncHTTPTransport(verify=True, trust_env=False, retries=0) as transport:
        response = await transport.handle_async_request(request)
        try:
            if (
                response.status_code != 200
                or response.headers.get("content-encoding", "identity") != "identity"
            ):
                raise ValueError
            body = bytearray()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > 262144:
                    raise ValueError
                body.extend(chunk)
        finally:
            await response.aclose()
    rows = json.loads(body, object_pairs_hook=unique)
    if (
        not isinstance(rows, list)
        or len(rows) > 256
        or auth.split()[1] in json.dumps(rows, ensure_ascii=False)
    ):
        raise ValueError
    result = []
    for r in rows:
        values = {
            key: int(r[field])
            for key, field in [
                ("rx", "rx-byte"),
                ("tx", "tx-byte"),
                ("rx_errors", "rx-error"),
                ("tx_errors", "tx-error"),
                ("rx_drops", "rx-drop"),
                ("tx_drops", "tx-drop"),
            ]
            if field in r and re.fullmatch("[0-9]{1,20}", str(r[field]))
        }
        result.append(
            Interface(
                name=r["name"],
                admin={"false": True, "true": False}.get(r.get("disabled")),
                up={"true": True, "false": False}.get(r.get("running")),
                **values,
            )
        )
    return result


async def snmpv3(device):
    from pysnmp.hlapi.v3arch import asyncio as snmp

    config = await asyncio.to_thread(load, device.private_file)
    user, auth, privacy = (config[k] for k in ("user", "auth", "privacy"))
    if not all(
        isinstance(v, str) and 8 <= len(v) <= 128 for v in (auth, privacy)
    ) or not re.fullmatch(r"[\w.-]{1,32}", user):
        raise ValueError
    security = snmp.UsmUserData(
        user,
        auth,
        privacy,
        authProtocol=snmp.USM_AUTH_HMAC192_SHA256,
        privProtocol=snmp.USM_PRIV_CFB128_AES,
    )
    engine = snmp.SnmpEngine(maxMessageSize=8192)
    try:
        udp = snmp.Udp6TransportTarget if ":" in device.endpoint else snmp.UdpTransportTarget
        target = await udp.create((device.endpoint, 161), timeout=1, retries=0)
        result = []
        for index in device.indexes:
            columns = ["31.1.1.1." + str(n) for n in (1, 6, 10, 15, 19)] + [
                "2.2.1." + str(n) for n in (7, 8, 13, 14, 19, 20)
            ]
            oids = ["1.3.6.1.2.1." + col + "." + str(index) for col in columns]
            error, status, _, pairs = await snmp.get_cmd(
                engine,
                security,
                target,
                snmp.ContextData(),
                *(snmp.ObjectType(snmp.ObjectIdentity(oid)) for oid in oids),
                lookupMib=False,
            )
            if error or status or [str(k) for k, v in pairs] != oids:
                raise ValueError
            values = [v for k, v in pairs]
            name = bytes(values[0]).decode("ascii")
            if any(v in name for v in (auth, privacy)):
                raise ValueError
            rx, tx, speed, disc, admin, oper, rd, re_, td, te = [
                int(v) if hasattr(v, "__int__") else None for v in values[1:]
            ]
            result.append(
                Interface(
                    index=index,
                    name=name,
                    rx=rx,
                    tx=tx,
                    speed=speed * 1000000 if speed else None,
                    discontinuity=disc,
                    admin={1: True, 2: False}.get(admin),
                    up={1: True, 2: False}.get(oper),
                    rx_errors=re_,
                    tx_errors=te,
                    rx_drops=rd,
                    tx_drops=td,
                )
            )
        return result
    finally:
        engine.close_dispatcher()


async def snapshot(device):
    data = await asyncio.to_thread(load, device.private_file)
    if data["alias"] != device.alias or data["generation"] != device.generation:
        raise ValueError
    stamp = datetime.fromisoformat(data["observed_at"])
    if stamp.tzinfo is None or stamp > utc_now():
        raise ValueError
    return stamp, TypeAdapter(list[Interface]).validate_python(data["interfaces"])


class Management:
    def __init__(self, settings):
        self.devices = {}
        self.latest = {}
        self.running = set()
        if settings.demo_enabled or not settings.network_management_file:
            return
        try:
            rows = TypeAdapter(list[Device]).validate_python(load(settings.network_management_file))
            self.devices = {row.alias: row for row in rows}
            if len(rows) != len(self.devices) or len(rows) > 32:
                raise ValueError
        except Exception:
            raise ValueError("Invalid management configuration") from None

    def inventory(self):
        return [
            dict(
                **d.model_dump(exclude={"indexes"}),
                **self.latest.get(
                    k,
                    dict(
                        state="unsupported" if d.adapter in ("omada", "pfsense") else "unchecked",
                        interfaces=[],
                    ),
                ),
            )
            for k, d in self.devices.items()
        ]

    async def refresh(self, key):
        d = self.devices[key]
        if key in self.running or len(self.running) >= 4:
            raise RuntimeError
        if d.adapter in ("omada", "pfsense"):
            return {"state": "unsupported", "interfaces": []}
        self.running.add(key)
        try:
            async with asyncio.timeout(5):
                if d.adapter == "snapshot":
                    stamp, ports = await snapshot(d)
                else:
                    ports = await (routeros(d) if d.adapter == "routeros" else snmpv3(d))
                    stamp = utc_now()
                indices = [p.index for p in ports if p.index is not None]
                if (
                    len(ports) > 256
                    or len({p.name for p in ports}) != len(ports)
                    or len(set(indices)) != len(indices)
                ):
                    raise ValueError
                previous = self.latest.get(key, {})
                elapsed = (stamp - previous.get("observed_at", stamp)).total_seconds()
                old = {p["port"].name: p["port"] for p in previous.get("interfaces", [])}
                samples = [dict(port=p, **rates(old.get(p.name), p, elapsed)) for p in ports]
                result = dict(state="observed", observed_at=stamp, interfaces=samples)
        except Exception:
            result = dict(state="unavailable", interfaces=[])
        finally:
            self.running.remove(key)
        self.latest[key] = result
        return result
