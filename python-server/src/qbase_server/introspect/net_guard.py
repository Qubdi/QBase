"""Guards for the outbound connections of introspection and drift (port of server/src/introspect/net-guard.ts).

Only what the configuration needs is here so far: the check of one allow-list entry."""

from __future__ import annotations

import ipaddress
import re

# a range wider than /8 would allow a continent of addresses by accident
MIN_ALLOW_CIDR_BITS = 8

_HOST_NAME = re.compile(r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$", re.IGNORECASE)


def _is_ipv4(text: str) -> bool:
    try:
        return isinstance(ipaddress.ip_address(text), ipaddress.IPv4Address)
    except ValueError:
        return False


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text.split("%", 1)[0])
        return True
    except ValueError:
        return False


def allow_entry_problem(entry: str) -> str | None:
    """Why `entry` is not a valid allow-list entry (a host name, an IP address or an IPv4 CIDR), or None when it is.
    A typo would otherwise match nothing and a `0.0.0.0/0` would match everything, both without a word."""
    if "/" in entry:
        base, bits_text, *extra = entry.split("/")
        if extra or not _is_ipv4(base):
            return "a range must be an IPv4 address and a prefix length, like 10.1.0.0/16"
        if not re.fullmatch(r"\d{1,2}", bits_text) or int(bits_text) > 32:
            return "the prefix length must be 0 to 32"
        if int(bits_text) < MIN_ALLOW_CIDR_BITS:
            return f"/{bits_text} is far too wide: ranges must be /{MIN_ALLOW_CIDR_BITS} or narrower"
        return None
    if _is_ip(entry):
        return None
    # a host name: letters, digits, dots and hyphens
    if _HOST_NAME.match(entry) and ".." not in entry:
        return None
    return "not a host name, an IP address or a range"
