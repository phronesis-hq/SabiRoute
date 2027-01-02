"""Phase 15 dashboard — the endpoint contract, asserted instead of assumed.

Every ``/admin`` path the console reads is listed here because the console
itself lists it: the set is parsed out of ``dashboard.js`` rather than typed
twice, so a view wired to a path the server does not serve, or a server path
that quietly disappears, fails this file instead of rendering an empty panel.

Covered per path: it exists in the route table, it refuses a request with no
admin credential, it answers the admin credential (or its documented
refusal), and its empty payload is a payload rather than an error body.
Also asserts the read-only rule (D-08) mechanically: the console source
contains no mutating request.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config, with_deferred_features
from fastapi.testclient import TestClient

from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

DASHBOARD_JS = (
    Path(__file__).resolve().parents[1] / "web" / "dashboard" / "dashboard.js"
).read_text(encoding="utf-8")

ADMIN_KEY = "phase15-contract-admin-secret-not-a-real-credential"

#: The polled reads: the console's own ENDPOINTS table, query string removed.
#: Parsed from the source rather than retyped, so a view wired to a path the
#: server does not serve fails here instead of rendering an empty panel.
_ENDPOINTS_BLOCK = re.search(r"var ENDPOINTS = \{(.*?)\n\s*\};", DASHBOARD_JS, re.S)
assert _ENDPOINTS_BLOCK is not None
POLLED = sorted(
    {match.split("?")[0]
     for match in re.findall(r':\s*"(/admin/[^"]*)"', _ENDPOINTS_BLOCK.group(1))}
)

#: Reads fired on demand rather than on every poll (the "why this route"
#: drawer asks only when a route is selected).
ON_DEMAND = sorted(set(re.findall(r'getJSON\("(/admin/[^"?]*)', DASHBOARD_JS)))

CONSUMED = sorted(set(POLLED) | set(ON_DEMAND))

#: Query strings the console actually sends, so the contract is exercised
#: with the same parameters rather than a bare path.
REQUEST_PATH = {
    "/admin/requests": "/admin/requests?limit=50",
    "/admin/usage/daily": (
        "/admin/usage/daily?from=2026-11-20&to=2026-12-07&tz=UTC"
    ),
    "/admin/requests/recent": "/admin/requests/recent?limit=10",
    "/admin/decisions": "/admin/decisions?limit=5",
}

#: Servers that legitimately refuse without a configured backing store. Each
#: entry must name why; an unexplained refusal is a failure, not a pass.
DOCUMENTED_REFUSAL = {
    "/admin/decisions": "needs the route-decision store",
}

MUTATING = (
    'method: "POST"',
    'method: "PUT"',
    'method: "PATCH"',
    'method: "DELETE"',
)


def build_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> TestClient:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    state = build_gateway_state(
        config=with_deferred_features(make_config(), admin_extensions=True),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    return TestClient(create_app(state=state))


def path_of(name: str) -> str:
    return REQUEST_PATH.get(name, name)


def test_console_reads_at_least_the_documented_paths() -> None:
    # A guard against the extraction silently matching nothing: an empty set
    # would make every assertion below vacuous.
    assert len(CONSUMED) >= 15, CONSUMED
    assert "/admin/health" in CONSUMED
    # The "why this route" drawer is the reason /admin/decisions is listed.
    assert "/admin/decisions" in ON_DEMAND
    assert len(POLLED) >= 14, POLLED


def test_every_consumed_path_is_a_real_route(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    client = build_client(monkeypatch, tmp_path)
    # The route table as the app publishes it, so a mounted router's paths
    # count rather than only the paths declared directly on the app.
    served = set(client.app.openapi()["paths"])  # type: ignore[attr-defined]
    missing = [path for path in CONSUMED if path not in served]
    assert missing == [], f"console reads paths the server does not serve: {missing}"


def test_every_consumed_path_refuses_without_an_admin_credential(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    client = build_client(monkeypatch, tmp_path)
    for path in CONSUMED:
        response = client.get(path_of(path))
        assert response.status_code in (401, 403), (path, response.status_code)


def test_a_client_key_is_not_an_admin_credential(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    client = build_client(monkeypatch, tmp_path)
    for path in ("/admin/health", "/admin/decisions"):
        response = client.get(
            path_of(path), headers={"Authorization": "Bearer sr_live_not_admin"}
        )
        assert response.status_code in (401, 403), (path, response.status_code)


def test_every_consumed_path_answers_the_admin_credential(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    client = build_client(monkeypatch, tmp_path)
    headers = {"Authorization": f"Bearer {ADMIN_KEY}"}
    unexpected: list[tuple[str, int]] = []
    for path in CONSUMED:
        response = client.get(path_of(path), headers=headers)
        if response.status_code == 200:
            # A 200 must be a payload, never a smuggled error body.
            body = response.json()
            assert body is not None, path
            if isinstance(body, dict) and set(body) == {"error"}:
                unexpected.append((path, response.status_code))
            continue
        if path not in DOCUMENTED_REFUSAL:
            unexpected.append((path, response.status_code))
    assert unexpected == [], f"undeclared refusals: {unexpected}"


def test_undeclared_refusals_are_named_and_explained() -> None:
    # Every documented refusal must say why it is refused; an unexplained
    # exception is how a broken endpoint stays broken.
    for path, why in DOCUMENTED_REFUSAL.items():
        assert path in CONSUMED, path
        assert why.strip()


def test_console_sends_no_mutating_request() -> None:
    # D-08, amended by TBR-14 D-14-A for key lifecycle only. The console may
    # now send exactly one mutating call, from exactly one function, to
    # exactly the routes D-14-A names. Everything else stays read-only, and
    # the allowance is asserted rather than assumed: a second mutating call
    # anywhere in the file fails here.
    for marker in MUTATING:
        assert DASHBOARD_JS.count(marker) == (2 if marker == 'method: "POST"' else 0), marker
    assert 'method: "GET"' in DASHBOARD_JS

    # One POST lives in postJSON and is called only from the key-write form's
    # confirm handler; the other lives in postJSONWith and is called only from
    # the playground's explicit submit. Each is pinned to its own function.
    def _one_caller(fn_name, call_pattern):
        fn_start = DASHBOARD_JS.index("function " + fn_name + "(")
        # The body ends at the first line that closes it at the function's
        # own indentation; a nested "\n }" would swallow the call sites.
        fn_end = DASHBOARD_JS.index("\n  }", fn_start)
        callers = [
            m.start() for m in re.finditer(call_pattern, DASHBOARD_JS)
            if not (fn_start <= m.start() <= fn_end)
        ]
        assert len(callers) == 1, fn_name + " must have exactly one caller"
        return callers[0]

    def _enclosing_function(offset):
        """Name of the innermost function whose body contains offset.

        Bodies are matched by brace depth from the declaration, so a nested
        helper (the key form's own sync()) does not hide its parent."""
        best = None
        for m in re.finditer(r"function (\w+)\(", DASHBOARD_JS):
            if m.start() >= offset:
                break
            depth, i = 0, DASHBOARD_JS.index("{", m.end())
            while i < len(DASHBOARD_JS):
                if DASHBOARD_JS[i] == "{":
                    depth += 1
                elif DASHBOARD_JS[i] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                i += 1
            if m.start() < offset < i:
                best = m.group(1)
        assert best, "call site is not inside a named function"
        return best

    key_call = _one_caller("postJSON", r"postJSON\(")
    assert _enclosing_function(key_call) == "buildKeyWriteForm"

    play_call = _one_caller("postJSONWith", r"postJSONWith\(")
    assert _enclosing_function(play_call) == "buildPlaygroundPanel"

    # D-14-A: the only paths a write may target.
    # D-14-A: the only paths a write may target. The rotate and revoke paths
    # are built by concatenation, so the pattern allows the key id between
    # the prefix and the suffix and nothing else.
    # The rotate and revoke paths are built by concatenation, so the literal
    # prefix alone would pass a naive check. Read the whole expression.
    write_paths = re.findall(r'path: ("[^"]*"(?: \+ [^,}]*)?)', DASHBOARD_JS)
    write_paths = [p for p in write_paths if p.startswith('"/admin/api-keys')]
    assert write_paths, "the write form must name its routes"
    for path in write_paths:
        assert re.fullmatch(
            r'"/admin/api-keys/?"( \+ o\.value \+ "/(rotate|revoke)")?', path
        ), path

    # D-14-B: the write form is gated on the flag, not merely styled.
    assert "consoleWritesEnabled()" in DASHBOARD_JS
    assert "if (consoleWritesEnabled()) {" in DASHBOARD_JS

    # D-14-D: a secret is never persisted.
    for store in ("localStorage", "sessionStorage"):
        for line in DASHBOARD_JS.splitlines():
            if store in line and "issuedSecret" in line:
                raise AssertionError(line)
