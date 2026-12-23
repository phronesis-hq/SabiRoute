# PL-1 MCP Server - Spec Draft Evidence (2026-12-23)

**State:** scope spec drafted only (rev 0, then rev 1 per owner revision). No implementation,
no `plugins/sabiroute-mcp/` folder, no change to `plugins/index.json` or `plugins/README.md`,
no commit/push/branch/rebase/merge.

**Spec:** `docs/planning/plugins/PL-1_MCP_SERVER_BUILD_SPEC.md` (new file, untracked).

## Revision 1 (2026-12-23) - owner revision applied

| Decision | Resolution recorded in spec |
|---|---|
| O-PL1-02 | Official `mcp` Python SDK for the stdio bridge, pinned `mcp>=2.4,<3`; no hand-rolled stdlib JSON-RPC; gateway `/mcp` remains the sole HTTP MCP surface |
| O-PL1-03 | Client tools are underscore aliases `sabiroute_chat` -> `gateway.chat` and `sabiroute_models` -> `gateway.models`; no dotted names in `tools/list`; listing + call mapping are verification requirements |
| O-PL1-04 | Deferred (`sabiroute_usage` not in v1; no client-key usage route exists) |
| O-PL1-05 | Slug/distribution `sabiroute-mcp` |
| O-PL1-06 | print-config only; no automatic harness config writes |
| O-PL1-07 | stdio only for clients |
| Clean-venv gate | literal README install + real MCP SDK client (`stdio_client` + `ClientSession`) `initialize`/initialized, `tools/list`, `tools/call`, negative dotted-name call |
| BE register | added BE-PL1-07 (SDK range/imports), BE-PL1-08 (httpx reuse), BE-PL1-09 (alias map) |

**mcp SDK fact (VERIFIED BY RUNTIME, PyPI JSON, 2026-12-23):** `mcp` latest `2.4.1`,
`requires-python >=3.11`; dependencies include `pydantic`, `httpx2`, `starlette`, `uvicorn`,
`anyio`. Spec pins `mcp>=2.4,<3`; exact resolution recorded in the implementation proof
(BE-PL1-07). Note: PyPI metadata shows `httpx2>=2.10.0` as a dependency, not `httpx`; the
forwarder HTTP client choice is left to BE-PL1-08 (reuse the SDK's HTTP client stack; do not
add a second one).

## Status labels for PL-1

| Label | Item |
|---|---|
| WORKING | nothing (no implementation exists) |
| NOT VERIFIED | none (nothing built to verify) |
| BLOCKED | PL-1 implementation - waits on owner acceptance of the spec (O-PL1-01) and the acceptance entry in APPROVALS/PHASE_MAP (owner-owned) |
| NOT A PLUGIN | n/a - PL-1 is classified as a standalone harness plugin candidate |

## Recon facts the spec relies on (VERIFIED BY INSPECTION)

| Fact | Source |
|---|---|
| Gateway exposes one MCP surface `POST /mcp`, Streamable HTTP JSON-RPC, methods `tools/list` and `tools/call` only | `src/sabiroute/mcp/server.py:47-52,75-128` |
| `/mcp` router is behind `require_client_key`, always mounted | `src/sabiroute/mcp/server.py:25-29`; `src/sabiroute/main.py:555-561` |
| Fixed capability today: `gateway.chat` with closed schema `prompt`+`model` (`extra="forbid"`) | `src/sabiroute/mcp/server.py:31-40,85-100` |
| No MCP SDK dependency in `pyproject.toml` | `pyproject.toml` dependencies (no `mcp`) |
| `GET /v1/models` exists behind `require_client_key` | `src/sabiroute/api/model_discovery.py:56-57` |
| No client-key usage route: `/admin/usage` is admin; `/v1/chat/quota-summary` is chat-session; SDK `quota.usage(admin=False)` is unsupported | `src/sabiroute/api/admin.py:834`; `src/sabiroute/api/chat.py:607`; `src/sabiroute/sdk/client.py:158-170` |
| Seat MCP (`sabicrew mcp serve`) is the ADR-003/PL-15 tool-proxy surface, four fixed `seat.*` tools | `src/sabiroute/harness/seat_mcp.py:1-32,59-66` |
| PL-15 boundary item PL15-T4-03: chat/model/usage tools must not be confused with tool proxy | `docs/planning/plugins/PL-15_CONTROLLED_MCP_TOOL_PROXY_BUILD_SPEC.md:93` |
| D13 PL-1: MCP server for Claude Code/Codex/Cursor; tools chat/usage/models; read API key via env; no admin surface; phases 26 -> 62 | `docs/business/D13-plugin-skill-blueprint-and-phase-register.md:38-47` |
| Published plugin shape: `plugin.json` + hatchling `pyproject.toml` + `sabiroute.harness_plugins` entry point + console script | `plugins/sabicrew/plugin.json`; `plugins/sabicrew/pyproject.toml`; `src/sabiroute/harness/plugin.py:31,40,150` |
| PL-1 is owner-held NOT STARTED in the phase map (phase 62, R2-P06) | `docs/planning/PHASE_MAP.md:139-145` |

## Gate

Stop here for owner acceptance of `PL-1_MCP_SERVER_BUILD_SPEC.md` (rev 1). After acceptance,
only the T1-T3 slices and the owner-recorded APPROVALS/PHASE_MAP entry proceed, with the
literal clean-venv / SDK-client commands from spec §9 and §12 recorded as evidence.
