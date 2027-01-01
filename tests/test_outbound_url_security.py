from __future__ import annotations

import http.server
import socket
import socketserver
import threading
from collections.abc import Iterator
from typing import Any
from urllib.request import Request

import httpcore
import httpx
import pytest

from sabiroute.onboarding.live import ProviderError, _urllib_fetch, _urllib_probe
from sabiroute.security.outbound import (
    OutboundUrlError,
    pinned_async_httpx_transport,
    validate_outbound_url,
)


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1/",
        "https://10.0.0.1/",
        "https://169.254.169.254/latest/meta-data/",
        "https://[::1]/",
        "https://[fd00::1]/",
        "https://[fe80::1]/",
        "https://[::ffff:127.0.0.1]/",
        "https://2130706433/",
        "https://0o177000000001/",
        "https://0x7f000001/",
    ],
)
def test_literal_internal_addresses_are_rejected(url: str) -> None:
    with pytest.raises(OutboundUrlError):
        validate_outbound_url(url)


def test_dns_answer_with_private_address_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_getaddrinfo(*args: Any, **kwargs: Any) -> list[tuple[Any, ...]]:
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("127.0.0.1", 443),
            )
        ]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

    with pytest.raises(OutboundUrlError):
        validate_outbound_url("https://public-looking.test/")


def test_public_https_literal_is_still_accepted() -> None:
    validated = validate_outbound_url("https://93.184.216.34/")

    assert str(validated.resolved_address) == "93.184.216.34"


class _ProxyStub(http.server.BaseHTTPRequestHandler):
    hits: list[str] = []

    def do_GET(self) -> None:
        self.__class__.hits.append(self.path)
        self.send_response(502)
        self.end_headers()

    def do_CONNECT(self) -> None:
        self.__class__.hits.append(self.path)
        self.send_response(502)
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        return


@pytest.fixture
def proxy_stub() -> Iterator[str]:
    _ProxyStub.hits.clear()
    with socketserver.TCPServer(("127.0.0.1", 0), _ProxyStub) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_address[1]}"
        finally:
            server.shutdown()
            thread.join()


def test_validated_urlopen_ignores_proxy_environment(
    monkeypatch: pytest.MonkeyPatch,
    proxy_stub: str,
) -> None:
    from sabiroute.security.outbound import validated_urlopen

    monkeypatch.setenv("HTTP_PROXY", proxy_stub)
    monkeypatch.setenv("HTTPS_PROXY", proxy_stub)
    monkeypatch.setenv("ALL_PROXY", proxy_stub)
    monkeypatch.setenv("NO_PROXY", "")

    _TargetServer.hits.clear()
    target = http.server.HTTPServer(("127.0.0.1", 0), _TargetServer)
    target_thread = threading.Thread(target=target.serve_forever)
    target_thread.start()
    try:
        real_create_connection = socket.create_connection

        def local_connection(*args: Any, **kwargs: Any) -> Any:
            return real_create_connection(
                ("127.0.0.1", target.server_address[1]), **kwargs
            )

        monkeypatch.setattr(socket, "create_connection", local_connection)
        url = f"http://93.184.216.34:{target.server_address[1]}/ok"
        with validated_urlopen(
            Request(url, method="GET"),
            timeout=1,
            allowed_schemes=("http",),
        ) as response:
            assert response.status == 200
    finally:
        target.shutdown()
        target_thread.join()

    assert _ProxyStub.hits == []
    assert _TargetServer.hits == ["/ok"]


def test_blocked_target_does_not_reach_proxy(
    monkeypatch: pytest.MonkeyPatch,
    proxy_stub: str,
) -> None:
    from sabiroute.security.outbound import validated_urlopen

    monkeypatch.setenv("HTTP_PROXY", proxy_stub)
    monkeypatch.setenv("HTTPS_PROXY", proxy_stub)
    monkeypatch.setenv("ALL_PROXY", proxy_stub)
    monkeypatch.setenv("NO_PROXY", "")

    with pytest.raises(OutboundUrlError):
        validated_urlopen(
            Request("https://169.254.169.254/latest/meta-data/", method="GET"),
            timeout=1,
        )

    assert _ProxyStub.hits == []


@pytest.mark.asyncio
async def test_pinned_httpx_ignores_proxy_environment(
    monkeypatch: pytest.MonkeyPatch,
    proxy_stub: str,
) -> None:
    monkeypatch.setenv("HTTP_PROXY", proxy_stub)
    monkeypatch.setenv("HTTPS_PROXY", proxy_stub)
    monkeypatch.setenv("ALL_PROXY", proxy_stub)
    monkeypatch.setenv("NO_PROXY", "")

    _TargetServer.hits.clear()
    target = http.server.HTTPServer(("127.0.0.1", 0), _TargetServer)
    target_thread = threading.Thread(target=target.serve_forever)
    target_thread.start()
    connect_targets: list[tuple[str, int]] = []
    try:
        original_connect = httpcore.AnyIOBackend.connect_tcp

        async def local_connect(
            self: Any,
            host: str,
            port: int,
            timeout: float | None = None,
            local_address: str | None = None,
            socket_options: Any = None,
        ) -> Any:
            connect_targets.append(("127.0.0.1", target.server_address[1]))
            return await original_connect(
                self,
                "127.0.0.1",
                target.server_address[1],
                timeout=timeout,
                local_address=local_address,
                socket_options=socket_options,
            )

        monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", local_connect)
        transport = pinned_async_httpx_transport(
            verify=False,
            trust_env=False,
        )
        backend = transport._pool._network_backend
        stream = await backend.connect_tcp("93.184.216.34", 443)
        await stream.aclose()

        async with httpx.AsyncClient(
            transport=transport,
            trust_env=False,
        ) as client:
            assert client._mounts == {}
    finally:
        target.shutdown()
        target_thread.join()

    assert _ProxyStub.hits == []
    assert connect_targets == [("127.0.0.1", target.server_address[1])]


@pytest.mark.parametrize(
    "url",
    [
        "https://169.254.169.254/latest/meta-data/",
        "https://[fe80::1]/",
        "https://10.0.0.1/models",
    ],
)
def test_onboarding_fetch_rejects_forbidden_destinations(url: str) -> None:
    with pytest.raises(ProviderError, match="unsafe_destination"):
        _urllib_fetch(url, {})


@pytest.mark.parametrize(
    "url",
    [
        "https://169.254.169.254/latest/meta-data/",
        "https://[fe80::1]/",
        "https://10.0.0.1/chat/completions",
    ],
)
def test_onboarding_probe_rejects_forbidden_destinations(url: str) -> None:
    with pytest.raises(ProviderError, match="unsafe_destination"):
        _urllib_probe(url, {}, {})


@pytest.mark.asyncio
async def test_httpx_connect_time_rebind_to_private_is_blocked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answers = iter(
        [
            [
                (
                    socket.AF_INET,
                    socket.SOCK_STREAM,
                    socket.IPPROTO_TCP,
                    "",
                    ("93.184.216.34", 443),
                )
            ],
            [
                (
                    socket.AF_INET,
                    socket.SOCK_STREAM,
                    socket.IPPROTO_TCP,
                    "",
                    ("127.0.0.1", 443),
                )
            ],
        ]
    )

    def fake_getaddrinfo(*args: Any, **kwargs: Any) -> list[tuple[Any, ...]]:
        return next(answers)

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    validate_outbound_url("https://rebind.test/")
    transport = pinned_async_httpx_transport(verify=False)

    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(OutboundUrlError):
            await client.get("https://rebind.test/")


class _RedirectServer(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(302)
        self.send_header("Location", "http://127.0.0.1:9/internal")
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        return


class _TargetServer(http.server.BaseHTTPRequestHandler):
    hits: list[str] = []

    def do_GET(self) -> None:
        self.__class__.hits.append(self.path)
        self.send_response(200)
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        return


@pytest.fixture
def redirect_server() -> Iterator[str]:
    with socketserver.TCPServer(("127.0.0.1", 0), _RedirectServer) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_address[1]}"
        finally:
            server.shutdown()
            thread.join()


def test_urllib_redirect_is_not_followed(redirect_server: str) -> None:
    from urllib.request import Request

    from sabiroute.security.outbound import validated_urlopen

    with pytest.raises(OutboundUrlError):
        validated_urlopen(
            Request(redirect_server, method="GET"),
            timeout=1,
            allowed_schemes=("http",),
        )
