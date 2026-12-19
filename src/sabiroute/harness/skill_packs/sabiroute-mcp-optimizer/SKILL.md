---
name: sabiroute-mcp-optimizer
description: Configure and troubleshoot SabiRoute SCIE MCP context optimization — compact tool index, lazy full-schema retrieval, schema deduplication, response projection with truncation metadata and recovery.
---

# SabiRoute MCP optimizer (SCIE-07)

Use this skill when configuring or troubleshooting SabiRoute's MCP context
optimizer. It only describes what the gateway/API already exposes: the
optimizer is an optional integration boundary and never rewrites a tool's
contract. SCIE core does not require MCP.

## Ground rules

- **Off by default.** A deployment without `context_intelligence.mcp_optimizer`
  (or with `enabled: false`) passes everything through byte-identically.
- **Contracts are never silently rewritten.** Tool names, parameter names,
  required fields, enum values and the full schema/description are byte
  copies of what the server declared (MCP `tools/list`). The compact index
  shows a first-sentence description preview, flagged `description_truncated`;
  fetch the schema for the exact text.
- **Omission is always flagged and recoverable.** A projected response
  carries `content` + `metadata` with `truncated`, `omitted` (field names),
  `omitted_items`, `total`, `next_cursor`, and `recovery_ref` (SCIE-05).
  Without a recovery store/tenant the original is returned unprojected.
- Per-route, owner-approved enablement, opt-in proxy projection:
  `proxy_enabled: true` wraps `security/tool_firewall_proxy.ToolCallProxy`
  with projection after an allowed call; refusals are never projected or
  cached and the proxy decision is unchanged.

## Configure

```yaml
context_intelligence:
  enabled: true
  mode: safe              # observe only reports; lossy projection needs recovery
  recovery:
    enabled: true
    require_recovery_for_lossy: true
  mcp_optimizer:
    enabled: true
    proxy_enabled: false  # opt-in
    allow_fields: ["results", "items", "total", "next_cursor"]   # optional default allowlist
    max_response_chars: 24000
    ttl_seconds: 3600
```

## Flow (admin key required on every route)

1. **Declare** each connected server's tools (its `tools/list` output):
   `POST /internal/context/mcp/declare` with
   `{"server": "atlas", "tools": [...]}`. Response lists `changes`
   (`added` / `changed` / `removed`) and catalog dedup stats. A tool whose
   schema hash changes is invalidated and replaced; a tool missing from a
   new declaration is marked `removed` and its full schema unbound.
2. **Discover** cheaply: `GET /internal/context/mcp/tools` returns the
   compact index — name, version, schema_hash, short description,
   parameters, required, enums — not full schemas.
3. **Fetch a full schema lazily**: `GET /internal/context/mcp/tools/{server}/{name}/schema`.
   Returns the full `inputSchema` and the complete declared `description`.
   `schema_id` (`sch_…`, a hash of the canonical schema) is shared by
   tools whose schemas are byte-identical (safe deduplication); each
   tool keeps its own full description.
   404 `tool_unknown_or_removed` means the tool was removed — re-declare.
4. **Project a tool response**: `POST /internal/context/mcp/responses/project`
   with `{"server", "tool", "content", "tenant_id", "allow_fields"?,
   "max_fields"?, "max_chars"?, "cursor"?, "page_size"?}`.
   - `truncated: true` → follow `next_cursor` for more items, or retrieve
     the full original with `POST /internal/context/recovery/retrieve`
     using the same tenant and the `recovery_ref`.
   - A list payload pages through `<list_field>`; cursors are opaque.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `enabled: false` / `applied: false`, `reason: "disabled"` | `mcp_optimizer.enabled` is false; enable it in config. |
| `tool_unknown_or_removed` on schema fetch | tool not declared yet or removed by a later declaration; re-declare. |
| `applied: false`, `reason: "recovery_unavailable"` | no recovery store, missing `tenant_id`, or store failed — original returned unprojected; check `context_intelligence.recovery` and config auth. |
| `422 invalid_projection` | bad cursor or `page_size`/`max_fields` < 1. |
| index shows a description ending in `…` | `description_truncated: true` — fetch the schema for the full text. |
| tool version/hash changed unexpectedly | caller should compare `schema_hash` / `version` in the index; a change means the server's contract changed. |

Benchmark: `docs/benchmarks/scie-07-mcp-alternative.json` and
`tests/fixtures/scie07/mcp_benchmark_cases.json`.
