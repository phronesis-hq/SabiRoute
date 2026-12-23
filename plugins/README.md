# Plugins

Every SabiCrew/SabiRoute plugin lives here, one folder per plugin:

```
plugins/<name>/
  README.md          what it is, how to install/use it
  plugin.json        name, version, api_version, cli_command, description
  CHANGELOG.md       per-plugin history (short index)
  releases/          one note per version: releases/vX.Y.Z.md (from _template.md)
```

- Registered (installed) plugins are discovered via the
  `sabiroute.harness_plugins` entry-point group.
- Folder-only plugins (not yet installed) still appear in
  `sabiroute plugins` with `registered: false`.

| Plugin | Folder | Status |
|---|---|---|
| SabiCrew | [sabicrew/](sabicrew/) | ✅ registered, v0.1.0 |
| SabiRoute MCP server | [sabiroute-mcp/](sabiroute-mcp/) | ✅ registered, v0.1.0 (PL-1: stdio MCP bridge to the gateway `/mcp` surface) |
