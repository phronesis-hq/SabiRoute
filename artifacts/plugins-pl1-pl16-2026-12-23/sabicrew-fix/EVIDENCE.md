# SabiCrew fix + PL-1…PL-16 catalogue inventory — evidence (2026-12-23)

No commits, pushes, branches, rebases or merges were made. All changes are
local working-tree edits on `feat/operation-compass-c0-source-typing`.

## 1. SabiCrew root cause

Repro (before the fix) is in `../repro/` (`09…11`): in a fresh venv with
only `sabicrew` installed, `sabicrew --help`, `connect` and `ps` printed

```
sabicrew: sabicrew host not configured: the gateway adapter must call sabicrew.host_shim.configure() before host-dependent verbs run
```

and exited 2. Causes found (three, all fixed):

1. **Nobody wired the host shim.** `sabiroute.seat_host.configure_standalone`
   (the gateway adapter that calls `sabicrew.host_shim.configure()`) existed
   but had no production caller. The standalone `sabicrew.plugin:sabicrew_main`
   checked `configured_host()` and refused — it never attempted to configure.
2. **One-command install could not work.** `plugins/sabicrew/pyproject.toml`
   declares only `pyyaml`; the seat CLI (`sabiroute.seat_cli`) and host
   adapters live in the `sabiroute` package. A `sabicrew connect` needs
   `sabiroute` installed in the same venv (README now says so, and
   troubleshooting names the error).
3. **Two-package venv broke discovery.** With `sabiroute` and the standalone
   `sabicrew` installed together, `sabiroute plugins` failed with
   `sabicrew: did not resolve to a HarnessPlugin` (two distinct
   `HarnessPlugin` dataclasses; gateway `_coerce` used `isinstance`), then
   `conflicting plugin registrations (0.1.0 vs 0.1.0)` (built-in vs
   standalone descriptor differ only in description). Discovery now accepts
   the same-shape descriptor by value and dedupes same-identity registration
   (name/version/api/cli_command equal); a different command/version still
   refuses.

Also fixed: in-tree `sabicrew --version` (script → `sabiroute.harness.plugin:sabicrew_main`)
printed the seat usage text; it now prints `sabicrew 0.1.0` host-free.

4. **Real approvals were invisible to `connect --exec`.** The supervisor
   daemon's `seat approve request|answer` writes `state_dir/supervisor/supervisor.json`
   (`supervisor.py:1197`), but `seat_cli._build_approval_store` read
   `state_dir/supervisor/state.json` (`seat_cli.py:626`). A real
   `approve request` + `approve answer allow-once` therefore still produced
   `approval_required` on `connect --exec`. Found by running the real flow
   (pre-fix refusal recorded in the session log; the unit tests faked the
   store, which is why it was missed). Fixed `_build_approval_store` to read
   `supervisor.json`; regression test
   `test_approval_store_reads_the_file_the_daemon_writes` added.

## 2. Files changed (this session)

| File | Change |
|---|---|
| `plugins/sabicrew/src/sabicrew/plugin.py` | `_configure_from_gateway` / `_config_path_from_args`; `sabicrew_main` lazily imports an installed gateway and calls `seat_host.configure_standalone(config.harness_plane, known_models=…)`; no gateway ⇒ unchanged closed refusal (exit 2); unusable config ⇒ configured with `enabled=False` so the seat CLI names the real error |
| `src/sabiroute/harness/plugin.py` | `sabicrew_main` answers `--version`; `_by_value_descriptor` + `_coerce` accept same-shape descriptors; `_same_registration` dedupes same-identity registration; `run_plugins_index_command` turns `HarnessPluginError` into a message + exit 2 instead of a traceback |
| `plugins/sabicrew/README.md` | Full per-plugin README: what/who/capabilities/requirements/harness versions/literal install + update/uninstall + verification + quick-use + permissions/troubleshooting/source links; keeps SC-T7-03 submission checklist |
| `plugins/sabicrew/CHANGELOG.md` | `Unreleased` bullet for the fix |
| `tests/test_sc_t7_01_packaging.py` | `-S` isolation for dist-only subprocess; 2 regression tests: standalone script wires installed gateway and renders a dry-run; missing config names `config_load_failed` |
| `tests/test_sabicrew_plugin.py` | 3 tests: in-tree `--version`; by-value descriptor accepted (bad api refused); same-identity registration deduped (different command refused) |
| `src/sabiroute/seat_cli.py` | `_build_approval_store` now reads `state_dir/supervisor/supervisor.json` — the file the supervisor daemon's `approve` verb writes (was `state.json`, so real approvals never opened the gate) |
| `tests/test_sc_t6_04_exec_gate.py` | `test_approval_store_reads_the_file_the_daemon_writes`: approval written through `SupervisorStore` passes `_check_exec_approval` built by `_build_approval_store` |
| `artifacts/.../sabicrew-fix/disposable-exec/run-disposable-exec.sh` | Driver for the throwaway Postgres cluster end-to-end `--exec` run (creates, migrates, runs, cleans up) |

## 3. Clean-venv verification (literal README commands)

Environment: fresh `python3 -m venv` (Python 3.11.16, pip 26.3.1) at
`/tmp/sabicrew-readme-verify.BlBdfl/venv`; `python -m pip install -e .`
(gateway from this checkout), `python -m pip install ./plugins/sabicrew`;
`pyyaml`, `sabiroute 0.1.0`, `sabicrew 0.1.0`, `litellm 1.115.0`, `pydantic 2.14.4`.
Per-command output, cwd, timestamp and exit code: `commands/*.out`.
Driver: `verify.sh <venv>`.

| # | Command | Exit | Result |
|---|---|---|---|
| 00 | env record | – | `commands/00-env.out` |
| 01 | `sabicrew --version` | 0 | `sabicrew 0.1.0` |
| 02 | `sabiroute plugins` | 0 | `sabicrew 0.1.0 api=1 command=seat registered readme=README.md …` |
| 03 | `sabiroute plugins index --check` | 0 | `plugins index: ok (…/plugins/index.json)` |
| 04 | `sabicrew connect claude-code --model demo-model --config sabicrew.local.yaml --print` | 0 | `dry-run: harness=claude-code model=demo-model`, `command=claude`, redacted env, `claude/settings.json mode=0600` |
| 05 | same + `--json` | 0 | JSON result `status: dry-run`, `key_id: null`, manifest verified_against 2.1.347 |
| 06 | `sabicrew ps --config sabicrew.local.yaml` | 3 | `[degraded: no supervisor]` / `No seats running` / `seats: total=0` (exit 3 = degraded answer, documented) |
| 07 | dist-only venv `sabicrew --version` | 0 | `sabicrew 0.1.0` |
| 08 | dist-only venv `sabicrew connect … --print` | 2 | `sabicrew host not configured …` (closed refusal kept) |
| 09 | `pip uninstall -y sabicrew` | 0 | uninstalled |
| 10 | `sabicrew --version` after uninstall | 127 | `command not found` |
| 11 | `pip install` of a copied `plugins/sabicrew` folder (clone-one-plugin mechanism) | 0 | installed without nesting `.git` |
| 12 | `sabicrew --version` after reinstall | 0 | `sabicrew 0.1.0` |
| 13 | pytest (repo `.venv`) `test_sc_t7_01_packaging`, `test_sabicrew_plugin`, `test_rem_wave2_plugin_discovery`, `test_sc_t7_02_plugin_index` | 0 | 79 passed |

Extra (uv fresh venv at `/tmp/sabicrew-repro-after.HzTlMi`, gateway editable +
standalone copy, stub harness manifest in `harness_plane.registry_paths`):

- `commands/14-exec-approval-and-db.out`

## 4. `connect --exec` — WORKING end-to-end on a disposable Postgres (2026-12-23)

The owner's local database (127.0.0.1:5432) was **not migrated and not
contacted**. Verification used a throwaway PostgreSQL 17.10 cluster:
`mktemp -d` data dir, random free port on 127.0.0.1, `--auth=trust`, `LC_ALL=C`
(macOS postmaster needs a valid locale), `fsync=off`; database
`sabiroute_disc`, user `sabiroute`. Repository migrations applied with
`python -m sabiroute.migrate` (`SABIROUTE_SCHEMA_GROUPS` unset → `full`):
35 tables; `sabiroute_api_keys` has `allowed_models`, `lineage_id`,
`organisation_id`, `workspace_id`, `owner_member_id`.

Driver: `disposable-exec/run-disposable-exec.sh <venv>` (venv =
`/tmp/sabicrew-readme-verify.BlBdfl/venv`, gateway editable + installed
standalone `sabicrew`). Per-command output, cwd, timestamp and exit code:
`commands/20…28*.out`.

| # | Step | Exit | Result |
|---|---|---|---|
| 20 | cluster init/start + `createdb` | 0 | PostgreSQL 17.10, endpoint `127.0.0.1:61307`, db `sabiroute_disc` |
| 21 | `python -m sabiroute.migrate` | 0 | `Migrations applied (groups=full).`; 35 tables; all five new key columns present; 0 keys |
| 22 | `sabicrew connect stub-harness … --exec` with no approval | 2 | `approval_required: connect --exec for seat 'stub-harness' action 'connect.exec' has no live allow-once/allow-session approval …` (fails closed) |
| — | `sabicrew supervisor --ready-file …` | – | daemon bound `<project>/.sabiroute/supervisor.sock` (0600), ready |
| 23 | `sabicrew approve request stub-harness connect.exec` | 0 | row `1fdfff552b28990e`, `status: pending`, TTL 900 s |
| 24 | `sabicrew approve answer 1fdfff552b28990e allow-once --by owner` | 0 | row `status: allow-once`, `answered_by: owner` |
| 25 | `sabicrew approve list` | 0 | `pending: []`, `expired: []` |
| 25b | daemon payload | – | `state/supervisor/supervisor.json` holds the answered row; mission events `approval.requested`, `approval.answered` |
| 26 | `sabicrew connect stub-harness --model demo-model … --exec --allow-unverified --json` | 0 | gate opened; `status: exec`; key id + fingerprint in plan (token redacted); stub harness launched (`stub-harness-launched`) |
| 27 | DB + seat home | – | one row `sabiroute_api_keys`: `key_id=c32d89f9f493e22933e4b0c9`, `name=seat:seat_7bef…`, `project_id=local`, `allowed_models=["demo-model"]`, `created_at` set, `revoked_at` set (connect revokes the key when the harness exits); `stub/config.json` mode `0600` |
| 28 | cleanup | – | supervisor stopped via socket `op=stop`; `pg_ctl -m fast stop`; temp dirs `/tmp/sabicrew-pg.ptjtKw` and `/tmp/sabicrew-exec.H5Cp9o` removed; verified gone, port 61307 answering nothing, no supervisor process, 5432 still up and untouched |

Notes:
- The approval row was created and answered only through the real
  supervisor daemon (`approve request`/`approve answer` over its control
  socket). No state was hand-inserted. The earlier seeded-`state.json`
  attempt (`commands/14-exec-approval-and-db.out`) is superseded and is kept
  only as history of why the real flow was investigated.
- `connect --exec` path proven: `_check_exec_approval` → `SeatService.create_seat`
  → `GatewayKeyIssuer(PostgresApiKeyStore).issue_seat_key` → home render →
  runner launch → `close_seat` revoke.
- Tests after the fix (repo `.venv`): `test_sc_t6_04_exec_gate`,
  `test_sc_t6_04_approvals`, `test_sc_t6_04_approval_panel`,
  `test_sc_t7_01_packaging`, `test_sabicrew_plugin`,
  `test_sc_t7_02_plugin_index` → **59 passed**; `ruff check` on
  `seat_cli.py`, `test_sc_t6_04_exec_gate.py`, `harness/plugin.py`,
  `plugins/sabicrew/src/sabicrew/plugin.py` → all checks passed.
- `sabicrew connect --exec` now **WORKING** for this flow. Not exercised:
  real harness binaries (`claude`, `opencode`, `codex`) under `--exec`, and
  `--exec --message` against a live model/gateway (the stub harness proves
  the gate, key issuance, home render and launch; the model call is outside
  this proof).

## 5. PL-1…PL-16 inventory (catalogue state)

Full matrix (classification, authoritative source, in-tree location, reason,
owner decision per item): **`artifacts/plugins-pl1-pl16-2026-12-23/PL-MATRIX.md`**.
Status labels are distinct: `WORKING`, `NOT VERIFIED`, `BLOCKED`,
`NOT A PLUGIN`.

Only `sabicrew` exists as a distribution today (`plugins/sabicrew/`, verified
above). Every other PL item is a gateway component, data/test pack, external
integration, SDK/library, not a plugin at all, or owner-held NOT STARTED;
none was placed in `plugins/` (no fake wrappers). Catalogue state evidence:
`commands/30-catalogue-and-registry-state.out` (`sabiroute plugins index --check`
→ ok; `sabiroute plugins` → one row, `sabicrew`; `plugins/` → `README.md`,
`index.json`, `sabicrew/`). `plugins/index.json` and `plugins/README.md`
already list only `sabicrew` and were left unchanged.

| PL | Name | Spec (authoritative) | Implementation in tree | Standalone plugin? | Status |
|---|---|---|---|---|---|
| PL-1 | SabiRoute MCP server | D13 §PL-1; no `PL-1_*.md` | none (Phase 62) | Owner-held, NOT STARTED (R2-P06) | **BLOCKED** |
| PL-2 | Route packs | D13 §PL-2; no `PL-2_*.md` | none (Phase 63) | Owner-held, NOT STARTED | **BLOCKED** |
| PL-3 | Observability plugins | `PL-3_OBSERVABILITY_PLUGINS_BUILD_SPEC.md` | `observability/grafana/`, `tools/monitor/`, `monitoring/otel.py` | Gateway component / extension | **NOT A PLUGIN** |
| PL-4 | Capability packs | D13 §PL-4; no `PL-4_*.md` | none (Phase 62) | Owner-held, NOT STARTED | **BLOCKED** |
| PL-5 | SabiCrew harness plugin family | `PL-5_SABICREW_BUILD_SPEC.md` | `src/sabiroute/harness/`, `plugins/sabicrew/` | **Yes** — standalone distribution | **WORKING** (dry run, discovery, version, `--exec` end to end on disposable Postgres); real-harness `--exec` and live-model `--exec --message` **NOT VERIFIED** |
| PL-6 | SabiChat (consumer app) | D13 §PL-6 — "not a plugin" | consumer app + `web/` UI | No — not a plugin at all | **NOT A PLUGIN** |
| PL-7 | Console / Phase 15 dashboard | `PL-7_CONSOLE_DASHBOARD_BUILD_SPEC.md` | `web/` console assets + dashboard APIs | Gateway component | **NOT A PLUGIN** |
| PL-8 | TypeScript client SDK | D13 §PL-8; no `PL-8_*.md` | none (Phase 63) | Owner-held, NOT STARTED; SDK/library | **BLOCKED** |
| PL-9 | chef-p-security-toolkit skill | `PL-9_CHEFP_SECURITY_TOOLKIT_INTEGRATION_SPEC.md` | `registry/entries/chef-p-security-toolkit.json` (listing only; never vendored) | External integration | **NOT A PLUGIN** (upstream install command **NOT VERIFIED**) |
| PL-10 | public-apis skill | `PL-10_PUBLIC_APIS_SKILL_INTEGRATION_SPEC.md` | `registry/entries/sabiroute-demo-routes.json`, `registry/sabiroute-demo-routes.yaml` (listing/data only) | External integration + data pack | **NOT A PLUGIN** (endpoint re-verification **NOT VERIFIED**) |
| PL-11 | Plugin registry and discovery | `PL-11_PLUGIN_REGISTRY_BUILD_SPEC.md` | `harness/plugin.py`, `plugin_registry.py`, `registry_cli.py`, `plugin_index.py`, `registry/` | Core gateway component | **NOT A PLUGIN** (exercised: `sabiroute plugins`, index check, `registry list`) |
| PL-12 | Python client SDK | `PL-12_PYTHON_SDK_BUILD_SPEC.md` | `src/sabiroute/sdk/` (inside `sabiroute` wheel per PL12-T3-01) | Core library | **NOT A PLUGIN** (PyPI upload **NOT VERIFIED** / not performed) |
| PL-13 | Provider adapter packs | `PL-13_PROVIDER_ADAPTER_PACKS_BUILD_SPEC.md` | `src/sabiroute/providers/adapter_manifest.py`, `conformance.py` | Core gateway component | **NOT A PLUGIN** |
| PL-14 | Routing benchmark and regression packs | `PL-14_ROUTING_BENCHMARK_PACKS_BUILD_SPEC.md`, `PL-14_T0_CONTRACT.md` | `src/sabiroute/benchmarks/routing_pack*.py` | Data/test packs + runner | **NOT A PLUGIN** |
| PL-15 | Controlled MCP tool proxy | `PL-15_CONTROLLED_MCP_TOOL_PROXY_BUILD_SPEC.md` | `ToolFirewallSettings`, `harness/host.py`, `seat mcp serve` | Core gateway component | **NOT A PLUGIN** |
| PL-16 | Route migration and compatibility doctor | `PL-16_ROUTE_MIGRATION_DOCTOR_BUILD_SPEC.md` (Tier 0 only) | setup/config CLI (`sabiroute config …`) | Core CLI component | **NOT A PLUGIN** (development **BLOCKED** beyond Tier 0) |

Counts: WORKING 1; BLOCKED 5 (PL-1, PL-2, PL-4, PL-8, PL-16); NOT A PLUGIN 10.
Missing specs: PL-1, PL-2, PL-4, PL-6, PL-8 have **no `PL-*.md` build spec**
in `docs/planning/plugins/` (their names/status come from the D13 blueprint
and PHASE_MAP; PL-1/2/4/8 are owner-held, PL-6 is not a plugin).

## 6. Remaining gaps

- PL-1…PL-16 other than PL-5: no self-contained `plugins/<slug>/` folders
  were created (no spec-approved distributions exist); this is reported, not
  faked. The catalogue is **not complete**; per-item classification and the
  exact owner decision needed are in `../PL-MATRIX.md`.
- `connect --exec`: verified end to end on a disposable migrated Postgres
  with the real supervisor approve flow and a stub harness (§4). Still
  unverified: `--exec` with the real `claude`/`opencode`/`codex` binaries
  and `--exec --message` against a live gateway/model.
- `sabicrew approve request|answer` needs the supervisor daemon running
  (degraded mode refuses it by design); start it with
  `sabicrew supervisor --ready-file <path> --config <cfg> --project-dir <p> --state-dir <s>`.
- The owner's local database at 127.0.0.1:5432 still predates the
  `allowed_models` column; running against it needs `python -m sabiroute.migrate`
  with an explicit owner decision (not done here).
- `sabiroute plugins` in a venv that has both `sabiroute` and the standalone
  `sabicrew` was fixed; a plain dist-only venv still has no `sabiroute`
  console script, by design.
