# SabiRoute MCP server (standalone distribution)

`sabiroute-mcp` is SabiRoute's stdio MCP server: an official-`mcp`-SDK stdio
bridge that forwards two client-safe tools to a running SabiRoute gateway's
`/mcp` surface.

## What it is and is not

- It **is** a stdio MCP server (official `mcp` Python SDK) started by an MCP
  client (Claude Code, Codex, Cursor, …) as `sabiroute-mcp serve`. It maps
  client tool aliases to the gateway's fixed MCP capabilities over
  `POST /mcp` (Streamable HTTP, JSON-RPC 2.0, Bearer client key).
- It is **not** a model router, a standalone server, or a new HTTP listener.
  The gateway `/mcp` route remains the sole HTTP MCP surface and the only
  place routing, budgets, keys, quota and model allowlists are enforced.
- It is **not** the PL-15 controlled MCP tool proxy: no tool execution, no
  filesystem/network proxying, no approvals, no sandbox.
- It carries no gateway (`sabiroute`) imports; it talks to the gateway only
  over HTTP.

## Requirements

- Python `>=3.11,<3.14` (`requires-python` in `pyproject.toml`).
- `mcp>=2.4,<3` (installed automatically; the resolved version on the proof
  machine is recorded in the PL-1 evidence).
- A reachable SabiRoute gateway exposing `/mcp`, and a **client** API key.
  Admin credentials gain no admin surface through this bridge.

## Install / update / uninstall

From the repository root:

```bash
# install into a fresh venv (pulls the pinned mcp SDK from PyPI; no gateway package needed)
python3 -m venv /tmp/pl1-venv
/tmp/pl1-venv/bin/python -m pip install --upgrade pip
/tmp/pl1-venv/bin/python -m pip install ./plugins/sabiroute-mcp
/tmp/pl1-venv/bin/python -m pip show mcp sabiroute-mcp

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

No state directory and no migrations. Removing the venv is a complete
uninstall. Harness registration is the client's own MCP config; the plugin
writes no harness files.

## Environment variables

| Variable | Required | Default | Meaning |
|---|---|---|---|
| `SABIROUTE_API_KEY` | yes | — | Gateway **client** key, sent as `Authorization: Bearer <key>` to `/mcp`. Never accepted as a tool argument. |
| `SABIROUTE_GATEWAY_URL` | no | `http://127.0.0.1:8000` | Gateway base URL (scheme + host[:port]); the plugin posts to `<url>/mcp`. Non-loopback allowed; HTTPS checks are not downgraded. |
| `SABIROUTE_MCP_TIMEOUT_S` | no | `120` | Bounded gateway request timeout in seconds (positive number). |

A missing `SABIROUTE_API_KEY` exits `2` with `sabiroute-mcp: SABIROUTE_API_KEY is required`
(the message names the variable, never its value).

## Harness configuration

Print a snippet (stdout only; writes no files) and paste it into the harness's
own MCP config:

```bash
sabiroute-mcp print-config claude-code   # JSON: ~/.claude.json or project .mcp.json
sabiroute-mcp print-config cursor        # JSON: ~/.cursor/mcp.json
sabiroute-mcp print-config codex         # TOML: ~/.codex/config.toml
```

Snippet shape (Claude Code / Cursor, JSON):

```json
{
  "mcpServers": {
    "sabiroute": {
      "command": "sabiroute-mcp",
      "args": ["serve"]
    }
  }
}
```

Snippet shape (Codex, TOML):

```toml
mcp_servers.sabiroute = { command = "sabiroute-mcp", args = ["serve"] }
```

The harness inherits `SABIROUTE_API_KEY` and optionally `SABIROUTE_GATEWAY_URL`
from its environment (or an `env` block in its MCP config); the snippet
deliberately carries no secret.

## Tools

Only these two client tools appear in `tools/list` (underscore aliases; the
dotted gateway capability names are internal and never listed):

| Client tool | Gateway capability | Closed arguments (`additionalProperties: false`) |
|---|---|---|
| `sabiroute_chat` | `gateway.chat` | `{"prompt": string, "model": string}` — both required; gateway enforces lengths (1..100000, 1..256) and the key's model allowlist |
| `sabiroute_models` | `gateway.models` | `{}` — no arguments; lists only the model names this key may call |

- `tools/call` for an alias forwards its arguments unchanged under the
  dotted capability name to `POST /mcp`.
- A `tools/call` naming a dotted capability (`gateway.chat`,
  `gateway.models`) or any other unknown tool is refused with MCP error
  `-32602` (`unknown tool`).
- No tenant, user, org or key argument exists; tenant identity is derived
  server-side from the key.
- No resources and no prompts; the server advertises the `tools` capability
  only.
- `sabiroute_usage` / `gateway.usage` is deferred (no client-key usage route
  exists).

## Failure messages

| Condition | Result |
|---|---|
| Missing/invalid `SABIROUTE_API_KEY` at startup | exit `2`, `sabiroute-mcp: SABIROUTE_API_KEY is required` |
| Bad `SABIROUTE_MCP_TIMEOUT_S` | exit `2`, `sabiroute-mcp: SABIROUTE_MCP_TIMEOUT_S must be a number|positive` |
| Gateway non-200 (e.g. 401 bad key, 403 model outside allowlist) | MCP error `-32000`, `gateway refused the request (status <N>)`; upstream body is never echoed |
| Gateway unreachable / timeout | MCP error `-32000`, `gateway unreachable` |
| Gateway response over 1 MiB | MCP error `-32000`, `gateway response too large` |
| Gateway JSON-RPC error | forwarded error code and message |
| Unknown or dotted tool name | MCP error `-32602`, `unknown tool` |

Stdout carries MCP protocol only; diagnostics and content-free logs
(`tools/call tool=… capability=… outcome=… latency_ms=…`; never prompt text,
model output, arguments or the key) go to stderr.

## Role of the gateway `/mcp` surface

The gateway `POST /mcp` endpoint (TBR-08) is unchanged by PL-1 except for the
accepted `gateway.models` capability addition. It requires a client key,
serves `tools/list` and `tools/call` for fixed capabilities with closed
schemas, and enforces key validity, allowed models, budgets, rate limits and
quota. This plugin is a transport bridge to that surface and adds no
permission and bypasses none.

## Verification

```bash
sabiroute-mcp --version      # sabiroute-mcp 0.1.0
sabiroute-mcp print-config claude-code
```

End-to-end: launch a gateway with a stub model, then run the SDK-client check
described in `docs/planning/plugins/PL-1_MCP_SERVER_BUILD_SPEC.md` §12 (the
literal script and its output live in
`artifacts/plugins-pl1-pl16-2026-12-23/pl1-mcp-server/`).
