# PL-1 MCP Server — Implementation Evidence (2026-12-23)

**Spec:** `docs/planning/plugins/PL-1_MCP_SERVER_BUILD_SPEC.md` rev 1 (owner-accepted;
acceptance entry in `docs/planning/APPROVALS.md`). Design-phase notes: `SPEC-DRAFT-EVIDENCE.md`
(kept as history; this file is the current status record).

**State:** implemented and proven clean-venv against a **running SabiRoute gateway process**;
**WORKING**; owner-closed **COMPLETE** 2026-12-23 (APPROVALS.md closure entry; O-PL1-01 and O-PL1-08 ticked in the spec). The stub-gateway proof was replaced on 2026-12-23 (repair pass: `/v1/models`
decorator restored, `plugins/index.json` regenerated, live-gateway proof recorded). Local
working tree only — no commit, push, branch, rebase or merge. Stayed on
`feat/operation-compass-c0-source-typing`. No Compass, Glasshouse, Lantern, S4b,
`PHASE_MAP.md`, legal/UI copy or unrelated files touched.

## Status labels

| Label | Item |
|---|---|
| **WORKING** | PL-1 `plugins/sabiroute-mcp/` v0.1.0: literal clean-venv install, `--version`, entry-point resolution, official SDK stdio client `initialize` -> `tools/list` -> `tools/call` for both aliases against a **running SabiRoute gateway process** (real `/mcp` and `/v1/models` routes), negative cases, tenant isolation, env-only key auth, admin-key refusal, content-free logs, update, uninstall, gateway-venv discovery, `plugins index --check` ok |
| **NOT VERIFIED** | Full proof ran on Python 3.11.16 only (`mcp` pin resolution was probed on 3.11.15, 3.12.16, 3.13.14 — see below). The live gateway ran with disposable in-memory API-key state and a disposable test provider as the execution engine (not PostgreSQL/Redis, not a paid upstream). Real harness (Claude Code/Codex/Cursor) UI pickup of the snippet was not exercised; `print-config` output was asserted as printed |
| **BLOCKED** | nothing |
| **NOT A PLUGIN** | n/a — PL-1 is a standalone harness plugin |

## Files changed (PL-1 only)

| File | Change |
|---|---|
| `plugins/sabiroute-mcp/` (new) | `plugin.json`, `pyproject.toml` (hatchling, `requires-python = ">=3.11,<3.14"`, `dependencies = ["mcp>=2.4,<3"]`), `README.md`, `CHANGELOG.md`, `releases/_template.md`, `releases/v0.1.0.md`, `src/sabiroute_mcp/{__init__,plugin,mapping,gateway,server,cli}.py` |
| `src/sabiroute/api/model_discovery.py` | `model_names_for_identity()` + `models_payload()` extracted; `list_models()` now delegates (behaviour unchanged). Repair 2026-12-23: the `@router.get("/v1/models", dependencies=[...])` decorator was moved back onto `async def list_models(request: Request)` (it had been attached to `model_names_for_identity(state, identity)`, which FastAPI returned 422 for in `tests/test_fs003_key_lifecycle.py`). `model_names_for_identity` is undecorated and reused by MCP; `require_client_key`, `refuse_admin_credential` and the allowlist response shape are unchanged |
| `src/sabiroute/mcp/server.py` | `gateway.models` capability (`MODELS_CAPABILITY_NAME`, `McpModelsArguments`, `TOOLS` tuple, admin-credential refusal via `refuse_admin_credential`, closed schema). `gateway.chat` path unchanged |
| `tests/test_tbr08_mcp_server.py` | `gateway.models` tests: v1 payload parity, key allowlist filter, no arguments, admin credential refused; fixed-registry assertion updated to two tools |
| `tests/test_pl1_sabiroute_mcp.py` (new) | 17 PL-1 plugin tests (alias map, closed schemas, forwarding, `-32000` mapping, timeout, size cap, dotted/unknown refusal, CLI, manifest, side-effect-free entry point, content-free logging) |
| `plugins/index.json`, `plugins/README.md` | `sabiroute-mcp` row added after the clean-venv proof; index regenerated with `sabiroute plugins index --write` (never hand-edited) and re-regenerated 2026-12-23 after `sabiroute-mcp` was installed editable into the dev `.venv` so the entry carries `api_version: 1`, `registered: true`, `plugin_json_sha256` `5746816a7d7bffe6b065fbd60949201295ad06da3f311c05295561cae75a3286`, `index_sha256` `8d275ce69cf0fc1a58de0572a1fd539a60cc592da5dce389fa99c597df47b30f`; `--check` ok |
| `docs/planning/APPROVALS.md` | PL-1 acceptance entry plus 2026-12-23 owner approval/closure entry (verbatim; O-PL1-01, O-PL1-08, BE-PL1-08, live-gateway proof accepted) |
| `artifacts/plugins-pl1-pl16-2026-12-23/PL-MATRIX.md` | PL-1 row BLOCKED -> WORKING; counts and preamble updated |
| `artifacts/plugins-pl1-pl16-2026-12-23/pl1-mcp-server/` | this file, `live/` (`live_fake_provider.py` disposable test provider, `live_gateway.py` real app launcher, `pl1_live_client_check.py` SDK client, `run_live_proof.sh` runner), `commands/*.out` (the earlier stub-gateway proof scripts and outputs were removed) |

## Resolved pins and import paths (BE-PL1-07, BE-PL1-08)

- `mcp>=2.4,<3` resolves to **`mcp 2.4.1`** (range not widened; no need).
- Pin probe (PyPI metadata + real install in fresh venvs): Python 3.11.15, 3.12.16 and
  3.13.14 all install `mcp 2.4.1`.
- Full clean-venv proof (install + SDK client) ran on Python **3.11.16**:
  `mcp 2.4.1` (`venv/lib/python3.11/site-packages/mcp/__init__.py`), `httpx2 2.18.1`
  (`.../site-packages/httpx2/__init__.py`), `sabiroute_mcp 0.1.0`
  (`.../site-packages/sabiroute_mcp/__init__.py`); dependencies pulled by `mcp`:
  `httpx2 2.18.1`, `httpcore2 2.18.1`, `mcp-types 2.4.1`, `pydantic 2.14.4`, `starlette 1.11.2`,
  `uvicorn 0.58.0`, `anyio 4.16.0`, `pyjwt 2.15.1`, `sse-starlette 4.0.1`, `jsonschema 4.26.0`,
  `opentelemetry-api 1.46.2`, `python-multipart`, `cryptography`.
- Import paths used against 2.4.1: server `mcp.server.Server` (low-level, `on_list_tools` /
  `on_call_tool`), `mcp.server.stdio.stdio_server`; client (proof script)
  `mcp.client.stdio.stdio_client` + `mcp.client.session.ClientSession`; wire types
  `mcp.types` (`Tool(input_schema=...)`, `ListToolsResult`, `CallToolResult`,
  `TextContent`, `ErrorData(code=INVALID_PARAMS)`). SDK 2.4 field names are snake_case
  (`init.server_info`, `tool.input_schema`).
- BE-PL1-08: the forwarder reuses **`httpx2`** (`httpx2.Client(timeout=...)`,
  `client.post(url, json=..., headers=...)`), the SDK's own HTTP stack — no second HTTP
  dependency added. The strategy's shorthand "`httpx`" was not installed by `mcp`; `httpx2` was.

## BE-check register results

| ID | Result |
|---|---|
| BE-PL1-01 | `gateway.models` reuses `models_payload()` from `api/model_discovery.py` (same function `GET /v1/models` uses); payload `{"object": "list", "data": [{"id", "object": "model", "owned_by"}]}` filtered by the calling key. Tests in `tests/test_tbr08_mcp_server.py` |
| BE-PL1-02 | Confirmed no client-key usage route; `sabiroute_usage` / `gateway.usage` stays deferred |
| BE-PL1-03 | SDK server owns `initialize`/`notifications/initialized` on stdio; plugin forwards only `tools/call` to gateway `/mcp`; gateway accepts only `tools/list`, `tools/call`. Confirmed against the running gateway in `04-live-gateway-proof.out` |
| BE-PL1-04 | `sabiroute plugins` (gateway venv) lists `sabiroute-mcp 0.1.0 api=1 command=sabiroute-mcp registered readme=README.md`; `plugins/index.json` carries `plugin_json_sha256` `5746816a7d7bffe6b065fbd60949201295ad06da3f311c05295561cae75a3286`; `index --check` ok (`08`, `09`) |
| BE-PL1-05 | `/mcp` router included at `src/sabiroute/main.py:555-561` (`from sabiroute.mcp.server import router as mcp_router` ... `app.include_router(mcp_router)`) unconditionally |
| BE-PL1-06 | `print-config` prints: `claude-code`/`cursor` -> `{"mcpServers":{"sabiroute":{"command":"sabiroute-mcp","args":["serve"]}}}`; `codex` -> `mcp_servers.sabiroute = { command = "sabiroute-mcp", args = ["serve"] }`. Verified by `03-...out` and unit test; formats were not asserted beyond that printed output |
| BE-PL1-07 | See above: `mcp 2.4.1` on 3.11/3.12/3.13; import paths confirmed |
| BE-PL1-08 | `httpx2 2.18.1` reuse confirmed |
| BE-PL1-09 | Alias map `{"sabiroute_chat": "gateway.chat", "sabiroute_models": "gateway.models"}`; unit tests + SDK client proof show `tools/list` == `["sabiroute_chat", "sabiroute_models"]`, no dotted names, dotted calls refused `-32602` |

## Clean-venv proof (§12) — commands and output

All outputs are in `commands/`. `$V` is a fresh `mktemp -d` venv (Python 3.11.16);
`$G` is a second fresh venv with the gateway package installed editable beside the plugin.

**Live-gateway gate (2026-12-23) — `live/run_live_proof.sh` → `commands/04-live-gateway-proof.out`**

What runs: a fresh clean venv (`python3 -m venv`, Python 3.11.16) with the literal
`pip install ./plugins/sabiroute-mcp`; a real SabiRoute gateway process
(`live/live_gateway.py`: `build_gateway_state` + `create_app` from this tree, real `/mcp`,
`/v1/models`, `/health` routes, disposable in-memory API-key state with two tenant keys whose
model allowlists are disjoint, a LiteLLM-boundary client pointed at `live/live_fake_provider.py`,
an OpenAI-compatible disposable **test provider** — the execution engine stand-in, not a stub
of the gateway contract); and the official MCP SDK client (`mcp.client.stdio.stdio_client` +
`ClientSession`) launching `$V/bin/sabiroute-mcp serve` over stdio with the client key in the
child environment only.

| Check | Result |
|---|---|
| Clean venv install | `mcp 2.4.1`, `mcp-types 2.4.1`, `httpx2 2.18.1`, `sabiroute-mcp 0.1.0`; `sabiroute-mcp --version` → `sabiroute-mcp 0.1.0` |
| `print-config` | `claude-code` → `{"mcpServers":{"sabiroute":{"command":"sabiroute-mcp","args":["serve"]}}}`; `codex` → `mcp_servers.sabiroute = { command = "sabiroute-mcp", args = ["serve"] }`; no key in output |
| Missing key | `serve` with `SABIROUTE_API_KEY` unset exits 2: `sabiroute-mcp: SABIROUTE_API_KEY is required` |
| Gateway alive | `GET /health` → `{"status":"ok","service":"sabiroute"}` |
| Real `GET /v1/models` | key A → `[{"id":"live-a",...}]` 200; key B → `[{"id":"live-b",...}]` 200; admin key → 403; no key → 401 |
| Gateway `POST /mcp` `tools/list` | `gateway.chat` + `gateway.models`, closed schemas (`additionalProperties:false`) |
| SDK `initialize` | `server: sabiroute-mcp 0.1.0` (both tenants, bad key, admin key) |
| SDK `tools/list` | `['sabiroute_chat', 'sabiroute_models']` — exactly the two aliases, no dotted names, no `sabiroute_usage`; closed schemas asserted |
| SDK `tools/call sabiroute_models` | tenant A → `{"data": [{"id": "live-a", "object": "model", "owned_by": "sabiroute"}], "object": "list"}`; tenant B → `live-b` only (key-filtered by the real gateway) |
| SDK `tools/call sabiroute_chat` | tenant A `live-a` → `live provider reply to: ping from tenant-a`; tenant B `live-b` → `live provider reply to: ping from tenant-b` (provider log: one call each) |
| Dotted names | `gateway.chat`, `gateway.models` refused (MCPError) |
| `sabiroute_usage` | refused (unknown tool), absent from `tools/list` |
| Tenant argument | `{"prompt","model","tenant_id"}` refused (closed schema) |
| Model outside allowlist | `not-allowed` refused (`-32000`) |
| Tenant isolation | tenant A calling `live-b` refused; tenant B calling `live-a` refused |
| Env-only auth | key passed only in the plugin child environment; never in argv/config |
| Bad key | `sabiroute_models` and `sabiroute_chat` refused (gateway 401 → `-32000`) |
| Admin key | `sabiroute_models` and `sabiroute_chat` refused (gateway 403 → `-32000`) |
| Logs | plugin stderr content-free (`INFO sabiroute_mcp tools/call tool=… capability=… outcome=… latency_ms=…`, `WARNING … refused reason=unknown_tool`); grep: keys in plugin stderr 0, keys in gateway log 0, prompt text in plugin stderr 0, prompt text in gateway log 0; provider log stores `model` and `prompt_chars` only |
| Result | `LIVE CLIENT CHECK PASS`, `LIVE GATEWAY PROOF PASS` |

The earlier stub-gateway proof (`pl1_stub_gateway.py`, `pl1_client_check.py`,
`04-sdk-client-check.out`, `05-content-free-logs.out`) is superseded and was removed; the
stub was a standalone re-implementation of the `/mcp` contract and is no longer used.

| Step | Command | Output | Result |
|---|---|---|---|
| 1 | `python3 -m venv $V`; `$V/bin/python -m pip install --upgrade pip` | `01-venv-and-pip.out` | pip 26.3.1 |
| 2 | `$V/bin/python -m pip install ./plugins/sabiroute-mcp` | `02-install-plugin.out` | `Successfully installed ... mcp-2.4.1 ... httpx2-2.18.1 ... sabiroute-mcp-0.1.0` |
| 3 | `sabiroute-mcp --version`; `pip show mcp sabiroute-mcp`; entry point; `print-config`; missing key | `03-version-show-entrypoint-printconfig.out` | `sabiroute-mcp 0.1.0`; `mcp 2.4.1`; entry point `('sabiroute-mcp', 'sabiroute_mcp.plugin:plugin')`; descriptor `HarnessPlugin(name='sabiroute-mcp', version='0.1.0', api_version=1, cli_command='sabiroute-mcp', ...)`; `print-config` snippets; `serve` without key exits 2 with `SABIROUTE_API_KEY is required` |
| 4 | `bash live/run_live_proof.sh` (fresh venv + real gateway + SDK client) | `04-live-gateway-proof.out` | see the table above; `LIVE GATEWAY PROOF PASS` |
| 5 | content-free log check | inside `04-live-gateway-proof.out` §5–§6 | grep counts 0 for keys/prompt text in plugin stderr and gateway log |
| 6 | `$V/bin/python -m pip install --force-reinstall ./plugins/sabiroute-mcp` (update in place) | `06-update-reinstall.out` | reinstall ok; `sabiroute-mcp 0.1.0` |
| 7 | `$V/bin/python -m pip uninstall -y sabiroute-mcp`; `ls $V/bin/sabiroute-mcp`; `import sabiroute_mcp`; reinstall | `07-uninstall.out`, `07-uninstall.out.append` | uninstalled; console script absent; import exit 1; reinstall restores `sabiroute-mcp 0.1.0` |
| 8 | second venv `$G`: `pip install ./plugins/sabiroute-mcp`, `pip install -e .`, `$G/bin/sabiroute plugins` | `08-gateway-venv-discovery.out` | `mcp 2.4.1`, `sabiroute 0.1.0`, `sabiroute-mcp 0.1.0`; `sabiroute-mcp 0.1.0 api=1 command=sabiroute-mcp registered readme=README.md SabiRoute MCP server: stdio bridge to the gateway MCP surface` (plus `sabicrew`) |
| 9 | `sabiroute plugins index --check` (before write) → `--write` → `--check` → `plugins` | `09-plugins-index.out`, `09-plugins-index.out.append` | before: `index is stale vs plugins/ folder`; after `--write`: `plugins index: ok`; `--check` exit 0; `sabiroute plugins` lists `sabiroute-mcp` |
| 10 | Regression repair pass (2026-12-23): five test files, plugin/packaging tests, ruff, `index --check` | `10-tests.out` | 73 passed (five files), 47 passed (plugin/packaging), `All checks passed!`, `plugins index: ok` |

Notes on the proof:
- The live gateway ran the real `create_app` routes with disposable in-memory API-key state
  (`InMemoryApiKeyStore`, the suite's double) and a disposable test provider as the execution
  engine; it did not connect to PostgreSQL/Redis and did not call a paid upstream. The test
  provider is an OpenAI-compatible upstream stand-in, not a stub of the gateway contract.
- `plugins/index.json` marks a folder plugin `registered: true` only when its entry point is
  installed in the interpreter that runs the generator; `sabiroute-mcp` was installed editable
  (no deps) into the dev `.venv` for the regeneration, so the index now carries
  `api_version: 1`, `registered: true` and the current `plugin_json_sha256`.
- `sabiroute-mcp` stderr logging: the HTTP stack's per-request INFO lines were silenced
  (`httpx2`/`httpcore2` set to WARNING) so stderr carries only the plugin's content-free lines.
- No secret is written in any command file: the proof keys are disposable test strings
  (tenant keys are `sr_…` strings held only in the temp state dir, not printed).

## Tests (`10-tests.out`)

```
$ .venv/bin/python -m pytest tests/test_fs003_key_lifecycle.py tests/test_p1_model_discovery.py \
    tests/test_sc_t7_02_plugin_index.py tests/test_pl1_sabiroute_mcp.py tests/test_tbr08_mcp_server.py -q
73 passed in 2.36s
$ .venv/bin/python -m pytest tests/test_pl1_sabiroute_mcp.py tests/test_sabicrew_plugin.py \
    tests/test_sc_t7_01_packaging.py -q
47 passed in 2.93s
$ .venv/bin/python -m ruff check tests/test_pl1_sabiroute_mcp.py plugins/sabiroute-mcp \
    src/sabiroute/mcp/server.py src/sabiroute/api/model_discovery.py tests/test_tbr08_mcp_server.py
All checks passed!
$ .venv/bin/sabiroute plugins index --check
plugins index: ok (/Users/airm2/My ML Hub/SabiRoute/plugins/index.json)
```

The dev `.venv` has `mcp 2.3.0`; the clean-venv proof runs `2.4.1`. Both pass the same plugin
behaviour (server API used exists in 2.3.0 and 2.4.1).

## Definition of Done (§19)

- [x] Owner acceptance in `APPROVALS.md`; owner closure confirmed 2026-12-23 with O-PL1-01 and O-PL1-08 ticked in the spec (`PHASE_MAP.md` intentionally not edited by this slice).
- [x] Implementation of T1–T3 only.
- [x] `gateway.models` in `src/sabiroute/mcp/server.py` with tests.
- [x] SDK-based stdio server serving exactly `sabiroute_chat` and `sabiroute_models` in a clean
  temp venv with literal §9/§12 commands recorded (`commands/`), real SDK client
  `initialize`, `tools/list`, `tools/call` against a running SabiRoute gateway process,
  negative cases, tenant isolation, admin-key refusal, content-free logs.
- [x] `plugins/index.json` and `plugins/README.md` updated only for the proven plugin;
  `sabiroute plugins index --check` ok.
- [x] `PL-MATRIX.md` PL-1 row updated BLOCKED -> WORKING with this evidence.
- [x] No commit, push, branch, rebase or merge; no Compass, Glasshouse, Lantern, S4b,
  APPROVALS-post-acceptance, PHASE_MAP or unrelated files touched.

## Open notes for the owner

- O-PL1-08 (confirm `mcp>=2.4,<3`): resolved to `mcp 2.4.1` on 3.11/3.12/3.13; the range did
not need widening. Confirmed by owner 2026-12-23; O-PL1-01 and O-PL1-08 are ticked in the spec
and the closure is recorded in `docs/planning/APPROVALS.md`.
- `sabiroute_usage` / `gateway.usage` remains deferred (O-PL1-04).
