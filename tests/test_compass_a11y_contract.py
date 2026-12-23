"""C-WP-01 customer webapp foundation — static ARIA/focus/a11y contract."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPASS = ROOT / "web" / "compass"
INDEX = COMPASS / "index.html"
CSS = COMPASS / "compass.css"
JS = COMPASS / "compass.js"
PREVIEW = COMPASS / "design-system.html"
SCRIPT = ROOT / "scripts" / "compass_a11y_tree_verify.mjs"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_required_landmarks_and_ids():
    html = _read(INDEX)
    for marker in (
        'role="banner"',
        'aria-label="Customer navigation"',
        'id="main-content"',
        'tabindex="-1"',
        'role="contentinfo"',
        'id="route-announcer"',
        'role="status"',
        'aria-live="polite"',
        'aria-atomic="true"',
        'id="page-title"',
        'id="route-view"',
    ):
        assert marker in html, marker


def test_skip_link_target_resolves():
    html = _read(INDEX)
    css = _read(CSS)
    assert 'class="skip-link" href="#main-content"' in html
    assert "Skip to main content" in html
    assert ".skip-link:focus" in css
    assert "transform: translateY(0)" in css


def test_nav_current_and_mobile_disclosure():
    html = _read(INDEX)
    js = _read(JS)
    css = _read(CSS)
    assert 'id="nav-toggle"' in html
    assert 'aria-expanded="false"' in html
    assert 'aria-controls="primary-nav"' in html
    assert 'setAttribute("aria-current", "page")' in js
    assert "aria-expanded" in js
    assert "Escape" in js
    assert "closeNav(true)" in js
    assert ".primary-nav.is-open" in css


def test_auth_pages_are_named_and_honest():
    js = _read(JS)
    html = _read(INDEX)
    assert 'novalidate: true' in js
    assert 'type: "submit"' in js
    assert "action:" not in js
    assert "Sign in" in js and "Create your account" in js and "Accept invitation" in js
    assert (
        "Sign-up is not available yet. Ask an organisation owner or admin for an invitation."
        in js
    )
    assert "Single sign-on is not available in this release. Use email and password." in js
    assert "MFA: not available" in js
    assert 'role: "alert"' in js and '"aria-live": "assertive"' in js
    assert "Enter a valid email address." in js
    assert "Email or password is incorrect." in js
    assert "This email belongs to more than one organisation. Enter an organisation slug." in js
    assert "Too many sign-in attempts. Try again later." in js
    assert 'id="scope-switcher"' in html
    assert 'aria-haspopup="listbox"' in html
    assert 'aria-controls="scope-listbox"' in html
    assert 'role="listbox"' in html
    assert 'aria-selected' in js
    assert 'document.getElementById("scope-switcher").click' not in js
    assert "closeScopeList(true)" in js
    assert "Invitation token" in js and "Find invitation" in js
    assert "No active sessions." in js and "Revoke session" in js


def test_dialog_focus_trap_contract():
    js = _read(JS)
    preview = _read(PREVIEW)
    assert 'role="dialog"' in preview
    assert 'aria-modal="true"' in preview
    assert 'aria-labelledby="reveal-title"' in preview
    for marker in (
        "trapFocus",
        "openDialog",
        "closeDialog",
        "event.key === \"Escape\"",
        "returnId",
    ):
        assert marker in js, marker


def test_focus_visible_and_reduced_motion_css():
    css = _read(CSS)
    assert ":focus-visible" in css
    assert "--focus-ring" in css
    assert "prefers-reduced-motion" in css
    assert "outline: 2px solid var(--focus-ring)" in css
    assert re.search(r"outline\s*:\s*none", css) is None


def test_states_and_microcopy():
    js = _read(JS)
    preview = _read(PREVIEW)
    for marker in (
    "Customer console is not enabled",
    "This is the static foundation for the SabiRoute customer console. "
    "Sign-in and account data are not available yet.",
    "state-disabled",
        "state-empty",
        "state-loading",
        "state-forbidden",
        "state-not-found",
        "state-error",
    ):
        assert marker in js or marker in preview, marker
    assert ">0<" not in preview
    assert "No data yet" in preview


def test_a11y_script_census():
    script = _read(SCRIPT)
    assert "EXPECTED_CHECKS = 28" in script
    assert 'DEFAULT_URL = "http://127.0.0.1:8099/portal/"' in script
    assert "PHASE15_ADMIN_KEY" not in script
    assert "SABIROUTE_ADMIN_KEY" not in script
    assert "Network.requestWillBeSent" in script
    assert "badRequests" in script
    assert "Accessibility.getFullAXTree" in script


def test_activity_shell_a11y_contract():
    js = _read(JS)
    for marker in (
        'role: "tablist"',
        '"aria-label": "Activity views"',
        'role: "tab"',
        '"aria-selected"',
        '"aria-controls": selected ? "activity-panel-" + name : null',
        'role: "tabpanel"',
        'id: "activity-panel-"',
        '"aria-labelledby": "activity-tab-"',
        'id: "activity-trace"',
        'role: "region"',
        '"aria-labelledby": "activity-trace-title"',
        'className: "state-hint"',
        '"aria-describedby"',
        '"data-state": "unavailable"',
        'role: "status"',
        '"aria-busy": "true"',
        "Activity analytics are not available yet.",
        "No requests in this range.",
        "You do not have permission to view this data. Ask an org owner or admin.",
        "Partial data \\u2014 results truncated.",
        "Requires Org Owner, Org Admin or Org Viewer",
        "Available when analytics are enabled",
        "Source not reported",
        "ArrowRight",
        "ArrowLeft",
        "Home",
        "End",
        "View trace",
        "Back to results",
        "Export CSV",
        "Clear all",
        "Trace detail",
        'role: "group"',
        '"aria-label": "Filters"',
    ):
        assert marker in js, marker
    assert ".tablist" in _read(CSS)
    assert ".source-badge" in _read(CSS)
    assert ".trace-view" in _read(CSS)
    assert ".metric-value" in _read(CSS)


def test_keys_shell_a11y_contract():
    js = _read(JS)
    html = _read(INDEX)
    css = _read(CSS)
    for marker in (
        "keys-create-dialog",
        "key-reveal-dialog",
        "key-rotate-dialog",
        "key-revoke-dialog",
        "keys-confirm-dialog",
        'aria-modal="true"',
        "reveal-title",
        "reveal-desc",
        "reveal-secret",
        "reveal-stored",
        "reveal-done",
        "reveal-copy",
        "I have stored this key",
        "This is the only time the secret is shown.",
        "Save your new key now",
        "The key secret was shown once and is no longer available.",
        "key-revoke-confirm",
        "Type the key name",
        "Key not found.",
        "No keys yet.",
        "Not used yet",
        "Not set",
        "Unrestricted",
        "Previous",
        "Next",
        "keys-create-reason",
        "key-rotate-reason",
        "key-revoke-reason",
        "rate-reason",
        "budget-reason",
        'role: "status"',
        'role: "alert"',
        '"aria-busy": "true"',
        '"data-state": status',
        'className: "status-chip status-"',
        'caption',
        'scope: "col"',
    ):
        assert marker in js or marker in html, marker
    assert ".keys-table" in css
    assert ".status-chip" in css
    assert ".reveal-secret" in css
    assert ".key-meta" in css
    assert ".button-danger" in css
    assert "openDialog(dialog" in js
    assert "trapFocus" in js
    assert "dialog._onClose" in js
    # no fake zero placeholders for unset values
    assert "Not used yet" in js and "Never" in js and "Not set" in js


def test_budgets_shell_a11y_contract():
    js = _read(JS)
    html = _read(INDEX)
    css = _read(CSS)
    script = _read(SCRIPT)
    for marker in (
        "budget-edit-dialog",
        "budget-remove-dialog",
        "budget-edit-form",
        "budget-edit-title",
        "budget-edit-desc",
        "budget-edit-hint",
        "budget-edit-error",
        "budget-remove-title",
        "budget-remove-desc",
        "budget-remove-confirm",
        "budget-save",
        '["daily", "Daily limit (USD)"]',
        '["weekly", "Weekly limit (USD)"]',
        '["monthly", "Monthly limit (USD)"]',
        '["lifetime", "Lifetime limit (USD)"]',
        'make("label", { for: "budget-" + interval }',
        'id: "budget-" + interval',
        "Daily limit (USD)",
        "Weekly limit (USD)",
        "Monthly limit (USD)",
        "Lifetime limit (USD)",
        "budgets-workspace",
        "budgets-add",
        "budgets-edit-reason",
        "Requires Org Owner or Org Admin",
        'role: "progressbar"',
        '"aria-valuemin": "0"',
        'barAttrs["aria-valuemax"]',
        'barAttrs["aria-valuenow"]',
        '"aria-valuetext"',
        'label + " budget usage"',
        "budget-bar-fill",
        "budget-percent",
        "budget-exceeded",
        "budget-exceeded-symbol",
        "budget-exceeded-text",
        "Exceeded",
        'Workspace " + interval + " budget exceeded. '
        "Requests in this workspace are refused with 403 until the limit is raised "
        "or the period resets.",
        "No reset",
        "make(\"time\", { datetime: utcIso, title: utcIso }",
        "No workspace budgets set.",
        "This workspace has no spend ceiling.",
        "You do not have permission to view budgets. Ask an org owner or org admin.",
        "Workspace not found.",
        "Back to budgets",
        "Include BYOK spend: ",
        "BYOK credentials are not available in this version; this setting has no effect.",
        "When a limit is reached, requests in this workspace are refused with HTTP 403 "
        "naming the exceeded interval.",
        "budget-remove-confirm",
        "state-error-text",
        'role: "alert"',
        '"aria-busy": "true"',
        '"aria-disabled", "true"',
        "openDialog(dialog, trigger)",
        "closeDialog(dialog)",
        "clear(dialog)",
        "dialog.removeAttribute(\"aria-labelledby\")",
        "dialog.setAttribute(\"aria-labelledby\", \"budget-edit-title\")",
        "dialog.setAttribute(\"aria-describedby\", \"budget-edit-desc\")",
        "aria-describedby\": \"budget-edit-hint\"",
        'errorNode.focus()',
    ):
        assert marker in js, marker
    assert 'id="budget-edit-dialog"' in html and 'aria-modal="true"' in html
    assert 'id="budget-remove-dialog"' in html
    # the hidden dialog shells carry no static labelling or placeholder values
    start = html.find('id="budget-edit-dialog"') - 30
    shell = html[start : html.find("</main>", start)]
    assert "aria-labelledby" not in shell and "aria-describedby" not in shell
    assert "value=" not in shell
    for marker in (
        ".budget-bar",
        ".budget-bar-fill",
        ".budget-exceeded",
        ".budget-row",
        ".budget-form",
        ".budget-bar.is-exceeded .budget-bar-fill",
    ):
        assert marker in css, marker
    # exceeded and percent state are text, never colour alone
    assert "Usage: " in js
    assert "is-exceeded" in js
    assert "EXPECTED_CHECKS = 28" in script
    for cid in ('"C25"', '"C26"', '"C27"', '"C28"'):
        assert cid in script, cid
