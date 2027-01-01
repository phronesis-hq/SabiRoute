"""Central validation and connection safeguards for outbound HTTP URLs."""

from __future__ import annotations

import ipaddress
import re
import socket
import urllib.request
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpcore
import httpx

_INTEGER_IP = re.compile(r"(?:0[xX][0-9a-fA-F]+|0[oO][0-7]+|[0-9]+)")
_METADATA_HOSTS = frozenset(
    {"metadata", "metadata.google.internal", "metadata.goog", "instance-data"}
)


class OutboundUrlError(ValueError):
    """Raised when an outbound URL cannot be safely connected."""


@dataclass(frozen=True)
class ValidatedOutboundUrl:
    """A validated URL and every address returned for its host."""

    url: str
    scheme: str
    hostname: str
    port: int
    resolved_addresses: tuple[ipaddress.IPv4Address | ipaddress.IPv6Address, ...]

    @property
    def resolved_address(
        self,
    ) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
        return self.resolved_addresses[0]


def _parse_integer_ip(host: str) -> ipaddress.IPv4Address | None:
    if not _INTEGER_IP.fullmatch(host):
        return None
    try:
        if host.lower().startswith("0x"):
            value = int(host[2:], 16)
        elif host.lower().startswith("0o"):
            value = int(host[2:], 8)
        else:
            value = int(host, 10)
    except ValueError:
        return None
    if value > 0xFFFFFFFF:
        return None
    return ipaddress.IPv4Address(value)


def _parse_ip_literal(
    host: str,
) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    bare = host.strip("[]")
    try:
        return ipaddress.ip_address(bare)
    except ValueError:
        return _parse_integer_ip(bare)


def _is_disallowed_address(
    address: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> bool:
    mapped = getattr(address, "ipv4_mapped", None)
    effective = mapped or address
    return (
        effective.is_loopback
        or effective.is_private
        or effective.is_link_local
        or effective.is_multicast
        or effective.is_unspecified
        or effective.is_reserved
        or not effective.is_global
    )


def _resolve_host(
    hostname: str,
    port: int,
) -> tuple[ipaddress.IPv4Address | ipaddress.IPv6Address, ...]:
    literal = _parse_ip_literal(hostname)
    if literal is not None:
        if _is_disallowed_address(literal):
            raise OutboundUrlError("outbound URL resolves to a forbidden address")
        return (literal,)

    try:
        answers = socket.getaddrinfo(
            hostname, port, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM
        )
    except OSError as exc:
        raise OutboundUrlError("outbound URL host could not be resolved") from exc

    addresses: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    seen: set[str] = set()
    for answer in answers:
        raw_address = answer[4][0]
        try:
            address = ipaddress.ip_address(raw_address)
        except ValueError:
            continue
        if str(address) in seen:
            continue
        seen.add(str(address))
        if _is_disallowed_address(address):
            raise OutboundUrlError("outbound URL resolves to a forbidden address")
        addresses.append(address)

    if not addresses:
        raise OutboundUrlError("outbound URL host has no usable resolved address")
    return tuple(addresses)


def validate_outbound_url(
    url: str,
    *,
    allowed_schemes: frozenset[str] | set[str] | tuple[str, ...] = ("https",),
) -> ValidatedOutboundUrl:
    """Resolve and validate an outbound URL, returning its resolved address."""

    try:
        parts = urlsplit(url)
    except ValueError as exc:
        raise OutboundUrlError("outbound URL is malformed") from exc

    scheme = parts.scheme.lower()
    if scheme not in allowed_schemes:
        raise OutboundUrlError("outbound URL uses a disallowed scheme")
    hostname = parts.hostname
    if not hostname:
        raise OutboundUrlError("outbound URL must name a host")
    if hostname.lower() in _METADATA_HOSTS or hostname.lower().endswith(
        (".google.internal", ".goog")
    ):
        raise OutboundUrlError("outbound URL names a metadata endpoint")
    try:
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise OutboundUrlError("outbound URL has an invalid port") from exc

    literal = _parse_ip_literal(hostname)
    if literal is not None:
        if _is_disallowed_address(literal):
            raise OutboundUrlError("outbound URL resolves to a forbidden address")
        resolved: tuple[ipaddress.IPv4Address | ipaddress.IPv6Address, ...] = (
            literal,
        )
    else:
        resolved = _resolve_host(hostname, port)

    return ValidatedOutboundUrl(
        url=url,
        scheme=scheme,
        hostname=hostname,
        port=port,
        resolved_addresses=resolved,
    )


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        req: Any,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> None:
        raise OutboundUrlError("outbound redirects are disabled")


def validated_urlopen(
    request: urllib.request.Request,
    *,
    timeout: float,
    allowed_schemes: frozenset[str] | set[str] | tuple[str, ...] = ("https",),
) -> Any:
    """Validate once and open without following redirects."""

    validate_outbound_url(
        request.full_url,
        allowed_schemes=allowed_schemes,
    )
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _NoRedirectHandler(),
    )
    return opener.open(request, timeout=timeout)


class _ValidatedAsyncNetworkBackend(httpcore.AsyncNetworkBackend):
    def __init__(
        self,
        *,
        allowed_schemes: frozenset[str] | set[str] | tuple[str, ...],
    ) -> None:
        self._backend = httpcore.AnyIOBackend()
        self._allowed_schemes = allowed_schemes

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> httpcore.AsyncNetworkStream:
        url = f"https://{host}:{port}"
        validated = validate_outbound_url(
            url,
            allowed_schemes=self._allowed_schemes,
        )
        return await self._backend.connect_tcp(
            str(validated.resolved_address),
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )


def pinned_async_httpx_transport(
    *,
    allowed_schemes: frozenset[str] | set[str] | tuple[str, ...] = ("https",),
    **transport_options: Any,
) -> httpx.AsyncHTTPTransport:
    """Build an httpx transport that revalidates and pins every TCP connection."""

    transport_options["trust_env"] = False
    transport = httpx.AsyncHTTPTransport(**transport_options)
    transport._pool._network_backend = _ValidatedAsyncNetworkBackend(
        allowed_schemes=allowed_schemes
    )
    return transport
