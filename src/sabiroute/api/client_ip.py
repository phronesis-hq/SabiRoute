"""Resolve client addresses only through explicitly trusted proxies."""

from __future__ import annotations

import ipaddress
import logging
import os
from collections.abc import Mapping
from functools import lru_cache

from starlette.requests import Request

logger = logging.getLogger(__name__)

TRUSTED_PROXIES_ENV = "SABIROUTE_TRUSTED_PROXIES"

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


@lru_cache(maxsize=8)
def _parse_networks(raw: str) -> tuple[IPNetwork, ...]:
    networks: list[IPNetwork] = []
    for entry in raw.split(","):
        entry = entry.strip()
        if not entry:
            continue
        try:
            networks.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            logger.warning("Ignoring invalid trusted proxy entry %r", entry)
    return tuple(networks)


def trusted_proxies(environ: Mapping[str, str] | None = None) -> tuple[IPNetwork, ...]:
    source = os.environ if environ is None else environ
    return _parse_networks((source.get(TRUSTED_PROXIES_ENV) or "").strip())


def _is_trusted(address: str, networks: tuple[IPNetwork, ...]) -> bool:
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(parsed in network for network in networks)


def resolve_client_ip(
    request: Request, environ: Mapping[str, str] | None = None
) -> str:
    """Use X-Forwarded-For only when the immediate peer is trusted."""
    client = request.client
    peer = str(client.host) if client is not None else "unknown"
    networks = trusted_proxies(environ)
    if not networks or not _is_trusted(peer, networks):
        return peer

    forwarded = request.headers.get("x-forwarded-for", "")
    hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
    for hop in reversed(hops):
        try:
            ipaddress.ip_address(hop)
        except ValueError:
            return peer
        if not _is_trusted(hop, networks):
            return hop
    return peer
