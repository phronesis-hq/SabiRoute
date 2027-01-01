"""TBR-19 Wave 4 (WP-07 Keys read-only depth, WP-08 config summary allowlist,
WP-09 latency percentiles) — backend, static and node-probe contracts.

WP-08: GET /admin/config/summary is admin-only, its response is exactly the
owner-approved allowlist, and a planted environment value never appears in the
serialized response. WP-09: LatencyTracker keeps at most MAX_SAMPLES (10,000)
most recent raw samples per model and reports p50_ms/p95_ms by nearest-rank.
WP-07/WP-08/WP-09 frontend: on-demand reads only, never in the poll map, no
write verb, no new storage key, honest null/404/fallback words.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config, with_deferred_features
from fastapi.testclient import TestClient
from test_tbr19_wave3_scope import DOM_STUB, _run_node, _strip_function

from sabiroute.api import config_summary_admin
from sabiroute.api.config_summary_admin import router as summary_router
from sabiroute.config.loader import DEFAULT_CONFIG_PATH, load_config
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.monitoring.latency import MAX_SAMPLES, LatencyTracker
from sabiroute.monitoring.signals_store import InMemoryBackend

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD_DIR = ROOT / "web" / "dashboard"
ADMIN_KEY = "tbr19-wave4-admin-secret-not-a-real-credential"
HEADERS = {"Authorization": f"Bearer {ADMIN_KEY}"}
SENTINEL = "SENTINEL-ENV-VALUE-DO-NOT-ECHO-7f3a"
TOP_KEYS = {"providers", "flags", "bind", "config", "validation", "definitions"}


def read(name: str) -> str:
    return (DASHBOARD_DIR / name).read_text(encoding="utf-8")


def _client(monkeypatch: pytest.MonkeyPatch, state=None) -> TestClient:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    if state is None:
        state = build_gateway_state(
            config=with_deferred_features(make_config(), admin_extensions=True),
            client=StubLiteLLMClient(),
            key_store=InMemoryApiKeyStore(),
        )
    return TestClient(create_app(state=state))


@pytest.fixture
def repo_state() -> object:
    """The real repo config and its shipped deployments."""
    return build_gateway_state(
        config=with_deferred_features(load_config(DEFAULT_CONFIG_PATH), admin_extensions=True),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )


# ------------------------------------------------------------ WP-08: summary


def test_config_summary_requires_admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)
    with client:
        assert client.get("/admin/config/summary").status_code == 401


def test_config_summary_is_exactly_the_allowlist(
    monkeypatch: pytest.MonkeyPatch, repo_state: object
) -> None:
    client = _client(monkeypatch, repo_state)
    with client:
        res = client.get("/admin/config/summary", headers=HEADERS)
    assert res.status_code == 200
    body = res.json()
    assert set(body) == TOP_KEYS
    assert set(body["flags"]) == {
        "writes_enabled",
        "playground_enabled",
        "seat_dashboard_enabled",
    }
    assert set(body["bind"]) == {"host", "non_loopback_opt_in"}
    assert set(body["config"]) == {"path", "loaded"}
    assert set(body["definitions"]) == {"set"}
    assert body["providers"], "shipped config declares providers"
    for row in body["providers"]:
        assert set(row) == {"provider", "env_var", "set"}
        assert isinstance(row["provider"], str) and row["provider"]
        assert row["env_var"] is None or re.match(r"^[A-Z][A-Z0-9_]*$", row["env_var"])
        assert row["set"] is None or isinstance(row["set"], bool)
    groq = next(r for r in body["providers"] if r["provider"] == "groq")
    assert groq["env_var"] == "GROQ_API_KEY"
    assert body["flags"] == {
        "writes_enabled": False,
        "playground_enabled": False,
        "seat_dashboard_enabled": False,
    }
    assert body["bind"]["host"] == "127.0.0.1"
    assert body["bind"]["non_loopback_opt_in"] is False
    assert body["config"] == {"path": "config/config.yaml", "loaded": True}
    assert body["validation"] == "ok"
    assert res.headers.get("x-snapshot-max-age") == "30"


def test_config_summary_never_echoes_a_planted_env_value(
    monkeypatch: pytest.MonkeyPatch, repo_state: object
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", SENTINEL)
    client = _client(monkeypatch, repo_state)
    with client:
        res = client.get("/admin/config/summary", headers=HEADERS)
    assert res.status_code == 200
    assert SENTINEL not in res.text
    groq = next(r for r in res.json()["providers"] if r["provider"] == "groq")
    assert groq == {"provider": "groq", "env_var": "GROQ_API_KEY", "set": True}

    monkeypatch.setenv("GROQ_API_KEY", "   ")
    with client:
        res2 = client.get("/admin/config/summary", headers=HEADERS)
    groq2 = next(r for r in res2.json()["providers"] if r["provider"] == "groq")
    assert groq2["set"] is False
    assert SENTINEL not in res2.text


def test_config_summary_provider_rows_never_guess_or_echo(monkeypatch: pytest.MonkeyPatch) -> None:
    deployments = [
        SimpleNamespace(provider="local", api_key_env=None),
        SimpleNamespace(provider="bad", api_key_env="not-a-valid-name"),
        SimpleNamespace(provider="groq", api_key_env="GROQ_API_KEY"),
        SimpleNamespace(provider="groq", api_key_env="GROQ_API_KEY"),
    ]
    monkeypatch.setenv("GROQ_API_KEY", SENTINEL)
    rows = config_summary_admin._provider_rows(
        SimpleNamespace(registry=SimpleNamespace(list_deployments=lambda: deployments))
    )
    assert rows == [
        {"provider": "bad", "env_var": None, "set": None},
        {"provider": "groq", "env_var": "GROQ_API_KEY", "set": True},
        {"provider": "local", "env_var": None, "set": None},
    ]
    assert SENTINEL not in json.dumps(rows)
    assert config_summary_admin._provider_rows(SimpleNamespace(registry=None)) == []


def test_config_summary_module_declares_only_a_get_and_never_resolves_env() -> None:
    methods = set()
    for route in summary_router.routes:
        methods |= set(getattr(route, "methods", set()) or set())
    assert methods == {"GET"}
    source = Path(config_summary_admin.__file__).read_text(encoding="utf-8")
    for forbidden in ("_resolve_os_environ_value", "resolve_env", "logger", "logging", "print("):
        assert forbidden not in source, forbidden
    # the only environment read is the boolean presence check
    assert source.count("os.environ.get(") == 1
    for broader in ("os.environ[", "os.environ.items", "os.environ.copy", "dict(os.environ"):
        assert broader not in source, broader
    assert 'os.environ.get(name, "").strip()' in source


# ------------------------------------------------------------ WP-09: tracker


def test_latency_nearest_rank_on_known_samples() -> None:
    tracker = LatencyTracker()
    for value in (10.0, 20.0, 30.0, 40.0):
        tracker.record("model-a", value)
    snap = tracker.snapshot()["model-a"]
    assert set(snap) == {"samples", "average_ms", "last_ms", "p50_ms", "p95_ms"}
    assert snap["samples"] == 4
    assert snap["average_ms"] == 25.0
    assert snap["last_ms"] == 40.0
    # nearest-rank: index ceil(q*n)-1 -> p50 idx 1 = 20, p95 idx 3 = 40
    assert snap["p50_ms"] == 20.0
    assert snap["p95_ms"] == 40.0


def test_latency_single_sample_p50_equals_p95() -> None:
    tracker = LatencyTracker()
    tracker.record("model-a", 12.345)
    snap = tracker.snapshot()["model-a"]
    assert snap["p50_ms"] == 12.35
    assert snap["p95_ms"] == 12.35


def test_latency_percentiles_round_to_two_decimals() -> None:
    tracker = LatencyTracker()
    tracker.record("model-a", 1.111)
    tracker.record("model-a", 2.222)
    snap = tracker.snapshot()["model-a"]
    assert snap["p50_ms"] == 1.11
    assert snap["p95_ms"] == 2.22


def test_latency_snapshot_empty_without_samples() -> None:
    assert LatencyTracker().snapshot() == {}


def test_latency_buffer_is_bounded_to_most_recent_samples() -> None:
    tracker = LatencyTracker()
    for i in range(MAX_SAMPLES + 5):
        tracker.record("model-a", float(i))
    assert MAX_SAMPLES == 10_000
    assert len(tracker.samples["model-a"]) == MAX_SAMPLES
    assert tracker.samples["model-a"][0] == 5.0
    assert tracker.samples["model-a"][-1] == float(MAX_SAMPLES + 4)
    snap = tracker.snapshot()["model-a"]
    assert snap["samples"] == MAX_SAMPLES
    assert snap["last_ms"] == float(MAX_SAMPLES + 4)
    # samples are 5..10004; p50 index 4999 -> 5004, p95 index 9499 -> 9504
    assert snap["p50_ms"] == 5004.0
    assert snap["p95_ms"] == 9504.0


def test_latency_hydration_is_bounded_too() -> None:
    from datetime import UTC, datetime, timedelta

    backend = InMemoryBackend()
    base = datetime.now(UTC)
    for i in range(MAX_SAMPLES + 3):
        backend.append_latency("model-a", base + timedelta(milliseconds=i), float(i))
    tracker = LatencyTracker(backend=backend)
    assert len(tracker.samples["model-a"]) == MAX_SAMPLES
    assert tracker.samples["model-a"][0] == 3.0
    assert tracker.snapshot()["model-a"]["samples"] == MAX_SAMPLES


def test_admin_latency_read_carries_percentiles(monkeypatch: pytest.MonkeyPatch) -> None:
    state = build_gateway_state(
        config=with_deferred_features(make_config(), admin_extensions=True),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    state.latency.record("primary", 10.0)
    state.latency.record("primary", 30.0)
    client = _client(monkeypatch, state)
    with client:
        res = client.get("/admin/latency", headers=HEADERS)
    assert res.status_code == 200
    primary = res.json()["primary"]
    assert primary["p50_ms"] == 10.0
    assert primary["p95_ms"] == 30.0
    assert primary["samples"] == 2


# ------------------------------------------------------------ frontend static


def _endpoints_block(js: str) -> str:
    start = js.find("var ENDPOINTS = {")
    end = js.find("\n  };", start)
    return js[start:end]


def test_wave4_reads_are_never_in_the_poll_map() -> None:
    js = read("dashboard.js")
    endpoints = _endpoints_block(js)
    for needle in ("config/summary", "/budget", "/rate-limit", "/usage?limit"):
        assert needle not in endpoints, needle
    # each new read is on demand via getJSON
    assert 'getJSON("/admin/config/summary")' in js
    assert 'getJSON(base + "/budget")' in js
    assert 'getJSON(base + "/rate-limit")' in js
    assert 'getJSON(base + "/usage?limit=50&offset=0")' in js


def test_wave4_frontend_adds_no_write_verb_and_no_storage_key() -> None:
    js = read("dashboard.js")
    wave4 = [
        _strip_function(js, name)
        for name in (
            "keyExpandCell",
            "keyDetailSection",
            "toggleKeyDetail",
            "attachKeyDetailRows",
            "keyDetailFailure",
            "ensureKeyDetail",
            "keyDetailWords",
            "renderKeyDetail",
            "credentialStatusWord",
            "credentialRow",
            "credentialRows",
            "buildCredentialStatus",
            "latencyHasPercentiles",
            "msHeader",
        )
    ]
    assert all(wave4), "a Wave 4 helper is missing"
    joined = "\n".join(wave4)
    for marker in ('"POST"', '"PUT"', '"DELETE"', "postJSON", "method:", ".innerHTML",
                   "localStorage", "sessionStorage", "XMLHttpRequest"):
        assert marker not in joined, marker


def test_wave7_keys_expand_contract_text() -> None:
    js = read("dashboard.js")
    for fn in ("keyExpandCell", "toggleKeyDetail", "ensureKeyDetail", "keyDetailWords"):
        assert _strip_function(js, fn), fn
    body = _strip_function(js, "keyExpandCell")
    assert 'setAttribute("aria-expanded", "false")' in body
    assert 'setAttribute("aria-controls"' in body
    assert 'setAttribute("aria-label"' in body
    assert "if (row.revoked_at) { return td; }" in body
    words = _strip_function(js, "keyDetailWords")
    for phrase in ("No budget set", "Not configured", "Key no longer exists", "Budget read failed"):
        assert phrase in words, phrase
    keys = _strip_function(js, "buildKeysPanel")
    assert "attachKeyDetailRows(keysTable, rows)" in keys
    assert "appendKeyWriteForm(panel, rows)" in keys
    assert 'label: "Details"' in keys


def test_wave8_credential_header_contract_text() -> None:
    js = read("dashboard.js")
    body = _strip_function(js, "buildCredentialStatus")
    assert "credential status not reported by this gateway" in body
    assert "No credential value is read into this page." in body
    assert '.setAttribute("aria-label", "Provider credential status")' in body
    assert 'getJSON("/admin/config/summary")' in body
    row = _strip_function(js, "credentialRow")
    # the client mirror reads only the three allowlisted keys
    for key in ("p.provider", "p.env_var", "p.set"):
        assert key in row, key
    for forbidden in ("definitions", "non_loopback", "flags", "validation"):
        assert forbidden not in row and forbidden not in body, forbidden
    providers = _strip_function(js, "buildProvidersPanel")
    assert "panel.appendChild(buildCredentialStatus());" in providers


def test_wave9_latency_percentile_columns_contract_text() -> None:
    js = read("dashboard.js")
    render = _strip_function(js, "renderLatency")
    assert "avg only" in render
    assert "percentiles: withPct" in render
    assert "percentile(" not in render
    # the bar-ring p95 over deployment averages is unchanged
    assert "Math.floor((vals.length - 1) * 0.95)" in render
    table = _strip_function(js, "routeTable")
    assert 'msHeader("p50")' in table and 'msHeader("p95")' in table
    assert 'pick(r, ["p50_ms"])' in table and 'pick(r, ["p95_ms"])' in table
    assert "if (opts && opts.percentiles)" in table
    # WP-09 does not add client-side sorting or aria-sort
    assert "aria-sort" not in js


def test_wave4_css_uses_tokens_only() -> None:
    css = read("dashboard.css")
    for sel in (".key-expand", "tr.key-detail-row > td", ".key-detail", ".credential-head",
                ".credential-head code"):
        assert sel in css, sel
    tail = css[css.index("/* TBR-19 WP-07"):]
    assert "#" not in tail, "raw colour literal in Wave 4 CSS"


def test_wave4_harness_contract() -> None:
    harness = (ROOT / "scripts" / "phase15_a11y_tree_verify.mjs").read_text(encoding="utf-8")
    assert "const EXPECTED_CHECKS = 26;" in harness
    for check_id in ('"A22"', '"A23"', '"A24"'):
        assert check_id in harness, check_id


# ------------------------------------------------------------ node probes


def _node_parts() -> list[str]:
    js = read("dashboard.js")
    parts = [DOM_STUB, 'var DASH = "\u2014";']
    for name in (
        "num",
        "fmt",
        "pick",
        "el",
        "budgetSummary",
        "credentialStatusWord",
        "credentialRow",
        "credentialRows",
        "keyDetailId",
        "keyDetailWords",
        "latencyHasPercentiles",
        "msHeader",
    ):
        body = _strip_function(js, name)
        assert body, f"{name}() is missing from dashboard.js"
        parts.append(body)
    return parts


def test_wave4_node_probes(tmp_path: Path) -> None:
    driver = r"""
const rows = credentialRows({ providers: [
  { provider: "groq", env_var: "GROQ_API_KEY", set: true, value: "SENTINEL", secret: "x" },
  { provider: "local", env_var: null, set: null },
  { provider: "other", env_var: "OTHER_KEY", set: false },
] });
const facts = keyDetailWords({
  budget: { ok: true, value: {
    budget: { daily_tokens: 1000 },
    usage: { period: { tokens: 10, cost_usd: "0.50" } },
  } },
  rateLimit: { ok: true, value: { requests_per_minute: 60, burst_capacity: 10 } },
  usage: { ok: true, value: { total: 3 } },
});
const noBudget = keyDetailWords({
  budget: { ok: true, value: { budget: null } },
  rateLimit: { ok: true, value: { requests_per_minute: null, burst_capacity: null } },
  usage: { ok: true, value: { total: 0 } },
});
const missing = keyDetailWords({
  budget: { ok: false, missing: true, label: "Budget" },
  rateLimit: { ok: false, missing: false, label: "Rate limit", why: "HTTP 500" },
  usage: { ok: false, missing: false, label: "Usage", why: "network" },
});
const h = msHeader("p50");
console.log(JSON.stringify({
  words: [credentialStatusWord(true), credentialStatusWord(false), credentialStatusWord(null)],
  rows, rowsText: JSON.stringify(rows),
  keyId: keyDetailId("k/1 x"),
  keyIdSafe: keyDetailId(null),
  facts, noBudget, missing,
  has: [latencyHasPercentiles([{ route: "a", average_ms: 1 }]),
         latencyHasPercentiles([{ route: "a", average_ms: 1, p95_ms: 2 }])],
  ms: { cls: h.className, text: h.textContent, title: h.children[0].title,
        tag: h.children[0].tagName },
}));
"""
    res = _run_node(tmp_path, _node_parts(), driver)
    assert res["words"] == ["set", "empty", "\u2014"]
    assert [set(r) for r in res["rows"]] == [{"provider", "env_var", "set"}] * 3
    assert res["rows"][0] == {"provider": "groq", "env_var": "GROQ_API_KEY", "set": True}
    assert res["rows"][1] == {"provider": "local", "env_var": None, "set": None}
    assert res["rows"][2] == {"provider": "other", "env_var": "OTHER_KEY", "set": False}
    assert "SENTINEL" not in res["rowsText"]
    assert res["keyId"] == "key-detail-k_1_x"
    assert res["keyIdSafe"] == "key-detail-"
    assert res["facts"] == [
        ["Budget", "1000 tok/day"],
        ["Budget used", "10 tokens, $0.50 this period"],
        ["Rate limit", "60 req/min, burst 10"],
        ["Recent usage", "3 recorded requests"],
    ]
    assert res["noBudget"] == [
        ["Budget", "No budget set"],
        ["Rate limit", "Not configured"],
        ["Recent usage", "0 recorded requests"],
    ]
    assert res["missing"] == [
        ["Budget", "Key no longer exists"],
        ["Rate limit", "Rate limit read failed (HTTP 500)"],
        ["Recent usage", "Usage read failed (network)"],
    ]
    assert res["has"] == [False, True]
    assert res["ms"] == {"cls": "num", "text": "p50", "title": "milliseconds", "tag": "ABBR"}
