import re


def hostname(raw: str) -> str | None:
    name = raw.removesuffix(".").lower()
    if len(name) <= 253 and all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in name.split(".")
    ):
        return name
    return None
