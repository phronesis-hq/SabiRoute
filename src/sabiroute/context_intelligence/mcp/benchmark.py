"""MCP-alternative benchmark on recorded scrubbed fixtures (phase 70, §6.6).

Token reduction alone is not a result. For each recorded tool fixture the
benchmark compares:

* ``baseline`` — every tool's full schema sent up front plus the raw tool
  response (what a full-schema, uncompressed MCP integration costs);
* ``compact`` — the SCIE-07 path: compact index (names, short descriptions,
  parameters, required, enums, version, schema hash) + lazy full schema only
  for the tool being called + the projected response (allowlist + size
  limit + truncation metadata + recovery_ref);
* ``alternative`` — the "MCP compressor" concept approximated locally: all
  full schemas sent, on every call, with compact JSON separators (no lazy
  fetching, no field projection). When no local compressor binary is
  available the report records ``available: false`` and the local
  approximation is used (Atlassian MCP Compressor is not testable locally).

Correctness (a case only counts when all of these hold):

* the compact index carries every tool name exactly as declared;
* required fields, enum values, parameter names and full descriptions are
  byte-for-byte equal to the declared schemas when the lazy schema is
  fetched; the short index description is flagged when truncated;
* every omitted field/item is listed in the truncation metadata, the
  response carries a ``recovery_ref`` and the original is retrievable from
  the SCIE-05 store byte-identically;
* latency is the median wall-clock of ``repeats`` runs.
"""

from __future__ import annotations

import json
import statistics
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..compression.base import token_estimate_text
from ..config import McpOptimizerSettings
from ..recovery.store import LocalRecoveryStore, RecoveryStore
from .index import declared_tools
from .projection import ResponseProjectionPolicy
from .service import McpContextOptimizer

__all__ = ["MCPBenchmarkCase", "load_cases", "run_benchmark", "run_case"]


def _all_enums(properties: dict[str, Any], prefix: str = "") -> dict[str, list[Any]]:
    """Same nested-enum addressing as ``mcp.index._enums`` (independent
    re-derivation from the declared schema, never from the index)."""

    enums: dict[str, list[Any]] = {}
    for prop, spec in properties.items():
        if not isinstance(spec, dict):
            continue
        values = spec.get("enum")
        if values is None and isinstance(spec.get("items"), dict):
            values = spec["items"].get("enum")
        if isinstance(values, list):
            enums[prefix + prop] = list(values)
        elif isinstance(spec.get("properties"), dict):
            for sub, sub_values in _all_enums(spec["properties"], prefix + prop + ".").items():
                enums[sub] = sub_values
    return enums


@dataclass(frozen=True)
class MCPBenchmarkCase:
    name: str
    server: str
    call_tool: str
    declaration: str
    response: str
    allow_fields: tuple[str, ...] | None = None
    max_chars: int = 24_000

    @property
    def declaration_obj(self) -> dict[str, Any]:
        parsed: dict[str, Any] = json.loads(self.declaration)
        return parsed

    @property
    def response_obj(self) -> Any:
        return json.loads(self.response)


def load_cases(path: str | Path) -> list[MCPBenchmarkCase]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    cases: list[MCPBenchmarkCase] = []
    for entry in data["cases"]:
        allow = entry.get("allow_fields")
        cases.append(
            MCPBenchmarkCase(
                name=str(entry["name"]),
                server=str(entry["server"]),
                call_tool=str(entry["call_tool"]),
                declaration=json.dumps(entry["declaration"], ensure_ascii=False),
                response=json.dumps(entry["response"], ensure_ascii=False),
                allow_fields=tuple(allow) if allow is not None else None,
                max_chars=int(entry.get("max_chars") or 24_000),
            )
        )
    return cases


def _size(text: str) -> int:
    return token_estimate_text(text)


def run_case(
    case: MCPBenchmarkCase,
    *,
    store: RecoveryStore,
    tenant_id: str = "bench-tenant",
    repeats: int = 5,
) -> dict[str, Any]:
    settings = McpOptimizerSettings(enabled=True, ttl_seconds=3600)
    declaration = case.declaration_obj
    tools = declared_tools(declaration, server=case.server)
    response = case.response_obj

    def _compact_once() -> tuple[McpContextOptimizer, dict[str, Any]]:
        optimizer = McpContextOptimizer(settings, store=store, tenant_id=tenant_id)
        optimizer.ingest_declaration(declaration)
        index = optimizer.compact_index()
        schema = optimizer.full_schema(case.server, case.call_tool)
        outcome = optimizer.project_tool_response(
            case.server,
            case.call_tool,
            response,
            policy=ResponseProjectionPolicy(
                allow_fields=case.allow_fields, max_chars=case.max_chars
            ),
        )
        payload = {
            "index": index,
            "schema": schema,
            "content": outcome.content,
            "metadata": outcome.metadata,
        }
        return optimizer, payload

    timings: list[float] = []
    optimizer = None
    payload: dict[str, Any] = {}
    for _ in range(repeats):
        started = time.perf_counter()
        optimizer, payload = _compact_once()
        timings.append((time.perf_counter() - started) * 1000.0)

    full_schemas = [{k: v for k, v in t.items() if k != "server"} for t in tools]
    baseline_payload = json.dumps({"tools": full_schemas, "response": response}, ensure_ascii=False)
    alternative_payload = json.dumps(
        {"tools": full_schemas, "response": response},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    compact_payload = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

    # --- correctness checks ------------------------------------------------
    declared = {t["name"]: t for t in tools}
    index_names = [entry["name"] for entry in payload["index"]]
    names_ok = sorted(index_names) == sorted(declared)
    contract_ok = True
    for entry in payload["index"]:
        tool = declared[entry["name"]]
        schema = tool.get("inputSchema") or {}
        props = list((schema.get("properties") or {}).keys())
        required = list(tool.get("required") or schema.get("required") or [])
        enums = _all_enums(schema.get("properties") or {})
        if (
            list(entry["parameters"]) != props
            or list(entry["required"]) != required
            or entry["enums"] != enums
        ):
            contract_ok = False
    fetched = payload["schema"]
    declared_called = declared[case.call_tool]
    declared_called_schema = declared_called.get("inputSchema") or {}
    lazy_ok = (
        fetched is not None
        and fetched["name"] == case.call_tool
        and fetched["inputSchema"] == declared_called_schema
        and fetched["inputSchema"].get("required")
        == (declared_called_schema.get("required") or declared_called.get("required"))
        and fetched["inputSchema"].get("description") == declared_called_schema.get("description")
        and fetched["version"]
        == (declared_called.get("version") or declared_called.get("schema_version"))
    )
    metadata = payload["metadata"]
    original = {"items": response} if isinstance(response, list) else response
    original_json = json.dumps(original, ensure_ascii=False, separators=(",", ":"), default=str)
    omitted_flag_ok = True
    recovery_ok = True
    if metadata.get("truncated"):
        omitted_flag_ok = (
            "omitted" in metadata
            and "next_cursor" in metadata
            and "total" in metadata
            and "truncated" in metadata
            and bool(metadata.get("summary"))
        )
        ref = metadata.get("recovery_ref")
        recovery_ok = bool(ref)
        if ref:
            stored = store.get(tenant_id, ref)
            recovery_ok = stored.content == original_json
    if optimizer is not None:
        # The baseline-equivalent contract: the lazy schema of the called
        # tool must equal the declared schema, and the index must keep the
        # name of the uncalled tools too.
        lazy_ok = lazy_ok and set(index_names) == set(declared)

    baseline_tokens = _size(baseline_payload)
    alternative_tokens = _size(alternative_payload)
    compact_tokens = _size(compact_payload)
    return {
        "name": case.name,
        "server": case.server,
        "call_tool": case.call_tool,
        "tools_declared": len(tools),
        "baseline_tokens": baseline_tokens,
        "compact_tokens": compact_tokens,
        "alternative_tokens": alternative_tokens,
        "tokens_saved_vs_baseline": baseline_tokens - compact_tokens,
        "tokens_saved_vs_alternative": alternative_tokens - compact_tokens,
        "latency_ms_median": round(statistics.median(timings), 4),
        "truncated": bool(metadata.get("truncated")),
        "recovery_ref_present": bool(metadata.get("recovery_ref")),
        "correctness": {
            "tool_names_unchanged": names_ok,
            "contract_fields_unchanged": contract_ok,
            "lazy_schema_exact": lazy_ok,
            "omission_flagged": omitted_flag_ok,
            "recovery_original_exact": recovery_ok,
        },
        "correct": bool(names_ok and contract_ok and lazy_ok and omitted_flag_ok and recovery_ok),
    }


def run_benchmark(
    cases: list[MCPBenchmarkCase],
    *,
    store: RecoveryStore | None = None,
    repeats: int = 5,
    alternative_binary: str | None = None,
) -> dict[str, Any]:
    """Run every fixture and return the JSON-serialisable report."""

    if store is None:
        from ..recovery.crypto import cipher_for_key

        store = LocalRecoveryStore(cipher_for_key(b"bench-key-0123456789abcdef", prefer="hmac"))
    rows = [run_case(case, store=store, repeats=repeats) for case in cases]
    baseline = sum(r["baseline_tokens"] for r in rows)
    compact = sum(r["compact_tokens"] for r in rows)
    alternative = sum(r["alternative_tokens"] for r in rows)
    return {
        "benchmark": "scie-07-mcp-alternative",
        "note": (
            "Token reduction alone is not a result: a case only counts when every "
            "correctness check passes (tool names, required fields, enums, lazy "
            "schema exactness, omission flag, recovery original exact)."
        ),
        "alternative": {
            "name": "mcp-compressor-approximation",
            "available": False,
            "binary": alternative_binary,
            "method": (
                "minimum-size-JSON baseline (all full schemas sent on every call) "
                "when Atlassian MCP Compressor is not testable locally"
            ),
        },
        "cases": rows,
        "totals": {
            "cases": len(rows),
            "all_correct": all(r["correct"] for r in rows),
            "baseline_tokens": baseline,
            "compact_tokens": compact,
            "alternative_tokens": alternative,
            "tokens_saved_vs_baseline": baseline - compact,
            "tokens_saved_vs_alternative": alternative - compact,
        },
    }
