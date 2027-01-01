# SCIE-06 — Developer Output Optimizer (phase 69)

**Status:** implementation merged on `main` (Wave C phase 69, #297, `75abf3a`, 2026-12-19). Local end-to-end proof on real captured developer-command output recorded 2026-12-24: `artifacts/scie-06-e2e-2026-12-24/e2e-evidence.json`. RTK remains not evaluated (`rtk_not_available`).
**Work package:** SCIE-06, spec §6.3 / §9 SCIE-06.
**Plan:** `SCIE/plans/WAVE_C_BUILD_PLAN.md` phase 69.

A local developer integration, not a gateway request-path transform: nothing
in this package runs inside a provider request, and the gateway never reads
its settings block. It compacts one developer command's captured output and
returns the exit status, stdout, stderr and a transform record.

## Integration contract

```python
from sabiroute.context_intelligence.developer_output import (
    CommandOutput, optimize_command_output,
)
from sabiroute.context_intelligence.config import DeveloperOutputSettings

result = optimize_command_output(
    CommandOutput(
        command="pytest", args=("-q",), exit_status=1,
        stdout=stdout_text, stderr=stderr_text,
    ),
    settings=DeveloperOutputSettings(enabled=True),
    store=None, tenant_id=None,
)
result.exit_status   # unchanged, every value including negative signal codes
result.stdout        # compacted stdout, or the original
result.stderr        # verbatim, never compacted, never merged into stdout
result.transform_record  # JSON-serialisable metadata, no output content
```

* **Exit status is passed through unchanged.** `0`, `1`, `2`, `126`, `127`,
  `137`, `-11`, `-9` are all returned as given.
* **stderr stays distinguishable.** stderr is returned byte-identical and is
  never compacted or mixed into stdout.
* **Failed tests remain individually identifiable.** The test-runner adapter
  keeps every `FAILED`/`ERROR`/`FAIL` marker line, failure totals, tracebacks
  and exit-code lines; passing test lines are summarised only as an explicit
  count. A failed run is never reduced to "tests failed".
* **Disabled is byte-identical.** `DeveloperOutputSettings.enabled` defaults
  to `False`; with no settings or disabled settings the input is returned
  unchanged and `transform_record.applied` is `False`
  (`reason: "disabled"`).
* **Unknown commands are refused unchanged** (`reason: "unknown_command"`):
  only the git, test-runner, build and package-manager families are adapted.

## Adapters

| Family | Commands recognised | Reuses (SCIE-04) | Lossy mode |
|---|---|---|---|
| `git` | `git status`, `git log`, `git diff`, … | `TerminalCompactor` | no |
| `tests` | `pytest`, `python -m pytest`, `uv run pytest`, `jest`, `vitest`, `npm test`, `npm run test`, `go test`, `cargo test`, `dotnet test`, `make test`, … | `TerminalCompactor` | yes (`TestOutputSummarizer`) |
| `build` | `make`, `cargo build/check/clippy`, `go build`, `tsc`, `maven`, `gradle`, `npm run build`, … | `LogCompactor` | no |
| `packages` | `pip`, `uv sync`, `poetry add`, `npm install`, `yarn`, `pnpm`, `cargo install`, `apt`, `brew`, … | `LogCompactor` | no |
| `linters` | `ruff`, `flake8`, `pylint`, `mypy`, `pyright`, `eslint`, `prettier`, `shellcheck`, `golangci-lint`, … | `TerminalCompactor` | no |
| `containers` | `docker build/run`, `docker compose`, `podman`, `buildah`, `nerdctl`, … | `LogCompactor` | no |

Known cloud/deployment CLIs (`kubectl`, `helm`, `terraform`, `aws`, `gcloud`,
`az`, `ansible`, …) are deliberately **not** adapted — the spec admits them
only after careful command-specific testing; they are returned unchanged.

There is no second compactor: every adapter instantiates the phase-67
optimizer. `CommandOutput.runner` can name a family explicitly when a custom
command's family cannot be derived from its argv.

## Spec §6.3 required fields in the transform record

`transform_record.fields` carries, for every command (enabled or not, applied
or not):

| Field | Meaning |
|---|---|
| `command` | the secret-redacted command + arguments |
| `exit_code` | the exit status, unchanged |
| `stdout_sha256`, `stderr_sha256`, `stderr_verbatim` | the stdout/stderr distinction |
| `errors` | error lines (the matching lines, capped at 40) |
| `warnings` | warning lines (capped at 40) |
| `file_references` | `{path, line}` pairs found in the output — `path:line`, `path:line:col`, and Python traceback `File "…", line N` frames (capped at 40) |
| `test_totals` | test summary lines (passed/failed/skipped totals) |
| `failing_tests` | failing test names, individually identifiable — `FAILED path::test`, `FAIL path`, `--- FAIL: name`, cargo `test name ... FAILED`, Jest `✕ name` / `● suite › test` bullets, Vitest `FAIL path > suite > test` nodes |
| `recovery_reference` | the `rec_…` reference for omitted content, or `null` on the lossless path |

Only these extracted details are carried in the record — never the whole
output text — and the extracted lines are secret-redacted.

## Lossy path and recovery

The one lossy transform is `TestOutputSummarizer` (`reversible_lossy`,
compatibility version `1.0.0`). It drops non-failing lines and appends
`[developer_output: N non-failing lines omitted; original recoverable through
the recovery reference]`. Every diagnostic line is preserved verbatim:
exit-code lines, error/exception lines (`ValueError: …`, `Error: …`),
warning lines, pytest `path::test FAILED` node lines and `FAILED …` summary
lines, jest/vitest failure bullets (`✕`, `×`, `●`), Python traceback frames
(`File "…", line N`) and their source lines, Go `panic:` / goroutine frames
(`.go:N`), Rust `panicked at` / assertion blocks, GoogleTest `[  FAILED  ]`
blocks, Go column-zero stack frames (`pkg/a.List(0xc000)`) and `created by …`
lines, and test totals. The same line set (`required_diagnostic_lines`) is
the benchmark's correctness check, so the summary and the check cannot
disagree.

* It only runs when `lossy_enabled: true` and only for the `tests` family.
* It only runs through
  `sabiroute.context_intelligence.recovery.lossy.run_with_recovery`: the
  original stdout is stored first (encrypted, tenant-scoped, TTL-bound) and
  the summary carries a `rec_…` `recovery_ref` in the transform record.
* If the store is missing, disabled, failing, or no `tenant_id` is supplied,
  the summary does not run and the **pass-through original** stdout is
  returned (`reason: "lossy_fallback_original"`) with
  `lossy_attempt.recovery_failure` naming the reason — never the lossless
  compaction and never a summary without a recovery object.
* `preview_command_output` / `DeveloperOutputOptimizer.preview` produce the
  same stdout/stderr/exit status as the live transform without touching the
  store. With `lossy_enabled` and an available store + tenant the preview
  shows the lossy summary and the record has `recovery_ref: null`,
  `recovery_pending: true`, `preview: true`. Without a store, without a
  tenant, or with a store that cannot report stats, the preview returns the
  same pass-through original as the live path and its `lossy_attempt`
  carries `recovery_failure` (`disabled` / `tenant_required` / `storage`).
* The original stdout is recovered through the admin-authenticated
  `POST /internal/context/recovery/retrieve` route with the reference and the
  same tenant.

## Configuration

```yaml
context_intelligence:
  developer_output:
    enabled: false          # default off
    lossy_enabled: false    # opt in to the reversible-lossy test summary
    ttl_seconds: null       # recovery TTL for lossy summaries; null -> recovery default
```

Unknown keys are rejected at config load (`extra="forbid"`); `ttl_seconds`
must be positive. The block is local to the developer integration and has no
effect on gateway request handling.

## Permissions and security

* The record carries metadata and the extracted §6.3 detail lines only:
  redacted command line, byte counts, SHA-256 digests, token estimates,
  adapter/optimizer names, recovery reference, errors, warnings, file
  references, totals, failing test names. It never contains the whole output
  text (the record's `stdout_sha256` is a digest), and every extracted
  error/warning/total/failing-test line is secret-redacted (token shapes,
  URL credentials, secret-named `KEY=value` / `--flag=value` values become
  `[REDACTED]`).
* The recorded command line is secret-redacted: secret-named flags
  (`--token`, `--password`, `--api-key`, …) and their values, `KEY=value`
  assignments, URL credentials and well-known token shapes become
  `[REDACTED]`.
* Recovery retrieval requires admin authorization (SCIE-05 routes) and is
  tenant-scoped; another tenant's reference is denied and audited.
* Nothing here adds a provider call, an auth path or routing logic.

## Portable agent configuration

Two portable agent skills ship with the package in the repo's skills
location (`src/sabiroute/harness/skill_packs/<id>/SKILL.md`, declared in
`src/sabiroute/harness/catalogs/<id>.catalog.yaml` so the harness skill-pack
projection installs them into each seat home unchanged):

* `sabiroute-context-optimizer` — configure and troubleshoot the gateway
  SCIE optimizers, recovery, and the developer output wrapper safely.
* `sabiroute-compression-benchmark` — run repeatable compression benchmarks
  and record token, latency and correctness evidence.

Agent-specific install locations (projected as `projection_relpath`):

| Agent | Installed skill path in the seat/project home |
|---|---|
| Claude Code | `claude/skills/sabiroute-context-optimizer/SKILL.md` |
| Codex | `codex/skills/sabiroute-context-optimizer/SKILL.md` |
| OpenCode | `opencode/skills/sabiroute-context-optimizer/SKILL.md` |
| other agents | `skills/sabiroute-context-optimizer/SKILL.md` |

Install by letting the harness skill-pack projection run (catalog
`src/sabiroute/harness/catalogs/*.catalog.yaml`), or copy the `SKILL.md`
file to the path above. The skills are instructions only: they never claim
to change provider behaviour and never bypass the gateway; the developer
output wrapper is local and does not touch the provider request path.
Agent configuration for the wrapper is the `developer_output` block above;
for the gateway it is the standard `context_intelligence` config and
`sabiroute optimization policy set <route>`.

## Local end-to-end proof (2026-12-24)

`artifacts/scie-06-e2e-2026-12-24/e2e-evidence.json` (runner:
`artifacts/scie-06-e2e-2026-12-24/run_e2e.py`) records real captured output from
`main` @ `0c101c56`, passed through `optimize_command_output` with
`DeveloperOutputSettings(enabled=True, lossy_enabled=False)`:

| Case | Exit status (raw → returned) | Tokens before → after (Conservative UTF-8 byte upper bound before → after) | Applied |
|---|---|---|---|
| `git status --short` | 0 → 0 | 6491 → 6491 | no (`no_reduction`) |
| `git status` | 0 → 0 | 6562 → 6562 | no (`no_reduction`) |
| `python -m pytest -v tests/test_scie_06_developer_output.py` | 0 → 0 | 9631 → 628 | yes, lossless |
| `python -m pytest -v tests/test_harness_conformance_r2b.py` (2 pre-existing pin-drift failures) | 1 → 1 | 4460 → 2916 | yes, lossless |
| `ruff check src/sabiroute/context_intelligence/developer_output/` | 0 → 0 | 19 → 19 | no (`no_reduction`) |

Every case: exit status preserved, stderr byte-identical (sha256 equal), streams
not merged, failing `FAILED` names present (32 markers on the failing run),
recoverable under the lossless loss class, with the transform record's recovery
and token fields captured. RTK is not installed, so this proof claims no RTK
comparison (`rtk.available: false`, `rtk_not_available`).

## RTK comparison benchmark

* Fixtures: `tests/fixtures/scie06/rtk_benchmark_cases.json` — 9 recorded,
  scrubbed command outputs (git status/log, pytest with traceback, jest,
  go test, go panic, cargo build, pip install, make build). The one `ghp_…`
  value is a fake sentinel used to test redaction.
* Runner: `sabiroute.context_intelligence.developer_output.benchmark`
  (`run_benchmark`) reports per fixture: baseline tokens, optimized tokens,
  tokens saved, wall-clock (median of repeats) and correctness checks (exit
  status equal, stderr byte-equal, failing names present, streams not
  merged, output recoverable).
* Recorded result: `docs/benchmarks/scie-06-rtk-comparison.json` — all 9
  cases correct; 11516 → 4985 tokens (6531 saved) with the lossless default
  settings. Token reduction alone is not a result: a case only counts when
  every correctness check passes.
* RTK: the `rtk` binary is not present on the build host, so the report
  records `rtk.available: false` and `comparison: "rtk_not_available"`; no
  RTK numbers are invented. When an `rtk` binary is present the probe records
  its path and version and marks the comparison `adapter_not_reviewed` — the
  optional RTK-compatible adapter ships only after a license/API review of
  RTK's interface, and that review has not been completed, so no adapter is
  shipped in this phase.

## Tests

`tests/test_scie_06_developer_output.py` — 87 tests: config defaults and
rejection, disabled byte-identity, exit-status pass-through (including signal
codes), stderr verbatim/distinct, failing-test identifiability, adapter family
detection, unknown-command refusal, git/build/package compaction, lossless
path without recovery, lossy summary with recovery object and tenant
isolation, lossy fallback on missing/failing store, preview == actual,
record content-freedom, secret redaction, immutability, spec §6.3 record
fields (errors/warnings, file paths and line numbers, totals, failing tests,
recovery reference), linter/container families, deployment-CLI refusal,
exact git-diff hunks, portable skills and agent configuration docs, the
recorded benchmark matching a fresh run, and review-r1 regressions (pytest
node FAILED lines, jest `✕` bullets, Go panic, traceback frames preserved by
the summariser; redaction of extracted error/warning lines; traceback
`File …, line N` file references; lossy-enabled preview == actual without
storing and == live pass-through when no store/tenant/store-stats is
available; store failure → pass-through original; Jest `●` bullet and
Vitest `FAIL file > suite > test` failing-test names in record fields; Go
column-zero panic frames preserved).

## Related

- Phase 70 MCP optimizer: `docs/scie-07-mcp-optimizer.md`.
