"""Phase 15 admin dashboard — static-content safety and contract.

These are reading-level assertions over the shipped dashboard assets. They
prove the page is read-only, keeps the operator's key in session storage only,
never injects HTML strings, references exactly the five admin endpoints, and
embeds no credential. Runtime serving and the auth boundary live in
``test_phase15_dashboard_serving.py``.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

DASHBOARD_DIR = Path(__file__).resolve().parents[1] / "web" / "dashboard"

ADMIN_ENDPOINTS = (
    "/admin/health",
    "/admin/metrics",
    "/admin/latency",
    "/admin/errors",
    "/admin/usage",
)

MUTATING_VERBS = re.compile(r"\b(POST|PUT|PATCH|DELETE)\b")

#: The one localStorage key the console may write: the D-07 map filter.
FILTER_KEY = "sabiroute.mapFilter"


def read(name: str) -> str:
    return (DASHBOARD_DIR / name).read_text(encoding="utf-8")


def test_dashboard_assets_exist():
    for name in ("index.html", "dashboard.js", "dashboard.css"):
        assert (DASHBOARD_DIR / name).is_file(), name


def test_dashboard_references_the_five_admin_endpoints():
    js = read("dashboard.js")
    for path in ADMIN_ENDPOINTS:
        assert path in js, path


def test_dashboard_files_embed_no_secret():
    bundle = read("index.html") + read("dashboard.js") + read("dashboard.css")
    for marker in (
        "sr_live_",
        "sk-",
        "api_key",
        "SABIROUTE_ADMIN_KEY",
        "LITELLM_MASTER_KEY",
    ):
        assert marker not in bundle, marker


def test_dashboard_keeps_the_credential_in_session_storage_only():
    """The admin key stays in session storage. The one localStorage entry is
    the D-07 map filter, and it carries no secret.

    Narrowed, not weakened. The original asserted the *string* ``localStorage``
    was absent, which forbade a persisted radio preference while proving
    nothing about where the credential lives. The property under test is where
    the key is stored, so it is now asserted by name.
    """
    js = read("dashboard.js")
    assert "sessionStorage" in js
    assert "document.cookie" not in js
    assert "sessionStorage.setItem(STORE_KEY" in js
    assert "sessionStorage.getItem(STORE_KEY" in js
    # localStorage is permitted for exactly two non-secret preferences: the
    # D-07 map filter and the C13 theme choice. The lines name the identifier;
    # the constants' values are asserted separately.
    assert '"sabiroute.mapFilter"' in js
    assert '"sabiroute.theme"' in js
    assert "localStorage" in js
    allowed = ("FILTER_KEY", "THEME_KEY")
    for line in js.splitlines():
        if "localStorage" in line:
            assert any(name in line for name in allowed), line


def test_dashboard_ships_the_d07_filter_and_the_daily_strip():
    """The three blocks the STAGE-5 spec specifies and the v4.1 shell lacked.

    D-07 replaced a four-mode topology selector with a count-bearing filter.
    The filter must exist, its caption must be verbatim, and the banned
    selector must not return in a shorter form.
    """
    js = read("dashboard.js")
    css = read("dashboard.css")

    for marker in ("All routes", "Serving now", "Needs attention", FILTER_KEY):
        assert marker in js, marker
    assert "It does not start, stop, or reroute traffic." in js
    assert "need attention and are hidden by this filter." in js
    for banned in ('value="Models"', 'value="Auto"', 'value="Off"'):
        assert banned not in js, banned

    assert "/admin/usage/daily" in js
    assert "ledger first recorded" in js
    assert "usage-hatch" in js
    assert ".usage-chart" in css


def test_dashboard_never_renders_an_unknown_count_as_zero():
    """D-08: an unmeasured count is an em dash, never a fabricated 0."""
    js = read("dashboard.js")
    assert "count === null ? DASH : String(count)" in js


def test_freshness_is_declared_by_the_server_not_guessed_by_the_client():
    """The client must not own the staleness threshold.

    It reads ``X-Snapshot-Max-Age`` and measures elapsed time against it. If
    this regresses to a hardcoded comparison, changing the poll interval would
    silently redefine what "stale" means for every panel.
    """
    js = read("dashboard.js")
    assert "X-Snapshot-Max-Age" in js
    assert "X-Snapshot-At" in js
    # The display instant is the server's own; age is measured from receipt.
    assert "receivedAt" in js
    assert "maxAgeMs" in js
    # No single global stamp left behind from the pre-contract version.
    assert "state.lastOkAt" not in js
    assert "state.dailyAt" not in js


def test_the_map_filter_reuses_the_state_vocabulary():
    """Unknown is a state, not a failure.

    The counts must come from ``stateOf()``, whose tones include ``unknown``.
    Deriving them from ``healthy`` alone folded every never-measured route
    into "needs attention" -- a verdict the gateway never issued.
    """
    js = read("dashboard.js")
    assert "function toneOf(rec)" in js
    assert 'toneOf(rec) === "up"' in js
    assert "function unmeasured(rec)" in js
    assert "never measured" in js


def test_serving_is_one_predicate_and_never_reads_available():
    """STAGE-5 §10 item 2: one predicate, two labels, and they may not disagree.

    The map node's label and the ``serving`` count are both read out of
    ``stateOf()``, so a single predicate inside it is what keeps them in
    agreement. ``available`` must not appear there: it is the router's
    *eligibility* test and is strictly weaker than health. A deployment that
    has tripped its gate and whose cooldown has expired reports
    ``available: True`` with ``healthy: False`` (the pair pinned by
    ``test_snapshot_is_read_only``), so ``available`` true says only "may be
    tried", never "is serving". An earlier revision OR-ed the two into the
    "up" branch, which advertised an admission into green that the gateway
    never issued.
    """
    js = read("dashboard.js")
    _, body = _strip_function(js, "stateOf")
    assert body, "stateOf() is missing or its braces do not balance"
    assert '"available"' not in body, (
        "stateOf() reads `available`; §10 item 2 allows exactly one predicate"
    )
    assert '"is_available"' not in body
    assert "healthy === true" in body
    assert "healthy === false" in body


def _strip_function(js: str, name: str) -> tuple[str, str]:
    """Split ``function name(...) {...}`` into (everything else, the function).

    Returns an empty body when the function is absent or its braces do not
    balance, so the caller's assertion fails loudly instead of passing on a
    tree it never actually inspected.
    """
    marker = "function " + name + "("
    start = js.find(marker)
    if start == -1:
        return js, ""
    brace = js.find("{", start)
    if brace == -1:
        return js, ""
    depth = 0
    for i in range(brace, len(js)):
        if js[i] == "{":
            depth += 1
        elif js[i] == "}":
            depth -= 1
            if depth == 0:
                return js[:start] + js[i + 1:], js[start:i + 1]
    return js, ""


def test_dashboard_issues_no_mutating_requests():
    """The console mutates nothing except the key writes TBR-14 allows.

    D-08 (owner ruling 2026-12-02) made this surface read-only. TBR-14
    (accepted 2026-12-07) amends it for key lifecycle only: one POST helper,
    one caller, and the routes D-14-A names. The lifecycle UI D-08 removed
    stays removed, and any other mutating verb still fails here.
    """
    js = read("dashboard.js")
    verbs = MUTATING_VERBS.findall(js)
    # TBR-17 adds a second POST, and it is not a console write: the
    # playground posts the operator's own client key to /admin/playground
    # through postJSONWith, which carries no console header. The count is
    # pinned at two and each helper is pinned to its one caller below.
    assert verbs == ["POST", "POST"], (
        "the console may send exactly two mutating verbs (TBR-14 D-14-A, "
        f"TBR-17 playground); found {verbs}"
    )
    assert js.count("function postJSON(") == 1
    assert js.count("function postJSONWith(") == 1
    assert js.count("postJSON(") == 2, "postJSON must have exactly one caller"
    assert js.count("postJSONWith(") == 2, "postJSONWith must have exactly one caller"
    assert "postLifecycle" not in js, "the lifecycle POST helper still exists"
    assert '"/admin/gateway/"' not in js, "the lifecycle endpoint is still called"
    assert "lifecycleButton" not in js, "the lifecycle button helper still exists"
    assert "Shut down" not in js, "the shutdown control label remains"
    # TBR-18 slice 3 added a read-only flag register whose caption says
    # "Requires Restart". That is a statement about the config, not a control,
    # so the guard is narrowed to what it was always about: a restart *action*.
    # A button labelled Restart, or a call to a restart route, still fails here.
    assert '"Restart"' not in js, "a restart control label remains"
    assert "/admin/gateway/restart" not in js, "a restart route is still called"
    assert "restartButton" not in js, "a restart button helper still exists"


def test_dashboard_sends_the_bearer_header():
    js = read("dashboard.js")
    assert "Authorization" in js
    assert "Bearer " in js


def test_dashboard_handles_401_with_a_key_prompt():
    js = read("dashboard.js")
    assert "401" in js
    assert "admin key" in js.lower()
    # The key prompt lives in dashboard.js, not index.html (which is a bare
    # shell: rail/stage/toast only). Assert the real auth affordance, not ids
    # that have never existed in the markup.
    assert "readKey" in js and "writeKey" in js


def test_dashboard_renders_without_html_injection():
    js = read("dashboard.js")
    for marker in (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
    ):
        assert marker not in js, marker
    assert "textContent" in js
    assert "createElement" in js


def test_dashboard_html_landmarks():
    html = read("index.html")
    # index.html is a bare shell; dashboard.js builds every other landmark.
    # Assert only the ids that actually exist in the markup.
    for element_id in ("rail", "stage", "toast"):
        assert f'id="{element_id}"' in html, element_id
    assert "<html lang=" in html
    assert 'name="viewport"' in html
    assert "dashboard.js" in html
    assert "dashboard.css" in html


def test_dashboard_js_passes_node_check():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    result = subprocess.run(
        [node, "--check", str(DASHBOARD_DIR / "dashboard.js")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_dashboard_respects_stated_preferences_and_tab_visibility():
    """The console answers the operator's environment, not a house default.

    The base surface is dark and a light override is derived from the stated
    scheme, so either direction proves the page honours it. Since C13 the
    scheme is resolved once by the theme bootstrap script instead of by a media query
    in the stylesheet: the token layer keys off one explicit `data-theme`, so
    "System" and an explicit Light/Dark choice can never disagree. The other
    two are separate promises an operator cannot see being broken: a console
    that animates against a reduced-motion request, or keeps polling from a tab
    nobody is watching, is a defect that reads as normal operation.
    """
    css = read("dashboard.css")
    script = read("dashboard.js")
    html = read("index.html")
    boot = read("theme-boot.js")
    assert "theme-boot.js" in html, "the shell no longer loads the theme bootstrap"
    assert 'matchMedia("(prefers-color-scheme: light)")' in boot, (
        "nothing consults the stated scheme, so System would not follow the OS"
    )
    assert ':root[data-theme="light"]' in css, (
        "the light palette is unreachable from the resolved scheme"
    )
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert "visibilityState" in script


def test_a_a9_reduced_transparency_and_more_contrast_solidify_composites():
    """STAGE-5 §8 A-A9: reduced-transparency and more-contrast make composite
    fills go solid and raise contrast, but no hue channel disappears.

    The fills are recomposited with color-mix from the same hue tokens, so the
    tint survives (channel kept) while becoming opaque (solid) instead of the
    surface showing through. Both preference queries must exist.
    """
    css = read("dashboard.css")
    assert "@media (prefers-reduced-transparency: reduce)" in css
    assert "@media (prefers-contrast: more)" in css
    assert "color-mix(in srgb" in css, (
        "composite fills are not recomposited from existing tokens, so they "
        "cannot go solid without inventing colour values"
    )
    assert re.search(r"color-mix\(in srgb,\s*var\(--(?:lime|amber|bad)\)\s+[1-9]\d*%", css), (
        "no state hue is carried into an opaque composite (channel dropped)"
    )


def test_a_a10_phone_reflow_keeps_the_spine_and_drops_to_one_column():
    """STAGE-5 §8 A-A10: at 320px there is no horizontal page scroll, and the
    map is the spine, not a shrunk ellipse.

    The minmax tracks overflow a ~288px content box at 320px, so the phone
    reflow query collapses both grids to one column and lets the spine fill the
    width. The topology already renders as the spine below 900px.
    """
    css = read("dashboard.css")
    script = read("dashboard.js")
    assert "@media (max-width: 380px)" in css
    assert "grid-template-columns: 1fr" in css, (
        "the two-up/card grids are never collapsed, so they overflow at 320px"
    )
    assert ".topo-spine { max-width: 100%; }" in css, "the spine is not allowed to fill the width"
    assert "buildTopoSpine" in script, "the narrow-width topology is not the spine"


def test_a_a11_interactive_targets_meet_forty_four_px():
    """STAGE-5 §8 A-A11, partial: the rail nav rows and `.btn` carry a 44px
    floor, and the drawn spine node stays 34px while a transparent 44x44 rect
    pads its hit area.

    Scope note: this pins the selectors the row changed. It does not prove every
    interactive target meets A-A11; the map filter radios and the usage window
    controls are uncovered and stay open in the scorecard.
    """
    css = read("dashboard.css")
    script = read("dashboard.js")
    assert re.search(r"\.nav-item\s*\{[^}]*min-height:\s*44px", css), (
        "the rail nav rows have no 44px floor"
    )
    assert re.search(r"\.btn\s*\{[^}]*min-height:\s*44px", css), (
        "the buttons have no 44px floor"
    )
    assert 'width: 44, height: 44, rx: 12, fill: "transparent"' in script, (
        "the 34px spine node has no padded 44px hit area"
    )
    # Completed at the a11y tail: these were the uncovered selectors.
    assert re.search(r"\.rail-search\s*\{[^}]*min-height:\s*44px", css), (
        "the rail search row has no 44px floor"
    )
    assert re.search(r"\.map-filter label\s*\{[^}]*min-height:\s*44px", css), (
        "the map-filter radios have no 44px row"
    )
    assert re.search(r"\.copy::after,\s*\n\.alias::after\s*\{[^}]*min-height:\s*44px", css), (
        "the dense chips have no expanded 44px hit area"
    )
    # The map scales its 1200-unit viewBox to fit, so a 44-unit node is 22.7
    # CSS px at 901px. The target must be sized from the live scale, not from a
    # constant, or the floor holds only at one viewport width.
    assert "function sizeTopoHits(" in script, "the map hit areas are never sized"
    assert '"class": "node-hit"' in script, "topology nodes carry no sized hit rect"
    assert 'svg.getScreenCTM ? svg.getScreenCTM()' in script, (
        "the hit area is not derived from the live screen scale"
    )
    assert 'sizeTopoHits(document.querySelector(".topo-svg"))' in script, (
        "a resize leaves the hit areas at the old scale"
    )


def test_a_a7_the_map_has_one_live_region_the_detail_strip():
    """STAGE-5 §8 A-A7: exactly one polite live region per map — the strip.

    This pins the invariant in the shipped markup, not a runtime repair of it.
    An earlier revision of this test required
    ``stageEl.removeAttribute("aria-live")``, which only made sense while
    index.html still carried ``aria-live`` on ``#stage``; that attribute is
    gone, so the call was dead code asserting an absence that already held.
    A dead neutralisation is worse than none: it reads as a guarantee while
    testing nothing, and it hid the fact that ``#stage`` was clean.
    """
    html = read("index.html")
    script = read("dashboard.js")
    assert not re.search(r'id="stage"[^>]*aria-live', html), (
        "#stage must not ship as a live region"
    )
    assert 'removeAttribute("aria-live")' not in script, (
        "#stage is no longer a live region in the markup, so repairing it at "
        "runtime is dead code; the invariant belongs to index.html"
    )
    assert "topo-strip" in script, "the map's detail strip is missing"


def test_p1_1_one_page_announcer_and_no_stage_live_region():
    """P1-1: #stage is not a live region; one hidden #announcer is the page's
    polite status region, written only via announce() on a real change."""
    html = read("index.html")
    js = read("dashboard.js")
    assert 'id="stage" aria-live' not in html, "#stage must not itself be a live region"
    assert 'id="announcer"' in html, "the page announcer is missing from index.html"
    assert 'role="status"' in html and 'aria-atomic="true"' in html, (
        "the announcer is not an atomic status region"
    )
    assert "function announce(" in js and "announce(pollSummary())" in js, (
        "the announcer is not driven by announce(pollSummary())"
    )


def test_p1_2_focus_capture_restore_unified():
    """P1-2: one capture/restore path covers the rail and stage rebuilds; the
    search input and nav carry stable keys."""
    js = read("dashboard.js")
    assert "function captureFocus(" in js and "function restoreFocus(" in js
    assert 'input.id = "rail-search"' in js, "the search input has no stable key"
    assert 'data-a11y-key", "nav:"' in js, "nav items have no stable key"
    assert "var railFocus = captureFocus();" in js and "restoreFocus(railFocus)" in js, (
        "renderRail does not capture/restore focus"
    )
    assert "var keepFocus = captureFocus();" in js and "restoreFocus(keepFocus)" in js, (
        "renderStage does not use the unified focus restore"
    )


def test_labels_on_ink_surfaces_do_not_follow_the_theme_text_tokens():
    """The topo hub core is filled with --ink-02, which is near-black in BOTH
    schemes, but its labels used --text-2/--text-3, which flip to dark values
    under light theme. Live measurement of the shipped console put "SABIROUTE"
    at 2.6:1 and "14 routes" at 3.8:1 against the hub disc in light mode, both
    below the 4.5:1 AA floor, while dark mode passed.

    Static guard: anything drawn on an --ink-* surface must use the invariant
    --on-ink-* pair, so a future edit cannot quietly re-point it at a token
    that only holds in one scheme.
    """
    css = read("dashboard.css")
    for name, value in (("--on-ink-2", "#A0A09A"), ("--on-ink-3", "#82827A")):
        assert f"{name}: {value};" in css, f"{name} is missing from the token layer"
    assert ".hub-core" in css and "fill: var(--ink-02)" in css, (
        "the hub core no longer uses the scheme-invariant ink fill this guard assumes"
    )
    for sel in (".hub-t", ".hub-s"):
        block = re.search(re.escape(sel) + r"\s*\{[^}]*\}", css)
        assert block, f"{sel} rule is missing"
        assert "var(--on-ink-" in block.group(0), (
            f"{sel} must paint with --on-ink-* (it sits on an --ink-* surface)"
        )
        assert "var(--text" not in block.group(0), (
            f"{sel} still follows a theme text token, which is unreadable on the "
            "hub disc under light theme"
        )


def test_the_active_nav_row_keeps_its_sub_label_readable():
    """The active rail row paints a lime wash over --panel. That lift is enough
    to pull the 10px sub-label off --text-3 below the floor: live measurement
    in dark at 420px read 4.35:1. The fix is a brighter token on that one
    state, not a global lift of --text-3, which would flatten the hierarchy
    everywhere else.
    """
    css = read("dashboard.css")
    active = re.search(
        r"\.nav-item\.is-active\s*\.nav-item-sub\s*\{[^}]*\}", css
    )
    assert active, (
        "the active nav row has no sub-label rule, so it inherits --text-3 and "
        "falls to 4.35:1 on the lime wash"
    )
    assert "var(--text-2)" in active.group(0), (
        "the active nav sub-label must use --text-2 on the lime-washed row"
    )


def _strip_root_scopes(css: str) -> str:
    """Remove every token scope, i.e. ``:root`` and its attribute variants.

    Brace-counted rather than matched line by line: a token scope can be nested
    inside an ``@media``, and a naive regex stops at the first ``}`` it meets.
    The selector set covers ``:root``, ``:root[data-theme="light"]`` and
    ``:root:not(...)`` — all of them declare tokens, so all of them are scopes
    a colour literal is allowed to appear in.
    """
    out: list[str] = []
    i = 0
    while True:
        m = re.search(r'(?m)^\s*:root(?::[^{]*|\[[^\]]*\])?\s*\{', css[i:])
        if not m:
            out.append(css[i:])
            return "".join(out)
        start = i + m.start()
        out.append(css[i:start])
        j = i + m.end()
        depth = 1
        while j < len(css) and depth:
            if css[j] == "{":
                depth += 1
            elif css[j] == "}":
                depth -= 1
            j += 1
        i = j


def test_a_a12_a_t1_no_colour_literals_outside_the_token_scopes():
    """STAGE-5 §8 A-A12 / A-T1: colour is declared once, in the token layer.

    A literal anywhere else is a value the light-scheme override cannot reach,
    which is how P2-3 shipped. This is the formal A-T1 pass the scorecard had
    only ever noted as owed: measured 0 outside the scopes, 97 inside them.
    """
    css = read("dashboard.css")
    outside = _strip_root_scopes(css)
    stray = re.findall(r"#[0-9A-Fa-f]{3,8}\b|rgba?\([^)]*\)", outside)
    assert not stray, f"colour literals outside the token scopes: {stray[:8]}"

    literals = re.findall(r"#[0-9A-Fa-f]{3,8}\b|rgba?\([^)]*\)", css)
    assert len(literals) > 40, (
        "the token layer looks empty; the sweep is probably parsing the wrong file"
    )

    for name in ("dashboard.js", "index.html"):
        body = read(name)
        hits = re.findall(r"#[0-9A-Fa-f]{6}\b|#[0-9A-Fa-f]{3}\b|rgba?\(\d", body)
        assert not hits, f"{name} carries raw colour literals: {hits[:8]}"


def test_p2_6_hover_does_not_restart_strip_animation():
    """P2-6: hovering only rebuilds the strip when the route actually changes,
    and the hover handler never starts motion (that is poll-driven)."""
    js = read("dashboard.js")
    assert "if (next === state.hover) { return; }" in js, (
        "hover re-renders the strip unconditionally, restarting its animation"
    )
    _rest, body = _strip_function(js, "attachTopoInput")
    assert body, "attachTopoInput not found"
    for fn in ("animateRaw", "pollPulse", "ambientPulse", "motionOnce"):
        assert fn not in body, f"hover handler starts motion via {fn}"


def test_p2_5_chart_has_dom_text_alt_and_fail_texture():
    """P2-5: the usage chart carries a DOM <desc> summary and a non-colour
    failure texture, so succeeded vs failed is not colour-only."""
    js = read("dashboard.js")
    assert 'svgEl("desc"' in js and "desc.textContent" in js, "no DOM text alternative"
    assert "usage-fail-hatch" in js, "failed is still colour-only"
    assert "usageColName(" in js, "per-day spoken summary missing"


def test_every_data_panel_reports_its_own_freshness():
    """STAGE-5 §6: a panel that reports data must say how old that data is.

    A freshness badge that only some panels carry is worse than none: the
    operator reads the console's silence on the other panels as "current".
    Each of these functions renders a different endpoint's reading, so each
    must call ``freshHead`` with the source name the loader actually records.
    ``buildQuickStart`` is excluded on purpose — it renders fixed prose, so it
    has no reading to date.

    The second half is what stops this from being a tautology: a name the
    loader never records can never flag STALE or UNREACHABLE, so the badge
    would render "current" forever. Requiring ``state.snap.<name>`` and
    ``state.failed.<name>`` to exist proves the wiring is connected at both
    ends rather than merely present.
    """
    script = read("dashboard.js")

    # (function, the source name its badge must be keyed on)
    wired = {
        "buildTopologyPanel": "health",
        "buildTopRoutesPanel": "health",
        "renderRoutes": "health",
        "renderLatency": "latency",
        "buildErrorsPanel": "errors",
        "buildTokensPanel": "usage",
        "buildUsagePanel": "daily",
        "buildRecentRequests": "recent",
    }

    for fn, source in wired.items():
        rest, body = _strip_function(script, fn)
        assert body, f"{fn} is missing; the freshness assertion would prove nothing"
        names = re.findall(r"freshHead\([^,]+,[^,]+,\s*\"([a-z]+)\"", body)
        assert names, f"{fn} renders a reading but declares no freshness"
        assert source in names, (
            f"{fn} should date its reading against {source!r}, found {names!r}"
        )

    # The loader must actually track every name a panel asks about. A name it
    # never records can never flag STALE or UNREACHABLE, so the badge would
    # render "current" forever. Endpoints are tracked generically (the loader
    # loops over ENDPOINTS keys), so a name is connected either by being one of
    # those keys or by an explicit literal assignment; the two generic writes
    # are asserted so the inference is grounded in the code, not the comment.
    endpoints = re.findall(
        r'^\s{4}([a-z]+):\s*"/admin/', script, re.MULTILINE
    )
    assert len(endpoints) >= 6, f"could not parse the ENDPOINTS map: {endpoints!r}"
    assert "state.snap[item.name]" in script, (
        "the loader no longer records a snapshot per endpoint, so the generic "
        "endpoint freshness below would not hold"
    )
    assert "state.failed[item.name]" in script, (
        "the loader no longer records a failure flag per endpoint"
    )
    for source in sorted(set(wired.values())):
        if source in endpoints:
            continue
        for kind in ("snap", "failed"):
            assert f"state.{kind}.{source}" in script, (
                f"freshHead({source!r}) is not an ENDPOINTS key and the loader "
                f"never writes state.{kind}.{source}, so its badge could never "
                "change state"
            )

    _, quick = _strip_function(script, "buildQuickStart")
    assert quick, "buildQuickStart is missing; the exclusion would prove nothing"
    assert "freshHead(" not in quick, (
        "the quick-start prose is static; it has no reading to date"
    )


def test_stale_keeps_the_reading_it_marks_stale():
    """STAGE-5 §6: STALE dates a reading, so the reading has to still be there.

    ``load()`` rebuilds ``state.data`` every cycle. Before retention, a source
    that failed dropped its payload at the same moment its snapshot was kept,
    so the panel showed a STALE badge over an em dash — the mark pointed at a
    number that had already been erased. ``state.lastGood`` now holds it.

    The second half is what keeps this honest rather than convenient. Payload
    presence is a *verdict* in places: the key-store check treats an answered
    ``/admin/metrics`` as proof the key store works, and the LiteLLM check
    reads health to decide reachability. If those read a retained payload, a
    dead endpoint would report PASS from a reading hours old. So display and
    verdict read through separate helpers, and ``metrics``/``daily`` are never
    retained at all — metrics feeds headline tiles that carry no as-of line,
    and a daily payload answers one specific request window.
    """
    script = read("dashboard.js")

    assert re.search(r"lastGood:\s*\{\s*\}", script), (
        "state.lastGood is missing; a failed cycle would blank the reading its "
        "STALE mark refers to"
    )
    assert "state.lastGood[item.name] = item.value" in script, (
        "the loader never records a last-good payload, so every STALE badge "
        "would still sit over an em dash"
    )

    # Exactly which sources may be carried across a failure. Parsed rather than
    # grepped so that adding `metrics` or `daily` here fails loudly.
    retained_match = re.search(r"var RETAINED = \{(.*?)\};", script, re.DOTALL)
    assert retained_match, "could not parse the RETAINED set"
    retained = set(re.findall(r"([a-z]+):\s*1", retained_match.group(1)))
    # Tier A adds seven readings, each of which carries its own as-of head, so
    # each may be carried across a failed poll and marked stale.
    # TBR-17 adds radar and the tool catalog: both carry their own as-of head
    # through tierHead, so both may be carried across a failed poll.
    # R2-P01 adds the merged plugin catalogue, which also carries its own
    # as-of head through tierHead.
    assert retained == {
        "health", "latency", "errors", "usage", "recent",
        "chains", "traces", "pricing", "costs", "cooldowns", "translate",
        "transform", "keys", "radar", "tools", "flags", "seats", "plugins",
        # TBR-19 WP-03 adds the Models read: it carries its own as-of head
        # through tierHead ("models"), so it may be carried across a failed
        # poll and marked stale. Wave 2 adds nothing else to this set.
        "models",
    }, f"retention moved: {sorted(retained)!r}"
    for refused in ("metrics", "daily", "caps"):
        assert refused not in retained, (
            f"{refused!r} must not be retained: its surfaces carry no as-of "
            "mark, so a carried-over payload would read as current"
        )

    # The display path may fall back; it must also refuse for anything not in
    # RETAINED, so the set above is load-bearing and not documentation.
    _, display = _strip_function(script, "readDisplay")
    assert display, "readDisplay is missing"
    assert "RETAINED[name]" in display, (
        "readDisplay falls back without checking RETAINED, so an unbadged "
        "source could be served stale data"
    )
    assert "state.lastGood[name]" in display, (
        "readDisplay never reads state.lastGood; retention would be inert"
    )

    # The four row accessors feed panels, which do carry an as-of mark.
    for fn in ("deployments", "latencyRows", "errorRows", "usageRows"):
        _, body = _strip_function(script, fn)
        assert body, f"{fn} is missing"
        assert "readDisplay(" in body, (
            f"{fn} bypasses readDisplay, so its panel loses the reading its "
            "STALE mark labels"
        )

    # Verdict surfaces must not read a retained payload. keyStoreCheck infers
    # "passed" from metrics merely being present, which is exactly the reading
    # that must never be carried over.
    _, keystore = _strip_function(script, "keyStoreCheck")
    assert keystore, "keyStoreCheck is missing"
    assert "readDisplay(" not in keystore, (
        "keyStoreCheck reads the display path; a retained metrics payload "
        "would report the key store as working after it stopped answering"
    )
    _, litellm = _strip_function(script, "litellmCheck")
    assert litellm, "litellmCheck is missing"
    assert "state.failed.health" in litellm, (
        "litellmCheck does not check whether health answered this cycle, so a "
        "retained reading could be reported as present reachability"
    )

    # The verdict line carries no as-of mark of its own. (The stat grid that
    # sat beside it is gone under §3:232 / §11, so there is nothing else on the
    # page to check here.)
    for fn in ("buildVerdict",):
        _, body = _strip_function(script, fn)
        assert body, f"{fn} is missing"
        assert "readLive(" in body, (
            f"{fn} is an undated surface but reads through the display path"
        )
        assert "readDisplay(" not in body, (
            f"{fn} has no as-of mark; it must not present retained data"
        )


def test_a_hung_endpoint_cannot_freeze_the_console():
    """One silent endpoint must fail alone, not take every panel with it.

    ``load()`` waits on ``Promise.all`` of every fetch, so a gateway that
    accepts the connection and then never answers froze the whole page: no
    panel refreshed and no freshness mark could advance, because the cycle
    that would have set them never resolved. The interval then stacked more
    cycles on top of the wedged one.

    Two properties are asserted, because either one alone leaves the other
    hole open: every request is bounded (so a silent endpoint becomes a failed
    poll), and a cycle cannot start while another is running (so a slow
    endpoint does not multiply into overlapping cycles).
    """
    script = read("dashboard.js")

    bound = re.search(r"var FETCH_TIMEOUT_MS = (POLL_MS|\d+);", script)
    assert bound, "FETCH_TIMEOUT_MS is missing; requests are unbounded again"
    if bound.group(1) != "POLL_MS":
        assert int(bound.group(1)) <= 15000, (
            "a request bound longer than the poll period lets the interval "
            "stack cycles on a wedged endpoint"
        )

    _, get = _strip_function(script, "getJSON")
    assert get, "getJSON is missing; the timeout assertions would prove nothing"
    assert "AbortController" in get, (
        "getJSON does not abort a request that overruns; a silent endpoint "
        "would hang the cycle again"
    )
    assert "FETCH_TIMEOUT_MS" in get, (
        "FETCH_TIMEOUT_MS is declared but never used as the abort deadline"
    )
    assert "TIMEOUT" in get, (
        "an aborted request is not given its own error code, so it would be "
        "indistinguishable from a network error in the freshness path"
    )
    # Both settle paths must clear the timer, or a resolved request leaves a
    # live abort pending behind it.
    assert get.count("done();") >= 2, (
        "the abort timer is not cleared on both the success and failure paths"
    )
    assert "clearTimeout" in get, "the abort timer is never cleared"

    _, loader = _strip_function(script, "load")
    assert loader, "load is missing"
    assert "if (loadInFlight)" in loader, (
        "load() does not guard against overlapping cycles"
    )
    assert script.count("loadInFlight = false") >= 3, (
        "loadInFlight must be declared and released on both the success and "
        "failure paths, or one throw stops polling for the life of the page"
    )


def test_the_topbar_carries_the_attention_count():
    """C12. One predicate, two renderings.

    The badge and the map filter must never disagree: "2 need attention" in the
    topbar beside "Needs attention (3)" in the fieldset is the exact confusion
    the filter exists to prevent, so both are derived from mapCounts().
    """
    script = read("dashboard.js")
    _, badge = _strip_function(script, "buildAlertBadge")
    assert badge, "buildAlertBadge is missing, so section 3 has no AlertBadge"
    assert "mapCounts(mergedRoutes())" in badge, (
        "the badge must count with the same predicate the filter uses"
    )
    assert "need attention" in badge, "the badge carries a number but no word"
    assert '!readDisplay("health")' in badge, (
        "with health never answered the badge must hide, not print an invented 0"
    )
    assert "DASH" in badge, (
        "an unknown count must render as an em dash, never as a zero"
    )

    _, bar = _strip_function(script, "buildTopbar")
    assert "buildAlertBadge()" in bar, "the topbar never renders the badge"
    # Read the rendered subtitle, not the whole function: a comment may name the
    # thing the copy must not promise.
    sub_lines = [ln for ln in bar.splitlines() if "page-sub" in ln]
    assert sub_lines, "the topbar has no subtitle line"
    # DSH-02. The console is not read-only: key lifecycle, the playground and
    # the flag/endpoint controls all write. The subtitle must not claim
    # otherwise, and it must be driven by the console payload's write gate
    # rather than a fixed string.
    assert "read-only" not in sub_lines[0].lower(), (
        "the topbar still claims the console is read-only, but it writes"
    )
    assert "consoleWritesEnabled()" in sub_lines[0], (
        "the subtitle must reflect the server's write gate, not a fixed claim"
    )


def test_the_token_layer_has_the_three_missing_tokens():
    """STAGE-5 section 1.4. Each token is defined per theme, never aliased."""
    css = read("dashboard.css")
    for token in ("--focus-ring", "--chart-axis", "--chart-grid"):
        assert css.count(token + ":") >= 2, (
            f"{token} must be defined in both the light and dark token scopes"
        )
    assert "outline: 2px solid var(--focus-ring)" in css, (
        "focus-visible does not use the focus-ring token, so the outline can "
        "drift to a hue that fails 3:1 against its surface"
    )


def test_the_detail_strip_is_one_atomic_announcement():
    """STAGE-5 section 7.1 and section 8 A-A7.

    One polite region per map, and it is atomic: a screen reader must hear the
    whole line ("sabiroute-openai, up, 620 ms"), never the fragment that moved.
    """
    script = read("dashboard.js")
    _, strip = _strip_function(script, "buildTopoStrip")
    assert strip, "buildTopoStrip is missing"
    assert 'setAttribute("aria-live", "polite")' in strip, (
        "the strip is not a polite live region"
    )
    assert 'setAttribute("aria-atomic", "true")' in strip, (
        "without aria-atomic a screen reader announces only the changed fragment"
    )
    assert '"PINNED"' in script, "the selection caption is not the spec's PINNED"
    assert '"SELECTED"' not in script, (
        "the old SELECTED caption still exists beside PINNED, so a pinned node "
        "can carry two names for one state"
    )

    css = read("dashboard.css")
    assert ".node.sel rect { stroke: var(--focus-ring)" in css, (
        "the pinned node is not drawn with the focus ring"
    )


def test_an_unreachable_panel_is_unknown_not_zero():
    """STAGE-5 section 7.3.

    ``unreachable`` is the state where nothing ever arrived. An empty table
    would be a false zero, which D-08 forbids in the same words it forbids a
    false unknown. The Retry is the ordinary poll, and a rejected credential
    gets no Retry at all, because that one cannot succeed.
    """
    script = read("dashboard.js")
    _, box = _strip_function(script, "buildUnreachable")
    assert box, "buildUnreachable is missing, so section 7.3 is unbuilt"
    assert "Can't reach the gateway" in box, "the panel does not say it is unreachable"
    assert "unknown, not zero" in box, (
        "the panel does not distinguish an absent reading from a zero"
    )
    assert "state.keyRejected" in box, (
        "a rejected credential is offered a Retry that cannot succeed"
    )
    assert "load()" in box, "the Retry does not reuse the ordinary poll"

    _, apply_ = _strip_function(script, "applyUnreachable")
    assert apply_, "applyUnreachable is missing"
    assert 'data-freshness="unreachable"' in apply_, (
        "the pass does not find the panels the freshness head marked"
    )
    assert "state.polledOnce" in apply_, (
        "the first paint would accuse the gateway before it has asked"
    )

    _, stage = _strip_function(script, "renderStage")
    assert "applyUnreachable()" in stage, (
        "renderStage never applies the unreachable body"
    )

    _, loader = _strip_function(script, "load")
    assert "state.polledOnce = true" in loader, (
        "load never records that the first cycle ran"
    )


def test_the_daily_chart_is_one_tab_stop_with_arrow_key_navigation():
    """STAGE-5 section 5.

    Fourteen columns must not mean fourteen tab stops. The chart is entered
    once, Left and Right walk the days, and Home and End jump to the ends.
    ``preventDefault`` on those keys is part of the contract: without it a
    horizontal-scroll page moves while a keyboard user is reading columns.
    """
    script = read("dashboard.js")
    _, chart = _strip_function(script, "buildUsageChart")
    assert chart, "buildUsageChart is missing, so section 5 is unbuilt"

    assert chart.count('tabindex: "0"') == 1, (
        "the chart must be exactly one tab stop, not one per column"
    )
    # Membership alone is not enough: the guard clause names every handled key,
    # so a chart that lost its movement would still pass a plain "in" check.
    for move in (
        'if (k === "ArrowLeft") { show(idx - 1); }',
        'else if (k === "ArrowRight") { show(idx + 1); }',
        'else if (k === "Home") { show(0); }',
        'else { show(nodes.length - 1); }',
    ):
        assert move in chart, "the chart does not move between days: " + move
    assert "preventDefault" in chart, (
        "arrow keys would scroll the page instead of moving between days"
    )
    assert "aria-activedescendant" in chart, (
        "the focused column is never exposed to assistive technology"
    )


def test_every_chart_column_is_named_by_its_own_figures():
    """STAGE-5 section 5.

    A column's spoken name and its echo both come from ``usageColName``, so the
    two cannot drift. The earlier code read a ``total`` that leaked out of the
    window loop, which made every column announce the last day's count; the
    contract now pins the reading to the column's own record.
    """
    script = read("dashboard.js")
    _, name = _strip_function(script, "usageColName")
    assert name, "usageColName is missing"
    assert "c.total" in name, (
        "the column name does not use the column's own request count"
    )
    for word in ("requests", "succeeded", "failed", "unfinished"):
        assert word in name, "the column name omits " + word
    assert "not yet recording" in name, (
        "a pre-ledger day would read as a measured zero"
    )

    _, chart = _strip_function(script, "buildUsageChart")
    assert 'aria-label": usageColName(c)' in chart, (
        "columns are not given their own accessible name"
    )
    assert chart.count("usageColName(c)") >= 2, (
        "the spoken name and the column title must share one source"
    )


def test_the_focused_day_is_echoed_below_the_chart():
    """STAGE-5 section 5.

    The echo is a fixed line under the chart, present in every state so that
    ``aria-describedby`` always resolves, and announced politely on each move.
    It repeats the focused column's own name rather than restating the figures
    separately, which is what keeps the two in step.
    """
    script = read("dashboard.js")
    _, chart = _strip_function(script, "buildUsageChart")
    assert 'aria-describedby": "usage-focus-echo"' in chart, (
        "the chart does not point at its echo line"
    )
    assert 'echo.id = "usage-focus-echo"' in chart, (
        "the echo line's id does not match the description"
    )
    assert 'setAttribute("aria-live", "polite")' in chart, (
        "the echo is not announced"
    )
    assert 'setAttribute("aria-atomic", "true")' in chart, (
        "a partial announcement could leave a stale figure behind"
    )
    assert 'getAttribute("aria-label")' in chart, (
        "the echo restates the figures instead of reusing the column's name"
    )
    assert "block.appendChild(echo)" in chart, (
        "the echo is not rendered below the chart"
    )

    _, panel = _strip_function(script, "buildUsagePanel")
    assert "buildUsageChart(byDay, win, firstDay)" in panel, (
        "the panel no longer renders the chart block"
    )


def test_the_focused_day_and_the_chart_ring_are_not_colour_only():
    """STAGE-5 section 5 and section 8.

    Two cues carry focus: the ring on the chart and a stroke on the focused
    column. Both resolve through ``--focus-ring``, so the light theme gets its
    own higher-contrast blue rather than a literal tuned for the dark canvas.
    """
    css = read("dashboard.css")
    assert ".usage-chart:focus-visible" in css, (
        "the chart has no visible focus indicator"
    )
    assert "outline: 2px solid var(--focus-ring)" in css, (
        "the chart ring does not use the theme's focus token"
    )
    assert ".usage-col.is-focused rect" in css, (
        "the focused column is not marked, so only the ring would move"
    )
    # The rule itself must resolve through the token; a literal here would pin
    # one theme's contrast into both.
    block = css.split(".usage-col.is-focused rect", 1)[1].split("}", 1)[0]
    assert "var(--focus-ring)" in block, (
        "the focused column uses a literal instead of the focus token"
    )
    assert ".usage-focus" in css, "the echo line has no style"


def test_the_home_layout_matches_the_spec_numbers():
    """STAGE-5 section 3.

    1180px page, 232px sidebar, breaks at 1024/900/640. The 232 matters: the
    conformance audit's summary said 236, but the spec's diagram and its prose
    both say 232, and the spec is the authority.
    """
    css = read("dashboard.css")
    assert "max-width: 1180px" in css, "the page grid is not 1180px"
    assert "--rail-w: 232px" in css, "the sidebar is not the spec's 232px"

    for bp in ("max-width: 1024px", "max-width: 900px", "max-width: 640px"):
        assert "@media (" + bp + ")" in css, "missing the " + bp + " break"

    # Nothing should pin the rail at an intermediate width any more: the spec
    # holds 232 down to 900, then collapses outright.
    assert "--rail-w: 228px" not in css, (
        "a 1024px rail override reintroduces a width the spec does not have"
    )


def test_region_four_stacks_below_1024_in_source_order():
    """STAGE-5 section 3.

    A media query adds no specificity, so a stacking rule declared *before* the
    base rule loses to it on source order and never applies. That was a real
    defect in this change; this contract pins the ordering.
    """
    css = read("dashboard.css")
    base = css.find(".home-row.two { grid-template-columns: 2fr 1fr; }")
    assert base != -1, "the Region 4 base rule is missing or is not the spec's 2fr / 1fr"

    stack = css.find(".home-row.two { grid-template-columns: 1fr; }")
    assert stack != -1, "Region 4 never restacks to one column"
    assert stack > base, (
        "the stacking rule precedes the base rule, so source order silently "
        "defeats it below 1024px"
    )

    # And the stack must be inside a 1024px media block, not global.
    head = css.rfind("@media (max-width: 1024px)", 0, stack)
    assert head != -1 and css.find("}", stack) != -1, "the stack is not in a media block"


def test_the_poll_interval_and_stale_threshold_are_stated():
    """STAGE-5 section 10, item 1.

    The Stale threshold is 2x the poll interval, and the interval is what
    decides how often Stale appears. The spec asks for it to be stated at
    review rather than discovered in use, so the pair is pinned here.
    """
    js = read("dashboard.js")
    assert "var POLL_MS = 15000;" in js, "the poll interval is no longer 15000ms"
    assert "var STALE_AFTER_MS = POLL_MS * 2;" in js, (
        "Stale must be derived from the interval, never set independently"
    )


def test_an_empty_ledger_reads_as_empty_not_as_a_failure():
    """STAGE-5 section 10, item 3.

    Under D-08 the ledger ships empty, so the empty state is the only state
    anyone reviews. It must say the ledger has not started, never imply a
    reading of zero, and never be confused with the unavailable or 422 states.
    """
    js = read("dashboard.js")
    _, panel = _strip_function(js, "buildUsagePanel")
    assert panel, "buildUsagePanel is missing"

    assert "The ledger begins with the first request." in panel, (
        "the empty ledger does not explain itself"
    )
    assert "No requests recorded in this window." in panel, (
        "an empty window inside a started ledger reads the same as an empty ledger"
    )
    assert "ledger not yet started" in panel, (
        "the left edge does not say the ledger has no first day"
    )
    assert "ledger first recorded " in panel, (
        "the left edge does not report the first recorded day once it exists"
    )

    # Three distinct states, three distinct messages: unavailable, rejected
    # window, empty. Collapsing any two would make emptiness look like a fault.
    assert '"Usage is unavailable."' in panel, "the unavailable state lost its copy"
    assert "not valid." in panel, "a 422 window is no longer distinguished"
    assert "payload.empty" in panel, "emptiness is inferred from absence of days"


def test_region_one_is_a_sentence_and_never_a_stat_triad():
    """STAGE-5 §3:232 and §11.

    Region 1 is "A sentence, never a triad of numerals", and §11 lists "No
    greeting hero, no slogan, no stat triad" under what the page must not
    contain — prefaced as "decisions rather than gaps". So the triad is not a
    residual design question: the sentence is the only reading of these
    numbers. A grid of large numerals beside it makes the user do the reading
    and cannot say "nothing has happened", which is the one thing Region 1
    exists to be able to say.
    """
    script = read("dashboard.js")
    _, overview = _strip_function(script, "renderOverview")
    assert overview, "renderOverview is missing"
    assert "buildStatusLine()" in overview, "Region 1 never renders, so C1 is unbuilt"
    assert "buildStats()" not in overview, (
        "the stat triad renders again; §3:232 and §11 both order it out"
    )
    assert "buildStats" not in script, (
        "the triad builder outlived its removal, so it can be re-wired silently"
    )


def test_the_status_sentence_is_one_sentence_saying_configured():
    """STAGE-5 C1: one sentence, and it never says a bare "routes".

    The configured count is a count of configured aliases. Pairing a bare
    "{n} routes" with a health colour implies every route answers, so the word
    "configured" is part of the sentence itself, not a caption elsewhere.
    """
    script = read("dashboard.js")
    _, sentence = _strip_function(script, "statusSentence")
    assert sentence, "statusSentence is missing, so C1 is unbuilt"
    assert '" configured"' in sentence, "the sentence never says the word configured"
    assert '" configured routes need attention."' in sentence, (
        "the attention sentence drops the word configured"
    )
    assert "configured routes need attention" in sentence, (
        "the attention form is no longer the configured-routes form"
    )


def test_zero_requests_states_the_absence_explicitly():
    """STAGE-5 C1 Empty and unknown.

    An empty ledger must be said in words, and the version where no route has
    runtime evidence must be distinguishable from the version where one does.
    Falling back to a count of zero would be the false zero D-08 forbids.
    """
    script = read("dashboard.js")
    _, sentence = _strip_function(script, "statusSentence")
    assert sentence, "statusSentence is missing"
    assert "No requests recorded yet." in sentence, (
        "the verified empty form lost its explicit copy"
    )
    assert "No requests recorded yet, and no route has runtime evidence." in sentence, (
        "the unverified empty form lost its no-runtime-evidence wording"
    )
    assert "avgOf(" in sentence, (
        "the empty forms are not distinguished by whether a route has evidence"
    )
    assert "Request count unknown." in sentence, (
        "an unanswered ledger would be reported as zero instead of unknown"
    )


def test_attention_routes_lead_the_sentence():
    """STAGE-5 C1: the problem leads.

    When routes need attention, the sentence opens with that fact. A request
    count first would make the reader finish the line to discover a fault.
    """
    script = read("dashboard.js")
    _, sentence = _strip_function(script, "statusSentence")
    assert sentence, "statusSentence is missing"
    attention_at = sentence.find("counts.attention")
    requests_at = sentence.find("statusRequests()")
    assert attention_at != -1, "the sentence never consults the attention count"
    assert requests_at != -1, "the sentence never consults the request window"
    assert attention_at < requests_at, (
        "the request count is computed before the attention check, so a fault "
        "does not lead the sentence"
    )
    assert " of " in sentence and "configured routes need attention." in sentence, (
        "the attention sentence lost its {n} of {configured} shape"
    )


def test_stale_wraps_the_previous_sentence_instead_of_replacing_it():
    """STAGE-5 C1 Stale: `Last known — {previous sentence}, as of {time}.`

    Replacing the sentence with a bare "stale" destroys the last good reading;
    the wrapper must carry it. The as-of time is part of the same sentence.
    """
    script = read("dashboard.js")
    _, line = _strip_function(script, "buildStatusLine")
    assert line, "buildStatusLine is missing"
    assert '"Last known — " + statusSentence()' in line, (
        "stale replaces the sentence instead of wrapping the previous one"
    )
    assert '", as of "' in line, "the stale sentence drops its as-of time"
    assert "shortTime(" in line, "the stale sentence has no rendered time"
    assert ".replace(/\\.$/, \"\")" in line, (
        "the wrapper appends a second full stop after the wrapped sentence"
    )


def test_status_line_pairs_its_sentence_with_its_own_as_of():
    """STAGE-5 C1 + C8: the sentence and the AsOf cannot disagree.

    Both are derived from the same health snapshot and the same failed flag. A
    sentence computed from one basis and an as-of from another could report a
    fresh time beside a stale reading.
    """
    script = read("dashboard.js")
    _, line = _strip_function(script, "buildStatusLine")
    assert line, "buildStatusLine is missing"
    assert "state.snap.health" in line, "the sentence ignores the health snapshot"
    assert "!!state.failed.health" in line, (
        "the sentence ignores the poll-failure flag, so it cannot know it is stale"
    )
    assert "freshnessAt(snap, failed)" in line, (
        "the sentence and the as-of do not share one freshness basis"
    )
    assert '"Last updated "' in line, "the stale as-of lost the C8 Last updated wording"
    assert '"As of " + DASH' in line, "an unfetched as-of would claim a time it never saw"
    assert "t.dateTime = snap.asOf" in line, "the as-of time is not machine-readable"
    assert 'el("span", "as-of")' in line, "the sentence is not paired with an AsOf element"
    assert 'el("p", "statusline-sentence"' in line, (
        "the region is not one sentence element"
    )


def test_the_verdict_survives_while_the_ordered_out_triad_does_not():
    """STAGE-5 Region 1, after the §3:232 / §11 ruling.

    This pins both halves of one distinction, because dropping either would
    read as the same removal. §11 forbids "no greeting hero, no slogan, no stat
    triad"; it says nothing about the verdict bar, which reports this cycle's
    reachability rather than a row of numerals. So the verdict stays and the
    triad goes — and the triad's stylesheet block goes with it, or a later
    re-wire would render an unstyled grid that no test would notice.
    """
    script = read("dashboard.js")
    _, verdict = _strip_function(script, "buildVerdict")
    _, overview = _strip_function(script, "renderOverview")
    assert verdict, "buildVerdict was deleted; §11 does not order the verdict removed"
    assert "stageEl.appendChild(buildVerdict())" in script, (
        "the verdict no longer renders; only the triad was ordered out"
    )
    assert "buildStats" not in script, (
        "the stat triad survives; §3:232 and §11 both order it out"
    )
    assert "stat-grid" not in read("dashboard.css"), (
        "the triad's stylesheet block outlived the triad, so a re-wire would be silent"
    )
    assert "buildStatusLine()" in overview, "Region 1 is not rendered"


def test_region_one_unreachable_is_one_bare_sentence():
    """STAGE-5 §7: under unreachable, Region 1 is `The gateway is not
    responding.` and nothing more.

    The panel body's copy ("This panel is unknown, not zero") and its Retry
    control belong to panels. Repeated in Region 1 they make the region talk
    about a panel that does not exist there, and offer the same control once
    per panel plus once more above them all.
    """
    script = read("dashboard.js")
    _, line = _strip_function(script, "buildStatusLine")
    assert line, "buildStatusLine is missing"
    assert '"The gateway is not responding."' in line, (
        "Region 1 lost its unreachable sentence"
    )
    assert "buildUnreachable()" not in line, (
        "Region 1 still renders the panel body, so the unreachable copy and "
        "Retry are duplicated above the panels"
    )


def test_home_follows_the_spec_region_order():
    """STAGE-5 §3: Regions 1-4 top to bottom, with the map directly above the
    request list, and no unnamed panel interrupting them.

    Order is asserted on renderOverview's call sequence: every panel returns
    the same `section.panel`, so class names cannot tell them apart. §3 names
    four regions and does not place the deploy cards, top routes, errors,
    tokens or the pipeline, so those must sit after Region 4 rather than
    between regions. The stat triad is a stricter case than any of those:
    §3:232 and §11 order it out of the page entirely, so it may not appear
    below Region 4 either.
    """
    script = read("dashboard.js")
    _, overview = _strip_function(script, "renderOverview")
    assert overview, "renderOverview is missing"

    def at(name):
        i = overview.find(name + "()")
        assert i != -1, "renderOverview no longer renders " + name
        return i

    region1 = at("buildStatusLine")
    region2 = at("buildTopologyPanel")
    region3 = at("buildRecentRequests")
    region4 = at("buildUsagePanel")

    assert region1 < region2, "Region 1 does not precede Region 2"
    assert region2 < region3, "the map does not precede the request list"
    assert region3 < region4, "the request list does not precede Region 4"

    between = overview[region2:region3]
    assert between.count("appendChild(") == 1, (
        "a panel is inserted between the map and the request list"
    )

    assert at("buildQuickStart") > region4, "quick start precedes the daily strip"

    for name in (
        "buildDeployCards",
        "buildTopRoutesPanel",
        "buildErrorsPanel",
        "buildTokensPanel",
    ):
        assert at(name) > region4, name + " interrupts the spec's four regions"

    assert "buildStats()" not in overview, (
        "the stat triad renders again; §3:232 and §11 order it out entirely, "
        "not merely below Region 4"
    )


# ---------------------------------------------------------------------------
# STAGE-5 §8. The seven checks that closed on this pass, each asserting the
# mechanism rather than the intention. A selector that names a colour, a label
# that would render empty, or a media query no declaration answers would all
# satisfy a weaker test and still fail the operator.
# ---------------------------------------------------------------------------


def test_a_a2_every_focus_ring_uses_the_focus_token_not_a_state_colour():
    """A-A2: one focus treatment, in both themes, using `--focus-ring`.

    `.btn`, the map nodes, the hub and the spine rows each drew their ring in
    `--lime`. Lime is the *healthy* state colour on this page, so a focused
    node and a healthy node were the same signal: the ring said "this route is
    up" when it meant "the keyboard is here". Every focus ring now takes the
    focus token, so it cannot drift to a hue that fails 3:1 against the
    surface it sits on.
    """
    css = read("dashboard.css")
    rings = [
        line for line in css.splitlines()
        if "focus-visible" in line and ("outline" in line or "stroke" in line)
    ]
    assert rings, "no focus-visible rule draws a visible ring"
    for rule in rings:
        assert "--focus-ring" in rule, f"a focus ring names no focus token: {rule!r}"
        assert "--lime" not in rule, f"a focus ring still uses the healthy colour: {rule!r}"

    # The floor for every element no component overrides.
    assert "outline: 2px solid var(--focus-ring)" in css
    assert "outline-offset: 2px" in css


def test_a_a1_escape_clears_the_selection_the_hover_and_the_filter():
    """A-A1: `Esc` returns from map selection, and it clears all three.

    A selection only a mouse can dismiss is a keyboard trap in everything but
    name. Clearing the selection while leaving the filter set would leave the
    map showing a filtered subset that `Esc` appears to have dismissed.
    """
    script = read("dashboard.js")
    assert 'e.key !== "Escape"' in script, "there is no Esc handler"
    after = script.split('e.key !== "Escape"', 1)[1][:400]
    for cleared in ('state.sel = ""', 'state.hover = ""', 'state.filter = ""'):
        assert cleared in after, f"Esc no longer clears {cleared}"
    assert "renderStage()" in after, (
        "Esc does not re-render, so the map keeps the state it was told to drop"
    )


def test_a_a3_a_map_node_is_named_by_route_state_and_one_metric():
    """A-A3: the node name is route + state + one metric.

    "SABIROUTE" alone is not a name a screen reader can act on, and a state
    without a number leaves the operator unable to rank two routes in the same
    state. An unmeasured route must also say so, rather than round to a metric
    it does not have.
    """
    script = read("dashboard.js")
    _, body = _strip_function(script, "topoAriaLabel")
    assert body, "topoAriaLabel is missing, so the map's nodes are unnamed"
    assert "stateWord(cls)" in body, "the name does not state the route's state"
    assert "milliseconds average" in body, "the name carries no latency metric"
    assert "no latency sample" in body, (
        "an unmeasured route is named as though it had a sample"
    )


def test_a_a4_four_states_read_as_four_shapes_and_the_hatch_carries_unfinished():
    """A-A4: every state survives a full-greyscale screenshot.

    Colour is the second channel, never the only one. The four map marks are
    four different drawn shapes; `unfinished` is a 45-degree hatch; STALE is
    the word, not a hue.
    """
    css = read("dashboard.css")
    for shape in (".mk-fill", ".mk-hollow", ".mk-arc", ".mk-bar"):
        assert shape in css, f"{shape} is one state's shape channel and is missing"

    script = read("dashboard.js")
    for kind in ('swatch("up"', 'swatch("held"', 'swatch("down"', 'swatch("unknown"'):
        assert kind in script, f"the legend does not show {kind}; the shape has no key"
    assert 'id: "usage-hatch"' in script and "rotate(45)" in script, (
        "unfinished is colour-only again; its 45-degree hatch is gone"
    )
    assert 'el("span", "stale-badge", "STALE")' in script, (
        "STALE stopped being DOM text"
    )


def test_a_a6_a_stale_panel_says_so_in_its_accessible_description():
    """A-A6: reading a stale panel tells you it is stale.

    `data-freshness` is invisible to assistive tech, so on its own it made the
    staleness a fact only the stylesheet knew. The panel is now named by its
    own title and, while stale, described by a sentence — not by the badge
    word alone, and never by a second visible claim.
    """
    script = read("dashboard.js")
    _, body = _strip_function(script, "freshHead")
    assert body, "freshHead is missing"
    assert "data-freshness" in body, "the panel stopped publishing its freshness"
    assert "labelPanel(panel, head, name)" in body, (
        "freshHead no longer names the panel it is describing"
    )
    _, labeller = _strip_function(script, "labelPanel")
    assert labeller, "labelPanel is missing"
    assert "aria-labelledby" in labeller, (
        "the panel has no accessible name for a description to attach to"
    )
    assert "panelSeq" in labeller, (
        "the panel id is derived from the data source alone, so the three panels "
        "reading 'health' emit the same id and aria-labelledby resolves to the "
        "wrong title"
    )
    assert 'labelPanel(panel, head, "quickstart")' in script, (
        "Quick start reads no source, so it never passes through freshHead and "
        "is the one panel a screen reader cannot name"
    )
    assert "aria-describedby" in body, (
        "a stale panel carries no accessible description"
    )
    assert "STALE_DESCRIPTION" in body, (
        "the description is not the stale sentence"
    )
    assert "visually-hidden" in body, (
        "the stale sentence is visible, so it duplicates the badge on screen"
    )
    assert '"stale"' in body, "the description is applied unconditionally"
    assert "last reading it received" in script, (
        "the stale sentence lost the words that make it a sentence"
    )


def test_a_a8_reduced_motion_removes_the_motion_rather_than_slowing_it():
    """A-A8: under `prefers-reduced-motion: reduce`, nothing animates.

    The universal 1ms cap is what makes the guarantee hold for an animation
    nobody remembered to list; the per-layer rules are what stop a pulse from
    being drawn at all. SMIL ignores CSS, so the script layers have to refuse
    to build rather than rely on a hidden element.
    """
    css = read("dashboard.css")
    parts = css.split("@media (prefers-reduced-motion: reduce)")
    assert len(parts) >= 4, (
        "the reduced-motion blocks are the only source of this guarantee; "
        f"found {len(parts) - 1} of them"
    )
    joined = "".join(parts[1:])
    assert "animation-duration: 1ms !important" in joined, (
        "no universal cap, so one unlisted animation could outrun these blocks"
    )
    assert "transition-duration: 1ms !important" in joined
    assert ".pulse { display: none; }" in joined, (
        "the pulse layer is slowed instead of removed, so it can strand mid-cycle"
    )
    assert ".pkt { display: none; }" in joined, (
        "the packet layer is slowed instead of removed"
    )

    script = read("dashboard.js")
    assert script.count("prefers-reduced-motion") >= 2, (
        "SMIL ignores CSS, so each SMIL layer must also refuse to build under "
        "reduce instead of being hidden after it starts"
    )


def test_a_a13_left_edge_unknown_and_token_coverage_are_stated_in_words():
    """A-A13: honesty is accessibility.

    The left edge of the window, an unmeasured route and the reach of the
    token figures are all claims about what the console does not know. Each is
    said in text, so it is available to a reader who cannot see the position
    of a bar or hover a tooltip.
    """
    script = read("dashboard.js")
    assert "not zero" in script, "an unreachable panel is no longer distinguished from zero"
    assert "The ledger begins with the first request." in script, (
        "the empty ledger stopped saying where it begins"
    )
    assert "tokens unknown" in script, (
        "token coverage is carried by the chart alone, not by words"
    )


def test_c13_theme_toggle_is_three_way_and_resolves_before_first_paint():
    """STAGE-5 §2 C13: System / Light / Dark, client-side only.

    Three things have to hold at once. The choice is persisted and read back;
    it is resolved before the first paint, so the page never renders the wrong
    theme and then corrects on every load; and every storage call is guarded,
    because a private window throws on access and that is the normal case, not
    an edge case.
    """
    html = read("index.html")
    boot = read("theme-boot.js")
    boot_at = html.find("theme-boot.js")
    css_at = html.find("dashboard.css")
    assert boot_at != -1, "the stored theme choice is never read"
    assert css_at != -1, "index.html no longer links the stylesheet"
    assert boot_at < css_at, (
        "the theme script runs at or after the stylesheet, so the page paints "
        "the wrong theme first and corrects on every load"
    )
    boot_tag = re.search(r'<script\b[^>]*theme-boot\.js[^>]*>', html[:css_at])
    assert boot_tag, (
        "the bootstrap must be a synchronous same-origin script in the head "
        "before the stylesheet: a deferred module reintroduces the flash, and "
        "an inline script is blocked by the strict Phase 17 CSP"
    )
    assert "defer" not in boot_tag.group(0) and "async" not in boot_tag.group(0), (
        "an async/defer bootstrap runs after the stylesheet and reintroduces "
        "the flash"
    )
    assert "try { stored = localStorage.getItem" in boot, (
        "the storage read is unguarded, so a private window would throw"
    )
    assert 'setAttribute("data-theme"' in boot

    script = read("dashboard.js")
    assert 'THEME_KEY = "sabiroute.theme"' in script, (
        "the toggle writes a key the bootstrap does not read, so the control "
        "would appear to work and be forgotten on reload"
    )
    assert "function buildThemeToggle" in script, "C13 is unbuilt"
    assert "buildThemeToggle()" in script, "C13 is built but never rendered"
    assert 'input.type = "radio"' in script, (
        "the three-way control is not a radio group, so which of the three is "
        "selected is left to a label that changes underfoot"
    )
    for choice in ('{ id: "system"', '{ id: "light"', '{ id: "dark"'):
        assert choice in script, f"the control is not three-way: {choice} missing"
    assert "try { window.localStorage.setItem(THEME_KEY" in script, (
        "the storage write is unguarded"
    )

    css = read("dashboard.css")
    assert ':root[data-theme="light"]' in css, (
        "the light palette is not scoped to the choice, so Light-only would "
        "have no effect"
    )
    assert "prefers-color-scheme" not in css, (
        "the stylesheet still guesses the scheme, so System and an explicit "
        "choice are two sources of truth for the same token"
    )


def test_dashboard_shell_has_no_inline_script():
    """The strict Phase 17 CSP is ``script-src 'self'`` with no nonce or hash.

    Every script the dashboard shell loads must therefore be a same-origin
    external file: an inline block is blocked at runtime and leaves a console
    CSP violation on every load.
    """
    html = read("index.html")
    tags = re.findall(r"<script\b[^>]*>", html)
    assert tags, "the shell loads no script at all"
    for tag in tags:
        src = re.search(r'\bsrc="([^"]+)"', tag)
        assert src, f"inline script remains in the dashboard shell: {tag}"
        assert not re.match(r"^(?:[a-z][a-z0-9+.-]*:)?//", src.group(1), re.I), (
            f"the dashboard loads a script from another origin: {src.group(1)}"
        )
    node = shutil.which("node")
    if node is not None:
        result = subprocess.run(
            [node, "--check", str(DASHBOARD_DIR / "theme-boot.js")],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr

def test_the_recent_requests_footer_states_the_bound_that_is_actually_hiding_rows():
    """STAGE-5 §10 truncation contract: a bounded table says so.

    Two bounds bite here, and the footer has to name whichever one hid a row:
    the server page this page requested (echoed back as `limit`) and the six
    rows the panel draws. Watching only the server bound left the footer silent
    while it hid four rows it had already fetched — the same false claim one
    level down.
    """
    script = read("dashboard.js")
    _, body = _strip_function(script, "buildRecentRequests")
    assert body, "buildRecentRequests is missing"
    assert "req-foot" in body, "the bounded table carries no footer"
    assert "rows.length >= pageSize" in body, (
        "the footer stopped watching the server page bound"
    )
    assert "rows.length > limit" in body, (
        "the footer does not fire when the display cap hides fetched rows, so "
        "it is silent while showing 6 of 10"
    )
    assert "Older requests are not retained in memory." in body, (
        "the server-bound footer lost the reason the older rows are missing"
    )

    css = read("dashboard.css")
    assert "grid-template-columns: 2fr 1fr" in css, (
        "Region 4 is not the spec's 2fr / 1fr split"
    )

    assert 'recent: "/admin/requests/recent?limit=10"' in script, (
        "Region 3 does not request the 10 rows §3 specifies"
    )


def test_pl7_t5_01_poll_failure_renders_stale_not_fabricated():
    """PL7-T5-01: a failed poll flips the live indicator to stale and says so."""
    js = read("dashboard.js")
    assert '"Poll failing"' in js
    assert "is-stale" in js


def test_pl7_t5_01_failure_count_unknown_never_zero():
    """PL7-T5-01: when the errors endpoint never answered, count is unknown."""
    js = read("dashboard.js")
    assert '"failure count unknown"' in js


def test_pl7_t5_01_responsive_viewport_and_breakpoints():
    """PL7-T5-01: viewport meta plus width breakpoints for small screens."""
    html = read("index.html")
    assert 'name="viewport"' in html
    assert "width=device-width" in html
    css = read("dashboard.css")
    assert "@media (max-width:" in css


def test_pl7_t5_01_loading_state_is_explicit_not_blank():
    """PL7-T5-01: pending panels announce loading instead of rendering blank."""
    js = read("dashboard.js")
    assert "Loading this route" in js


# ---------- TBR-19 Wave 1 WP-05: mobile slide-over nav ----------


def test_tbr19_wp05_index_has_rail_toggle_and_scrim():
    """The toggle and scrim are static elements in the shell, outside #rail so
    renderRail()'s clear() never removes them or resets their state."""
    html = read("index.html")
    toggle = re.search(
        r'<button\b[^>]*\bid="rail-toggle"[^>]*>', html
    )
    assert toggle, "index.html has no #rail-toggle button"
    tag = toggle.group(0)
    assert 'type="button"' in tag, "the toggle must be type=button"
    assert 'aria-controls="rail"' in tag, "the toggle must name the rail it controls"
    assert 'aria-expanded="false"' in tag, "the toggle must start collapsed"
    assert "Navigation menu" in html, "the toggle has no accessible name"
    scrim = re.search(r'<div\b[^>]*\bid="rail-scrim"[^>]*>', html)
    assert scrim, "index.html has no #rail-scrim element"
    scrim_tag = scrim.group(0)
    assert 'aria-hidden="true"' in scrim_tag
    assert re.search(r"\bhidden\b", scrim_tag), "the scrim must start hidden"
    rail_at = html.index('<aside class="rail" id="rail"')
    assert toggle.start() < rail_at, "the toggle must live outside #rail"
    assert scrim.start() < rail_at, "the scrim must live outside #rail"


def test_tbr19_wp05_css_hides_toggle_above_900_and_makes_rail_off_canvas():
    """Desktop is unchanged; <=900px the rail is an off-canvas slide-over whose
    closed state is visibility:hidden so links leave the tab order."""
    css = read("dashboard.css")
    assert re.search(r"\.rail-toggle\s*\{\s*display:\s*none;\s*\}", css), (
        "the toggle is not hidden above 900px"
    )
    assert re.search(r"\.rail-scrim\s*\{\s*display:\s*none;\s*\}", css), (
        "the scrim is not hidden above 900px"
    )
    i900 = css.index("@media (max-width: 900px)")
    i640 = css.index("@media (max-width: 640px)", i900)
    block = css[i900:i640]
    rail = re.search(r"\.rail\s*\{([^}]*)\}", block)
    assert rail, "no .rail rule inside the <=900px block"
    body = rail.group(1)
    for needle in (
        "position: fixed;",
        "width: 280px;",
        "max-width: 85vw;",
        "transform: translateX(-100%);",
        "visibility: hidden;",
        "height: 100vh;",
        "overflow-y: auto;",
    ):
        assert needle in body, f".rail at <=900px is missing {needle}"
    open_rule = re.search(r"\.rail\.is-open\s*\{([^}]*)\}", block)
    assert open_rule, "no .rail.is-open rule"
    assert "transform: translateX(0);" in open_rule.group(1)
    assert "visibility: visible;" in open_rule.group(1)
    assert ".rail-foot { display: grid; }" in block, (
        "the rail foot stays hidden inside the slide-over"
    )
    assert ".rail-foot { display: none; }" not in block
    toggle = re.search(r"\.rail-toggle\s*\{([^}]*)\}", block)
    assert toggle and "display: inline-flex;" in toggle.group(1), (
        "the toggle is not shown at <=900px"
    )
    assert "min-height: 44px;" in toggle.group(1), "toggle target below 44px"
    scrim = re.search(r"\.rail-scrim\s*\{([^}]*)\}", block)
    assert scrim and "position: fixed;" in scrim.group(1)
    assert ".rail-scrim[hidden] { display: none; }" in block
    # Tokens only: no palette literal inside the new rules.
    for rule in (body, open_rule.group(1), toggle.group(1), scrim.group(1)):
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b", rule), (
            "a palette literal crept into the mobile nav rules"
        )


def test_tbr19_wp05_init_mobile_nav_called_once_from_boot_and_binds_actions():
    """One initMobileNav() from boot(); it owns open/close, aria-expanded,
    Escape, the media query, link-select, the scrim and the focus trap."""
    js = read("dashboard.js")
    _, boot_body = _strip_function(js, "boot")
    assert boot_body, "boot() is missing"
    assert boot_body.count("initMobileNav();") == 1, (
        "initMobileNav() must be called exactly once from boot()"
    )
    _, rail_body = _strip_function(js, "renderRail")
    assert "initMobileNav(" not in rail_body, (
        "initMobileNav() must not run from the 15 s rail rebuild"
    )
    _, fn = _strip_function(js, "initMobileNav")
    assert fn, "initMobileNav() is missing"
    for needle in (
        'getElementById("rail-toggle")',
        'getElementById("rail-scrim")',
        'aria-expanded',
        '"Escape"',
        "matchMedia(",
        'classList.add("is-open")',
        'classList.remove("is-open")',
        "scrim.hidden",
        "tabindex",
        "focus()",
    ):
        assert needle in fn, f"initMobileNav() is missing {needle}"
    assert "aria-modal" not in fn
    assert 'role="dialog"' not in fn
    assert "localStorage" not in fn, "no new browser storage in the mobile nav"
    assert "sessionStorage" not in fn
    assert "fetch(" not in fn and "getJSON(" not in fn


# ---------- TBR-19 Wave 1 WP-06 part A: honest Spend label + CSV ----------


def test_tbr19_wp06a_costs_caption_is_row_count_and_built_from_payload():
    """The caption names the server's window basis and says it is a row-count
    window, not a time range; the numbers come from the payload, never a
    literal; a missing basis is reported as missing."""
    js = read("dashboard.js")
    _, body = _strip_function(js, "buildCostsPanel")
    assert body, "buildCostsPanel() is missing"
    assert "row-count window, not a time range" in body
    assert "Window basis not reported by the server." in body
    assert "window.basis" in body and "window.rows_read" in body
    assert "500" not in body, "the caption hard-codes the server's window size"
    assert "payload.by_deployment" in body, (
        "the costs rows must be the server's by_deployment buckets, not "
        "itemsOf() over window/totals/definitions"
    )
    assert "itemsOf(payload)" not in body
    # The Price table panel is config-derived and gains no window label.
    _, pricing = _strip_function(js, "buildPricingPanel")
    assert "row-count" not in pricing and "window.basis" not in pricing


def test_tbr19_wp06a_costs_and_pricing_export_only_after_empty_returns():
    """Export is created past the empty/unreachable return in both panels,
    the same rule A8 uses, so no file is written from nothing."""
    js = read("dashboard.js")
    for name, call in (
        ("buildCostsPanel", "exportCostsCSV(rows)"),
        ("buildPricingPanel", "exportPricingCSV(rows)"),
    ):
        _, body = _strip_function(js, name)
        assert body, f"{name}() is missing"
        empty_at = body.index("if (!rows.length)")
        export_at = body.index(call)
        assert export_at > empty_at, (
            f"{name} creates its export trigger before the empty return"
        )
        assert '"Export CSV"' in body


def test_tbr19_wp06a_usage_csv_columns_and_filename_unchanged():
    js = read("dashboard.js")
    _, body = _strip_function(js, "exportUsageCSV")
    assert body, "exportUsageCSV() is missing"
    cols = [
        "day", "requests", "succeeded", "failed", "unfinished",
        "total_tokens", "estimated_tokens", "reported_tokens",
        "requests_with_token_usage",
    ]
    positions = [body.index('"' + c + '"') for c in cols]
    assert positions == sorted(positions), "the nine A8 columns changed order"
    assert '"sabiroute-usage-"' in body

# ---------- TBR-19 Wave 3 WP-02/WP-10: navigation regroup + visual consistency ----------

def _w3_var_block(js: str, name: str, closer: str) -> str:
    start = js.find("var " + name + " = ")
    assert start != -1, f"{name} is missing"
    eq = js.find("=", start)
    rest = js[eq + 1:].lstrip()
    opener, closer = ("[", "]") if rest.startswith("[") else ("{", "}")
    begin = js.find(opener, eq)
    depth = 0
    for i in range(begin, len(js)):
        if js[i] == opener:
            depth += 1
        elif js[i] == closer:
            depth -= 1
            if depth == 0:
                return js[start:i + 1] + ";"
    raise AssertionError(f"{name} is not closed")


def _w3_block(css: str, selector: str) -> str:
    start = css.index(selector)
    brace = css.index("{", start)
    depth = 0
    for i in range(brace, len(css)):
        if css[i] == "{":
            depth += 1
        elif css[i] == "}":
            depth -= 1
            if depth == 0:
                return css[brace:i]
    raise AssertionError(selector)


def _w3_tok(block: str, name: str) -> str:
    m = re.search(r"--" + re.escape(name) + r"\s*:\s*(#[0-9A-Fa-f]{6})\s*;", block)
    assert m, f"--{name} is not a hex literal"
    return m.group(1)


def _w3_contrast(fg: str, bg: str) -> float:
    def lum(lit: str) -> float:
        h = lit.lstrip("#")
        chans = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
        lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in chans]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    a, b = lum(fg), lum(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def test_tbr19_wave3_rail_regroups_into_seven_groups_and_seventeen_destinations():
    js = read("dashboard.js")
    groups = _w3_var_block(js, "GROUPS", "]")
    labels = re.findall(r'label:\s*"([^"]+)"', groups)
    assert labels == [
        "Overview", "Traffic", "Routes", "Usage", "Access", "Configuration", "Developer",
    ]
    views = _w3_var_block(js, "VIEWS", "]")
    rows = re.findall(
        r'\{\s*id:\s*"([^"]+)",\s*group:\s*"([^"]+)",\s*title:\s*"([^"]+)",\s*sub:\s*"[^"]*",\s*icon:\s*"[^"]+"\s*\}',
        views,
    )
    assert len(rows) == 17, "VIEWS must hold 17 destinations after the regroup"
    ids = [r[0] for r in rows]
    for folded in ("routing", "radar", "providers", "cooldowns", "chains", "tools"):
        assert folded not in ids, f"{folded} is still a rail destination"
    by_id = {r[0]: r for r in rows}
    assert by_id["traces"][2] == "Requests"
    assert by_id["routes"][1] == "Routes"
    assert by_id["models"][1] == "Routes"
    assert by_id["playground"][1] == "Configuration", "playground stays a visible rail off-state"
    assert by_id["seats"][1] == "Configuration" and by_id["plugins"][1] == "Configuration"
    # the rail is drawn from GROUPS in order; no hard-coded group list survives
    rail = _strip_function(js, "renderRail")[1]
    assert '"Console", "Observe", "Tier A"' not in rail
    assert "for (var g = 0; g < GROUPS.length; g++)" in rail
    assert "gatedViewOff(v.id)" in rail
    assert 'state.railCollapsed[grp.id] === true' in rail
    assert '"aria-expanded"' in rail and '"aria-controls", lid' in rail
    assert '"role", "group"' in rail and '"aria-labelledby", gid' in rail
    assert "localStorage" not in rail and "sessionStorage" not in rail


def test_tbr19_wave3_routes_workspace_contract():
    js = read("dashboard.js")
    tabs = re.findall(
        r'\{\s*id:\s*"([^"]+)",\s*label:\s*"([^"]+)"\s*\}',
        _w3_var_block(js, "ROUTES_TABS", "]"),
    )
    assert [t[0] for t in tabs] == [
        "deployments", "radar", "providers", "cooldowns", "chains", "capabilities",
    ]
    assert dict(tabs)["capabilities"] == "Capabilities"
    assert dict(tabs)["providers"] == "By provider"
    ws = _strip_function(js, "renderRoutesWorkspace")[1]
    assert ws, "renderRoutesWorkspace() is missing"
    assert 'setAttribute("aria-label", "Routes sections")' in ws
    assert '"aria-orientation", "horizontal"' in ws
    assert 'setAttribute("role", "tab")' in ws
    assert '"aria-selected"' in ws and '"aria-controls", "routes-panel"' in ws
    assert '"tabpanel"' in ws and '"routes-labelledby"' not in ws
    assert 'host.setAttribute("aria-labelledby", "routes-tab-" + active)' in ws
    assert 'tab.setAttribute("tabindex", isSel ? "0" : "-1")' in ws
    assert 'ArrowRight' in ws and 'ArrowLeft' in ws and '"Home"' in ws and '"End"' in ws
    # no mobile <select> fallback, no storage, no fetch
    for bad in ('"select"', "localStorage", "sessionStorage", "fetch(", "getJSON("):
        assert bad not in ws, bad
    stage = _strip_function(js, "renderStage")[1]
    assert stage.count("renderRoutesWorkspace()") == 1
    for folded in ("routing", "chains", "cooldowns", "radar", "providers", "tools"):
        assert f'state.view === "{folded}"' not in stage, folded
    route_from_hash = _strip_function(js, "routeFromHash")[1]
    assert 'if (path === "routes")' in route_from_hash
    assert "ROUTE_ALIASES" in route_from_hash
    assert "replaceState" not in route_from_hash and "pushState" not in route_from_hash
    assert "function parseHashQuery(query)" in js
    assert "function validRoutesTab(id)" in js
    for marker in (
        "gatedViewOff(id)",
        'routing: "deployments"',
        'tools: "capabilities"',
    ):
        assert marker in js, marker


def test_tbr19_wave3_models_link_retarget_and_no_focus_highlight():
    js = read("dashboard.js")
    assert 'a.href = "#routes?tab=deployments"' in js
    models = _strip_function(js, "buildModelsPanel")[1]
    assert 'setAttribute("data-deployment"' in models
    assert '"#routing"' not in models
    assert "focus=" not in js, "focus=<deployment> is deferred out of Wave 3"


def test_tbr19_wave3_text3_token_lift_meets_contrast_on_five_surfaces():
    css = read("dashboard.css")
    dark = _w3_block(css, ":root {")
    light = _w3_block(css, ':root[data-theme="light"] {')
    assert _w3_tok(dark, "text-3") == "#8E8E86"
    assert _w3_tok(light, "text-3") == "#66665F"
    surfaces = ("panel", "panel-2", "panel-3", "canvas-2", "canvas")
    for surface in surfaces:
        dk = _w3_contrast(_w3_tok(dark, "text-3"), _w3_tok(dark, surface))
        lt = _w3_contrast(_w3_tok(light, "text-3"), _w3_tok(light, surface))
        assert dk >= 5.0, f"dark --text-3 on --{surface}: {dk:.2f}:1 < 5.0"
        assert lt >= 4.5, f"light --text-3 on --{surface}: {lt:.2f}:1 < 4.5"
        assert dk > _w3_contrast("#82827A", _w3_tok(dark, surface))
        assert lt > _w3_contrast("#6E6E66", _w3_tok(light, surface))
    # token-only: the lift touches exactly the two --text-3 literals, no new font
    assert "@font-face" not in css and "fonts.googleapis" not in css
    assert css.count("--text-3: #8E8E86;") == 1
    assert css.count("--text-3: #66665F;") == 1


def test_tbr19_wave3_sticky_header_pinned_and_row_ring_only_for_focusable_rows():
    css = read("dashboard.css")
    head = _w3_block(css, "table.data thead th {")
    assert re.search(r"position:\s*sticky\s*;", head)
    assert re.search(r"top:\s*0\s*;", head)
    assert re.search(r"background:\s*var\(--canvas-2\)\s*;", head)
    ring = re.search(r"table\.data tbody tr:focus-visible\s*\{([^}]*)\}", css)
    assert ring, "table.data tbody tr:focus-visible ring missing"
    assert "outline: 2px solid var(--focus-ring)" in ring.group(1)
    assert css.count("table.data tbody tr:focus-visible") == 1
    js = read("dashboard.js")
    assert "aria-sort" not in js and "aria-sort" not in css
    # the ring is CSS-only: no new tabindex is minted on inert rows
    traces = _strip_function(js, "buildTracesPanel")[1]
    assert '"tabindex": "0"' in traces
    assert "table.data tbody tr" in css


def test_tbr19_wave3_datatable_shared_by_pricing_costs_traces_keys():
    js = read("dashboard.js")
    body = _strip_function(js, "dataTable")[1]
    assert body, "dataTable() is missing"
    markers = ('"table-wrap"', '"table", "data"', '"thead"', '"tbody"', "DASH", 'el("td"',
               "appendChild")
    for marker in markers:
        assert marker in body, marker
    assert "innerHTML" not in body and "fetch(" not in body and "getJSON(" not in body
    for name in ("buildPricingPanel", "buildCostsPanel", "buildTracesPanel", "buildKeysPanel"):
        fn = _strip_function(js, name)[1]
        assert fn, f"{name} is missing"
        assert "dataTable(" in fn, f"{name} does not call dataTable()"
        assert 'el("table", "data"' not in fn
    # the helpers the browser-only probes depend on still exist
    helpers = (
        "routeFromHash", "renderStage", "renderRail", "countFor", "gatedViewOff",
        "renderRoutes", "renderProviders", "renderRadar", "renderCooldowns",
        "renderChains", "renderTools",
    )
    for name in helpers:
        assert _strip_function(js, name)[1], f"{name}() disappeared"

