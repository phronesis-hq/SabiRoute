# SCIE-07 MCP Context Optimizer (phase 70)

Replaces nothing; new doc alongside `docs/scie-06-developer-output-optimizer.md`
(linked from it and from the portable skill's benchmark pointer; not in mkdocs.yml,
same as the phase 69 doc). Spec: §6.6 MCP schema and response optimization,
§9 SCIE-07. Package: `src/sabiroute/context_intelligence/mcp/`. Optional
integration boundary: SCIE core never requires MCP; it never affects the
provider request path.

## Configuration — off by default

```yaml
context_intelligence:
  enabled: true
  mode: safe
  recovery:
    enabled: true
    require_recovery_for_lossy: true
  mcp_optimizer:
    enabled: false            # off by default: everything is byte-identical passthrough
    proxy_enabled: false      # opt-in hook around security/tool_firewall_proxy.py
    allow_fields: null        # default response allowlist (null = every declared field)
    max_response_chars: 24000 # projected response size cap (list shrinks; fields stay whole)
    ttl_seconds: null         # recovery-object TTL for omitted originals
```

A deployment without the `mcp_optimizer` block gets `McpOptimizerSettings()`
(disabled). `GET /internal/context/policies` reports the block and lists
`mcp` among the known optimizer names.

## What is built

| Concern | Where | Behaviour |
|---|---|---|
| Compact derived tool index | `mcp/index.py` `ToolIndex` | Built only from tool declarations connected servers post (`POST …/declare`, MCP `tools/list` shape). Entry: server, name, version, `schema_hash`, first-sentence description (+`description_truncated`), parameter names, required fields, enum values (nested objects addressed `parent.child`). No parallel runtime registry. |
| Contract preservation | `ToolIndex` + `SchemaCatalog` | Names, parameter names, required fields, enum values and the full schema/description are verbatim copies of the declaration — never rewritten. Only the index's one-line description is a flagged preview. |
| Lazy full-schema retrieval | `GET /internal/context/mcp/tools/{server}/{name}/schema` | Full `inputSchema` and the complete declared `description` fetched on demand only; 404 `tool_unknown_or_removed` after removal. |
| Schema deduplication | `mcp/dedup.py` `SchemaCatalog` | `schema_id = "sch_" + sha256(canonical JSON)[:32]`: identical schemas share one stored copy and one id; different definitions never share; each tool's full description is kept per binding, so tools sharing a schema never share or lose descriptions; a changed tool's old copy is pruned once unreferenced. `get` re-hashes and refuses tampered entries. |
| Version tracking / invalidation | `ToolIndex.update` | Identity is `(server, name)`. Any change to the declared contract (schema, version, description) marks the entry `changed` and replaces it; a tool missing from a later declaration (including an explicit server envelope with `tools: []`) is `removed`, its binding unbound and its schema copy pruned when unreferenced; a returning tool is re-added as `active`. Removals are passed to the catalog as structured `(server, name)` pairs, so server names containing `/` are handled. Version and hash are visible to callers. |
| Safe response projection | `mcp/projection.py` | Top-level field allowlist, `max_fields`, `max_chars` (list tail shrinks first, then trailing fields — whole JSON values only; if the limit cannot be met without cutting a value, e.g. one oversized scalar, the projection keeps its allowlist/paged result with `size_limit_exceeded: true`, `truncated: true` and `omitted_data=True` so the original is stored and `recovery_ref` returned; only a projection that restricted nothing falls back to the untouched original with `size_limit_exceeded: true`, `truncated: false` and no recovery object), list pagination with opaque `next_cursor`. |
| Truncation metadata | `truncation_metadata()` | `omitted` (field names), `omitted_items`, `total`, `next_cursor`, `truncated`, `summary`. Lossless projections (nothing omitted) are `truncated: false` and need no recovery object. |
| Recovery | `McpContextOptimizer.project_tool_response` | Any omitting projection stores the complete original through `run_with_recovery` (SCIE-05, tenant-scoped, encrypted, TTL-bound) and returns `recovery_ref`. No store / no tenant / store failure → original returned unprojected (`reason: recovery_unavailable`). |
| Admin routes | `mcp/api.py`, registered in `main.py` | `POST …/mcp/declare`, `GET …/mcp/tools`, `GET …/mcp/tools/{server}/{name}/schema`, `POST …/mcp/responses/project`. All behind `require_admin_key`. Disabled → passthrough / empty index / 404. |
| Optional proxy hook | `mcp/proxy.py` `attach_projection` | Wraps `security.tool_firewall_proxy.ToolCallProxy` (not modified). Active only when `enabled` **and** `proxy_enabled`. Projects the result of an allowed call after the decision; refusals are never projected or cached; decision unchanged. Default off. |
| Portable skill | `src/sabiroute/harness/skill_packs/sabiroute-mcp-optimizer/SKILL.md` | Configure and troubleshoot progressive MCP discovery; catalog pins updated to six builtin skills. |

## Benchmark — MCP alternative

Fixtures: `tests/fixtures/scie07/mcp_benchmark_cases.json` — 4 recorded,
scrubbed declarations and responses (atlas search/fetch, billing invoice
search paged, notionlike 18-tool block server). No credentials.
Recorded result: `docs/benchmarks/scie-07-mcp-alternative.json`.

| Case | Baseline tokens | Compact tokens | Alternative tokens | Correct |
|---|---:|---:|---:|:---:|
| atlas_search_projected | 22591 | 4954 | 21973 | yes |
| atlas_fetch_document | 6691 | 2802 | 6523 | yes |
| billing_search_invoices_paged | 19233 | 7318 | 18548 | yes |
| notionlike_blocks_projected | 15703 | 8960 | 14698 | yes |
| **Total** | **64218** | **24034** | **61742** | all |

* baseline = all full schemas up front + raw response;
* alternative = "MCP compressor" concept approximated locally as minimum-size
  JSON with all schemas sent on every call (`available: false` recorded:
  Atlassian MCP Compressor is not testable locally);
* compact = SCIE-07: index + one lazy schema + projected response.

Token reduction alone is not a result: every case also passes correctness —
tool names unchanged, parameter/required/enum contract byte-equal, lazy
schema byte-equal to the declaration (including version), omission flagged,
and the stored original retrievable byte-identically. Every case in the
current run projects something (response size cap, allowlist or paging) and
carries a `recovery_ref`.

## Tests

`tests/test_scie_07_mcp_optimizer.py` (37 tests) — defaults off, disabled byte-identical
passthrough (service and routes), contract fidelity against every fixture
declaration, schema dedup safety/integrity/pruning, changed + removed
invalidation, server-scoped identity, allowlist, lossless projection,
max_fields + cursor pagination round trip, max_chars whole-field drops,
recovery original exact + tenant boundary, paginated omission recoverable,
lossless needs no recovery, no store / failing store / no tenant → original,
admin auth on all four routes, enabled route flow, opt-in proxy hook (off by
default, refusals untouched), benchmark fixture scrubbed + all correct,
recorded benchmark == fresh run, portable skill and docs present; r1 regressions: empty server envelope removes the last tool, version/description change detected, removed tool reactivated, server name with `/` unbinds the right binding, full description returned per tool, changed tool prunes its old schema copy (non-negative stats), oversized scalar passes through instead of bypassing `max_chars`, size-limit fallback never widens an allowlisted/paged projection (keeps projection, flags `size_limit_exceeded`, returns recovery_ref).
