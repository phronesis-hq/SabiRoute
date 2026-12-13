# PL-14 T0 Contract — Routing Benchmark and Regression Packs

- **Status:** Tier 0 contract implemented as code + tests at owner direction for
  `PL14-T0-01..03`. This is **not** an Accepted specification: the PL-14 build
  spec (`PL-14_ROUTING_BENCHMARK_PACKS_BUILD_SPEC.md`) remains `Proposed`, and
  D13 accepts PL-14 for register inclusion only (no phase, no build slice in
  `docs/planning/APPROVALS.md`). T0 freezes shapes and deterministic rules; it
  authorizes no runner (T1), no integrity tier (T2), and no CI execution (T4).
  (Tier 1 was built subsequently at owner direction; see §7.)
- **Tier IDs:** PL14-T0-01, PL14-T0-02, PL14-T0-03
- **Spec:** `docs/planning/plugins/PL-14_ROUTING_BENCHMARK_PACKS_BUILD_SPEC.md`
- **Registers:** `docs/planning/plugins/PLUGIN_TIER_REGISTER.md`,
  `docs/planning/plugins/PLUGIN_WAVE_REGISTER.md`
- **Code:** `src/sabiroute/benchmarks/routing_packs.py` (new; alongside the
  existing `benchmarks/chaos.py` and `benchmarks/memory_poisoning.py`, which are
  untouched). No existing module is modified by T0.
- **Boundary (hard):** SabiRoute decides, LiteLLM executes. T0 code performs
  no routing, no provider call, and no training. It only loads/validates a
  pack document and computes deterministic verdicts over *observed* outcomes
  supplied by a future T1 runner.

## 1. Recon baseline (VERIFIED BY INSPECTION, 2026-12-13, HEAD 2b3ef79)

| Claim | Evidence |
|---|---|
| Phase 23 substrate exists in tree | `src/sabiroute/evidence.py:115` `CapabilityEvidence`; `src/sabiroute/decisions.py:59` `DecisionRecord`, `:43` `DecisionEventRecord`; `src/sabiroute/intelligence/dataset.py:889` `chronological_split`, `:939` `audit_dataset`; `src/sabiroute/cost.py` `CostProvenance` (null cost = unknown, never zero) |
| Router owns capability → attempted → health ordering and typed failures | `src/sabiroute/routing/router.py:79` `Router`; `:67` `NoCapableDeploymentError`, `:71` `NoHealthyDeploymentError`, `:75` `NoRemainingDeploymentError`; `:334` `_evidence_exclusions` (FS-002 evidence gate) |
| Health is passive cooldown; never-measured ≠ healthy | `src/sabiroute/routing/health.py:16` `DeploymentHealth` (`healthy: bool \| None`); `:34` `is_available` |
| Scoring identity is `deterministic-v1` | `src/sabiroute/routing/scoring.py:29` `ScoringSettings.policy_version` |
| FS-012 shadow eval is synthetic-only and refuses at load | `src/sabiroute/eval/corpus.py:58` `CorpusError`; `FORBIDDEN_FIELDS` includes replay/transcript-style keys; `src/sabiroute/commands.py:218` `_eval` |
| `benchmarks/` package exists but holds no routing packs | `src/sabiroute/benchmarks/` = `chaos.py`, `memory_poisoning.py` only (VERIFIED BY INSPECTION) |
| FS-002 name collision (two specs, one number) | `FS-002_event_webhooks.md` Accepted 2026-12-04 (`APPROVALS.md` FS-002); `FS-002_capability_evidence_and_route_decision_record.md` status line still reads `Proposed`, yet `docs/planning/README.md:77` records it Done/merged (#55, #62). Wave register's "Phase 23 blocked on FS-002 (Proposed)" quotes the stale line; the code above is present and tested. **This contract does not edit either status line** (owner-only per `APPROVALS.md`); discrepancy reported, not resolved silently. |
| PL-14 authorization state | D13 PL-14: owner-accepted for register inclusion 2026-12-13; §3.4: "does not … authorize implementation of PL-11, PL-12, PL-13, PL-14 or PL-16. Those require new phase entries and Accepted specifications in `APPROVALS.md`." No PL-14 entry exists there. Phase disposition: reconcile Phase 14 / Phase 23 / Phase 43 — see §5. |

## 2. PL14-T0-01 — Pack manifest (`PackManifest`)

Pydantic, `extra="forbid"` (mirrors `src/sabiroute/policy.py` `PolicyDocument`),
`PACK_SCHEMA_VERSION = 1`. YAML or JSON documents load through
`load_pack(path)`; refusal is always at load time, before any execution
(mirrors `eval/corpus.py` ordering).

| Field | Rule |
|---|---|
| `schema_version` | Must equal `1`; anything else → `schema_version` refusal |
| `name` | Lowercase slug (`^[a-z0-9][a-z0-9._-]*$`) |
| `version` | Semver `MAJOR.MINOR.PATCH` |
| `source` | `"synthetic"` or `"recorded"` — mandatory, never inferred |
| `baselines` | Map of scoring-policy version → `sha256:<64 lower-hex>` pin; malformed pin → `baseline` refusal |
| `scenarios` | Non-empty; scenario ids unique (`duplicate_scenario` refusal) |

Pack digest (`pack_digest`): SHA-256 over canonical JSON (`sort_keys=True`,
`(",", ":")` separators — same convention as `policy.digest_of`).

## 3. PL14-T0-02 — Scenario fixtures (`ScenarioFixture`)

| Field | Rule |
|---|---|
| `id` | Lowercase slug, unique within pack |
| `source` | Explicit per scenario; must equal the pack-level `source` (mixed packs refused — corrections create new records, spec §12) |
| `recorded` scenarios | Require `provenance` (source record reference) **and** `redaction` statement; refusal code `provenance` |
| `synthetic` scenarios | Must **not** carry `provenance`/`redaction` (the synthetic/recorded distinction Tier 0 exists to freeze) |
| `required_capabilities` | Each must be a member of `capabilities.Capability` (13 values); unknown name → `capability` refusal |
| `candidate_deployments` / `eligible_deployments` | Deployment names as recorded; T0 validates shape only — membership against live config is T1/T2 |
| `capability_expectations` | Map capability → closed vocabulary `{verified, unsupported, unknown}`. `unknown` is preserved as unknown: it asserts *not confirmed*, and no validation or verdict path upgrades it to verified support |
| `health` | `HealthExpectation{deployment, healthy: bool\|null, in_cooldown}`; `healthy=null` = never measured (unknown), preserved as-is |
| `attempted_deployments` | Deployments the scenario assumes already attempted (drives the `exhausted` outcome) |
| `expected_outcome` | Closed vocabulary: `selected`, `model_unavailable` (= `NoCapableDeploymentError`: no candidate has every required capability verified), `route_unavailable` (= `NoHealthyDeploymentError`: capable but all unhealthy/cooling), `exhausted` (= `NoRemainingDeploymentError`) |
| `expected_deployment` | Required iff outcome is `selected`; must appear in `eligible_deployments` when that list is non-empty |
| `cost` | Optional `CostExpectation{cost_usd ≥ 0, cost_source, currency?, price_version?}`; `cost_source="unknown"` refused (`cost` code) — unknown cost is expressed by omitting the block, never by a null that could equal zero (mirrors `cost.py`) |

No timestamps, labels, selection propensities, or probabilities exist anywhere
in the T0 schema: there is no field a fixture could use to invent one.
Recorded-data chronology remains governed by
`intelligence/dataset.py:chronological_split` / `audit_dataset` (T2-04).

## 4. PL14-T0-03 — Baseline and verdict rules

- **Baseline pin:** `verify_baseline_pin(manifest, policy_version, hex)` —
  refuses (`baseline` code) when no pin exists for the policy version, when
  the computed digest is not 64 lower-hex chars, or on any mismatch.
- **No pin, no verdict:** `verdict_for_pack` refuses to produce a verdict for
  an unpinned `baseline_policy_version`, and verifies the computed digest
  against the pin whenever one is supplied.
- **Scenario verdict** (`evaluate_scenario`): pass iff every check matches;
  each mismatch is named in `reasons` (outcome, deployment, per-capability
  state, cost). An absent observed capability state reads as `unknown` — so
  expecting `unknown` passes and expecting `verified` fails; unknown is
  never upgraded by the verdict.
- **Cost verdict:** an expected calculable cost fails against an observed
  `unknown`/null cost, a different amount/source, or a currency mismatch.
- **Pack verdict** (`PackVerdict.as_dict`): stable JSON shape —
  `{pack, pack_version, baseline_policy_version, baseline_pin, status,
  scenarios[]}` with per-scenario `{scenario_id, status, reasons}`; a
  scenario with no observed outcome is a named failure, never silently
  skipped. Same pack + same baseline + same observed outcomes ⇒ identical
  verdict dict (pinned by test).

Error codes are stable contract: `schema`, `schema_version`, `source`,
`baseline`, `duplicate_scenario`, `capability`, `cost`, `provenance`
(`PackError.code`).

## 5. Reconciliation notes (unresolved, owner decisions)

1. **Phase 14 / 23 / 43 overlap** (D13 §3.4 gate): T0 assumes Phase 23
   evidence/decisions are the substrate (true in tree today) and that packs
   are *routing* fixtures, distinct from FS-012 `eval/` corpora (provider
   response assertions) and Phase 43 shadow evaluation. Accepting the PL-14
   spec should ratify or correct that split.
2. **FS-002 status line** in the capability-evidence spec still says
   `Proposed` while `README.md` planning table says Done. Owner-only edit;
   flagged here, not made.
3. **Open owner decisions from spec §11** (baseline owner, synthetic-vs-recorded
   policy, pack repository, CI cadence) remain open and are not decided by T0.

## 6. Explicitly not built

T2 provenance/redaction scans and dataset-chronology enforcement, T3
reporting surfaces, T4 CI execution, T5 hardening — none exist.
`routing_packs.py` imports no provider client and contains no execution
path (pinned by test).

## 7. Tier 1 addition (built at owner direction, 2026-12-13)

`src/sabiroute/benchmarks/routing_pack_runner.py` replays fixtures through
the existing `Router` (`replay_one` / `run_pack`): capability denial →
`model_unavailable`, cooldown exclusion / all-cooling → `route_unavailable`,
attempted-exclusion → next deployment, all-attempted → `exhausted`.
Unknown capability stays unknown (declared-state facts only, no
`CapabilityEvidence` configured); a `healthy=false` fixture without
`in_cooldown` is refused as unreachable via `HealthRegistry`. No provider
execution. Tests: `tests/test_pl14_t1_routing_pack_runner.py` (9 passed,
VERIFIED BY RUNTIME). Formal spec acceptance in `APPROVALS.md` remains
outstanding for Tier 2+.


## 8. Tier 2 partial addition — T2-01 only (owner direction, 2026-12-13)

`src/sabiroute/benchmarks/routing_pack_integrity.py`: `validate_pack_for_run`
refuses (`CODE_PROVENANCE`) packs with blank pack identity, no scenarios, or
recorded scenarios missing provenance/redaction -- including in-code
manifests that bypass document load -- and refuses recorded provenance text
containing sensitive values (reusing `intelligence.dataset`'s existing
scan; refusal never echoes the secret). `run_pack_checked` gates before the
T1 runner. T2-02 (full fixture scan), T2-03 (checksum beyond T0 pin), and
T2-04 (chronology) are **not** built. Tests:
`tests/test_pl14_t2_provenance_gate.py` (11 passed, VERIFIED BY RUNTIME).
Formal spec acceptance in `APPROVALS.md` remains outstanding.


## 9. Tier 2 partial addition — T2-02 (owner direction, 2026-12-13)

`scan_pack_fixtures` (in `routing_pack_integrity.py`, run by
`validate_pack_for_run`) scans every serialized fixture field with the
existing dataset sensitive-value scan and refuses (`CODE_SECRET_SCAN`)
credentials anywhere in a scenario or any prompt-bearing field name
(`prompt`, `messages`, `content`, …). Refusals name only the scenario
position and field -- never the matched value (a credential-bearing `id`
must not be echoed). Tests: `tests/test_pl14_t2_fixture_scan.py`.
T2-03/T2-04 not built; spec acceptance in `APPROVALS.md` outstanding.


## 10. Tier 2 partial addition — T2-03 (owner direction, 2026-12-13)

`PackManifest.content_sha256` (optional at load, additive in schema v1)
pins `content_digest()` = SHA-256 over canonical identity+scenarios with
`baselines` and `content_sha256` excluded (a self-pin would be circular).
`verify_content_digest()` refuses (`CODE_BASELINE`) a missing or stale
pin; `validate_pack_for_run` enforces it. Editing any scenario/identity
without repinning refuses the run; repinning baselines alone does not
break the content pin. Tests: `tests/test_pl14_t2_baseline_checksum.py`.
T2-04 (chronology) not built at that point; see §11. Spec acceptance in `APPROVALS.md` outstanding.

## 11. Tier 2 partial addition — T2-04 (owner direction, 2026-12-13)

Proof gate: "Chronological split rule is enforced if used" (PL14-T2-04).

`ScenarioFixture.recorded_at: str | None` (additive in schema v1) carries
the copied source-record timestamp for a recorded scenario. It is never
invented: a synthetic scenario carrying `recorded_at` is refused at load
(`CODE_SCHEMA`), and a pack that uses no timestamps is not given any.

`validate_pack_chronology` (in `routing_pack_integrity.py`, run by
`validate_pack_for_run` after the digest pin) engages only when at least
one scenario carries `recorded_at`. Then:

* every scenario must carry a timestamp -- a partial timeline is refused
  (`CODE_CHRONOLOGY`), because a pack cannot be split chronologically if
  part of it has no position in time;
* every timestamp must parse as timezone-aware ISO-8601 via the existing
  `intelligence.dataset._parsed_aware_timestamp` (naive or malformed
  refused, `CODE_CHRONOLOGY`) -- no second parser is introduced;
* completeness + validity is the whole gate. A sorted complete timeline
  always admits a leakage-safe cut under `chronological_split`'s
  `latest_training <= earliest_evaluation` rule (equal timestamps across
  the boundary satisfy `<=`), so no stricter overlap condition is
  invented here. The dataset rule itself is unchanged and remains the
  authority for exported rows.

Refusals name the scenario id and the field, never a matched value.
`recorded_at` is inside the T2-03 content digest, so adding or editing a
timestamp without repinning refuses the run. Tests:
`tests/test_pl14_t2_chronology.py` (11 passed, VERIFIED BY RUNTIME).
T3–T5 not built at that point; see §12. Spec acceptance in `APPROVALS.md` outstanding.

## 12. Tier 3 addition — T3-01..03 (owner direction, 2026-12-13)

`routing_pack_report.py` renders a run's result; it performs no routing
and no provider execution.

- **T3-01 (JSON result is stable):** `pack_report()` returns one
  JSON-stable document per run (`schema_version: 1`): pack identity,
  source, baseline policy + pin, `content_sha256` when pinned, status,
  pass/fail summary counts, and per-scenario status/verdict reasons plus
  the observed outcome, deployment, capability states, and explanation.
  `render_json()` serialises canonically (sorted keys); the same pack,
  baseline and registry produce byte-identical JSON across runs.
- **T3-02 (score and fallback reasons are visible):** the runner now
  captures the router's own `RouteExplanation` into
  `ObservedOutcome.explanation` (additive field; verdict rules ignore
  it) -- selected deployment or typed refusal, selection reason, scoring
  policy/fallback reason, ranked candidates with per-candidate scores,
  capability exclusions with reasons, and unhealthy/cooling deployments.
  Refused scenarios carry the evaluation that led to the refusal
  (re-run of the router's pure `evaluate_candidates` filter). Nothing
  is re-scored or re-derived in the report layer; `render_text()` shows
  all of it per scenario, and a run without captured explanations is
  labelled "explanation unavailable", never given an invented reason.
- **T3-03 (runs are reproducibly named):** `artifact_name()` =
  `<pack>-<version>--<baseline_policy_version>--<digest12>.json`, where
  the digest covers the canonical report body. No wall-clock timestamp
  enters the name. Same run => same name; any content/verdict/pin
  change => a different name.

`run_and_report()` runs the T2 integrity gate, replays each scenario
once, verdicts via T0 `verdict_for_pack`, and returns
`(report, json_text, artifact_name)` -- the reported explanations are
the very outcomes the verdict judged. Tests:
`tests/test_pl14_t3_reporting.py` (11 passed, VERIFIED BY RUNTIME).
T4–T5 not built at that point; see §13. Spec acceptance in `APPROVALS.md` outstanding.

## 13. Tier 4 addition — T4-01..03 (owner direction, 2026-12-13)

- **T4-01 (regression fail blocks merge):** the pinned pack
  `benchmarks/routing/routing-regression-v1.yaml` (content digest pinned,
  baseline `deterministic-v1`) is executed in CI by
  `scripts/run_routing_pack.py`, invoked as a dedicated step in
  `.github/workflows/ci.yml` after the test suite. The script loads the
  pack, runs the T2 integrity gates inside `run_and_report`, replays
  through the real Router (no provider calls), writes the T3 artifacts
  beside the pack, and exits 1 on a failing verdict or any gate refusal.
  Proven by runtime: committed pack exits 0 (pass 5/5); a repinned wrong
  expectation exits 1 (fail 4/5); a stale content pin exits nonzero with
  "content digest mismatch".
- **T4-02 (unknown pack fields fail):** `routing_pack_validator.py`
  exposes `validate_community_pack(document, registry=None)`, the
  community-facing entry point over the closed T0 schema: unknown fields
  at pack, scenario, health, and cost level are refused (`CODE_SCHEMA`;
  cost-block errors map to `CODE_COST` per the T0 vocabulary) -- never
  repaired or dropped. With a registry supplied,
  `validate_pack_deployments` additionally refuses any pack referencing
  an unknown deployment (candidates, eligible, attempted, expected
  selection, health preconditions). Validation only; admission here
  still requires the T2 gate before replay.
- **T4-03 (policy fixture and benchmark baseline coexist):** the shipped
  route packs under `config/routes/` load via
  `PolicyRegistry.from_directory` against the shipped config registry
  while the benchmark pack loads and verdicts independently against its
  own pin; loading policies does not change the pack report. The two
  fixtures are separate pins over separate deployment universes
  (shipped-config names vs the runner's `make_config` shape) and neither
  mutates the other.

Tests: `tests/test_pl14_t4_ecosystem.py` (16 passed, VERIFIED BY RUNTIME).
T5 not built at that point; see §14. Spec acceptance in `APPROVALS.md` outstanding.

## 14. Tier 5 addition — T5-01..03 (owner direction, 2026-12-13)

Final tier. PL-14 build sequence T0–T5 is now complete at the slice level;
formal spec acceptance in `APPROVALS.md` remains the owner's separate act.

- **T5-01 (memory/time bounds enforced):** `routing_packs.py` freezes
  `MAX_PACK_BYTES` (1 MiB, checked pre-parse in `load_pack`),
  `MAX_SCENARIOS` (500), `MAX_DEPLOYMENTS_PER_SCENARIO` / per-scenario
  lists (64), `MAX_CAPABILITIES_PER_SCENARIO` (32), `MAX_HEALTH_PER_SCENARIO`
  (64), `MAX_BASELINES` (32), and `MAX_TEXT_FIELD_CHARS` (2048 for
  provenance/redaction/recorded_at). Field `too_long` refusals map to the
  new stable `CODE_LIMIT`; the text-field model-validator refusal lands
  in `CODE_PROVENANCE` via the existing `_code_for_loc` vocabulary (both
  refusals; pinned by test). The runner enforces `MAX_RUN_SECONDS` (60s)
  per pack -- checked between scenarios in both `run_pack` and
  `run_and_report`, never mid-decision -- refusing (`CODE_LIMIT`) rather
  than hanging CI.
- **T5-02 (shared state cannot alter results):** isolation was already
  structural (fresh `HealthRegistry`/`Router` per scenario in
  `replay_one`); T5 makes the contract explicit and tested -- candidate
  lists are copied out of the frozen fixture, the shared
  `ProviderRegistry` is read-only during replay, cooldown seeded for one
  scenario cannot leak into the next, and interleaved (parallel-shape)
  replays produce identical outcomes to sequential ones.
- **T5-03 (temporary data follows policy):** `prune_artifacts` in
  `routing_pack_report.py` deletes all but the newest `keep` files
  matching the `artifact_name` shape only (`<pack>-<ver>--<baseline>--<12hex>.json|.txt`);
  anything else in the directory -- pinned pack YAML included -- is never
  touched. `keep < 1` is refused rather than deleting everything; a
  missing directory is a no-op. The CI script prunes to the newest 10
  runs after writing its artifacts.

Tests: `tests/test_pl14_t5_hardening.py` (14 passed, VERIFIED BY RUNTIME).

## 15. Closeout gap audit (2026-12-13, `feat/pl14-closeout` off `7b7c35f`)

Item-by-item re-audit of PL14-T0-01..T5-03 against merged code and
suites. One real gap found and pinned: recorded-shaped fixtures were
validated (T0 load, T2-01 provenance, T2-04 chronology) but never
replayed end-to-end to a verdict/report. Closed by
`tests/test_pl14_closeout_recorded_replay.py` (3 tests: recorded pack
replays through `run_pack_checked` — the single admission point — to a
pass verdict; recorded report keeps `streaming: unknown`; loading
shipped `config/routes/` policies leaves the benchmark report
byte-identical under canonical JSON). No production code changed.

| Item | Evidence | State |
|---|---|---|
| PL14-T0-01 pack manifest | `routing_packs.PackManifest`; T0 suite | VERIFIED BY RUNTIME |
| PL14-T0-02 scenario fixtures | `ScenarioFixture`, explicit synthetic/recorded | VERIFIED BY RUNTIME |
| PL14-T0-03 baseline/verdict rules | `verdict_for_pack`; T0 suite | VERIFIED BY RUNTIME |
| PL14-T1-01 deterministic replay | `routing_pack_runner.replay_one/run_pack` | VERIFIED BY RUNTIME |
| PL14-T1-02 unknown != support | capability tests; closeout recorded report | VERIFIED BY RUNTIME |
| PL14-T1-03 health/cooldown filter | runner + T1/T5 isolation tests | VERIFIED BY RUNTIME |
| PL14-T1-04 fallback sequence | attempted/exhausted tests | VERIFIED BY RUNTIME |
| PL14-T2-01 provenance gate | `validate_pack_for_run`; closeout replay via `run_pack_checked` | VERIFIED BY RUNTIME |
| PL14-T2-02 secret/redaction scan | `scan_pack_fixtures`, position-only refusals | VERIFIED BY RUNTIME |
| PL14-T2-03 baseline checksum | content digest pin; tamper tests | VERIFIED BY RUNTIME |
| PL14-T2-04 chronology if used | `validate_pack_chronology`; recorded pack with `recorded_at` replays | VERIFIED BY RUNTIME |
| PL14-T3-01 stable JSON | `render_json` canonical; stability tests | VERIFIED BY RUNTIME |
| PL14-T3-02 human explanation | `RouteExplanation` capture; text tests | VERIFIED BY RUNTIME |
| PL14-T3-03 reproducible naming | digest-named artifacts; pruning | VERIFIED BY RUNTIME |
| PL14-T4-01 CI blocks merge | `scripts/run_routing_pack.py` 5/5 exit 0; regression/stale-pin exits | VERIFIED BY RUNTIME |
| PL14-T4-02 community validator | `routing_pack_validator`; unknown-field refusals | VERIFIED BY RUNTIME |
| PL14-T4-03 route-pack coexistence | policy load leaves verdict (T4) and report bytes (closeout) unchanged | VERIFIED BY RUNTIME |
| PL14-T5-01 large-fixture limits | `CODE_LIMIT` bounds + 60s run budget | VERIFIED BY RUNTIME |
| PL14-T5-02 parallel isolation | fresh registry per scenario; interleaving tests | VERIFIED BY RUNTIME |
| PL14-T5-03 retention/cleanup | `prune_artifacts` shape-gated | VERIFIED BY RUNTIME |

Spec section 16 DoD: provenance validation (T2-01), deterministic
result (T1-01/T3-01), tamper tests (T2-03/T4-01), no
live-provider/no-training proof (runner surface tests; router replay
only), routing explanation (T3-02), redaction (T2-02), exact runtime
evidence (114 PL-14 tests + CI script 5/5 exit 0 on this branch).

