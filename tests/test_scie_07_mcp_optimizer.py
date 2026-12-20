"""SCIE-07 MCP Context Optimizer (phase 70, spec §6.6, §9 SCIE-07).

Covers: disabled config byte-identical; contract preservation (names,
parameter names, required fields, enum values, descriptions); schema
deduplication safety and integrity; invalidation on change/removal;
field allowlists and size limits; pagination/truncation metadata;
recovery (original stored + retrievable, tenant-scoped, store failure ->
original); admin auth on every index route; optional proxy hook; recorded
benchmark fixture present and matching a fresh run; portable skill.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sabiroute.context_intelligence.config import (
    ContextIntelligenceSettings,
    McpOptimizerSettings,
)
from sabiroute.context_intelligence.mcp import (
    McpContextOptimizer,
    ResponseProjectionPolicy,
    SchemaCatalog,
    ToolIndex,
    attach_projection,
    project_response,
)
from sabiroute.context_intelligence.mcp.api import router as mcp_router
from sabiroute.context_intelligence.mcp.benchmark import load_cases, run_benchmark
from sabiroute.context_intelligence.recovery import LocalRecoveryStore, cipher_for_key
from sabiroute.context_intelligence.recovery.errors import (
    RecoveryNotFound,
    RecoveryStorageError,
    RecoveryTenantMismatch,
)
from sabiroute.security.auth import require_admin_key
from sabiroute.security.tool_firewall_proxy import (
    FirewallPolicy,
    InMemoryAuditSink,
    ServerSpec,
    ToolCallProxy,
)

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "tests" / "fixtures" / "scie07" / "mcp_benchmark_cases.json"
RECORDED = ROOT / "docs" / "benchmarks" / "scie-07-mcp-alternative.json"
KEY = b"m" * 32


def _store() -> LocalRecoveryStore:
    return LocalRecoveryStore(cipher_for_key(KEY, prefer="hmac"))


def _enabled(**kw: Any) -> McpOptimizerSettings:
    return McpOptimizerSettings(enabled=True, ttl_seconds=600, **kw)


DECLARATION = {
    "server": {"name": "atlas", "version": "1.4"},
    "tools": [
        {
            "name": "search",
            "version": "3",
            "description": (
                "Search documents by query. Returns ranked matches. Supports pagination."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Full-text query."},
                    "space": {"type": "string", "enum": ["ENG", "OPS"], "description": "Space."},
                    "filter": {
                        "type": "object",
                        "description": "Nested filter.",
                        "properties": {
                            "kind": {"type": "string", "enum": ["page", "comment"]},
                        },
                    },
                },
                "required": ["query"],
            },
        },
        {
            "name": "list_spaces",
            "description": "List spaces.",
            "inputSchema": {"type": "object", "properties": {}},
        },
    ],
}
SEARCH_STDOUT = {
    "results": [
        {"id": f"D-{i}", "title": f"Doc {i}", "body": "x" * 80, "internal": True} for i in range(12)
    ],
    "total": 12,
    "trace": "debug-trace",
}


# --- config / disabled byte-identity ---------------------------------------


def test_settings_default_off_and_block_defaults():
    settings = ContextIntelligenceSettings()
    assert settings.mcp_optimizer == McpOptimizerSettings()
    assert settings.mcp_optimizer.enabled is False
    assert settings.mcp_optimizer.proxy_enabled is False
    dumped = settings.model_dump()
    assert dumped["mcp_optimizer"]["enabled"] is False


def test_disabled_config_is_byte_identical_passthrough():
    raw = json.dumps(SEARCH_STDOUT, ensure_ascii=False)
    opt = McpContextOptimizer(McpOptimizerSettings())
    before = opt.ingest_declaration(DECLARATION)
    assert before["applied"] is False
    assert opt.compact_index() == []
    assert opt.full_schema("atlas", "search") is None
    outcome = opt.project_tool_response(
        "atlas",
        "search",
        SEARCH_STDOUT,
        policy=ResponseProjectionPolicy(allow_fields=("results",), max_chars=500),
    )
    assert outcome.applied is False
    assert outcome.reason == "disabled"
    assert outcome.metadata == {}
    assert json.dumps(outcome.content, ensure_ascii=False) == raw


def test_policies_endpoint_reports_mcp_block_default_off():
    from sabiroute.context_intelligence.api.routes import effective_policy

    policy = effective_policy(ContextIntelligenceSettings())
    assert policy["mcp_optimizer"]["enabled"] is False
    assert "mcp" in policy["known_optimizer_names"]


# --- index: contract fidelity ----------------------------------------------


def test_index_preserves_names_params_required_enums_and_short_description():
    opt = McpContextOptimizer(_enabled())
    opt.ingest_declaration(DECLARATION)
    index = {entry["name"]: entry for entry in opt.compact_index()}
    assert set(index) == {"search", "list_spaces"}
    search = index["search"]
    assert search["parameters"] == ["query", "space", "filter"]
    assert search["required"] == ["query"]
    assert search["enums"] == {"space": ["ENG", "OPS"], "filter.kind": ["page", "comment"]}
    assert search["version"] == "3"
    assert search["description"] == "Search documents by query."
    assert search["description_truncated"] is True
    full = opt.full_schema("atlas", "search")
    assert full is not None
    assert full["inputSchema"] == DECLARATION["tools"][0]["inputSchema"]
    assert full["schema_hash"] == search["schema_hash"]
    assert len(search["schema_hash"]) == 64


def test_index_never_rewrites_declared_contract():
    opt = McpContextOptimizer(_enabled())
    payload = json.loads(CASES.read_text(encoding="utf-8"))
    for case in payload["cases"]:
        decl = case["declaration"]
        opt.ingest_declaration(decl)
        declared = {t["name"]: t for t in decl["tools"]}
        server = decl["server"]["name"]
        for entry in opt.compact_index():
            if entry["server"] != server:
                continue
            tool = declared[entry["name"]]
            schema = tool["inputSchema"]
            assert entry["parameters"] == list(schema["properties"])
            assert entry["required"] == list(schema.get("required", []))
            full = opt.full_schema(server, entry["name"])
            assert full is not None
            assert full["inputSchema"] == schema
            assert full["inputSchema"]["properties"] == schema["properties"]
            assert full["inputSchema"].get("required", []) == schema.get("required", [])


# --- schema dedup / integrity / invalidation -------------------------------


def test_identical_schemas_share_one_schema_id_and_one_stored_copy():
    catalog = SchemaCatalog()
    shared = {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}
    id_a = catalog.put({"server": "a", "name": "get", "inputSchema": shared, "version": "1"})
    id_b = catalog.put(
        {"server": "b", "name": "get", "inputSchema": json.loads(json.dumps(shared))}
    )
    assert id_a == id_b
    assert id_a.startswith("sch_")
    assert catalog.stats() == {"schemas": 1, "bindings": 2, "deduplicated": 1}
    # Different schema -> different id, never a false share.
    other = dict(shared, required=["id", "extra"])
    id_c = catalog.put({"server": "c", "name": "get", "inputSchema": other})
    assert id_c != id_a
    assert catalog.stats()["schemas"] == 2
    # Unbinding one tool keeps the shared schema for the other; removing
    # the last reference prunes it.
    catalog.unbind("a", "get")
    assert catalog.get(id_a) is not None
    catalog.unbind("b", "get")
    assert catalog.get(id_a) is None
    assert catalog.get(id_c) is not None


def test_schema_integrity_check_refuses_tampered_store():
    catalog = SchemaCatalog()
    sid = catalog.put({"server": "a", "name": "get", "inputSchema": {"type": "object"}})
    catalog._schemas[sid]["type"] = "array"  # tamper
    with pytest.raises(ValueError):
        catalog.get(sid)


def test_changed_and_removed_tools_invalidate_stored_index_entries():
    opt = McpContextOptimizer(_enabled())
    first = opt.ingest_declaration(DECLARATION)
    assert sorted(first["changes"]["added"]) == ["atlas/list_spaces", "atlas/search"]
    old_hash = next(e["schema_hash"] for e in opt.compact_index() if e["name"] == "search")
    changed = json.loads(json.dumps(DECLARATION))
    changed["tools"][0]["inputSchema"]["properties"]["limit"] = {"type": "integer"}
    changed["tools"].pop(1)  # list_spaces removed
    result = opt.ingest_declaration(changed)
    assert result["changes"]["changed"] == ["atlas/search"]
    assert result["changes"]["removed"] == ["atlas/list_spaces"]
    assert [e["name"] for e in opt.compact_index()] == ["search"]
    assert opt.compact_index()[0]["schema_hash"] != old_hash
    assert opt.full_schema("atlas", "list_spaces") is None
    full = opt.full_schema("atlas", "search")
    assert full is not None and "limit" in full["inputSchema"]["properties"]
    # The removed tool's schema copy is gone from the catalog.
    canonical = json.dumps(
        DECLARATION["tools"][1]["inputSchema"], sort_keys=True, separators=(",", ":")
    )
    removed_schema_id = "sch_" + hashlib.sha256(canonical.encode()).hexdigest()[:32]
    assert opt.catalog.get(removed_schema_id) is None
    # Re-declaring the same contract again changes nothing.
    again = opt.ingest_declaration(changed)
    assert again["changes"] == {"added": [], "changed": [], "removed": []}


def test_index_records_keyed_by_server_and_name():
    index = ToolIndex()
    index.update({"tools": [{"name": "ping", "inputSchema": {"type": "object"}}]}, server="a")
    index.update({"tools": [{"name": "ping", "inputSchema": {"type": "object"}}]}, server="b")
    assert len(index.compact()) == 2
    assert index.lookup("a", "ping") is not None and index.lookup("c", "ping") is None


# --- projection: allowlist, size limits, pagination, metadata -------------


def test_allowlist_drops_fields_and_flags_omission():
    result = project_response(
        SEARCH_STDOUT,
        ResponseProjectionPolicy(allow_fields=("results", "total"), max_chars=10_000),
    )
    assert set(result.content) == {"results", "total"}
    assert result.metadata["omitted"] == ["trace"]
    assert result.omitted_data is True
    assert result.metadata["truncated"] is True
    assert result.metadata["total"] == 12


def test_lossless_projection_needs_no_recovery_and_is_not_truncated():
    result = project_response(
        {"a": 1, "b": [1, 2, 3]},
        ResponseProjectionPolicy(allow_fields=None, max_chars=10_000),
    )
    assert result.content == {"a": 1, "b": [1, 2, 3]}
    assert result.metadata["truncated"] is False
    assert result.metadata["omitted"] == []
    assert result.metadata["next_cursor"] is None
    assert result.omitted_data is False


def test_max_fields_and_pagination_with_next_cursor():
    items = [{"id": i} for i in range(10)]
    page = project_response({"items": items, "total": 10}, ResponseProjectionPolicy(), page_size=4)
    assert page.content["items"] == items[:4]
    assert page.metadata["total"] == 10
    assert page.metadata["omitted_items"] == 6
    assert page.metadata["next_cursor"] is not None
    seen = list(page.content["items"])
    cursor = page.metadata["next_cursor"]
    while cursor:
        nxt = project_response(
            {"items": items, "total": 10}, ResponseProjectionPolicy(), cursor=cursor, page_size=4
        )
        seen.extend(nxt.content["items"])
        # Every page flags what it left out of this page, never more.
        assert nxt.metadata["omitted_items"] == len(items) - len(nxt.content["items"])
        cursor = nxt.metadata["next_cursor"]
    assert seen == items  # full round trip through the cursor
    limited = project_response({"items": items}, ResponseProjectionPolicy(max_fields=3))
    assert len(limited.content["items"]) == 3
    assert limited.metadata["omitted_items"] == 7
    assert limited.metadata["next_cursor"] is not None
    with pytest.raises(ValueError):
        project_response({"items": items}, ResponseProjectionPolicy(), cursor="not-a-cursor")
    with pytest.raises(ValueError):
        project_response({"items": items}, ResponseProjectionPolicy(), page_size=0)


def test_max_chars_keeps_fields_whole_and_flags_every_drop():
    content = {"a": "x" * 300, "b": "y" * 300, "items": [{"v": "z" * 60} for _ in range(20)]}
    result = project_response(content, ResponseProjectionPolicy(max_chars=700))
    encoded = json.dumps(
        {"content": result.content, "metadata": result.metadata}, ensure_ascii=False
    )
    assert len(encoded) <= 700
    assert result.content["a"] == "x" * 300  # kept whole, never cut
    assert result.omitted_data is True  # size pass alone triggers recovery
    assert result.metadata["truncated"] is True
    assert result.metadata["summary"]
    # Every dropped top-level field is named; every dropped item is counted.
    for key in content:
        if key not in result.content:
            assert key in result.metadata["omitted"]
    remaining = len(result.content.get("items", []))
    assert result.metadata["omitted_items"] == 20 - remaining


def test_service_projection_stores_original_for_recovery():
    store = _store()
    opt = McpContextOptimizer(_enabled(), store=store, tenant_id="tenant-a")
    outcome = opt.project_tool_response(
        "atlas",
        "search",
        SEARCH_STDOUT,
        policy=ResponseProjectionPolicy(allow_fields=("results", "total"), max_chars=10_000),
    )
    assert outcome.applied is True
    assert outcome.reason == "applied_projected"
    assert outcome.recovery_ref is not None and outcome.recovery_ref.startswith("rec_")
    assert outcome.metadata["recovery_ref"] == outcome.recovery_ref
    stored = store.get("tenant-a", outcome.recovery_ref)
    assert json.loads(stored.content) == SEARCH_STDOUT
    # Tenant boundary: another tenant cannot read it.
    with pytest.raises(RecoveryTenantMismatch):
        store.get("tenant-b", outcome.recovery_ref)
    with pytest.raises(RecoveryNotFound):
        store.get("tenant-a", "rec_does_not_exist")


def test_pagination_omission_is_recoverable_in_full():
    store = _store()
    opt = McpContextOptimizer(_enabled(), store=store, tenant_id="tenant-a")
    outcome = opt.project_tool_response(
        "atlas", "search", SEARCH_STDOUT, policy=ResponseProjectionPolicy(), page_size=5
    )
    assert outcome.applied is True and outcome.recovery_ref is not None
    assert len(outcome.content["results"]) == 5
    assert outcome.metadata["next_cursor"] is not None
    assert json.loads(store.get("tenant-a", outcome.recovery_ref).content) == SEARCH_STDOUT


def test_service_lossless_projection_has_no_recovery_ref():
    store = _store()
    opt = McpContextOptimizer(_enabled(), store=store, tenant_id="tenant-a")
    outcome = opt.project_tool_response(
        "atlas", "search", {"a": 1}, policy=ResponseProjectionPolicy(max_chars=10_000)
    )
    assert outcome.applied is True
    assert outcome.reason == "applied_lossless"
    assert outcome.recovery_ref is None
    assert store.stats()["entries"] == 0


class _FailingStore:
    def put(self, *args: Any, **kwargs: Any) -> Any:
        raise RecoveryStorageError("down")

    def get(self, *args: Any, **kwargs: Any) -> Any:
        raise RecoveryStorageError("down")

    def delete(self, *args: Any, **kwargs: Any) -> bool:
        return False

    def stats(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return {}


@pytest.mark.parametrize(
    "store_kind,tenant",
    [("none", "tenant-a"), ("failing", "tenant-a"), ("real", None)],
    ids=["no-store", "store-fails", "no-tenant"],
)
def test_omitting_projection_without_recovery_returns_original(
    store_kind: str, tenant: Any
) -> None:
    if store_kind == "none":
        store: Any = None
    elif store_kind == "failing":
        store = _FailingStore()
    else:
        store = _store()
    opt = McpContextOptimizer(_enabled(), store=store, tenant_id=tenant)
    outcome = opt.project_tool_response(
        "atlas",
        "search",
        SEARCH_STDOUT,
        policy=ResponseProjectionPolicy(allow_fields=("results",), max_chars=10_000),
    )
    assert outcome.applied is False
    assert outcome.reason == "recovery_unavailable"
    assert outcome.recovery_ref is None
    assert outcome.metadata == {}
    assert outcome.content == SEARCH_STDOUT  # unprojected original


# --- admin routes ----------------------------------------------------------


def _client(settings: McpOptimizerSettings | None, *, recovery_enabled: bool = True) -> TestClient:
    app = FastAPI()
    app.include_router(mcp_router)
    intelligence = ContextIntelligenceSettings(
        enabled=True,
        recovery={"enabled": recovery_enabled},
        mcp_optimizer=settings or McpOptimizerSettings(),
    )
    gateway = type("G", (), {})()
    gateway.config = type("Cfg", (), {"context_intelligence": intelligence})()
    app.state.gateway = gateway
    app.state.recovery_store = _store()
    app.dependency_overrides[require_admin_key] = lambda: "admin"
    return TestClient(app)


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("get", "/internal/context/mcp/tools", None),
        ("get", "/internal/context/mcp/tools/atlas/search/schema", None),
        ("post", "/internal/context/mcp/declare", {"server": "atlas", "tools": []}),
        (
            "post",
            "/internal/context/mcp/responses/project",
            {"server": "atlas", "tool": "search", "content": {}},
        ),
    ],
)
def test_mcp_routes_require_admin_key(
    monkeypatch: pytest.MonkeyPatch, method: str, path: str, body: Any
) -> None:
    app = FastAPI()
    app.include_router(mcp_router)
    client = TestClient(app)
    call = getattr(client, method)
    # No admin key configured -> unavailable (503); never an open route.
    response = call(path, json=body) if body is not None else call(path)
    assert response.status_code == 503
    # With a configured admin key but no/incorrect credential -> 401.
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "admin-test-key-0123456789")
    response = call(path, json=body) if body is not None else call(path)
    assert response.status_code == 401
    wrong = {"Authorization": "Bearer wrong"}
    response = (
        call(path, json=body, headers=wrong) if body is not None else call(path, headers=wrong)
    )
    assert response.status_code == 401


def test_routes_disabled_are_passthrough_and_enabled_flow_works() -> None:
    disabled = _client(McpOptimizerSettings())
    r = disabled.post(
        "/internal/context/mcp/declare", json={"server": "atlas", "tools": DECLARATION["tools"]}
    )
    assert r.json()["applied"] is False
    assert r.json()["tools"] == DECLARATION["tools"]
    assert disabled.get("/internal/context/mcp/tools").json() == {"enabled": False, "tools": []}
    assert disabled.get("/internal/context/mcp/tools/atlas/search/schema").status_code == 404
    r = disabled.post(
        "/internal/context/mcp/responses/project",
        json={
            "server": "atlas",
            "tool": "search",
            "content": SEARCH_STDOUT,
            "allow_fields": ["total"],
        },
    )
    assert r.json()["applied"] is False and r.json()["content"] == SEARCH_STDOUT

    client = _client(_enabled(max_response_chars=10_000))
    declared = client.post(
        "/internal/context/mcp/declare", json={"server": "atlas", "tools": DECLARATION["tools"]}
    )
    assert declared.status_code == 200
    assert sorted(declared.json()["changes"]["added"]) == ["atlas/list_spaces", "atlas/search"]
    tools = client.get("/internal/context/mcp/tools").json()["tools"]
    search = next(t for t in tools if t["name"] == "search")
    assert "inputSchema" not in search  # compact index only, no full schema
    schema = client.get("/internal/context/mcp/tools/atlas/search/schema").json()
    assert schema["inputSchema"] == DECLARATION["tools"][0]["inputSchema"]
    assert schema["schema_id"].startswith("sch_")
    assert client.get("/internal/context/mcp/tools/atlas/nope/schema").status_code == 404
    projected = client.post(
        "/internal/context/mcp/responses/project",
        json={
            "server": "atlas",
            "tool": "search",
            "content": SEARCH_STDOUT,
            "tenant_id": "tenant-a",
            "allow_fields": ["results", "total"],
            "max_chars": 10_000,
        },
    ).json()
    assert projected["applied"] is True
    assert projected["metadata"]["truncated"] is True
    assert projected["metadata"]["omitted"] == ["trace"]
    ref = projected["recovery_ref"]
    assert ref and ref.startswith("rec_")
    original = client.app.state.recovery_store.get("tenant-a", ref)  # type: ignore[attr-defined]
    assert json.loads(original.content) == SEARCH_STDOUT
    # Without recovery enabled the projection falls back to the original.
    no_recovery = _client(_enabled(), recovery_enabled=False)
    no_recovery.post(
        "/internal/context/mcp/declare", json={"server": "atlas", "tools": DECLARATION["tools"]}
    )
    fallback = no_recovery.post(
        "/internal/context/mcp/responses/project",
        json={
            "server": "atlas",
            "tool": "search",
            "content": SEARCH_STDOUT,
            "tenant_id": "tenant-a",
            "allow_fields": ["total"],
        },
    ).json()
    assert fallback["applied"] is False and fallback["content"] == SEARCH_STDOUT
    bad = client.post(
        "/internal/context/mcp/responses/project",
        json={"server": "atlas", "tool": "search", "content": SEARCH_STDOUT, "cursor": "bogus"},
    )
    assert bad.status_code == 422


# --- optional proxy hook ---------------------------------------------------


def _proxy(forward: Any) -> ToolCallProxy:
    return ToolCallProxy(
        enabled=True,
        servers=[ServerSpec(name="atlas", command="atlas-mcp")],
        policy=FirewallPolicy(allow=frozenset({"search", "delete_everything"})),
        audit=InMemoryAuditSink(),
        project_id="p",
        seat_id="s",
        forward=forward,
    )


def test_proxy_hook_is_opt_in_and_never_changes_decisions():
    store = _store()
    base = _proxy(lambda server, tool, args: SEARCH_STDOUT)

    # Optimizer enabled but proxy_enabled false (default): verbatim.
    off_opt = McpContextOptimizer(_enabled(allow_fields=["total"]), store=store, tenant_id="t")
    off = attach_projection(base, off_opt)
    assert off.active is False
    decision, result = off.call("atlas", "search", {})
    assert decision.allowed and result == SEARCH_STDOUT

    on_opt = McpContextOptimizer(
        _enabled(proxy_enabled=True, allow_fields=["results", "total"], max_response_chars=10_000),
        store=store,
        tenant_id="t",
    )
    on = attach_projection(base, on_opt)
    assert on.active is True
    decision, result = on.call("atlas", "search", {})
    assert decision.allowed is True
    assert result["content"] == {"results": SEARCH_STDOUT["results"], "total": 12}
    assert result["metadata"]["truncated"] is True
    assert result["metadata"]["recovery_ref"].startswith("rec_")
    assert json.loads(store.get("t", result["metadata"]["recovery_ref"]).content) == SEARCH_STDOUT
    # A refusal passes through untouched (no projection, no recovery object).
    entries = store.stats()["entries"]
    refused, none = on.call("atlas", "not_allowed", {})
    assert refused.allowed is False and none is None
    assert store.stats()["entries"] == entries


# --- benchmark / skills / docs ---------------------------------------------


def test_benchmark_fixture_present_scrubbed_and_all_cases_correct():
    raw = CASES.read_text(encoding="utf-8")
    for secret_prefix in ("ghp_", "sk-", "AKIA", "Bearer "):
        assert secret_prefix not in raw
    cases = load_cases(CASES)
    assert len(cases) >= 4
    report = run_benchmark(cases, repeats=3)
    assert report["totals"]["all_correct"] is True
    for row in report["cases"]:
        assert row["correct"] is True, row
        assert row["compact_tokens"] < row["baseline_tokens"]
        if row["truncated"]:
            assert row["recovery_ref_present"] is True
        else:
            assert row["recovery_ref_present"] is False


def test_recorded_benchmark_matches_fresh_run():
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    fresh = run_benchmark(load_cases(CASES), repeats=3)
    assert recorded["totals"]["all_correct"] is True
    assert fresh["totals"]["all_correct"] is True
    for rec_row, new_row in zip(recorded["cases"], fresh["cases"], strict=True):
        for key in (
            "name",
            "baseline_tokens",
            "compact_tokens",
            "alternative_tokens",
            "correctness",
        ):
            assert rec_row[key] == new_row[key], (rec_row["name"], key)
    for key in (
        "baseline_tokens",
        "compact_tokens",
        "alternative_tokens",
        "tokens_saved_vs_baseline",
    ):
        assert recorded["totals"][key] == fresh["totals"][key]


def test_portable_mcp_skill_and_docs_present():
    skill = ROOT / "src/sabiroute/harness/skill_packs/sabiroute-mcp-optimizer/SKILL.md"
    text = skill.read_text(encoding="utf-8")
    assert "name: sabiroute-mcp-optimizer" in text
    needles = (
        "/internal/context/mcp/tools",
        "/internal/context/recovery/retrieve",
        "mcp_optimizer",
        "recovery_ref",
    )
    for needle in needles:
        assert needle in text
    doc = (ROOT / "docs/scie-07-mcp-optimizer.md").read_text(encoding="utf-8")
    for needle in (
        "off by default",
        "next_cursor",
        "truncated",
        "schema_id",
        "tool_firewall_proxy",
    ):
        assert needle in doc


# --- r1 review regressions --------------------------------------------------


def test_empty_server_envelope_removes_that_servers_last_tools():
    opt = McpContextOptimizer(_enabled())
    opt.ingest_declaration({"server": {"name": "a"}, "tools": [DECLARATION["tools"][1]]})
    result = opt.ingest_declaration({"server": {"name": "a"}, "tools": []})
    assert result["changes"]["removed"] == ["a/list_spaces"]
    assert opt.compact_index() == []
    assert opt.full_schema("a", "list_spaces") is None
    assert opt.catalog.stats()["bindings"] == 0
    # A bare empty list with no scope still changes nothing.
    assert opt.ingest_declaration([])["changes"] == {"added": [], "changed": [], "removed": []}


def test_version_and_description_changes_are_detected_as_changed():
    opt = McpContextOptimizer(_enabled())
    base = {"server": {"name": "a"}, "tools": [DECLARATION["tools"][1]]}
    opt.ingest_declaration(base)
    bumped = {"server": {"name": "a"}, "tools": [dict(DECLARATION["tools"][1], version="9")]}
    assert opt.ingest_declaration(bumped)["changes"]["changed"] == ["a/list_spaces"]
    assert opt.compact_index()[0]["version"] == "9"
    reworded = {
        "server": {"name": "a"},
        "tools": [dict(DECLARATION["tools"][1], version="9", description="Lists every space.")],
    }
    assert opt.ingest_declaration(reworded)["changes"]["changed"] == ["a/list_spaces"]
    assert opt.compact_index()[0]["description"] == "Lists every space."
    assert opt.full_schema("a", "list_spaces")["description"] == "Lists every space."


def test_removed_tool_is_reactivated_when_declared_again():
    opt = McpContextOptimizer(_enabled())
    a, b = DECLARATION["tools"]
    opt.ingest_declaration({"server": {"name": "a"}, "tools": [a, b]})
    removed = opt.ingest_declaration({"server": {"name": "a"}, "tools": [b]})
    assert removed["changes"]["removed"] == ["a/search"]
    assert opt.full_schema("a", "search") is None
    back = opt.ingest_declaration({"server": {"name": "a"}, "tools": [a, b]})
    assert back["changes"] == {"added": ["a/search"], "changed": [], "removed": []}
    states = {e["name"]: e["state"] for e in opt.compact_index()}
    assert states == {"search": "active", "list_spaces": "active"}
    full = opt.full_schema("a", "search")
    assert full is not None and full["inputSchema"] == a["inputSchema"]


def test_server_name_with_slash_unbinds_the_right_catalog_binding():
    opt = McpContextOptimizer(_enabled())
    x = {"name": "x", "inputSchema": {"type": "object"}}
    y = {"name": "y", "inputSchema": {"type": "object"}}
    opt.ingest_declaration({"server": {"name": "a/b"}, "tools": [x]})
    result = opt.ingest_declaration({"server": {"name": "a/b"}, "tools": [y]})
    assert result["changes"] == {"added": ["a/b/y"], "changed": [], "removed": ["a/b/x"]}
    assert opt.catalog.binding("a/b", "x") is None and opt.catalog.binding("a", "b/x") is None
    assert opt.full_schema("a/b", "x") is None
    stats = opt.catalog.stats()
    assert stats == {"schemas": 1, "bindings": 1, "deduplicated": 0}


def test_full_schema_returns_complete_description_per_tool():
    opt = McpContextOptimizer(_enabled())
    shared = {"type": "object", "properties": {"id": {"type": "string"}}}
    opt.ingest_declaration(
        {
            "server": {"name": "a"},
            "tools": [
                {
                    "name": "one",
                    "description": "First tool. Full second sentence.",
                    "inputSchema": shared,
                },
                {
                    "name": "two",
                    "description": "Second tool description only.",
                    "inputSchema": shared,
                },
            ],
        }
    )
    index = {e["name"]: e for e in opt.compact_index()}
    assert index["one"]["description_truncated"] is True
    one = opt.full_schema("a", "one")
    two = opt.full_schema("a", "two")
    assert one["description"] == "First tool. Full second sentence."
    assert two["description"] == "Second tool description only."
    assert one["schema_id"] == two["schema_id"]  # schema shared, descriptions not


def test_changed_tool_prunes_its_old_schema_copy_and_stats_stay_non_negative():
    opt = McpContextOptimizer(_enabled())
    old_schema = {"type": "object", "properties": {"q": {"type": "string"}}}
    new_schema = {
        "type": "object",
        "properties": {"q": {"type": "string"}, "n": {"type": "integer"}},
    }
    opt.ingest_declaration(
        {"server": {"name": "a"}, "tools": [{"name": "x", "inputSchema": old_schema}]}
    )
    old_id = opt.full_schema("a", "x")["schema_id"]
    assert opt.catalog.stats() == {"schemas": 1, "bindings": 1, "deduplicated": 0}
    opt.ingest_declaration(
        {"server": {"name": "a"}, "tools": [{"name": "x", "inputSchema": new_schema}]}
    )
    assert opt.catalog.get(old_id) is None
    stats = opt.catalog.stats()
    assert stats == {"schemas": 1, "bindings": 1, "deduplicated": 0}
    assert stats["deduplicated"] >= 0


def test_oversized_scalar_passes_through_instead_of_bypassing_size_limit():
    content = {"a": "x" * 5000}
    result = project_response(content, ResponseProjectionPolicy(max_chars=500))
    assert result.content == content  # original, nothing cut or emptied
    assert result.omitted_data is False
    assert result.metadata["truncated"] is False
    assert result.metadata["size_limit_exceeded"] is True
    assert result.metadata.get("summary") is None


def test_size_fallback_never_widens_allowlisted_or_paged_projection():
    sensitive = {"secret": "SENSITIVE", "huge": "x" * 5000}
    # Allowlist + oversized scalar: disallowed field must not come back.
    r = project_response(sensitive, ResponseProjectionPolicy(allow_fields=("huge",), max_chars=500))
    assert "secret" not in r.content and set(r.content) == {"huge"}
    assert r.metadata["omitted"] == ["secret"]
    assert r.metadata["truncated"] is True and r.metadata["size_limit_exceeded"] is True
    assert r.omitted_data is True
    # Paging + size limit: paged items and the disallowed sibling stay out.
    paged = {"items": [1, 2, 3], "sibling": "S"}
    p = project_response(paged, ResponseProjectionPolicy(max_fields=1, max_chars=50), page_size=1)
    assert "sibling" not in p.content
    assert p.content["items"] in ([], [1])
    assert p.metadata["omitted"] == ["sibling"]
    assert p.metadata["truncated"] is True and p.metadata["size_limit_exceeded"] is True
    assert p.omitted_data is True
    # Never a cursor that skips an item the budget dropped.
    assert p.metadata["next_cursor"] is None or p.content["items"] == [1]


def test_service_size_fallback_returns_recovery_ref_and_original():
    store = _store()
    opt = McpContextOptimizer(_enabled(), store=store, tenant_id="t")
    sensitive = {"secret": "SENSITIVE", "huge": "x" * 5000}
    outcome = opt.project_tool_response(
        "a", "t", sensitive, policy=ResponseProjectionPolicy(allow_fields=("huge",), max_chars=500)
    )
    assert outcome.applied is True and outcome.reason == "applied_projected"
    assert "secret" not in outcome.content
    assert outcome.recovery_ref and outcome.metadata["recovery_ref"] == outcome.recovery_ref
    assert json.loads(store.get("t", outcome.recovery_ref).content) == sensitive
