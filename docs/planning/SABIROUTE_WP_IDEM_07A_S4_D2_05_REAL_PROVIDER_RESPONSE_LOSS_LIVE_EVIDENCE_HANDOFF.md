# S4-D2-05 / S4R-08 Real Provider Response-Loss Live Evidence Handoff

Date: 2026-12-30
Status: REAL PROVIDER RESPONSE-LOSS EVIDENCE CAPTURED

## Outcome

One authorized non-production Groq request completed through the production canonical provider client and production outcome-classification path.

The localhost-only fault proxy:

- forwarded the application request to the temporary LiteLLM proxy;
- received upstream HTTP 200 complete response;
- captured redacted response ID, `x_groq` request ID, usage and timing metadata;
- closed the downstream connection without sending the upstream body;
- caused the application to receive a transport/response-loss error.

Production canonical classification:

- application state: `replaying`
- attempts: `1`
- last error: `provider_outcome_unknown`
- mark_unknown calls: `1`
- provider request count: `1`
- automatic second provider request: `false`

This is real provider response-loss evidence for one request.

It does not prove:

- PostgreSQL authority
- cross-process mutation/recovery
- production readiness
- exactly-once external provider execution
- real-provider response-loss behavior across all providers
- broader S4-D2-05/S4R-08 closure

## Authorization and guards

Owner-authorized:

- credential variable: `GROQ_API_KEY`
- credential scope: non-production
- application model_name: `sabiroute-groq`
- provider model: `groq/openai/gpt-oss-120b`
- maximum live requests: `3`
- maximum spend: `USD 5`
- fixed prompt: `Reply exactly with OK.`
- max_tokens: `1`
- temperature: `0`
- reasoning_effort: `low`
- tools: disabled
- streaming: disabled
- provider storage: not requested
- web/file/structured side effects: disabled
- temporary SQLite only
- no production database URL
- no production queue database
- no production resource

Price basis:

- input: `$0.33` per million tokens
- output: `$0.71` per million tokens
- conservative per-call estimate: `$0.00104`
- three-call estimate: `$0.00312`
- actual one-request cost: `$0.00002579`

Actual usage:

- prompt tokens: `76`
- completion tokens: `1`
- total tokens: `77`
- actual cost formula:
  - `76 * 0.33 / 1_000_000`
  - `+ 1 * 0.71 / 1_000_000`
  - `= USD 0.00002579`

## Temporary runtime

Created outside repository:

- `/tmp/s4d205-runtime-20261230`

Exact versions:

- LiteLLM: `1.110.2`
- litellm-proxy: `1.110.2`
- litellm-proxy-extras: `0.4.114.post1`
- orjson: `3.13.0`
- httpx: `0.29.0`
- python-dotenv: `1.2.5`
- fastapi: `0.170.8`
- uvicorn: `0.58.0`

Runtime creation:

```bash
uv venv /tmp/s4d205-runtime-20261230 --python 3.11 --no-project
uv pip install --python /tmp/s4d205-runtime-20261230/bin/python 'litellm[proxy]==1.110.2'
```

The project `.venv`, project dependencies, `uv.lock`, config, migrations and schemas were untouched.

## Canonical production path

Production canonical provider client:

- `src/sabiroute/providers/litellm_client.py`
- `LiteLLMClient.chat_completion()`

Production outcome classification:

- `src/sabiroute/commands.py`
- `_replay_entry()`
- `ProviderOutcomeUnknown`
- `EngineError`
- `mark_unknown`

Queue state path:

- `src/sabiroute/queue/store.py`
- `QueueStore.drain_one()`
- `record_outcome()`

The harness used:

- production `LiteLLMClient`
- production `_replay_entry`
- production `QueueStore.drain_one`
- fake unit authority injected through the production `PostgresIdempotencyStore` import
- temporary SQLite
- localhost-only fault proxy

No direct provider SDK was used.

## Response-loss mechanism

The fault proxy:

1. received application HTTP request;
2. forwarded it to local LiteLLM proxy at `127.0.0.1:4000`;
3. LiteLLM proxy forwarded to Groq;
4. Groq returned upstream HTTP 200 complete response;
5. fault proxy captured response ID, `x_groq` request ID, usage, timing and selected headers;
6. fault proxy closed the downstream socket without sending the upstream body;
7. production `LiteLLMClient` received a transport/response-loss error;
8. production `_replay_entry` classified it as `ProviderOutcomeUnknown`;
9. `QueueStore.drain_one` recorded `REPLAYING`, attempts 1, `provider_outcome_unknown`.

## Provider evidence

Artifact:

- `/Users/airm2/.copilot/session-state/15098120-9d23-42fd-b7eb-9f39c51ff999/files/s4_d2_05_live_evidence/provider_evidence.json`

Redacted evidence:

- upstream status: `200`
- upstream response complete: `true`
- downstream body sent: `false`
- response ID present: yes, redacted
- `x_groq.id` present: yes, redacted
- model: `sabiroute-groq`
- created: `1798660828`
- system fingerprint present: yes, redacted
- prompt tokens: `76`
- completion tokens: `1`
- total tokens: `77`
- prompt time: `0.001626311`
- completion time: `0.003099271`
- total time: `0.004725582`
- queue time: `0.017917598`
- request started: `2026-12-30T20:00:27.463709+00:00`
- request ended: `2026-12-30T20:00:28.568416+00:00`
- provider execution confirmed: `true`

Selected headers:

- content-type: application/json
- x-ratelimit-limit-requests: 100
- x-ratelimit-limit-tokens: 8000
- x-ratelimit-remaining-requests: 98
- x-ratelimit-remaining-tokens: 7923
- x-ratelimit-reset-requests: 28m48s
- x-ratelimit-reset-tokens: 577ms

Response ID presence and `x_groq.id` presence distinguish provider execution from a pre-execution connection failure. Full IDs remain intentionally absent from the sanitized package.

## Application evidence

Artifact:

- `/Users/airm2/.copilot/session-state/15098120-9d23-42fd-b7eb-9f39c51ff999/files/s4_d2_05_live_evidence/application_state.json`

Observed:

- first drain state: `replaying`
- second drain state: `replaying`
- queue state: `replaying`
- attempts: `1`
- last error: `provider_outcome_unknown`
- mark_unknown calls: `1`
- provider request count: `1`
- automatic second provider request: `false`

The second `drain_one()` returned current `REPLAYING` and did not invoke the provider.

## Commands

Dry run:

```bash
./.venv/bin/python /Users/airm2/.copilot/session-state/15098120-9d23-42fd-b7eb-9f39c51ff999/files/s4_d2_05_live_harness.py
```

Exit: `0`

Output:

```text
dry_run=passed
request_count=0
estimated_three_call_usd=0.00312
```

Live run:

```bash
S4_D2_05_EXISTING_PROXY=1 \
S4_D2_05_LITELLM_BIN=/tmp/s4d205-runtime-20261230/bin/litellm \
./.venv/bin/python /Users/airm2/.copilot/session-state/15098120-9d23-42fd-b7eb-9f39c51ff999/files/s4_d2_05_live_harness.py --live --confirm-owner-scope
```

Exit: `0`

Output:

```text
live_call_complete
provider_request_count=1
provider_execution_confirmed=true
application_state=replaying
attempts=1
last_error=provider_outcome_unknown
automatic_second_request=false
```

Temporary proxy health:

```bash
curl --noproxy '*' -sS -o /dev/null -w '%{http_code}\n' --connect-timeout 2 --max-time 5 http://127.0.0.1:4000/health
```

Exit: `0`

Output:

```text
200
```

## Cleanup

- temporary LiteLLM proxy stopped
- temporary runtime `/tmp/s4d205-runtime-20261230` removed
- temporary diagnostic log removed
- temporary session LiteLLM config removed
- fault proxy stopped
- temporary SQLite removed
- no provider request remains in the harness
- no credential value printed or persisted
- no `.env` modification
- no repository code/test/config/dependency change

## Evidence hygiene closeout

Sanitized artifact:

- `s4_d2_05_live_evidence/provider_evidence.json`

Sanitized fields:

- response ID: full value removed; presence retained as provider execution confirmation
- `x_groq.id`: full value removed; presence retained
- system fingerprint: full value removed; presence retained
- seed: full value removed

The sanitized artifact preserves:

- upstream HTTP 200
- upstream response complete
- downstream body intentionally not sent
- provider execution confirmed
- status, usage, timing, model, created timestamp and selected rate-limit headers
- request count 1

The standalone handoff was updated to:

- show response ID and `x_groq.id` presence as redacted;
- show system fingerprint presence as redacted;
- state that the temporary session LiteLLM config was removed;
- retain the unchanged evidence result and all limitations.

## Register disposition

Updated:

- `SABIROUTE_MASTER_SECURITY_REGISTER.md`
  - S4R-08 status:
    - `REAL PROVIDER RESPONSE-LOSS EVIDENCE CAPTURED / OTHER PG/REDIS/PROCESS EVIDENCE OPEN`
- `SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`
  - S4-D2-05:
    - `REAL PROVIDER RESPONSE-LOSS EVIDENCE CAPTURED / OTHER INTEGRATION EVIDENCE OPEN`
  - S4R-08:
    - `REAL PROVIDER RESPONSE-LOSS EVIDENCE CAPTURED / OTHER PG/REDIS/PROCESS EVIDENCE OPEN`

Canonical IDs preserved.

No whole-defect-family closure.

## Limitations

- one request only
- one provider/model
- fake unit authority
- temporary SQLite
- no PostgreSQL authority
- no cross-process mutation/recovery
- no production recovery/failover
- no exactly-once guarantee
- no provider exactly-once behavior
- no real provider response-loss across all providers
- no production readiness
- no broader remediation
- no S4-D2-05/S4R-08 whole closure

## Git state

Initial/final:

- branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- upstream: `ahead 1, behind 2`
- staged: `0`
- working tree: dirty with extensive pre-existing tracked modifications/untracked paths

No commit, staging, branch, stash, reset, publication, project dependency change, `uv.lock` change, migration, schema, `.github/**`, deployment, secret, production resource, or SabiCrew action occurred.

## Owner Final Acceptance — S4-D2-05 Single-Provider Exercise

Date recorded: 2026-12-31

Independent review verdict:

- `ACCEPTED WITH CONDITIONS`
- conditions 1–6: closed
- condition 7: closed for the review

Accepted limitation:

- a pre-closeout filesystem snapshot was absent;
- the recorded closeout actions plus corroborating timestamp evidence were accepted as sufficient evidence for condition 7.

Owner final acceptance:

- the independently reviewed real-provider response-loss evidence is accepted for the single Groq `gpt-oss-120b` exercise only;
- credential variable: `GROQ_API_KEY`
- application alias: `sabiroute-groq`
- provider model: `groq/openai/gpt-oss-120b`
- live request count: `1`
- actual cost: `USD 0.00002579`

Scope limits:

- S4-D2-05 remains OPEN for PostgreSQL, Redis, cross-process, broader-provider, and other integration evidence.
- S4R-08 remains OPEN for PostgreSQL, Redis, process, and other integration evidence.
- no production readiness claim is implied;
- no exactly-once execution claim is implied;
- no S4R-08 closure is implied;
- legitimate admin replay remains disabled.

Evidence-hygiene closeout:

- the evidence-hygiene closeout made no source, test, configuration, dependency, schema, migration, workflow, or authoritative-register change;
- no live provider request was repeated;
- the absence of a pre-closeout snapshot remains an accepted record-keeping limitation;
- recorded closeout actions plus corroborating timestamp evidence were accepted as sufficient evidence for condition 7.

This owner acceptance documentation edit modifies only the existing live-evidence handoff. It does not change the authoritative registers.

## File-by-File Owner Acceptance Closeout

### Files read

- `docs/planning/SABIROUTE_WP_IDEM_07A_S4_D2_05_REAL_PROVIDER_RESPONSE_LOSS_LIVE_EVIDENCE_HANDOFF.md`
  - read: complete handoff, sections `Outcome` through `Git state`;
  - symbols/sections: `Outcome`, `Authorization and guards`, `Canonical production path`, `Response-loss mechanism`, `Provider evidence`, `Application evidence`, `Commands`, `Cleanup`, `Evidence hygiene closeout`, `Register disposition`, `Limitations`, `Git state`;
  - line range before this owner acceptance edit: `1-350`.
- `docs/planning/SABIROUTE_WP_IDEM_07A_S4_D2_05_REAL_PROVIDER_RESPONSE_LOSS_STOP_HANDOFF.md`
  - read: complete stop handoff;
  - symbols/sections: `Outcome`, `Authorization and guards`, `Deterministic dry run`, `Live guard attempt`, `Proxy startup diagnostic`, `Canonical path inspected`, `Files inspected`, `Temporary harness and artifacts`, `Register disposition`, `Limitations`, `Cleanup`, `Git state`;
  - line range: `1-255`.
- `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md`
  - read: current S4R-08 register text;
  - symbols/sections: S4R-08 table row at line `156`; S4R-08 detail section `5.9` at lines `897-900`;
  - exact current wording: `REAL PROVIDER RESPONSE-LOSS EVIDENCE CAPTURED / OTHER PG/REDIS/PROCESS EVIDENCE OPEN`.
- `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`
  - read: current S4-D2-05 and S4R-08 register text;
  - symbols/sections: S4-D2-05 table row at line `206`; S4R-08 table row at line `220`; S4R-08 evidence reconciliation at lines `1426` and `1446`;
  - exact current S4-D2-05 wording: `REAL PROVIDER RESPONSE-LOSS EVIDENCE CAPTURED / OTHER INTEGRATION EVIDENCE OPEN`;
  - exact current S4R-08 wording: `REAL PROVIDER RESPONSE-LOSS EVIDENCE CAPTURED / OTHER PG/REDIS/PROCESS EVIDENCE OPEN`.

### File modified

- `docs/planning/SABIROUTE_WP_IDEM_07A_S4_D2_05_REAL_PROVIDER_RESPONSE_LOSS_LIVE_EVIDENCE_HANDOFF.md`
  - modified: added `Owner Final Acceptance — S4-D2-05 Single-Provider Exercise` and `File-by-File Owner Acceptance Closeout`;
  - no source, test, configuration, dependency, schema, migration, workflow, secret, SabiCrew, or register file changed.

### Files created

- None.

### Initial Git state

- branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- upstream: `ahead 1, behind 2`
- staged: `0`
- unstaged tracked: `63`
- untracked non-ignored: `423`
- deleted: `1`
- live-evidence handoff: pre-existing untracked file
- working tree: extensive pre-existing tracked modifications, deletions, and untracked paths

### Final Git state

- branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- upstream: `ahead 1, behind 2`
- staged: `0`
- unstaged tracked: `63`
- untracked non-ignored: `423`
- deleted: `1`
- live-evidence handoff: pre-existing untracked file, modified by this documentation-only edit
- working tree: extensive pre-existing tracked modifications, deletions, and untracked paths preserved

### Exact commands and exit codes

```bash
git --no-pager status --short --branch
```

Exit: `0`

```bash
git rev-parse HEAD
```

Exit: `0`

```bash
git --no-pager diff --cached --name-only
git --no-pager diff --name-only
git ls-files --others --exclude-standard
git --no-pager diff --name-only --diff-filter=D
```

Exit: `0` for each command.

```bash
git diff --check
```

Exit: `0`

The live-evidence handoff was pre-existing untracked, so `git diff --check` does not inspect it. A separate untracked-file check was run:

```bash
git diff --no-index --check -- /dev/null '/Users/airm2/My ML Hub/SabiRoute/docs/planning/SABIROUTE_WP_IDEM_07A_S4_D2_05_REAL_PROVIDER_RESPONSE_LOSS_LIVE_EVIDENCE_HANDOFF.md'
```

Exit: `1`, expected because the command compares `/dev/null` with a new-file difference; output: `0` lines, so no whitespace error was reported.

### Residual risks

- the live-evidence handoff remains untracked in the current Git state;
- the working tree remains extensive and dirty;
- the owner acceptance record is documentation-only and does not change S4-D2-05/S4R-08 evidence status;
- PostgreSQL, Redis, cross-process, broader-provider, and other integration evidence remain open;
- no production readiness, exactly-once execution, or S4R-08 closure is implied;
- no live provider call occurred during this owner acceptance documentation edit.
