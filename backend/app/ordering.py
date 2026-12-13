"""Sort a filtered projection before slicing. Keep missing evidence last."""

import re
from ipaddress import ip_address


def natural(value):
    if not isinstance(value, str):
        return value
    # Compare significant digit lengths first, without converting untrusted
    # arbitrarily long names to integers.
    return tuple(
        (len(part.lstrip("0")), part.lstrip("0")) if i % 2 else part
        for i, part in enumerate(re.split("([0-9]+)", value.casefold()))
    )


def address(value):
    try:
        ip = ip_address(value)
        return ip.version, int(ip)
    except ValueError:
        return 9, 0


def order(rows, key, identity, direction):
    rows.sort(key=identity)
    present, missing = [], []
    for row in rows:
        value = key(row)
        if value is None or value == "":
            missing.append(row)
        else:
            present.append((natural(value), row))
    present.sort(key=lambda pair: pair[0], reverse=direction == "desc")
    rows[:] = [row for _, row in present] + missing
