"""C-WP-01 customer webapp foundation — route and hash registry contract."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "web" / "compass" / "index.html"
JS = ROOT / "web" / "compass" / "compass.js"

EXPECTED = {
    "overview": "#/overview",
    "activity": "#/activity",
    "keys": "#/keys",
    "key-detail": "#/keys/{key_id}",
    "budgets": "#/budgets",
    "wallet": "#/wallet",
    "wallet-top-up": "#/wallet/top-up",
    "wallet-invoices": "#/wallet/invoices",
    "members": "#/members",
    "notifications": "#/notifications",
    "privacy": "#/privacy",
    "audit": "#/audit",
    "settings": "#/settings",
    "settings-members": "#/settings/members",
    "settings-workspaces": "#/settings/workspaces",
    "settings-billing": "#/settings/billing",
    "settings-management-keys": "#/settings/management-keys",
    "settings-security": "#/settings/security",
    "settings-account": "#/settings/account",
    "sign-in": "#/sign-in",
    "sign-up": "#/sign-up",
    "invitation-accept": "#/invitations/accept",
    "not-found": "#/not-found",
}
ROLES = {
    "org_owner",
    "org_admin",
    "org_viewer",
    "workspace_admin",
    "workspace_member",
    "workspace_viewer",
}
QUERY_KEYS = [
    "from",
    "to",
    "tz",
    "model",
    "provider",
    "key",
    "member",
    "status",
    "group",
    "metric",
    "rollup",
    "tab",
]
SLICES = {f"C-WP-{i:02d}" for i in range(1, 11)}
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


def _registry() -> dict:
    html = INDEX.read_text(encoding="utf-8")
    match = re.search(
        r'<script id="compass-route-registry" type="application/json">(.*?)</script>',
        html,
        re.S,
    )
    assert match, "embedded route registry missing"
    return json.loads(match.group(1))


def test_registry_header_and_exact_routes() -> None:
    reg = _registry()
    assert reg["version"] == 1
    assert reg["base"] == "/portal/"
    assert reg["default"] == "overview"
    assert reg["queryKeys"] == QUERY_KEYS
    assert reg["activityTabs"] == ["overview", "trends", "explore"]
    routes = reg["routes"]
    assert len(routes) == 23
    ids = [r["id"] for r in routes]
    assert len(ids) == len(set(ids))
    assert set(ids) == set(EXPECTED)
    for route in routes:
        assert route["hash"] == EXPECTED[route["id"]], route
        assert route["title"].strip()
        assert route["slice"] in SLICES, route
        assert route["state"] in {"disabled", "auth-shell", "not-found"}
        assert set(route["roles"]) <= ROLES
        assert route["hash"].startswith("#/")
        assert "/app" not in route["hash"]
        assert "/admin" not in route["hash"]


def test_states_and_role_metadata() -> None:
    routes = _registry()["routes"]
    states = {r["id"]: r["state"] for r in routes}
    assert sum(1 for s in states.values() if s == "disabled") == 19
    assert sum(1 for s in states.values() if s == "auth-shell") == 3
    assert sum(1 for s in states.values() if s == "not-found") == 1
    live = {r["id"] for r in routes if r.get("liveAuth") is True}
    assert live == {"sign-in", "sign-up", "invitation-accept"}
    for route in routes:
        if route["id"] in live:
            assert route["state"] == "auth-shell", route["id"]
        if route["state"] in {"auth-shell", "not-found"}:
            assert route["roles"] == []
        else:
            assert route["roles"], route["id"]
    assert "token" not in QUERY_KEYS
    assert "tab" in QUERY_KEYS


def test_no_route_makes_unapproved_network_requests_or_mutates_storage() -> None:
    js = JS.read_text(encoding="utf-8")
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
        assert marker not in js, marker
    assert "fetch(" in js
    assert "innerHTML" not in js
    # C-WP-02: the only API targets are the accepted S1 relative paths.
    paths = set(re.findall(r'"(/admin/[^"]*)"', js))
    assert paths, "no S1 client path found"
    assert paths <= ALLOWED_S1_PATHS, paths - ALLOWED_S1_PATHS
    assert "http://" not in js and "https://" not in js
    assert "Authorization" not in js


def test_route_normalization_cases() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not available")
    script = r"""
const fs = require("fs");
const vm = require("vm");
const html = fs.readFileSync("web/compass/index.html", "utf8");
const open = '<script id="compass-route-registry" type="application/json">';
const start = html.indexOf(open);
const end = html.indexOf("</script>", start);
const m = start >= 0 && end > start ? [html, html.slice(start + open.length, end)] : null;
if (!m) throw new Error("registry missing");
global.window = { location: { hash: "" }, addEventListener() {} };
global.document = {
  getElementById(id) { return id === "compass-route-registry" ? { textContent: m[1] } : null; },
  querySelectorAll() { return []; },
  addEventListener() {},
  title: "",
};
vm.runInThisContext(fs.readFileSync("web/compass/compass.js", "utf8"));
const cases = [
  "",
  "#/",
  "#/activity?tab=trends&from=1&bogus=2",
  "#/activity?tab=guardrails",
  "#/keys/abc123",
  "#/does-not-exist",
  "#/settings/billing",
  "#/invitations/accept?token=secret",
];
const out = cases.map((hash) => {
  const r = window.Compass.resolve(hash);
  return { id: r.route.id, tab: r.params.get("tab"), keys: [...r.params.keys()] };
});
console.log(JSON.stringify(out));
"""
    proc = subprocess.run(
        [node, "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out[0]["id"] == "overview"
    assert out[1]["id"] == "overview"
    assert out[2]["id"] == "activity" and out[2]["tab"] == "trends"
    assert "from" in out[2]["keys"] and "bogus" not in out[2]["keys"]
    assert out[3]["id"] == "activity" and out[3]["tab"] == "overview"
    assert out[4]["id"] == "key-detail"
    assert out[5]["id"] == "not-found"
    assert out[6]["id"] == "settings-billing"
    assert out[7]["id"] == "invitation-accept" and out[7]["keys"] == []
