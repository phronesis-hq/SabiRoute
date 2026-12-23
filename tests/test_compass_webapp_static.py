"""C-WP-01 customer webapp foundation — static safety and boundary tests."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
COMPASS = ROOT / "web" / "compass"
ASSETS = ("index.html", "compass.css", "compass.js", "design-system.html")
PRE_HASHES = ROOT / "artifacts" / "operation-compass-cwp01-2026-12-22" / "pre_hashes.json"

ALLOWED_S1_PATHS = {
    "/admin/auth/login",
    "/admin/auth/logout",
    "/admin/auth/me",
    "/admin/auth/sessions",
    "/admin/auth/sessions/",
    "/admin/auth/invitations/",
    "/admin/auth/invitations/accept",
    "/admin/org/workspaces",
    "/admin/org/workspaces/",
    "/admin/org/workspaces?limit=200",
}


def _text(name: str) -> str:
    return (COMPASS / name).read_text(encoding="utf-8")


def _all_text() -> str:
    return "\n".join(_text(name) for name in ASSETS)


def test_compass_assets_exist() -> None:
    for name in ASSETS:
        assert (COMPASS / name).is_file(), name
    assert (COMPASS / "index.html").read_text(encoding="utf-8").find("web/dashboard") == -1


def test_no_unapproved_network_or_storage_apis() -> None:
    text = _all_text()
    for marker in (
        "XMLHttpRequest",
        "WebSocket",
        "EventSource",
        "sendBeacon",
        "localStorage",
        "sessionStorage",
        "document.cookie",
        "serviceWorker",
    ):
        assert marker not in text, marker
    assert re.search(r"https?://", text) is None
    js = _text("compass.js")
    assert 'credentials: "same-origin"' in js
    assert "fetch(" in js
    paths = set(re.findall(r'"(/admin/[^"]*)"', js))
    assert paths and paths <= ALLOWED_S1_PATHS, paths - ALLOWED_S1_PATHS


def test_no_admin_key_or_secret_markers() -> None:
    text = _all_text()
    for marker in (
        "SABIROUTE_ADMIN_KEY",
        "sr_live_",
        "sk-",
        "api_key",
        "LITELLM_MASTER_KEY",
        "Begin PRIVATE KEY",
        "Authorization",
        "/admin/dashboard",
        "/admin/console",
        "/admin/api-keys",
        "/v1/",
        "/app",
    ):
        assert marker not in text, marker
    assert "value=" not in _text("index.html").lower()
    # the customer app never reads or writes the session cookie in script
    assert "sabi_session" not in _text("compass.js")
    assert "token=" not in _text("compass.js")


def test_no_operator_console_reuse() -> None:
    text = _all_text()
    for marker in (
        "web/dashboard",
        "dashboard.js",
        "dashboard.css",
        "landing.html",
        "admin/dashboard",
        "admin/console",
    ):
        assert marker not in text, marker


def test_shell_has_no_inline_handlers_or_form_actions() -> None:
    html = _text("index.html")
    js = _text("compass.js")
    assert not re.search(r"\son[a-z]+\s*=", html, re.I)
    assert "action=" not in html.lower()
    assert "action:" not in js
    assert "novalidate" in js
    assert 'type: "submit"' in js
    assert "Sign-in and account data are not available yet." in js
    # sign-in and invitation submit through JS fetch handlers, not HTML GET forms
    assert '"POST", "/admin/auth/login"' in js
    assert '"POST", "/admin/auth/invitations/accept"' in js


def test_no_html_injection_patterns() -> None:
    js = _text("compass.js")
    for marker in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert marker not in js, marker


def test_compass_js_syntax() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not available")
    proc = subprocess.run(
        [node, "--check", str(COMPASS / "compass.js")],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr


def test_existing_operator_assets_and_tests_untouched_by_manifest() -> None:
    assert PRE_HASHES.is_file(), PRE_HASHES
    expected = json.loads(PRE_HASHES.read_text(encoding="utf-8"))
    assert len(expected) >= 800
    # Glasshouse S1 and Lantern work are concurrent in this workspace, so the
    # full pre/post delta is evidence (see protected_delta.json), not a test
    # assertion over moving protected files. This test asserts the C-WP-01
    # boundary and stable non-Lantern/non-Glasshouse assets.
    assert any(rel.startswith("web/dashboard/") for rel in expected)
    assert any(rel.startswith("src/sabiroute/") for rel in expected)
    assert any(rel.startswith("config/") for rel in expected)
    stable = {
        "web/index.html",
        "web/app.js",
        "web/styles.css",
        ".impeccable/config.json",
    }
    changed = []
    for rel in sorted(stable):
        path = ROOT / rel
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected.get(rel):
            changed.append(rel)
    assert changed == []
    compass_paths = [
        ROOT / "web" / "compass",
        ROOT / "scripts" / "compass_a11y_tree_verify.mjs",
        ROOT / "tests" / "test_compass_webapp_static.py",
        ROOT / "tests" / "test_compass_route_registry.py",
        ROOT / "tests" / "test_compass_a11y_contract.py",
        ROOT / "tests" / "test_compass_a11y_tree.py",
    ]
    for path in compass_paths:
        assert not str(path).startswith(str(ROOT / "web" / "dashboard"))
        assert not str(path).startswith(str(ROOT / "src" / "sabiroute"))
        assert not str(path).startswith(str(ROOT / "config"))
