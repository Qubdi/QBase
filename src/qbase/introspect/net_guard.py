"""Guards for the outbound connections of introspection and drift (port of node-reference:server/src/introspect/net-guard.ts): where the
server may connect to on behalf of a user. Private, loopback and link-local addresses are refused unless an allow-list
names them, and the connection goes to the address that was checked, not to a fresh DNS answer."""

from __future__ import annotations

import asyncio
import ipaddress
import re
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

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


class ForbiddenTargetError(Exception):
    def __init__(self, host: str, why: str) -> None:
        super().__init__(
            f"Connections to {host} are blocked ({why}). Ask the server admin to add it to INTROSPECT_ALLOW_HOSTS."
        )


def _is_ipv6(text: str) -> bool:
    try:
        return isinstance(ipaddress.ip_address(text), ipaddress.IPv6Address)
    except ValueError:
        return False


def _bytes_v4(ip: str) -> list[int]:
    return [int(x) for x in ip.split(".")]


def parse_ipv6(ip: str) -> list[int] | None:
    """Parses any IPv6 text form (::, embedded IPv4) into 16 bytes."""
    text = ip.split("%")[0].lower()
    tail: list[int] = []
    last_colon = text.rfind(":")
    if "." in text:
        v4 = text[last_colon + 1 :]
        if not _is_ipv4(v4):
            return None
        tail = _bytes_v4(v4)
        text = f"{text[: last_colon + 1]}0:0"
    halves = text.split("::")
    if len(halves) > 2:
        return None

    def parse(part: str) -> list[int | None]:
        if part == "":
            return []
        out: list[int | None] = []
        for group in part.split(":"):
            try:
                out.append(int(group, 16))
            except ValueError:
                out.append(None)
        return out

    head = parse(halves[0])
    rest = parse(halves[1]) if len(halves) == 2 else []
    groups = [*head, *([0] * (8 - len(head) - len(rest))), *rest] if len(halves) == 2 else head
    if len(groups) != 8 or any(g is None or g > 0xFFFF for g in groups):
        return None
    out_bytes = [b for g in groups for b in (g >> 8, g & 255)]  # type: ignore[operator]
    if len(tail) == 4:
        out_bytes[12:16] = tail
    return out_bytes


def _classify_v4(b: list[int]) -> str:
    a, c = b[0], b[1]
    if a == 0:
        return "unspecified"
    if a == 127:
        return "loopback"
    if a == 10 or (a == 172 and 16 <= c <= 31) or (a == 192 and c == 168) or (a == 100 and 64 <= c <= 127):  # CGNAT
        return "private"
    if a == 169 and c == 254:
        return "link_local"  # incl. cloud metadata
    if 224 <= a <= 239:
        return "multicast"
    if a >= 240:
        return "reserved"
    if (
        (a == 192 and c == 0 and b[2] in (0, 2))
        or (a == 192 and c == 88 and b[2] == 99)  # 6to4 relay anycast, deprecated
        or (a == 198 and c in (18, 19))
        or (a == 198 and c == 51 and b[2] == 100)
        or (a == 203 and c == 0 and b[2] == 113)
    ):
        return "reserved"
    return "public"


def classify_ip(ip: str) -> str:
    if _is_ipv4(ip):
        return _classify_v4(_bytes_v4(ip))
    b = parse_ipv6(ip) if _is_ipv6(ip) else None
    if b is None:
        return "reserved"  # unparseable: never trust it
    if all(x == 0 for x in b):
        return "unspecified"
    if all(x == 0 for x in b[:15]) and b[15] == 1:
        return "loopback"
    # IPv4-mapped (::ffff:a.b.c.d) and NAT64 (64:ff9b::/96) carry an IPv4 target
    if all(x == 0 for x in b[:10]) and b[10] == 0xFF and b[11] == 0xFF:
        return _classify_v4(b[12:])
    # IPv4-translated (::ffff:0:a.b.c.d, RFC 2765) names an IPv4 target the same way
    if all(x == 0 for x in b[:8]) and b[8] == 0xFF and b[9] == 0xFF and b[10] == 0 and b[11] == 0:
        return _classify_v4(b[12:])
    if b[0] == 0 and b[1] == 0x64 and b[2] == 0xFF and b[3] == 0x9B:
        # 64:ff9b::/96 holds the IPv4 address in its last four bytes; the rest of 64:ff9b::/32 puts it elsewhere
        return _classify_v4(b[12:]) if all(x == 0 for x in b[4:12]) else "reserved"
    # transition ranges that wrap an IPv4 address in a form the checks above do not decode: never a place to connect to
    if b[0] == 0x20 and b[1] == 0x02:
        return "reserved"  # 6to4, 2002::/16
    if b[0] == 0x20 and b[1] == 0x01 and b[2] == 0 and b[3] == 0:
        return "reserved"  # Teredo, 2001::/32
    if all(x == 0 for x in b[:12]):
        return "reserved"  # ::a.b.c.d, ::/96
    if b[0] == 0xFE and (b[1] & 0xC0) == 0x80:
        return "link_local"
    if (b[0] & 0xFE) == 0xFC:
        return "private"  # fc00::/7
    if b[0] == 0xFE and (b[1] & 0xC0) == 0xC0:
        return "private"  # fec0::/10, deprecated site-local
    if b[0] == 0xFF:
        return "multicast"
    if b[0] == 0x20 and b[1] == 0x01 and b[2] == 0x0D and b[3] == 0xB8:
        return "reserved"  # documentation range
    if b[0] == 0x3F and b[1] == 0xFF and (b[2] & 0xF0) == 0:
        return "reserved"  # documentation range, 3fff::/20 (RFC 9637)
    if b[0] == 0x01 and all(x == 0 for x in b[1:8]):
        return "reserved"  # discard-only, 100::/64
    if b[0] == 0x5F and b[1] == 0:
        return "reserved"  # SRv6 segment ids, 5f00::/16
    return "public"


def _ipv4_to_int(ip: str) -> int:
    n = 0
    for part in _bytes_v4(ip):
        n = n * 256 + part
    return n


def matches_ip_entry(ip: str, entry: str) -> bool:
    """Does `ip` match an allow-list entry (exact IP or IPv4 CIDR)?"""
    if "/" in entry:
        base, bits_text = entry.split("/")[:2]
        try:
            bits = float(bits_text) if bits_text.strip() else 0.0
        except ValueError:
            return False
        if not _is_ipv4(base) or not _is_ipv4(ip):
            return False
        if not bits.is_integer() or bits < 0 or bits > 32:
            return False
        size = 2 ** (32 - int(bits))
        return bool(_ipv4_to_int(ip) // size == _ipv4_to_int(base) // size)
    return bool(entry.lower() == ip.lower())


LookupAll = Callable[[str], Awaitable[Sequence[dict[str, Any]]]]


async def _default_lookup(host: str) -> list[dict[str, Any]]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, None)
    seen: dict[str, dict[str, Any]] = {}
    for family, _type, _proto, _canon, sockaddr in infos:
        address = str(sockaddr[0])
        seen.setdefault(address, {"address": address, "family": 6 if family.name == "AF_INET6" else 4})
    return list(seen.values())


async def resolve_allowed_target(
    host: str, allow: Sequence[str] = (), lookup: LookupAll | None = None
) -> dict[str, Any]:
    """Resolves a host and refuses private/loopback/link-local targets unless the hostname or the resolved IP is in the
    allow-list. The caller must connect to the returned address (not the hostname) so DNS cannot change in between."""
    lookup = lookup or _default_lookup
    # "[::1]" is a valid way to write an IPv6 literal in a URL; unwrap it so it is classified as the address it is
    trimmed = re.sub(r"^\[(.*)\]$", r"\1", host.strip())
    if trimmed == "":
        raise ForbiddenTargetError(host, "empty host")
    allow_host = any("/" not in a and a.lower() == trimmed.lower() for a in allow)
    if _is_ip(trimmed):
        addrs: Sequence[dict[str, Any]] = [{"address": trimmed, "family": 6 if _is_ipv6(trimmed.split("%")[0]) else 4}]
    else:
        try:
            addrs = await lookup(trimmed)
        except Exception as err:
            raise ForbiddenTargetError(host, "host did not resolve") from err
    if not addrs:
        raise ForbiddenTargetError(host, "host did not resolve")
    for entry_addr in addrs:
        cls = classify_ip(entry_addr["address"])
        if cls == "public":
            continue
        if not (allow_host or any(matches_ip_entry(entry_addr["address"], e) for e in allow)):
            # the class only: the address a typed name resolves to is not for the caller to learn, or any name would map the
            # internal network
            raise ForbiddenTargetError(host, f"{cls} address")
    first = addrs[0]
    return {"address": first["address"], "family": 6 if first["family"] == 6 else 4}
