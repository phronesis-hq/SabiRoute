"""Remediation Wave 1 — console trust (DSH-01, 02, 04, 05, 08).

Reading-level assertions over the shipped dashboard assets plus one
behavioural test of the duplicate-.env-key detector. Each test names the
finding it pins, so a regression says which trust defect came back.
"""

from __future__ import annotations

from pathlib import Path

DASHBOARD_DIR = Path(__file__).resolve().parents[1] / "web" / "dashboard"


def read(name: str) -> str:
    return (DASHBOARD_DIR / name).read_text(encoding="utf-8")


def _strip_function(js: str, name: str) -> str:
    """Return the body of ``function name(...) {...}``, or "" when absent."""

    marker = "function " + name + "("
    start = js.find(marker)
    if start == -1:
        return ""
    brace = js.find("{", start)
    if brace == -1:
        return ""
    depth = 0
    for i in range(brace, len(js)):
        if js[i] == "{":
            depth += 1
        elif js[i] == "}":
            depth -= 1
            if depth == 0:
                return js[brace : i + 1]
    return ""


# ---------- DSH-01: per-endpoint error chips, no false "0 need attention" ----------


def test_dsh01_every_polled_endpoint_has_a_human_label():
    js = read("dashboard.js")
    chips = _strip_function(js, "buildEndpointChips")
    assert chips, "buildEndpointChips is missing"
    assert "ENDPOINT_LABELS" in chips, (
        "a chip must name the read that failed, not the whole admin surface"
    )
    labels = js.split("var ENDPOINT_LABELS")[1].split("};")[0]
    for key in ("health", "metrics", "keys", "seats", "daily"):
        assert key + ":" in labels, key


def test_dsh01_load_records_every_endpoint_error_not_just_the_first():
    js = read("dashboard.js")
    load = _strip_function(js, "load")
    assert load, "load() is missing"
    assert "errs[item.name] = item.error" in load, (
        "only the first error is kept, so the chips cannot name the rest"
    )
    assert "state.errors = errs" in load, "the per-endpoint errors never reach state"


def test_dsh01_topbar_renders_the_chips():
    js = read("dashboard.js")
    bar = _strip_function(js, "buildTopbar")
    assert "buildEndpointChips()" in bar, "the topbar never renders the chips"


def test_dsh01_a_partial_poll_does_not_print_zero_need_attention():
    js = read("dashboard.js")
    badge = _strip_function(js, "buildAlertBadge")
    assert badge, "buildAlertBadge is missing"
    assert "state.errors" in badge, (
        "a zero computed from a partial poll is not a reading"
    )
    assert "n = null" in badge, "the badge must fall back to the em dash"


def test_dsh01_verdict_distinguishes_partial_from_unreachable():
    js = read("dashboard.js")
    verdict = _strip_function(js, "buildVerdict")
    assert verdict, "buildVerdict is missing"
    assert "admin reads failed" in verdict, (
        "a partial failure must not be reported as an unreachable gateway"
    )
    assert "state.data.health" in verdict, (
        "only a cycle where health itself failed is the gateway unreachable"
    )


# ---------- DSH-02: no false READ-ONLY banner ----------


def test_dsh02_no_rendered_string_claims_the_console_is_read_only():
    """Comments may describe a read-only panel; a rendered string may not
    describe the whole console that way, because it writes."""

    for name in ("dashboard.js", "index.html"):
        for line in read(name).splitlines():
            stripped = line.strip()
            if stripped.startswith("//") or stripped.startswith("*"):
                continue
            lowered = stripped.lower()
            if "read-only" not in lowered and "read only" not in lowered:
                continue
            assert '"' not in stripped or "read-only" not in stripped.split('"')[1].lower(), (
                f"{name} renders a read-only claim: {stripped}"
            )


def test_dsh02_brand_reflects_the_write_gate():
    js = read("dashboard.js")
    rail = _strip_function(js, "renderRail")
    assert "consoleWritesEnabled()" in rail, (
        "the brand must follow the server's write gate, not a fixed claim"
    )


# ---------- DSH-04: inline auth form, key kept on 401, duplicate .env warning ----------


def test_dsh04_auth_is_an_inline_form_not_a_prompt():
    js = read("dashboard.js")
    assert "window.prompt(" not in js, (
        "the credential prompt appeared before the page explained itself"
    )
    form = _strip_function(js, "openAuthForm")
    assert form, "openAuthForm is missing"
    assert 'input.type = "password"' in form, "the key must not be echoed"


def test_dsh04_a_401_keeps_the_key():
    js = read("dashboard.js")
    get_json = _strip_function(js, "getJSON")
    assert get_json, "getJSON is missing"
    auth_branch = get_json.split("res.status === 401")[1].split("}")[0]
    assert 'writeKey("")' not in auth_branch, (
        "a 401 must not destroy the operator's only copy of the key"
    )


def test_dsh04_duplicate_env_keys_are_detected(tmp_path):
    from sabiroute.config.loader import _duplicate_env_keys

    env = tmp_path / ".env"
    env.write_text(
        "# comment\n"
        "SABIROUTE_ADMIN_KEY=first\n"
        "OTHER=1\n"
        "export SABIROUTE_ADMIN_KEY=second\n"
        "SABIROUTE_ADMIN_KEY=third\n",
        encoding="utf-8",
    )
    assert _duplicate_env_keys(env) == ["SABIROUTE_ADMIN_KEY"]


def test_dsh04_a_clean_env_reports_no_duplicates(tmp_path):
    from sabiroute.config.loader import _duplicate_env_keys

    env = tmp_path / ".env"
    env.write_text("A=1\nB=2\n", encoding="utf-8")
    assert _duplicate_env_keys(env) == []


# ---------- DSH-05: the seats route exists ----------


def test_dsh05_seats_route_is_mounted_when_enabled():
    from sabiroute.api.seat_dashboard import router

    assert router.prefix == "/dashboard/seats", (
        "the console fetches /dashboard/seats; the router must serve it"
    )


def test_dsh05_seats_is_not_fetched_before_the_flag_is_known():
    """A 404 on an unmounted optional route must not count as a failed poll."""

    js = read("dashboard.js")
    load = _strip_function(js, "load")
    assert load, "load() is missing"
    assert 'gatedViewOff(names[i])' in load, (
        "the seats and plugins fetches must wait for the console payload's flag"
    )


def test_dsh05_seats_view_names_the_flag_when_off():
    js = read("dashboard.js")
    panel = _strip_function(js, "buildSeatsPanel")
    assert panel, "buildSeatsPanel is missing"
    assert "seat_dashboard.enabled" in panel, (
        "with the flag off the view must say so, not fall back silently"
    )


# ---------- DSH-08: empty states name the endpoint and the cause ----------


def test_dsh08_tier_empty_accepts_a_source_and_prints_it():
    js = read("dashboard.js")
    empty = _strip_function(js, "tierEmpty")
    assert empty, "tierEmpty is missing"
    assert "source" in empty, "an empty state must be able to name its endpoint"
    assert "ENDPOINTS[source]" in empty, "the panel must print the path it read"
    assert "state.errors" in empty, "the panel must print the cause it can know"
    assert "Retry" in empty, "a failed read must offer the ordinary poll"


def test_dsh08_empty_states_pass_their_source():
    js = read("dashboard.js")
    calls = [ln for ln in js.splitlines() if "tierEmpty(" in ln and "function" not in ln]
    assert calls, "no tierEmpty call sites found"
    lines = js.splitlines()
    keys = (
        "health", "metrics", "latency", "errors", "usage", "webhooks", "keys",
        "console", "endpoints", "recent", "chains", "traces", "pricing",
        "costs", "cooldowns", "translate", "transform", "radar", "tools",
        "flags", "seats", "daily",
    )
    sourced = sum(
        1 for ln in lines if any(ln.rstrip().endswith(f'", "{k}");') for k in keys)
    )
    assert sourced >= 25, (
        f"only {sourced} empty states name their endpoint; the rest are generic"
    )


# ---------- TBR-19 WP-01: the plugins route shares the seats gate ----------


def test_tbr19_wp01_plugins_use_the_seat_dashboard_gate():
    """The plugin routes mount under the same flag as the seats routes, so a
    default install must not poll /dashboard/plugins and count its 404 as a
    failed read (the P0 defect found 2026-12-21)."""
    js = read("dashboard.js")
    gate = _strip_function(js, "gatedViewOff")
    assert gate, "gatedViewOff is missing"
    assert 'id === "plugins"' in gate and "!seatDashboardEnabled()" in gate, (
        "the gate must cover plugins and defer to the console payload flag"
    )
    for fn in ("renderRail", "load", "routeFromHash"):
        body = _strip_function(js, fn)
        assert body, f"{fn} is missing"
        assert "gatedViewOff(" in body, f"{fn} bypasses the gate"
    panel = _strip_function(js, "buildPluginsPanel")
    assert panel and 'gatedViewOff("plugins")' in panel, (
        "the plugins view must say the catalogue is off, not show a failed read"
    )
