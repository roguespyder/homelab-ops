"""Evidence scoped to the configured device generation, never a machine merge."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.applications import Alias

Name = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.:/ -]{1,80}$")]
Counter = Annotated[int, Field(ge=0, le=2**64 - 1)]
Index = Annotated[int, Field(ge=1, le=2147483647)]


class Interface(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    index: Index | None = None
    name: Name
    admin: bool | None = None
    up: bool | None = None
    speed: Counter | None = None
    duplex: Literal["half", "full"] | None = None
    kind: Literal["physical", "virtual", "unknown"] = "unknown"
    rx: Counter | None = None
    tx: Counter | None = None
    rx_errors: Counter | None = None
    tx_errors: Counter | None = None
    rx_drops: Counter | None = None
    tx_drops: Counter | None = None
    discontinuity: Counter | None = None
    vlans: list[Annotated[int, Field(ge=1, le=4094)]] = Field(default_factory=list, max_length=128)
    aggregate: Name | None = None
    lldp: list[Name] = Field(default_factory=list, max_length=16)
    gateways: list[Name] = Field(default_factory=list, max_length=32)
    routes: list[Name] = Field(default_factory=list, max_length=32)


class Device(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    alias: Alias
    generation: Alias
    role: Literal["router", "firewall", "switch", "access-point"]
    adapter: Literal["snmpv3", "routeros", "pfsense", "omada", "snapshot"]
    endpoint: str | None = Field(default=None, repr=False, exclude=True, max_length=512)
    private_file: str = Field(exclude=True, repr=False, max_length=1024)
    indexes: list[Index] = Field(default_factory=list, max_length=16)

    @model_validator(mode="after")
    def validate_scope(self):
        from ipaddress import ip_address
        from pathlib import Path
        from urllib.parse import urlsplit

        from app.monitoring import valid_url

        if not Path(self.private_file).is_absolute():
            raise ValueError
        if self.adapter == "snmpv3":
            ip = ip_address(self.endpoint or "")
            if (
                ip.is_multicast
                or int(ip) == 2**32 - 1
                and ip.version == 4
                or ip.is_unspecified
                or not self.indexes
                or len(set(self.indexes)) != len(self.indexes)
            ):
                raise ValueError
        elif self.adapter == "routeros":
            url = self.endpoint or ""
            if (
                not valid_url(url)
                or not url.startswith("https://")
                or urlsplit(url).path not in ("", "/")
            ):
                raise ValueError
        elif self.endpoint:
            raise ValueError
        return self


def rates(old, new, elapsed):
    if (
        not old
        or elapsed <= 0
        or (old.name, old.index, old.discontinuity) != (new.name, new.index, new.discontinuity)
    ):
        return {}
    result = {}
    for key in ("rx", "tx"):
        a, b = getattr(old, key), getattr(new, key)
        if a is not None and b is not None and b >= a:
            result[key + "_bps"] = 8 * (b - a) / elapsed
    return result
