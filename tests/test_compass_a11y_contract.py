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
    assert "EXPECTED_CHECKS = 16" in script
    assert 'DEFAULT_URL = "http://127.0.0.1:8099/portal/"' in script
    assert "PHASE15_ADMIN_KEY" not in script
    assert "SABIROUTE_ADMIN_KEY" not in script
    assert "Network.requestWillBeSent" in script
    assert "badRequests" in script
    assert "Accessibility.getFullAXTree" in script
