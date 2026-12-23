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
    "/admin/activity/overview",
    "/admin/activity/trends",
    "/admin/activity/explore",
    "/admin/activity/export",
    "/admin/api-keys",
    "/admin/api-keys/",
    # C-WP-05: the accepted S3 workspace-budget route prefix (GET and PUT
    # only; the ws id and /budgets suffix are appended in budgetsPath).
    "/admin/workspaces",
}

FORBIDDEN_OPERATOR_PATHS = (
    "/admin/usage",
    "/admin/usage/daily",
    "/admin/requests",
    "/admin/metrics",
    "/admin/costs",
)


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
        "LITELLM_MASTER_KEY",
        "Begin PRIVATE KEY",
        "Authorization",
        "/admin/dashboard",
        "/admin/console",
        "/v1/",
        "/app",
        "reconcile-lineage",
        "key_hash",
        "digest",
        "PATCH",
    ):
        assert marker not in text, marker
    # C-WP-04: the accepted S2 path literal and the single response-field read
    # of the one-time secret (body.api_key in oneTimeSecretFrom) are the only
    # permitted occurrences of these two markers; they take no value.
    js = _text("compass.js")
    assert js.count("api_key") == 1, "only the one-time secret field read may name api_key"
    assert "var value = body.api_key;" in js
    assert '"/admin/api-keys"' in js
    assert "api_key" not in _text("index.html")
    assert "api_key" not in _text("compass.css")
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


def test_activity_contract_paths_only() -> None:
    js = _text("compass.js")
    paths = set(re.findall(r'"(/admin/[^"]*)"', js))
    activity = {p for p in paths if p.startswith("/admin/activity")}
    assert activity == {
        "/admin/activity/overview",
        "/admin/activity/trends",
        "/admin/activity/explore",
        "/admin/activity/export",
    }
    for marker in FORBIDDEN_OPERATOR_PATHS:
        assert marker not in js, marker
    assert "MAX_USAGE" not in js
    assert "activityContract" in _text("index.html")
    assert "activity-v1" in _text("index.html")


def _budgets_section() -> str:
    js = _text("compass.js")
    start = js.find("// C-WP-05 Budgets")
    end = js.find("window.Compass = {", start)
    assert start != -1 and end > start, "C-WP-05 budgets section markers missing"
    return js[start:end]


def test_budgets_contract_paths_and_math_guards() -> None:
    js = _text("compass.js")
    budgets = _budgets_section()
    # Only the accepted S3 workspace-budget GET/PUT prefix is referenced.
    paths = set(re.findall(r'"(/admin/[^"]*)"', budgets))
    assert paths == {"/admin/workspaces"}, paths
    for marker in (
        "PATCH",
        "/settings",
        "/budgets/activity",
        "/admin/api-keys",
        "/admin/usage",
        "/v1/",
        "parseFloat(",
        "toFixed(",
        "innerHTML",
        "localStorage",
        "sessionStorage",
        "document.cookie",
    ):
        assert marker not in budgets, marker
    # Money display/conversion is exact string/integer math only.
    assert "formatMicroUsd" in budgets and "usdInputToMicro" in budgets
    assert "microToUsdInput" in budgets
    # Full-set writes: one PUT body key, csrf header, no org id in the body.
    assert 'body = { budgets:' in budgets
    assert 'request("PUT", budgetsPath(workspaceId), { csrf: true, body: body })' in budgets
    assert "organisation_id" not in budgets and "org_id" not in budgets
    # The single api_key read from C-WP-04 is unchanged and not added here.
    assert "api_key" not in budgets
    assert js.count("api_key") == 1
    html = _text("index.html")
    for marker in ('id="budget-edit-dialog"', 'id="budget-remove-dialog"'):
        assert marker in html, marker
    start = html.find('id="budget-edit-dialog"')
    end = html.find("</main>", start)
    assert start != -1 and end > start
    dialogs = html[start:end]
    assert "value=" not in dialogs.lower()
    assert "$" not in dialogs and "limit_micro_usd" not in dialogs
    assert "budgetsContract" in html and "budgets-v1" in html
