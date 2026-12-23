# SabiRoute MCP server Changelog

Per-plugin history for `sabiroute-mcp`. Release notes live in
[`releases/`](releases/); this file is the short index.

## 0.1.0

- Initial standalone distribution (PL-1): official `mcp` SDK stdio server
  mapping `sabiroute_chat` -> `gateway.chat` and `sabiroute_models` ->
  `gateway.models` over the gateway `POST /mcp` surface.
- `sabiroute-mcp serve`, `--version`, and `print-config <claude-code|codex|cursor>`.
- Registered under `sabiroute.harness_plugins` (API version 1).
  See [releases/v0.1.0.md](releases/v0.1.0.md).
