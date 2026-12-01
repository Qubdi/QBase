"""The client address of a request (Fastify's `trustProxy`): the socket's, unless proxies are trusted.

`trust_proxy` is False (the socket's address), a hop count (the nearest N proxies are trusted) or a list of
addresses/CIDRs; X-Forwarded-For is believed only up to the first address that is not trusted."""

from __future__ import annotations

import ipaddress
from collections.abc import Callable, Mapping
from typing import Any

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address


def _parse(text: str) -> IPAddress | None:
    try:
        addr = ipaddress.ip_address(text.strip())
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        return addr.ipv4_mapped
    return addr


def trust_function(trust_proxy: bool | int | list[str]) -> Callable[[str, int], bool]:
    if trust_proxy is True:
        return lambda _addr, _hop: True
    if isinstance(trust_proxy, int) and not isinstance(trust_proxy, bool):
        return lambda _addr, hop: hop < trust_proxy
    if isinstance(trust_proxy, list) and trust_proxy:
        networks = [
            ipaddress.ip_network(a if "/" in a else a + ("/128" if ":" in a else "/32"), strict=False)
            for a in trust_proxy
            if _parse(a.split("/")[0]) is not None
        ]

        def trusted(addr: str, _hop: int) -> bool:
            parsed = _parse(addr)
            return parsed is not None and any(parsed in n for n in networks if n.version == parsed.version)

        return trusted
    return lambda _addr, _hop: False


def header(scope: Mapping[str, Any], name: str) -> str | None:
    wanted = name.lower().encode()
    for key, value in scope.get("headers", []):
        if key == wanted:
            return str(value.decode("latin-1"))
    return None


def client_ip(scope: Mapping[str, Any], trust_proxy: bool | int | list[str]) -> str:
    client = scope.get("client")
    peer = client[0] if client else ""
    forwarded = header(scope, "x-forwarded-for")
    if not forwarded or trust_proxy is False:
        return str(peer)
    addrs = [peer] + [a.strip() for a in reversed(forwarded.split(",")) if a.strip()]
    trusted = trust_function(trust_proxy)
    for hop, addr in enumerate(addrs):
        if not trusted(addr, hop):
            return addr
    return addrs[-1]


def request_protocol(scope: Mapping[str, Any], trust_proxy: bool | int | list[str]) -> str:
    """https when the request came in over TLS, or a trusted proxy says so (X-Forwarded-Proto)."""
    scheme = str(scope.get("scheme", "http"))
    if scheme == "https" or trust_proxy is False or trust_proxy == []:
        return "https" if scheme == "https" else "http"
    client = scope.get("client")
    peer = client[0] if client else ""
    if trust_function(trust_proxy)(peer, 0):
        proto = header(scope, "x-forwarded-proto")
        if proto:
            return proto.split(",")[0].strip().lower()
    return scheme
