"""Trusted-proxy handling for per-client authentication throttles."""

from __future__ import annotations

from starlette.requests import Request

from sabiroute.api.client_ip import resolve_client_ip


def _request(peer: str | None, forwarded: str | None = None) -> Request:
    headers = []
    if forwarded is not None:
        headers.append((b"x-forwarded-for", forwarded.encode("latin-1")))
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/v1/auth/login",
        "query_string": b"",
        "headers": headers,
        "client": (peer, 54321) if peer is not None else None,
    }
    return Request(scope)


TRUSTED = {"SABIROUTE_TRUSTED_PROXIES": "10.0.0.2,10.0.0.0/8"}


def test_forwarded_header_is_ignored_when_proxy_trust_is_not_configured() -> None:
    assert resolve_client_ip(_request("10.0.0.2", "203.0.113.7"), {}) == "10.0.0.2"


def test_forwarded_header_is_ignored_from_an_untrusted_peer() -> None:
    assert (
        resolve_client_ip(_request("198.51.100.4", "203.0.113.7"), TRUSTED)
        == "198.51.100.4"
    )


def test_trusted_proxy_uses_the_rightmost_untrusted_address() -> None:
    request = _request("10.0.0.2", "198.51.100.9, 203.0.113.7, 10.1.2.3")

    assert resolve_client_ip(request, TRUSTED) == "203.0.113.7"


def test_malformed_forwarded_chain_falls_back_to_the_peer() -> None:
    request = _request("10.0.0.2", "203.0.113.7, not-an-address")

    assert resolve_client_ip(request, TRUSTED) == "10.0.0.2"


def test_invalid_proxy_configuration_trusts_no_forwarded_headers() -> None:
    request = _request("10.0.0.2", "203.0.113.7")

    assert (
        resolve_client_ip(request, {"SABIROUTE_TRUSTED_PROXIES": "not-a-proxy"})
        == "10.0.0.2"
    )


def test_ipv6_proxy_resolution_and_missing_peer() -> None:
    request = _request("::1", "2001:db8::7")

    assert (
        resolve_client_ip(request, {"SABIROUTE_TRUSTED_PROXIES": "::1"})
        == "2001:db8::7"
    )
    assert resolve_client_ip(_request(None, "203.0.113.7"), TRUSTED) == "unknown"


def test_all_trusted_forwarded_hops_fall_back_to_the_peer() -> None:
    request = _request("10.0.0.2", "10.1.0.1, 10.1.0.2")

    assert resolve_client_ip(request, TRUSTED) == "10.0.0.2"
