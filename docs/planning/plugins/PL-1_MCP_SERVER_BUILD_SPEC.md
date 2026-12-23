# PL-1 - SabiRoute MCP Server (standalone harness plugin) - Scope Specification

**Document type:** Scope specification (no implementation authorised by this file)\
**Status:** Accepted and complete (2026-12-23, owner) - rev 1 accepted; O-PL1-01 and O-PL1-08 confirmed; implementation complete (owner-closed 2026-12-23)\
**Canonical sources:**

- `docs/business/D13-plugin-skill-blueprint-and-phase-register.md` §2 "PL-1" (phases 26 -> 62)
- `docs/planning/plugins/PL-15_CONTROLLED_MCP_TOOL_PROXY_BUILD_SPEC.md` (PL15-T4-03 boundary)
- `docs/planning/plugins/PL-11_PLUGIN_REGISTRY_BUILD_SPEC.md` (discovery/install metadata format)
- `artifacts/plugins-pl1-pl16-2026-12-23/PL-MATRIX.md` (PL-1 row: BLOCKED, no spec)
- Existing code: `src/sabiroute/mcp/server.py` (TBR-08), `src/sabiroute/api/model_discovery.py`,
  `src/sabiroute/harness/plugin.py`, `plugins/sabicrew/` (published plugin shape)

**Phase:** 62 (owner-parallel per `docs/planning/PHASE_MAP.md`); this spec assigns no new phase.\
**Kind:** Standalone harness plugin (MCP client bridge)
**Slug:** `plugins/sabiroute-mcp/` (distribution `sabiroute-mcp`) - owner-selected (O-PL1-05).

## 0. Revision log

| Rev | Date | Change |
|---|---|---|
| 0 | 2026-12-23 | Initial scope spec drafted; stopped for acceptance |
| 1 | 2026-12-23 | Owner revision: O-PL1-02 selects the official `mcp` Python SDK (pinned range; no hand-rolled stdlib JSON-RPC); O-PL1-03 exposes underscore aliases `sabiroute_chat` / `sabiroute_models` mapped internally to `gateway.chat` / `gateway.models` (no dotted names to clients); clean-venv gate requires the real SDK client handshake + `tools/list` + `tools/call`. O-PL1-04 deferred, O-PL1-05 `sabiroute-mcp`, O-PL1-06 print-config only, O-PL1-07 stdio only; `gateway.models` capability stays in scope. |

## 1. Mission

Give coding agents (Claude Code, Codex, Cursor, and any MCP stdio client) a small,
installable MCP server that answers SabiRoute gateway questions through the caller's own
SabiRoute API key: chat via the SabiRoute pipeline and model listing for that key. It is a
**client-side stdio bridge built on the official `mcp` Python SDK, forwarding to the existing
gateway MCP surface**, not a second MCP implementation and not a model router.

## 2. Non-negotiable boundaries

- **Reuse `src/sabiroute/mcp/server.py`.** The gateway's `/mcp` Streamable HTTP surface
  (TBR-08) stays the single HTTP MCP server and the only place capabilities are executed.
  The plugin adds no routing, provider or execution logic.
- **Official `mcp` Python SDK** for the stdio server side (`mcp>=2.4,<3`; exact imports
  confirmed at implementation time, BE-PL1-07). No hand-rolled JSON-RPC stdio loop.
- **PL-15 boundary (PL15-T4-03):** this surface exposes chat/model capabilities only.
  It never executes external tools, never proxies a tool call, and never exposes the ADR-003
  tool-firewall, approvals or a general MCP tool proxy. Those belong to PL-15 only.
- **Client-safe tool names only.** Clients see `sabiroute_chat` and `sabiroute_models`
  (underscore aliases). Dotted gateway capability names (`gateway.chat`, `gateway.models`)
  are never exposed in `tools/list` or accepted as client-side tool names.
- **Client key only.** Never accept, store or forward an admin credential or a chat session.
  No admin route is ever called (`refuse_admin_credential` semantics reused, not re-implemented).
- Closed argument schemas (`additionalProperties: false`), fixed alias->capability map, no
  client-supplied tool definitions, provider fields, routing policy or tenant identifiers.
- Fail closed: missing key, unreachable gateway, unknown tool or non-200 gateway response
  becomes an MCP error; never a fabricated success or fabricated zero usage.
- Secrets (`SABIROUTE_API_KEY`) are read from the environment only; never logged, printed,
  echoed in tool results or written to disk.
- LiteLLM/SabiRoute identity unchanged; the plugin performs no provider calls itself.
- No fake wrapper around a non-distributable component; the plugin is only publishable if it
  installs and serves in a clean temp venv against a running gateway.

## 3. Architecture (reuse, not a second server)

```text
MCP client (Claude Code / Codex / Cursor)
   |  stdio: MCP protocol handled by the official `mcp` Python SDK server
   v
sabiroute-mcp serve   (plugins/sabiroute-mcp; alias map + HTTP forwarder)
   |  POST {SABIROUTE_GATEWAY_URL}/mcp  (Streamable HTTP JSON-RPC, Bearer client key)
   |  tool alias: sabiroute_chat -> gateway.chat, sabiroute_models -> gateway.models
   v
SabiRoute gateway /mcp   (src/sabiroute/mcp/server.py, TBR-08)
   |  existing pipeline: require_client_key -> chat_completions / models read
   v
SabiRoute routing -> LiteLLM -> provider
```

- The SDK server handles `initialize`, `notifications/initialized` and protocol framing;
  the plugin implements `tools/list` and `tools/call` handlers that translate the alias to
  the gateway capability name and forward the closed argument object unchanged to
  `POST {SABIROUTE_GATEWAY_URL}/mcp`.
- One alias map, defined once in the plugin: `{"sabiroute_chat": "gateway.chat",
  "sabiroute_models": "gateway.models"}`. `tools/list` returns the aliases with the gateway
  capability's closed schema; `tools/call` rejects any name not in the map (including the
  dotted gateway names) with MCP error `-32602`.
- Gateway-side capability addition `gateway.models` is a change to
  `src/sabiroute/mcp/server.py` under the same auth dependency, closed schema and TBR-08
  tests (BE-PL1-01). It is a `[BE-check]` item, not plugin-side logic.
- The plugin talks to the gateway with an HTTP client already pulled in by the SDK
  (`httpx`; BE-PL1-08 confirms the version and reuse instead of adding a second HTTP dep).
- Dependency footprint: official `mcp` SDK only, pinned range `mcp>=2.4,<3`. Python range
  stays `>=3.11,<3.14` (the SDK declares `>=3.11`).

## 4. Scope

### In scope (v1, after acceptance)

| Item | Detail |
|---|---|
| Plugin folder | `plugins/sabiroute-mcp/` with `plugin.json`, `pyproject.toml`, `README.md`, `CHANGELOG.md`, `src/sabiroute_mcp/` |
| Console script | `sabiroute-mcp serve` (stdio MCP server), `sabiroute-mcp --version`, `sabiroute-mcp print-config <harness>` (prints a JSON/TOML snippet to stdout only; writes no files) |
| Entry point | `sabiroute.harness_plugins` group, name `sabiroute-mcp`, API version 1 (same descriptor shape as `plugins/sabicrew/src/sabicrew/plugin.py`) |
| Tools (client names) | `sabiroute_chat` -> `gateway.chat` (existing TBR-08); `sabiroute_models` -> `gateway.models` (new fixed capability, `/v1/models` semantics filtered to the calling key) |
| Resources / prompts | `resources/list` -> empty list; `prompts/list` -> empty list; no resource subscription |
| Catalogue | Add `plugins/sabiroute-mcp/` to `plugins/index.json` and `plugins/README.md` only after clean-venv proof |
| Evidence | `artifacts/plugins-pl1-pl16-2026-12-23/pl1-mcp-server/` |

### Out of scope (explicitly)

- `sabiroute_usage` / `gateway.usage` - deferred (O-PL1-04; no client-key usage route exists).
- Any tool execution, filesystem/network proxying, approvals, sandbox or ADR-003 firewall work
  (PL-15). No admin/tenant/console routes. No SSE/WebSocket transport. No hosted OAuth flow.
- Automatic editing of a harness's config file (v1 prints the snippet; the user pastes it).
- PyPI/registry publication, signing, versioning automation beyond `plugin.json` + CHANGELOG.
- Any change to routing, budgets, keys, Compass, Glasshouse, Lantern, S4b, APPROVALS, PHASE_MAP.

## 5. Transports

| Transport | Direction | v1 |
|---|---|---|
| MCP stdio (official `mcp` SDK server) | client -> plugin | **Yes - the only client transport** |
| Streamable HTTP `POST /mcp` (JSON-RPC 2.0, Bearer key) | plugin -> gateway | **Yes - existing TBR-08 endpoint, the only HTTP MCP surface** |
| MCP Streamable HTTP as a *served* transport | client -> plugin | No - would duplicate the gateway `/mcp` route |
| SSE / WebSocket | either | No |

Stdout carries MCP protocol only; diagnostics go to stderr. The plugin sets a bounded gateway
request timeout (default 120 s, env `SABIROUTE_MCP_TIMEOUT_S`), a maximum response size
(default 1 MiB), and exits non-zero on fatal configuration errors with a message naming the
missing variable (never its value).

## 6. Tools and resources

Client-visible tools (only these appear in `tools/list`):

| Client tool (alias) | Gateway capability | Arguments (closed schema) | Backing | Status |
|---|---|---|---|---|
| `sabiroute_chat` | `gateway.chat` | `prompt` (string, 1..100000), `model` (string, 1..256) | existing `POST /mcp` -> `chat_completions` | Exists today (TBR-08); alias mapping to build |
| `sabiroute_models` | `gateway.models` | `{}` | `GET /v1/models` semantics (`api/model_discovery.py`), filtered to the calling key | To build (`[BE-check]` BE-PL1-01, BE-PL1-02) |

- Mapping contract: `tools/list` returns `sabiroute_chat` and `sabiroute_models` with the exact
  closed `inputSchema` of their gateway capability; `tools/call` for an alias forwards the
  arguments unchanged under the dotted capability name to `POST /mcp`. A `tools/call` naming
  a dotted capability (or any other unknown tool) returns MCP error `-32602`.
- Listing and call mapping are test requirements: unit tests on the map plus real SDK-client
  assertions in the clean-venv gate (§12) and `tests/test_tbr08_mcp_server.py` regressions on
  the gateway side.
- Non-200 gateway responses become `-32000` "gateway refused the request" with the gateway
  status, never the upstream body verbatim.
- No resources in v1; the server advertises `tools` capability only.

## 7. Authentication and permissions

- Environment only: `SABIROUTE_GATEWAY_URL` (default `http://127.0.0.1:8000`) and
  `SABIROUTE_API_KEY` (a gateway client key). Optional `SABIROUTE_MCP_TIMEOUT_S`.
- The plugin sends `Authorization: Bearer <SABIROUTE_API_KEY>` to `/mcp`; it never reads any
  other credential file and never accepts a key as a tool argument.
- The gateway enforces all permissions: key validity, allowed models, budgets, rate limits,
  quota. The plugin adds none and bypasses none.
- Admin credentials: `/mcp` is behind `require_client_key`; the plugin does not call admin
  routes, so an admin key gains no admin surface through PL-1.
- Non-loopback `SABIROUTE_GATEWAY_URL` is allowed (D13: self-hosted or managed endpoint with a
  governed key); the plugin does not downgrade HTTPS checks and logs only scheme+host.

## 8. Security and tenant isolation

- Tenant/owner is derived server-side from the key; no tenant, user or org id is accepted
  in any argument (`additionalProperties: false` on every schema).
- Every capability answers only for the calling key: `sabiroute_models` is filtered by the
  key's allowed models; no usage tool exists in v1.
- Content-free logging: stderr logs carry method, client tool alias, capability, outcome and
  latency only; never prompt text, model output, arguments or the key.
- No prompt-injection expansion: arguments can only select a mapped tool and its closed
  fields; a prompt cannot name another capability, server, model beyond the key's allowlist
  or any admin action.
- No new listener: the plugin opens no port; the SDK stdio server reads stdin/writes stdout.
  The gateway `/mcp` route, its auth dependency and its closed schemas are unchanged except
  for the accepted `gateway.models` addition.
- Clean-venv proof includes a negative test (401 with a bad key, model outside the key
  allowlist refused, dotted/unknown tool name refused).

## 9. Install / update / uninstall

Exact commands (run in the implementation slice, recorded verbatim in evidence; these are
the literal README install path):

```bash
# install into a fresh temp venv (pulls the pinned mcp SDK from PyPI; no gateway package needed)
python3 -m venv /tmp/pl1-venv
/tmp/pl1-venv/bin/python -m pip install --upgrade pip
/tmp/pl1-venv/bin/python -m pip install ./plugins/sabiroute-mcp
/tmp/pl1-venv/bin/python -m pip show mcp sabiroute-mcp   # record resolved mcp version in evidence

# optional: install the gateway package beside it for `sabiroute plugins` discovery proof
/tmp/pl1-venv/bin/python -m pip install -e .

# run the stdio server (normally launched by the harness)
SABIROUTE_API_KEY=... SABIROUTE_GATEWAY_URL=http://127.0.0.1:8000 \
  /tmp/pl1-venv/bin/sabiroute-mcp serve

# update: reinstall the new version in place
/tmp/pl1-venv/bin/python -m pip install --force-reinstall ./plugins/sabiroute-mcp

# uninstall
/tmp/pl1-venv/bin/python -m pip uninstall -y sabiroute-mcp
```

Harness registration is the client's own MCP config, using the snippet from
`sabiroute-mcp print-config <claude-code|codex|cursor>`; the plugin writes no harness files.
No state directory, no migrations. Removing the venv is a complete uninstall.

## 10. Manifest and entry point

`plugins/sabiroute-mcp/plugin.json` (same shape as `plugins/sabicrew/plugin.json`):

```json
{
  "name": "sabiroute-mcp",
  "version": "0.1.0",
  "description": "SabiRoute MCP server: stdio bridge to the gateway MCP surface",
  "cli_command": "sabiroute-mcp",
  "api_version": 1
}
```

`pyproject.toml`: hatchling build, `requires-python = ">=3.11,<3.14"`,
`dependencies = ["mcp>=2.4,<3"]`, scripts `sabiroute-mcp = "sabiroute_mcp.cli:main"`, entry
point
`[project.entry-points."sabiroute.harness_plugins"] sabiroute-mcp = "sabiroute_mcp.plugin:plugin"`.
The entry-point factory imports no gateway modules and makes no network call at import time
(discovery must stay side-effect free, as for SabiCrew). The `mcp` version is pinned to a
range in `pyproject.toml`; the exact resolved version on the proof machine is recorded in the
evidence, and the range is widened/narrowed only with new clean-venv evidence (BE-PL1-07).

## 11. README requirements

`plugins/sabiroute-mcp/README.md` must state: what it is and is not (SDK-based stdio bridge,
not a router, not the PL-15 tool proxy); requirements (`mcp>=2.4,<3`, Python 3.11-3.13);
the literal install/update/uninstall commands (§9); the two environment variables; the harness
config snippet; the client tool alias table (`sabiroute_chat` -> `gateway.chat`,
`sabiroute_models` -> `gateway.models`) with closed argument schemas; failure messages; and the
role of the gateway `/mcp` surface.

## 12. Clean-venv verification (proof gate)

Run in a fresh temp venv with a local gateway (stub model; disposable Postgres only if the
gateway needs one; never the owner's `127.0.0.1:5432` database). The gate uses the official
SDK client (`mcp.client.stdio.stdio_client` + `mcp.client.session.ClientSession`), not raw
JSON lines:

```bash
# 1. literal README install
V="$(mktemp -d)/venv"; python3 -m venv "$V"
"$V/bin/python" -m pip install --upgrade pip
"$V/bin/python" -m pip install ./plugins/sabiroute-mcp
"$V/bin/sabiroute-mcp" --version
"$V/bin/python" -c "import importlib.metadata as m; print(m.version('mcp')); print([e.value for e in m.entry_points(group='sabiroute.harness_plugins') if e.name=='sabiroute-mcp'])"

# 2. real MCP SDK client: initialize -> notifications/initialized -> tools/list -> tools/call
cat > /tmp/pl1_client_check.py <<'PY'
import asyncio, json, os, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    params = StdioServerParameters(
        command=sys.argv[1], args=["serve"],
        env={**os.environ, "SABIROUTE_API_KEY": sys.argv[2], "SABIROUTE_GATEWAY_URL": sys.argv[3]},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()          # initialize + notifications/initialized
            print("server:", init.serverInfo.name, init.serverInfo.version)
            tools = await session.list_tools()
            print("tools:", [t.name for t in tools.tools])
            assert [t.name for t in tools.tools] == ["sabiroute_chat", "sabiroute_models"]
            models = await session.call_tool("sabiroute_models", {})
            print("models:", models.content and models.content[0].text[:200])
            chat = await session.call_tool("sabiroute_chat", {"prompt": "ping", "model": os.environ["TEST_MODEL"]})
            print("chat:", chat.content and chat.content[0].text[:200])
            bad = await session.call_tool("gateway.chat", {"prompt": "x", "model": "m"})
            print("dotted refused:", bad.isError)
asyncio.run(main())
PY
"$V/bin/python" /tmp/pl1_client_check.py "$V/bin/sabiroute-mcp" "$TEST_CLIENT_KEY" "$TEST_GATEWAY_URL"
```

Pass: literal README install succeeds and `pip show mcp` records the resolved version;
`sabiroute-mcp --version` prints; entry point resolves; SDK `initialize` returns server info;
`tools/list` returns exactly `["sabiroute_chat", "sabiroute_models"]` with closed schemas and
no dotted names; `sabiroute_models` returns the key's models (stub fixture); `sabiroute_chat`
returns the stub gateway reply; calling `gateway.chat` (dotted) is refused as an MCP error;
bad key -> error; `sabiroute plugins` in a gateway venv discovers `sabiroute-mcp`;
`sabiroute plugins index --check` passes after the `plugins/index.json` update. Every command
and its output is saved under `commands/` in the evidence path. Raw JSON-line tests may remain
as unit tests but are not the gate.

## 13. Tests

- Unit: alias map completeness and rejection of dotted/unknown tool names; `tools/list`
  schema equals gateway capability schema; `tools/call` forwards arguments unchanged under the
  mapped name; non-200 -> `-32000`; missing env -> exit with variable name (no value); key
  never logged; timeout; response size cap; `print-config` output for each harness.
- Gateway: `gateway.models` closed-schema, auth required, key-filtered; regression on the
  existing `tests/test_tbr08_mcp_server.py` contract.
- Integration (SDK client): `initialize` handshake, `tools/list`, `tools/call` for both
  aliases against a stub gateway, as in §12.
- Security: bad key 401; model outside key allowlist refused; admin credential gains no admin
  surface; no tenant argument accepted; stderr contains no prompt/key; dotted names refused.
- Packaging: literal clean-venv install/uninstall; entry point discovery; `plugin.json`
  matches `plugins/index.json` sha256; README command block executed verbatim.

## 14. Evidence path and status vocabulary

`artifacts/plugins-pl1-pl16-2026-12-23/pl1-mcp-server/`: `EVIDENCE.md` (with `WORKING`,
`NOT VERIFIED`, `BLOCKED`, `NOT A PLUGIN` used distinctly), `commands/*.out` with exact
commands and output (including the resolved `mcp` version), and the clean-venv client script.
A plugin row is marked `WORKING` only after the literal commands of §12 run clean; anything
not run stays `NOT VERIFIED`.

## 15. Rollback

Delete `plugins/sabiroute-mcp/`, revert its `plugins/index.json` and `plugins/README.md` entry,
and remove the `gateway.models` addition from `src/sabiroute/mcp/server.py` and its tests.
The gateway `/mcp` surface returns to its TBR-08 state; users `pip uninstall sabiroute-mcp`
and remove their harness config snippet. No database, migration or persistent state to undo.

## 16. Delivery sequence

| Tier | ID | Item | Size | Proof gate |
|---|---|---|---:|---|
| T0 | PL1-T0-01 | Owner acceptance of this spec + APPROVALS/PHASE_MAP entry (owner-owned; not edited here) | S | Acceptance recorded by owner |
| T0 | PL1-T0-02 | Confirm `mcp` SDK version/imports and the alias map | S | §12 runs against the installed SDK |
| T1 | PL1-T1-01 | `gateway.models` fixed capability in `src/sabiroute/mcp/server.py` | S | Auth + closed schema + key filter tests pass |
| T1 | PL1-T1-02 | `plugins/sabiroute-mcp` package: `plugin.json`, `pyproject.toml`, package skeleton | S | Entry point resolves; `sabiroute-mcp --version` in clean venv |
| T2 | PL1-T2-01 | SDK stdio server: `tools/list` + `tools/call` handlers with alias map and error mapping | M | Unit + SDK-client tests pass |
| T2 | PL1-T2-02 | `print-config` + README + CHANGELOG | S | Commands in README run verbatim |
| T3 | PL1-T3-01 | Clean-venv verification via real SDK client against a live gateway (stub model) | M | §12 passes; evidence recorded |
| T3 | PL1-T3-02 | Catalogue update: `plugins/index.json` + `plugins/README.md` | S | `sabiroute plugins index --check` ok; discovered row |

## 17. `[BE-check]` register (implementation-time verification; separate from owner decisions)

| ID | Item | Where to verify |
|---|---|---|
| BE-PL1-01 | `gateway.models` response shape and key filtering: reuse `api/model_discovery.py` logic rather than duplicating it; exact field set follows that route | `src/sabiroute/api/model_discovery.py`, TBR-08 tests |
| BE-PL1-02 | No client-key usage route exists (`/admin/usage` admin only, `/v1/chat/quota-summary` chat session) - keep `sabiroute_usage` deferred | `src/sabiroute/api/admin.py:834`, `src/sabiroute/api/chat.py:607`, `src/sabiroute/sdk/client.py:158` |
| BE-PL1-03 | `/mcp` accepts only `tools/list` and `tools/call`; the SDK server owns `initialize`/initialized on stdio, the plugin forwards only the two methods - confirm in the SDK-client proof | `src/sabiroute/mcp/server.py:50`, §12 |
| BE-PL1-04 | `sabiroute plugins` discovery validates `HarnessPlugin` descriptor fields and `plugin.json` sha256 in `plugins/index.json` | `src/sabiroute/harness/plugin.py:40,150`, `plugins/index.json` |
| BE-PL1-05 | Gateway `/mcp` router is always mounted (`main.py:555-561`); confirm no flag gates it in the verification config | `src/sabiroute/main.py:555` |
| BE-PL1-06 | `print-config` snippets match current Claude Code / Codex / Cursor MCP config formats at implementation time; do not assert formats beyond tested output | clean-venv proof |
| BE-PL1-07 | `mcp` SDK pinned range `mcp>=2.4,<3` (PyPI latest 2.4.1 at 2026-12-23, `requires-python >=3.11`): confirm the exact version resolves under Python 3.11-3.13 and record it; confirm the import paths (`mcp.server` low-level server or `FastMCP`, `mcp.client.stdio.stdio_client`, `mcp.client.session.ClientSession`) against the installed version | clean-venv proof, `pyproject.toml` |
| BE-PL1-08 | Gateway HTTP client for the forwarder: reuse the `httpx` the SDK already requires instead of adding a second HTTP dependency; confirm the installed `httpx` version and API | clean-venv proof |
| BE-PL1-09 | Alias mapping: exactly `{"sabiroute_chat": "gateway.chat", "sabiroute_models": "gateway.models"}`; no dotted name appears in `tools/list`; dotted names refused in `tools/call` | unit tests + §12 SDK-client assertions |

## 18. Owner decisions

Decisions recorded by the owner in the 2026-12-23 revision instruction:

- [x] O-PL1-02 **Official `mcp` Python SDK** for the stdio bridge; pinned range `mcp>=2.4,<3`;
  clean-venv install path per §9. Gateway `/mcp` remains the sole HTTP MCP surface.
- [x] O-PL1-03 **Underscore aliases only**: `sabiroute_chat` -> `gateway.chat`,
  `sabiroute_models` -> `gateway.models`; no dotted names to clients; tool listing and call
  mapping are verification requirements (§6, §12).
- [x] O-PL1-04 **Deferred** (`sabiroute_usage` not in v1; no client-key usage route exists).
- [x] O-PL1-05 Slug `plugins/sabiroute-mcp/`, distribution `sabiroute-mcp`.
- [x] O-PL1-06 **print-config only**; no automatic harness config writes in v1.
- [x] O-PL1-07 **stdio only** for clients in v1.

Confirmed and closed by owner 2026-12-23 (APPROVALS.md, Operation PL-1 closure entry):

- [x] O-PL1-01 Accept this revised spec (rev 1) and record PL-1 acceptance in
  `docs/planning/APPROVALS.md` and `docs/planning/PHASE_MAP.md` (owner-owned; not touched by
  this revision).
- [x] O-PL1-08 Confirm the `mcp` pin `>=2.4,<3` (or name a different bounded range) once
  BE-PL1-07 resolves the exact version on the proof machine.
  Confirmed 2026-12-23: keep `mcp>=2.4,<3`; resolves to `mcp 2.4.1` on Python 3.11.15,
  3.12.16, and 3.13.14. BE-PL1-08 confirmed: `httpx2 2.18.1` accepted as the SDK-supplied HTTP
  client. PL-1 is complete.

## 19. Definition of Done

Owner acceptance in APPROVALS/PHASE_MAP; implementation of tiers T1-T3 only; `gateway.models`
in `src/sabiroute/mcp/server.py` with tests; SDK-based stdio server serving exactly
`sabiroute_chat` and `sabiroute_models` in a clean temp venv with literal commands from §9/§12
recorded as evidence (real SDK client `initialize`, `tools/list`, `tools/call`, negative
cases); `plugins/index.json` and `plugins/README.md` updated only for the proven plugin with
`sabiroute plugins index --check` ok; `PL-MATRIX.md` PL-1 row updated from BLOCKED to its real
status in a separate evidence turn; no commit, push, branch, rebase or merge without explicit
owner instruction; no Compass, Glasshouse, Lantern, S4b, APPROVALS, PHASE_MAP or unrelated
files touched by the implementation slice beyond the owner-recorded acceptance.
