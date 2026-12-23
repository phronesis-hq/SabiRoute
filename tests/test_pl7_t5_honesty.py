"""PL7-T5-01 — dashboard honesty contract, pinned as JS/CSS source facts.

The honesty contract is browser behaviour: a cold-start (unobserved) route
must render ``unknown``, never a false ``up``; a failed read must surface as
unknown/failed, never as a stale healthy value; a not-yet-loaded panel must
be distinguishable from a loaded-empty one; and the responsive layout rules
must exist. ``web/dashboard/dashboard.js`` already implements all of this —
these tests pin the code facts so a future edit cannot silently regress to
default-to-healthy.

No browser runs in this sandbox (Chrome SIGABRTs at launch; see
``tests/test_console_v41_acceptance_a15.py``, whose style this file matches),
so each test asserts the specific source fact the behaviour depends on and
fails loudly when it is removed. These are source-fact guards, not
browser-executed tests — the same honest limit A15 documents.

Overlap with ``test_phase15_dashboard_static.py`` is deliberate only where
PL7-T5-01 names a fact that file does not (cold-start guard *order* and
fallthrough, ``mapCounts`` null counts, the unreachable panel, drawer
loading copy, responsive breakpoints); the one-predicate / never-reads-
``available`` pin there is not re-asserted here.

Break-and-restore proof (performed during authoring, see the hand-off):
each guarded fact below was temporarily broken in ``dashboard.js``, the
corresponding test confirmed red, and the fact was restored byte-identical.
"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
JS = REPO_ROOT / "web" / "dashboard" / "dashboard.js"
CSS = REPO_ROOT / "web" / "dashboard" / "dashboard.css"

UNKNOWN_RETURN = '{ label: "unknown", tone: "unknown" }'


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _state_of_body(src: str) -> str:
    """The full ``stateOf`` function (the single health predicate)."""
    start = src.index("function stateOf(rec)")
    end = src.index("var state = {", start)
    return src[start:end]


def test_pl7_t5_01_cold_start_unobserved_renders_unknown_never_up() -> None:
    """Unobserved (cold start) has no measurement behind it: it must read
    unknown, and ``healthy === true`` is the only boolean path to ``up``."""
    body = _state_of_body(_read(JS))
    guard = "if (observed === false || healthy === null) { return " + UNKNOWN_RETURN
    assert guard in body, "cold-start guard missing from stateOf"
    assert body.index(guard) < body.index("if (healthy === true)") < body.index(
        'label: "up"'
    ), "the unknown guard must precede the only boolean -> up branch"
    # The fallthrough is unknown too: no default-to-healthy exit exists.
    # (The last return inside the raw===null branch is the fallthrough.)
    assert body.count(f"return {UNKNOWN_RETURN};") >= 2
    # "up" requires an explicit healthy measurement, nothing weaker.
    assert 'if (healthy === true) { return { label: "up", tone: "up" }; }' in body


def test_pl7_t5_01_unmeasured_routes_never_counted_as_serving_or_failing() -> None:
    """Counts derive from the same toneOf predicate: with no health answer
    ever, serving/attention are unknown (null), every route unmeasured."""
    src = _read(JS)
    start = src.index("function mapCounts(routes)")
    body = src[start:src.index("function matchesMapFilter", start)]
    assert 'if (!readDisplay("health"))' in body
    assert "serving: null, attention: null, unknown: routes.length" in body, (
        "no-health-answer counts must be unknown, not 0"
    )
    assert 'function servingNow(rec) { return toneOf(rec) === "up"; }' in src


def test_pl7_t5_01_failed_read_surfaces_as_unknown_not_zero_or_stale_up() -> None:
    """A failed poll replaces the panel body with an explicit unreachable
    reading ('unknown, not zero') and marks the live indicator stale —
    a failed read never renders as a healthy value."""
    src = _read(JS)
    start = src.index("function buildUnreachable()")
    body = src[start:src.index("function applyUnreachable()", start)]
    assert "Can't reach the gateway. This panel is unknown, not zero." in body
    # The error path is wired, not orphaned: unreachable renders on error.
    assert "buildUnreachable()" in src
    assert 'state.error ? " is-stale"' in src
    assert 'state.error ? "Poll failing"' in src
    # Decision-history read failure: rendered unknown-not-empty.
    assert "This route's history is unknown, not empty." in src


def test_pl7_t5_01_loading_is_distinguishable_from_loaded_empty() -> None:
    """Not-yet-loaded, failed, and loaded-empty are three different
    sentences in the decision drawer — loading never masquerades as empty
    and empty never masquerades as loading."""
    src = _read(JS)
    start = src.index("function buildDecisionDrawer(route)")
    body = src[start:start + 1200]
    assert "Loading this route's most recent decisions." in body
    assert "No decision recorded for this route yet." in body
    assert body.index("if (!payload)") < body.index("Loading this route")
    assert body.index("Loading this route") < body.index("if (!items.length)")
    # Loaded-empty panels (no rows at all) say so explicitly too.
    assert '"No deployments reporting"' in src
    assert '"No route matches"' in src


def test_pl7_t5_01_responsive_layout_rules_exist() -> None:
    """The layout restacks at the documented breakpoints: rail collapses to
    one column at 900px, stage gutter drops at 640px, and reduced-motion
    is honoured. Asserted like A15 asserts focus-visible stroke facts.

    TBR-19 WP-05 (Wave 1): the rail no longer stacks statically above the
    stage at <=900px — it leaves the flow as an off-canvas slide-over, and
    the shell rule is unchanged."""
    css = _read(CSS)
    assert "@media (max-width: 900px)" in css
    i900 = css.index("@media (max-width: 900px)")
    i640 = css.index("@media (max-width: 640px)", i900)
    block900 = css[i900:i640]
    assert ".shell { grid-template-columns: 1fr; }" in block900
    assert ".rail {" in block900 and "position: fixed;" in block900
    assert "transform: translateX(-100%);" in block900
    assert "visibility: hidden;" in block900
    assert ".rail.is-open {" in block900
    assert "position: static;" not in block900
    assert "@media (max-width: 640px)" in css
    assert ".stage { padding: 16px 16px 40px; }" in css[i640:i640 + 300]
    assert "@media (prefers-reduced-motion: reduce)" in css


MANUAL_PL7_T5_CHECKLIST = """
PL7-T5-01 manual checklist (run where Chrome launches; blocked here: SIGABRT).
1. Boot gateway with a fresh process (no observed deployments).
2. Load /admin/dashboard/; assert every route reads unknown, none reads up.
3. Stop the gateway; assert panels read 'unknown, not zero' and the live
   indicator reads 'Poll failing', never stale green.
4. Open a route drawer before its decisions load; assert the Loading copy,
   distinct from the loaded-empty 'No decision recorded' copy.
5. Resize to 900px and 640px widths; assert the rail restacks and the
   stage gutter drops to 16px.
"""


def test_pl7_t5_01_manual_checklist_is_documented() -> None:
    assert "unknown" in MANUAL_PL7_T5_CHECKLIST
    assert "Poll failing" in MANUAL_PL7_T5_CHECKLIST
    assert "Loading" in MANUAL_PL7_T5_CHECKLIST
