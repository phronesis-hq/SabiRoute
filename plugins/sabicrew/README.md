# SabiCrew (standalone distribution)

SabiCrew is SabiRoute's connector plugin for external coding harnesses. The
`sabicrew` command creates an isolated **seat** for a harness (Claude Code,
OpenCode, Codex, or any harness with a manifest under
`src/sabiroute/harness/manifests/`): it renders the harness home, points the
harness at the SabiRoute gateway, issues an ephemeral seat key, and starts
the harness in the foreground.

## What it is

- A standalone distribution, `plugins/sabicrew/` (SC-T7-01), that installs
  into any Python 3.11–3.13 venv: `sabicrew --version` works with nothing
  else installed.
- A **shell** around the SabiRoute gateway's seat CLI. The seat
  implementation, the host adapters (`sabiroute.seat_host`), the host
  contract (`sabiroute.harness.host`) and the bundled harness manifests live
  in the `sabiroute` package. The distribution carries no `sabiroute`
  imports at import time (two severed seams: dispatch
  `sabicrew.plugin:sabicrew_main` and the `sabicrew.host_shim` protocols).
- Registered under the `sabiroute.harness_plugins` entry-point group
  (API version 1) so `sabiroute plugins` discovers it.

## Who it is for

Operators and developers running a SabiRoute gateway who want coding
harnesses to run as scoped seats under SabiRoute's keys, budgets and
routing. It is not a model router and not a standalone server.

## Capabilities

| Area | Commands |
|---|---|
| Seat connect | `sabicrew connect <harness> --model <virtual-model> [--exec [--message <text>]] [--print] [--json]` |
| Read-only seat state | `sabicrew ps [--json]`, `sabicrew logs <seat>`, `sabicrew roster` |
| Supervisor | `sabicrew up / down / restart / attach / exec / park / unpark / …` |
| Approvals | `sabicrew approve request / answer / list` (`connect --exec` needs a live allow row) |
| Read-only TUI view | `sabicrew tui` |

## Requirements

- Python `>=3.11,<3.14` (the distribution declares `requires-python` that way).
- `pyyaml>=6.0.2` (installed automatically).
- For **host verbs** (`connect`, `ps`, supervisor verbs, …): the `sabiroute`
  gateway package installed in the same venv from this checkout:

  ```bash
  python -m pip install -e .
  ```

- A SabiRoute config with `harness_plane.enabled: true`, the virtual model
  the seat is bound to in `model_list`, and (for `connect --exec`) a
  `DATABASE_URL` Postgres database and an allow-once/allow-session approval
  row for `<harness>` + `connect.exec`.
- Without the gateway installed, `sabicrew --version` still works and every
  host verb exits `2` with a `host not configured` message.

## Supported harness / runtime versions

Bundled manifests in `src/sabiroute/harness/manifests/`:

| Harness id | Harness | `verified_against` |
|---|---|---|
| `claude-code` | Claude Code | tested, 2.1.347 (2026-12-12) |
| `opencode` | OpenCode | see manifest header |
| `codex` | Codex | see manifest header |

A custom harness is a `*.harness.yaml` listed in
`harness_plane.registry_paths`.

## Install (clean checkout / venv)

From the repository root:

```bash
python3 -m venv .venv-sabicrew && source .venv-sabicrew/bin/activate
python -m pip install -e .
python -m pip install ./plugins/sabicrew
sabicrew --version
```

Expected: `sabicrew 0.1.0`.

## Update / uninstall

```bash
python -m pip install --upgrade --force-reinstall ./plugins/sabicrew
python -m pip uninstall -y sabicrew
```

## Verification command

```bash
sabicrew --version          # sabicrew 0.1.0
sabiroute plugins           # sabicrew 0.1.0 api=1 command=seat registered readme=README.md ...
```

Or, with the gateway installed, a dry run against an enabled config (see
below):

```bash
sabicrew connect claude-code --model demo-model --config sabicrew.local.yaml --print
```

## Quick-use example

Create `sabicrew.local.yaml` in the repo root (the virtual model must be in
`model_list`):

```yaml
model_list:
  - model_name: demo-model
    litellm_params:
      model: openai/gpt-4o-mini
harness_plane:
  enabled: true
```

Dry run (default; prints files, env names and launch command, writes
nothing, issues no key):

```bash
sabicrew connect claude-code --model demo-model --config sabicrew.local.yaml --print
```

Exec (needs `DATABASE_URL` and a live approval row for `<harness>` +
`connect.exec`; see Permissions):

```bash
sabicrew connect claude-code --model demo-model --config sabicrew.local.yaml --exec
```

Headless exec (`launch.prompt_argv` replaces the interactive launch):

```bash
sabicrew connect claude-code --model demo-model --config sabicrew.local.yaml --exec --message "explain this repo"
```

Machine-readable output: add `--json` to any of the above.

## Permissions

- `connect --exec` is gated (SC-T6-04): it refuses with
  `approval_required` until an owner has answered an
  `allow-once`/`allow-session` approval row for the seat name (`<harness>`
  id) and action `connect.exec`. Raise and answer it with the supervisor
  running:

  ```bash
  sabicrew approve request claude-code connect.exec --config sabicrew.local.yaml --ttl 600
  sabicrew approve answer <request_id> allow-once
  ```

- The seat key is ephemeral: issued for the run, placed only in the child
  harness process environment, redacted in all output, and revoked when the
  run exits.
- Seat homes are isolated directories under the seat state dir
  (`SABIROUTE_SEAT_STATE_DIR`, else `$XDG_STATE_HOME/sabiroute/harness`,
  else `~/.local/state/sabiroute/harness`); rendered file modes are applied
  from the manifest (e.g. `claude/settings.json` mode `0600`).
- Read-only verbs (`ps`, `logs`, …) do not need `DATABASE_URL`.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `sabicrew: sabicrew host not configured: …` (exit 2) | The `sabiroute` gateway is not installed in this venv. Run `python -m pip install -e .` from the repo root. |
| `harness_plane_disabled: harness_plane.enabled is false; …` | Pass `--config <yaml>` with `harness_plane: {enabled: true}` (or set `SABIROUTE_CONFIG_PATH`). |
| `config_load_failed: …` | The `--config` path does not exist or fails validation; fix the path/fields. |
| `database_url_required: DATABASE_URL is required to issue a seat key; use --print for a dry run` | `--exec` needs `DATABASE_URL`; use `--print` for a dry run. |
| `approval_required: connect --exec for seat '<id>' action 'connect.exec' has no live allow-once/allow-session approval; …` | Raise and answer an approval row (see Permissions); the supervisor must be reachable. |
| `model_not_found` / unknown model | The `--model` value must appear in the config's `model_list`. |
| `[degraded: no supervisor]` then `seats: total=0` (exit 3) | `ps` and other read-only verbs still answer from the state file when the per-project supervisor is not running; exit code 3 marks the degraded answer. |

## Source files

- `plugins/sabicrew/pyproject.toml` — package metadata, `sabicrew` script, entry point
- `plugins/sabicrew/plugin.json` — catalogue manifest (name, version, `cli_command`)
- `plugins/sabicrew/src/sabicrew/plugin.py` — `sabicrew_main` (console script), `sabicrew_plugin` (entry point), gateway wiring
- `plugins/sabicrew/src/sabicrew/host_shim.py` — the injected host protocols (`ConfiguredHost`, `configure`, `configured_host`)
- `plugins/sabicrew/CHANGELOG.md`, `plugins/sabicrew/releases/v0.1.0.md` — history and release note
- Gateway side: `src/sabiroute/seat_host.py` (`configure_standalone`), `src/sabiroute/seat_cli.py`, `src/sabiroute/harness/`
- Specs: `docs/planning/harness-plane/SABICREW_TIER_REGISTER.md`, `docs/planning/harness-plane/SABICREW_PLUGIN_BOUNDARY.md`, `docs/planning/plugins/PL-5_SABICREW_BUILD_SPEC.md`

## Registry submission checklist (SC-T7-03)

- **Name / version:** `sabicrew` `0.1.0` (`plugin.json`, `pyproject.toml`)
- **Description:** SabiCrew standalone distribution: seat harness connector (SC-T7-01)
- **Entry points:** `sabicrew` console script; `sabiroute.harness_plugins` → `sabicrew.plugin:sabicrew_plugin` (API v1)
- **Host contract:** two severed seams — dispatch + `sabicrew.host_shim` protocols; gateway adapter `sabiroute.seat_host`
- **Index:** `plugins/index.json` (generated, drift-checked — `sabiroute plugins index --check`)
- **Install:** `python -m pip install ./plugins/sabicrew` (fresh-venv verified, zero host imports)
- **Publish:** `.github/workflows/plugin-publish.yml` (dry-run default; staged, immutable, hashed plans)
