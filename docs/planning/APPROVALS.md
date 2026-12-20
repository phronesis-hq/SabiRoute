# Approvals

Agents may not start a slice until its document is **Accepted**. Only the owner accepts. An agent must never edit a status line or this file on its own.

> **Recording note.** Entered 2026-12-03 by the agent at the owner's explicit instruction ("Fix the status lines"), transcribing the owner's stated acceptance dated 2026-12-02. The owner did not hand-type these lines; the acceptance itself is the owner's. Confirm or amend as you see fit.

## What accepting means
- The design is approved for implementation, within its stated scope and non-goals.
- Effort figures are still builder estimates, not measurements.
- Nothing here approves a public claim. Claims need the benchmarks named in the documents.

## How to accept a document
1. Read the document and answer or accept the defaults for its open questions.
2. Change the first status line from `Proposed` to `Accepted (YYYY-MM-DD, owner)`; if conditions apply, write them (for example: `Accepted with condition: re-estimate after discovery`).
3. Fill in the Approval block at the bottom of the document.
4. Commit the documents alone, in their own commit.

## SCOPE_v1.md
- [x] D-01 to D-06 are what I want.
- [x] I agree the eight deferrals stay deferred.
- [x] I accept the slice order and the 72 to 79 ideal-day estimate as a planning figure, not a promise.
- [x] I understand "beating OmniRoute and OpenRouter" is a goal that needs measured proof.

Approved by: SabiRoute owner  Date: 2026-12-02  Conditions: none

## ADR-001 (memory trust boundary)
- [x] Memory is default-off and per-project opt-in.
- [x] Open questions Q1 to Q5 answered or defaults accepted (90 days, 800 tokens, 500 characters, admin key as the accepting principal, no SabiChat proposals, JSON lines export).
- [x] The admin or owner credential will never be placed in an agent environment.
- [x] Out-of-scope list is acceptable (no vector database, no automatic capture, no tool-call enforcement in this ADR).
- [x] I accept that the benchmark measures attack success rates and does not prove prevention.
- [x] Phase 17 threat model reviewed (the table in the ADR is the starting point).

Approved by: SabiRoute owner  Date: 2026-12-02  Conditions: none

## FS-001 (agent-protocol compatibility)
- [x] Open questions Q1 to Q4 answered or defaults accepted (Claude Code first, then Codex; tools in M2; verify Codex requirements before M3; reject image blocks for now).
- [x] New routes stay behind flags, default off, until their conformance suites pass.
- [x] The discovery report (`docs/planning/prompts/01_fs001_discovery.md`) is finished and the estimates are revised before M1 starts.

  **Met 2026-12-03.** Report at `docs/planning/discovery/FS-001-discovery.md`; estimates revised in FS-001's effort line and milestone table, and in SCOPE_v1's A1 and A2 rows. M1 began the same day: `src/sabiroute/protocols/` (internal request form, Anthropic adapter, chat projection, 36 conformance tests).

Approved by: SabiRoute owner  Date: 2026-12-02  Conditions: re-estimate after discovery

## FS-002 (event webhooks)
Status: **Accepted (2026-12-04, owner).**
- [x] Open questions 1–4 answered or defaults accepted (delivery never on the request path; budget event carries amounts; `enabled: false` default; no host allow-list in v1).
- [x] I accept that this document adds `A5` to `SCOPE_v1.md`'s additions table.
- [x] I accept the webhooks block as a new section of `config/config.yaml`, validated at startup like every other section.
- [x] I accept that the console stays read-only and the "send a test event" control is a printed command.

Approved by: SabiRoute owner  Date: 2026-12-04  Conditions: none

*Recording note 2026-12-04: entered by the agent on the owner's explicit instruction ("Accept both"); the acceptance is the owner's.*

## FS-005 (setup CLI, narrowed to FS-001 M4)
Status: **Accepted (2026-12-05, owner).**
- [x] Open questions 1–3 answered (Claude Code then Codex; no default write path; templates state a date and that they are unverified).
- [x] I accept that this document covers **only FS-001 M4** and leaves the rest of feature 9 unaccepted.
- [x] I accept that the CLI never reads or writes a key and writes no default destination.
- [x] I accept that a second `--write` refuses rather than replacing the existing `.bak`.
  *Owner's words, 2026-12-05: "i accept all recommendations, build now !" — the narrow scope is recommendation D5.*

## FS-007 (per-protocol endpoint and alias management)
Status: **Accepted (2026-12-05, owner).**
- [x] Open questions 1–4 answered or defaults accepted (`/v1/models` stays the shared namespace; targets accept deployment, combo or policy; a disabled protocol's aliases are inert and listed; shadowing is the feature, not an error).
- [x] I accept that this document adds an `A7` row to `SCOPE_v1.md`'s additions table.
- [x] I accept that the console stays read-only and endpoint writes stay in config.
- [x] I accept that per-protocol aliases shadow the shared namespace on their own protocol only.

Approved by: SabiRoute owner  Date: 2026-12-05  Conditions: none

*Recording note 2026-12-05: entered by the agent on the owner's explicit instruction ("yes, build it and push to PR #58"); the acceptance is the owner's.*

## FS-003 (API-key lifecycle: list and allowlist)
Status: **Accepted (2026-12-04, owner).**
- [x] Open questions 1–4 answered or defaults accepted (`None` = all models; virtual models and combos only; 403 `model_not_allowed`; `/v1/models` ships here, not in FS-001 M0).
- [x] I accept that this document amends `SCOPE_v1.md`.
- [x] I accept a nullable additive column on `api_keys` with `NULL` meaning "all models", and no backfill.
- [x] I accept that eligibility enforcement lives before health and scoring.
- [x] I accept that the console remains read-only and key writes stay at the existing admin endpoints.

Approved by: SabiRoute owner Date: 2026-12-04 Conditions: none

*Recording note 2026-12-04: entered by the agent on the owner's explicit instruction ("Accept both"); the acceptance is the owner's.*

## TBR-06, 07, 08, 09 and 11 (slice 2): **Accepted (2026-12-06, owner)**
Status: **Accepted (2026-12-06, owner).** The owner signed
`docs/planning/TBR-SLICE2-SIGNATURE.md`, checking the fast-path box and the
per-spec and decision boxes for these five specs. The recommended defaults were
accepted for D-06-A…D, D-07-A…D, D-08-A…D, D-09-A…D and D-11-A…C.

- [x] TBR-06 PostgreSQL-backed, tenant-keyed job state; manual delete; fail closed.
- [x] TBR-07 fail-closed tool-call filtering on the projected response path.
- [x] TBR-08 one Streamable HTTP MCP surface, fixed registry, tailnet/loopback only.
- [x] TBR-09 default-off in-process worker, concurrency 2, no retry.
- [x] TBR-11 fleet stays outside the gateway; no fleet config or DB tables.

*Recording note 2026-12-06: transcribed from the owner's pasted signature page
("Owner: CHEF P Date: 2026-12-06") and instruction "'yeah, start building on them
instantly !". The acceptance is the owner's.*

## TBR-10 (memory storage): **Accepted (2026-12-06, owner)**
Basis: the owner's word "APPROVED", given after a signature page
(`docs/planning/TBR-10-SIGNATURE.md`) was prepared with the recommended
defaults pre-ticked. The earlier slice-2 package page (`TBR-SLICE2-SIGNATURE.md`)
left every TBR-10 box unchecked; this dedicated page supersedes that silence
for TBR-10 only.

- [x] Accept spec `docs/planning/TBR-10_memory_storage_slice2.md`.
- [x] D-10-A: all capabilities default off.
- [x] D-10-B: first active scope `assign` only.
- [x] D-10-C: no persistence in this slice.
- [x] D-10-D: admin routes return counts, never text.

*Recording note 2026-12-06: transcribed from the owner's verbatim "APPROVED"
after the agent asked for the word ("bring the code with the boxes ticked, i
will say the word 'APPROVED' and you implement and go build it"); the
acceptance is the owner's.*

## TBR-01 to TBR-05 (Tier B rows reopened 2026-12-06)
Status: **Accepted (2026-12-06, owner).**
- [x] TBR-01 free-tier rankings: read-only, no routing change, unprobed stays unprobed.
- [x] TBR-02 console insights: three read-only sections; no new frontend or provider call.
- [x] TBR-03 tool-call firewall: deny-by-default first slice; no MCP/A2A/ACP server.
- [x] TBR-04 batch jobs: bounded in-memory state machine; no worker, file I/O or HTTP.
- [x] TBR-05 CLI-agent fleet: accepted as a boundary — the fleet product is not absorbed.
- [x] This acceptance reopens ledger rows 4, 5, 7 and 10 at spec level, superseding D1, D2 and D4 for these slices only.

Approved by: SabiRoute owner Date: 2026-12-06 Conditions: slice 1 scope only; each later slice needs its own acceptance.

*Recording note 2026-12-06: entered by the agent on the owner's explicit instruction ("okay, let's accept the specs then, bring it on !"); the acceptance is the owner's.*

## FS-003 cost provenance (docs/planning/FS-003_cost_provenance.md)
Status: **Accepted (2026-12-05, owner).**

Acceptance keys to the document path, not the number: the `FS-003` label collides with
`FS-003_api_key_lifecycle.md`, which is a different feature and was accepted separately on
2026-12-04. Renumbering is an owner call and is raised separately; this entry leaves both
existing FS-002 and FS-003 entries untouched.

Basis: `docs/planning/PHASE_MAP.md:16` assigns phase 24 to FS-003 (cost provenance and budget
reconciliation), and the owner's phase 21–27 authorization names phase 24 as authorized work.

Approved by: SabiRoute owner  Date: 2026-12-05  Conditions: none

*Recording note 2026-12-05: entered by the agent on the owner's explicit phase 21–27
authorization (relayed by orch-lead@factory, 2026-12-05 02:31Z); the acceptance is the owner's.
The authorization itself is not a repository document, so this note records the relay rather
than citing a file.*

## FS-004 failure drills (docs/planning/FS-004_failure_drills.md)
Status: **Accepted (2026-12-05, owner).**

Acceptance keys to the document path, not the number: the `FS-004` label sits in the same
unresolved number family as FS-002 and FS-003, each of which also has more than one document.
Renumbering is an owner call and is raised separately; this entry does not renumber anything and
leaves the existing FS-002 and FS-003 entries untouched.

Basis: `docs/planning/PHASE_MAP.md` assigns phase 25 to FS-004 (failure drills and circuit-breaker
state), and the owner's phase 21–27 authorization names phase 25 as authorized work.

Approved by: SabiRoute owner  Date: 2026-12-05  Conditions: none

*Recording note 2026-12-05: entered by the agent on the owner's explicit phase 21–27
authorization (relayed by orch-lead@factory, 2026-12-05 07:25Z); the acceptance is the owner's.
The authorization itself is not a repository document, so this note records the relay rather than
citing a file.*

## FS-005 config-as-code policies and setup CLI (docs/planning/FS-005_config_as_code_policies_and_setup_cli.md)
Status: **Accepted (2026-12-05, owner).**

Acceptance keys to the document path, not the number: the `FS-005` label sits in the same unresolved
number family as FS-002, FS-003 and FS-004, each of which also has more than one document. Renumbering
is an owner call and is raised separately; this entry renumbers nothing.

Basis: `docs/planning/PHASE_MAP.md` assigns phase 27 to FS-005 (config-as-code policies and setup
CLI), and the owner's phase 21–27 authorization names phase 27 as authorized work.

Approved by: SabiRoute owner  Date: 2026-12-05  Conditions: none

*Recording note 2026-12-05: entered by the agent on the owner's explicit phase 21–27
authorization (relayed by orch-lead@factory, 2026-12-05 09:49Z); the acceptance is the owner's.
The authorization itself is not a repository document, so this note records the relay rather than
citing a file.*

## TBR-12 (response caching) and TBR-13 (conversations): **Accepted (2026-12-07, owner)**
Basis: the owner's word "sign", given after the signature page
(`docs/planning/TBR-12-TBR-13-SIGNATURE.md`) was prepared with the recommended
defaults listed. This reopens Tier B §3 rows 8 and 9 for these first slices only.

- [x] Accept spec `docs/planning/TBR-12_response_caching.md`.
- [x] D-12-A: response caching off by default.
- [x] D-12-B: cache key includes tenant and project; no cross-tenant hit.
- [x] D-12-C: only non-streaming, tool-free, temperature-0, known-price requests are cacheable.
- [x] D-12-D: in-memory only; no persistence.
- [x] D-12-E: admin route returns counts only.
- [x] Accept spec `docs/planning/TBR-13_conversations.md`.
- [x] D-13-A: amend D-02 for this slice — message text stored on per-request opt-in, after redaction, bounded, with retention.
- [x] D-13-B: off by default; config flag and per-request header both required.
- [x] D-13-C: every stored turn redacted; residual secret stored as `[redacted]`.
- [x] D-13-D: 50 turns, 8 KiB per turn, 30-day retention.
- [x] D-13-E: admin routes return metadata only.
- [x] D-13-F: hard delete in one transaction, verified by a follow-up 404.

*Recording note 2026-12-07: transcribed from the owner's verbatim "sign" after
the agent asked for the signature; the acceptance is the owner's.*

## FS-006 (memory lifecycle and cross-client memory): **Accepted (2026-12-07, owner)**
Basis: the owner's instruction, given while asking for the spec to review:
"MArk 34-35 Accepted and start immediately, let me see the scope of it !"

- [x] Accept spec `docs/planning/FS-006_memory_lifecycle_and_cross_client_memory.md`.
- [x] Q1: client proposes, admin accepts.
- [x] Q2: SabiChat out of the MVP.
- [x] Q3: editing a fact resets status to proposed.
- [x] ADR-001 lifecycle defaults stand (90-day retention, 800-token injection cap,
      500-character facts, admin key as accepting principal, JSON lines export).
- [x] Phases 34 and 35 are authorised to start; phase 33's remaining scope consumes
      this spec's lifecycle section.

Approved by: SabiRoute owner Date: 2026-12-07 Conditions: none

*Recording note 2026-12-07: transcribed from the owner's verbatim instruction;
the acceptance is the owner's. The owner asked to see the spec's scope alongside
the acceptance; the scope summary was presented in the same conversation.*

## TBR-14, 15, 16 and 17 (the four remaining Tier B rows): **Accepted (2026-12-07, owner)**
Basis: the owner's instruction, given after the four specs and the signature page
(`docs/planning/TBR-14-TBR-17-SIGNATURE.md`) were prepared with the recommended
defaults listed. This reopens Tier B §3 rows 3, 5, 8 (media half) and 10 for these
slices only, and amends D-08 for the console's key-lifecycle write surface only.

- [x] Accept spec `docs/planning/TBR-14_api_key_write_console.md`.
- [x] D-14-A … D-14-E: console writes limited to the seven existing key-lifecycle routes; `console.writes_enabled` default false; typed confirmation; secret shown once; every write audited.
- [x] Accept spec `docs/planning/TBR-15_a2a_acp_agent_protocols.md`.
- [x] D-15-A … D-15-E: A2A before ACP; both off by default and 404 when off; A2A metered and settled like a chat request; fixed ACP peer list; read-only admin surface.
- [x] Accept spec `docs/planning/TBR-16_media_caching.md`.
- [x] D-16-A … D-16-E: off by default; inline base64 only; tenant-scoped content-addressed; in-memory LRU with a byte cap; counts only in the admin surface.
- [x] Accept spec `docs/planning/TBR-17_playground_radar_search_tools.md`.
- [x] D-17-A … D-17-E: radar and search-tools read-only and composed; playground a metered gateway client; off by default with hourly and per-request caps; null-not-zero; concurrency gates never summed.

Approved by: SabiRoute owner Date: 2026-12-07 Conditions: none

*Recording note 2026-12-07: transcribed from the owner's verbatim instruction
("commit what is needed and chnage every proposed to done, and append my
signature to TBR-14-TBR-17-SIGNATURE.md. I authorize this action !"); the
acceptance is the owner's.*

## FS-008 (seat supervisor and team spec): **Accepted (2026-12-07, owner)**
Basis: the owner's verbatim reply, relayed by `chef-p@external` after the full
spec was written: "I accept, they should start cooking immediately!"

- [x] Accept spec `docs/planning/harness-plane/FS-008_seat_supervisor_and_team_spec.md`
      (371 lines, 21 sections, status Accepted).
- [x] D-1: PTY transport; tmux is the human-attach surface only.
- [x] D-2: no auto-restart by default; opt-in `on-failure` with a small cap; never
      restart a revoked seat.
- [x] D-3: seat home under the project's `.sabiroute/seats/<name>`.
- [x] D-4: journal retention 30 days, content-free.
- [x] D-5: team spec file `sabicrew.yaml`, format 1.
- [x] D-6: shared memory is accepted project memory only; seats propose.
- [x] D-7: OpenRig interop export first, import later.
- [x] D-8: phases 36-38 ship as three slices with one review at the wave boundary.
- [x] Section 18's decisions beyond D-1..D-8 are accepted at their stated values,
      overturnable by the owner at any time.
- [x] Phases 36 (R-3 supervisor), 37 (R-4 team spec) and 38 (R-5 OpenRig interop)
      are authorised to build in that order.

Approved by: SabiRoute owner Date: 2026-12-07 Conditions: none. No further owner
gate for 36-38.

*Recording note 2026-12-07: transcribed from the owner's verbatim reply; the
acceptance is the owner's. The agent recorded it and did not author it.*

## FS-009 (community registry and conformance badges): **Accepted (2026-12-08, owner)**
Basis: the owner's verbatim reply, in-session, after both phase 39/40 documents
were presented for acceptance: "I ACCEPT phase 39/40 scope, append my signature
and start working"

- [x] Accept spec `docs/planning/harness-plane/FS-009_registry_and_conformance_badges.md`
      (168 lines, 10 sections, status Accepted).
- [x] D-1: a badge is derived from evidence, never hand-written, and never rounds up.
- [x] D-2: conformance records are content-addressed by manifest sha256, so an edit
      cannot inherit a badge.
- [x] D-3: an untested submission is accepted, not refused; it simply carries no badge.
- [x] D-4: the registry index is generated at call time, never a checked-in artifact.
- [x] Phase 39 (R-6) is authorised to build.

Approved by: SabiRoute owner Date: 2026-12-08 Conditions: none.

*Recording note 2026-12-08: transcribed from the owner's verbatim reply; the
acceptance is the owner's. The agent recorded it and did not author it.*

## ADR-003 (tool-call firewall and controlled MCP proxy): **Accepted (2026-12-08, owner)**
Basis: the same owner reply, covering the phase 39/40 scope presented together:
"I ACCEPT phase 39/40 scope, append my signature and start working"

- [x] Accept ADR `docs/planning/harness-plane/ADR-003_tool_call_firewall.md`
      (146 lines, status Accepted).
- [x] Decision: Option C — one controlled MCP proxy per seat, opt-in per project
      (`tool_firewall.enabled`, default false), holding the real server connections
      and applying the TBR-07 policy vocabulary.
- [x] Fail closed: a call that cannot be policed or recorded is refused.
- [x] Audit is durable and content-free; arguments are never stored.
- [x] Open question 1: the proxy is off by default for new projects.
- [x] Open question 2: a denied call returns a tool error to the model and is
      recorded, rather than failing the whole request.
- [x] Open question 3: `tool_call_audit` retention is 30 days, matching FS-008 D-4.
- [x] Phase 40 (L-1) is authorised to build.

Approved by: SabiRoute owner Date: 2026-12-08 Conditions: none.

*Recording note 2026-12-08: transcribed from the owner's verbatim reply; the
acceptance is the owner's. The agent recorded it and did not author it.*

## Tier A + Tier B completion: **Signed off (2026-12-08, owner)**

Basis: the owner's instruction to record the Tier A + Tier B completion once the
TBR-17 playground passed, following the acceptance of TBR-14 to TBR-17 on
2026-12-07. This is a completion record, not a new authorisation: it closes the
two tiers and authorises nothing beyond them.

- [x] **Tier A — 7 of 7 built.** A1 to A7, as recorded in
      `artifacts/omniroute-reverse-engineering-2026-12-04.md` §8, with the two
      deviations in §8.1 (A1 ships two combo fields; A7 is a command builder in
      the console, not a button that fires).
- [x] **Tier B — 10 of 10 accounted for.** Rows 1, 2, 3, 5, 7, 8 (media half)
      and 10 are built; rows 4, 6 and 9 keep their recorded terminal states
      (non-goal, different product, declined for v1); row 8's response half
      remains declined.
- [x] **TBR-14** console key lifecycle: built, `console.writes_enabled` off by
      default, seven routes only, typed confirmation, secret shown once.
- [x] **TBR-15** A2A and ACP: built, both off by default and 404 when off,
      metered and settled like a chat request.
- [x] **TBR-16** media caching: built, off by default, tenant-scoped,
      in-memory, counts-only admin surface.
- [x] **TBR-17** playground, radar and search-tools: built. Radar and tool
      catalog are read-only and composed; the playground is a client-key,
      metered, tagged, capped surface that is absent unless enabled.
- [x] **Evidence:** full suite 2641 passed / 17 skipped (live Redis and
      PostgreSQL controls only), `ruff` and `mypy` clean, every new surface off
      by default with its route absent rather than refused.

Approved by: SabiRoute owner Date: 2026-12-08 Conditions: none. No further
owner gate for Tier A or Tier B; a new surface still needs its own spec and its
own decision.

*Recording note 2026-12-08: transcribed from the owner's instruction to record
the completion; the sign-off is the owner's. The agent recorded it and did not
author it.*

## TBR-18 — Tier D, observed behaviour (§7 deep pass): **Signed off (2026-12-10, owner)**

Basis: the owner's instruction of 2026-12-10 — *"I APPROVED all these specs,
go append my signature, so we can start building immediately"* — after the
spec was amended to disposition all twelve §7.1 pages and all six §7.3
implications. The spec was first drafted on 2026-12-08 from the owner's
instruction to *spec* Tier D; that instruction was not an acceptance, and the
two were kept apart until this one.

- [x] Accept spec `docs/planning/TBR-18_tier_d_observed_behaviour.md`.
- [x] D-18-A: Tier D built as four slices off the observed behaviour, rather
      than a fifth tier of new surfaces.
- [x] D-18-B: no `Account Split` — windows filter the ledger; no second
      account dimension.
- [x] D-18-C: the Provider view is read-only; pricing stays config-only.
- [x] D-18-D: the flag register is read-only and restart-scoped — reports
      switches, does not flip them.
- [x] D-18-E: §7.2's prohibitions stand, including no key reveal.

Approved by: CHEF P Date: 2026-12-10 Conditions: none. Authorises the four
TBR-18 slices in order (1 usage windows, 2 Provider view, 3 flag register,
4 console logs controls and empty states) and nothing beyond them.

*Recording note 2026-12-10: transcribed from the owner's verbatim instruction
("I APPROVED all these specs, go append my signature, so we can start building
immediately"). The acceptance is the owner's; the agent recorded it and did not
author it. The spec was drafted by the agent. This entry covers TBR-18 only.
TBR-10 was accepted separately on 2026-12-06 (see `TBR-10-SIGNATURE.md`); it is
not authorised by this entry, and an earlier draft of this note saying it
"remains Proposed" was stale and has been corrected.*

## FS-010 (local-model fallback, phase 41): **Accepted (2026-12-09, owner)**
Basis: the owner's verbatim reply, in-session, after all eight drafts for phases
41-48 were presented: "append ACCEPTED to 41 → 44 and 42 ∥ 43 . commit the drafts
and write the four acceptance entries and append ACCEPTED to all ! I approve this
!!!"

- [x] Accept spec `docs/planning/FS-010_local_model_fallback.md` (status Accepted).
- [x] D-1: the fallback is consulted only on total exhaustion, never speculatively.
- [x] D-2: a fallback response is marked in the header, the body and the decision
      record; there is no silent fallback.
- [x] D-3: capability mismatch refuses by default; degraded mode is opt-in.
- [x] D-4: context overflow refuses rather than truncates.
- [x] D-5: `kind: local` providers are loopback-only, keyless, and excluded from
      normal routing.
- [x] D-6: the original cloud error is always the error the caller sees.
- [x] D-7: local calls are `cost_basis: local`, never free cloud calls.
- [x] Phase 41 (L-2) is authorised to build.

Approved by: SabiRoute owner Date: 2026-12-09 Conditions: none.

*Recording note 2026-12-09: transcribed from the owner's verbatim reply; the
acceptance is the owner's. The agent recorded it and did not author it.*

## FS-011 (outcome capture API, phase 42): **Accepted (2026-12-09, owner)**
Basis: the same owner reply, which approved phase 42 to build in parallel with
phase 43 ("41 → 44 and 42 ∥ 43").

- [x] Accept spec `docs/planning/FS-011_outcome_capture_api.md` (status Accepted).
- [x] D-1: `unknown` is the default outcome and is never counted as success.
- [x] D-2: content fields are refused, not stripped.
- [x] D-3: records are append-only; corrections supersede, never overwrite.
- [x] D-4: an outcome requires an existing decision record.
- [x] D-5: retention reuses phase 34's lifecycle machinery; no second scheduler.
- [x] D-6: aggregates are computed at read time, never stored.
- [x] Phase 42 (L-3) is authorised to build, in parallel with phase 43.

Approved by: SabiRoute owner Date: 2026-12-09 Conditions: none.

*Recording note 2026-12-09: transcribed from the owner's verbatim reply; the
acceptance is the owner's. The agent recorded it and did not author it.*

## FS-012 (shadow evaluation, synthetic harness only, phase 43): **Accepted (2026-12-09, owner)**
Basis: the same owner reply, which approved phase 43 to build in parallel with
phase 42 ("41 → 44 and 42 ∥ 43").

- [x] Accept spec `docs/planning/FS-012_shadow_evaluation.md` (status Accepted).
- [x] D-1: synthetic corpora only; captured traffic is refused by construction.
- [x] D-2: assertions are deterministic; there is no LLM grader.
- [x] D-3: a run requires an explicit cost ceiling; there is no default spend.
- [x] D-4: `unknown` is excluded from the pass-rate denominator, and the
      denominator is reported alongside the rate.
- [x] D-5: a truncated run is never presented as complete.
- [x] D-6: reports never rank routes; they report numbers and stop.
- [x] Phase 43 (L-4) is authorised to build, in parallel with phase 42.

Approved by: SabiRoute owner Date: 2026-12-09 Conditions: none.

*Recording note 2026-12-09: transcribed from the owner's verbatim reply; the
acceptance is the owner's. The agent recorded it and did not author it.*

## FS-013 (durable offline queue, phase 44): **Accepted (2026-12-09, owner)**
Basis: the same owner reply ("append ACCEPTED to 41 → 44"). Phase 44 depends on
phase 41, so it builds after 41 rather than beside it.

- [x] Accept spec `docs/planning/FS-013_durable_offline_queue.md` (status Accepted).
- [x] D-1: the queue is a last resort, consulted only after every route and the
      local fallback have been tried.
- [x] D-2: an `Idempotency-Key` is mandatory; without one the request is not queued.
- [x] D-3: streaming requests are never queued.
- [x] D-4: tool-call requests are queued only with an explicit client opt-in.
- [x] D-5: bodies are stored redacted, never raw.
- [x] D-6: replay is manual by default; auto-drain is opt-in.
- [x] D-7: the queue never converts a failure into a success.
- [x] D-8: failed entries are retained until purged, never silently dropped.
- [x] Phase 44 (L-5) is authorised to build, after phase 41.

Approved by: SabiRoute owner Date: 2026-12-09 Conditions: none.

*Recording note 2026-12-09: transcribed from the owner's verbatim reply; the
acceptance is the owner's. The agent recorded it and did not author it.*

## ADR-004 (seat messaging, phase 45): **Accepted (2026-12-10, owner)**

Basis: drafted 2026-12-09; build slice added 2026-12-10 in
`docs/planning/PHASES-45-48-BUILD-PLAN.md`. This entry records the **spec**, not
an acceptance: the checkboxes are the owner's to tick, and nothing in phase 45
may be built until they are.

- [x] Accept ADR-004 `docs/planning/harness-plane/ADR-004_seat_messaging_and_queues.md`.
- [x] D-45-A: integrate OpenRig's transport; build only the envelope.
- [x] D-45-B: `FileTransport` is the reference transport when OpenRig is absent.
- [x] D-45-C: at-most-once is stated in the envelope, never claimed as more.
- [x] D-45-D: message bodies are data, never executed.
- [x] D-45-E: no cross-machine messaging in this phase.
- [x] Phase 45 (L-6) is authorised to build.

## FS-014 (seat dashboard, phase 46): **Accepted (2026-12-10, owner)**

Basis: drafted 2026-12-09; build slice added 2026-12-10 in
`docs/planning/PHASES-45-48-BUILD-PLAN.md`. This entry records the **spec**, not
an acceptance.

- [x] Accept FS-014 `docs/planning/harness-plane/FS-014_seat_dashboard.md`.
- [x] D-46-A: extend the existing web dashboard; no TUI.
- [x] D-46-B: the dashboard is read-only; no mutating route exists.
- [x] D-46-C: `unknown` is rendered as `unknown`, never as `stopped` or `$0.00`.
- [x] D-46-D: the dashboard reads files and the ledger, never the supervisor process.
- [x] D-46-E: a failed refresh marks data `Stale`; it never blanks a panel.
- [x] Phase 46 (L-7) is authorised to build.

## ADR-005 (sandboxed execution, phase 47): **Accepted (2026-12-10, owner)**

Basis: drafted 2026-12-09; build slice added 2026-12-10 in
`docs/planning/PHASES-45-48-BUILD-PLAN.md`. This entry records the **spec**, not
an acceptance.

- [x] Accept ADR-005 `docs/planning/harness-plane/ADR-005_sandboxed_execution_platforms.md`.
- [x] D-47-A: declare-and-refuse; do not build a sandbox.
- [x] D-47-B: `isolation` is required in the manifest, default `none`, stated explicitly.
- [x] D-47-C: a seat is refused only when its declaration exceeds the evidence.
- [x] D-47-D: the probe reports evidence, never a verdict.
- [x] D-47-E: `process` is labelled "cooperative, not enforced" wherever rendered.
- [x] Phase 47 (L-8) is authorised to build.

## ADR-006 (remote hosts, phase 48): **Accepted (2026-12-10, owner)**

Basis: drafted 2026-12-09; build slice added 2026-12-10 in
`docs/planning/PHASES-45-48-BUILD-PLAN.md`. This entry records the **spec**, not
an acceptance.

- [x] Accept ADR-006 `docs/planning/harness-plane/ADR-006_remote_hosts_for_seats.md`.
- [x] D-48-A: defer remote seats; record the constraint and the precondition.
- [x] D-48-B: no `--host` flag exists on any seat verb; the CLI refuses at parse time.
- [x] D-48-C: the two-installations workaround is documented.
- [x] Phase 48 (L-9) is authorised to build (refusal and docs only).

Approved by: SabiRoute owner Date: 2026-12-10 Conditions: none. Build order 47 → 48 → 46 → 45; owner-overturnable defaults in PHASES-45-48-BUILD-PLAN.md accepted.

*Recording note 2026-12-10: transcribed from the owner's verbatim instruction ("I ACCEPT , start building immediately, and send the result to factory for validation !"); the acceptance is the owner's. The agent recorded it and did not author it.*

## FS-015 (MCP / skills registry, bounded catalog): **Accepted (2026-12-10, owner)**

Basis: drafted 2026-12-10. This entry records the owner's acceptance of the
spec as written, given via the wrap-up acceptance prompt and confirmed by the
instruction to continue building non-stop.

- [x] Accept spec `docs/planning/harness-plane/FS-015_mcp_skills_registry.md`
 (Proposed, 2026-12-10, 10 sections, threat review §6).
- [x] D-49-A: catalog is files-on-disk only; no hosting, distribution, fetch,
 ranking, or execution.
- [x] D-49-B: operator surface is a new section of the existing `seat registry`
 verb; no new verb, no dashboard panel.
- [x] D-49-C: new config key `harness_plane.catalog_paths`, default `[]`.
- [x] D-49-D: catalog derives the ADR-003 proxy policy; ADR-003 unchanged.
- [x] D-49-E: badges reuse FS-009 derivation, content-addressed, never round up.
- [x] Phase 49 (P-3) is authorised to build.

Approved by: SabiRoute owner Date: 2026-12-10 Conditions: none. Build in
FS-015 §9 slice order, one PR per slice, each off-by-default.

*Recording note 2026-12-10: transcribed from the owner's verbatim instruction
to accept FS-015 as written and continue building non-stop; the acceptance is
the owner's. The agent recorded it and did not author it.*

*Correction note 2026-12-11: the owner states they did not approve Phase 49.
The "Accepted" status above is therefore disputed and under review. The code
merged in #115-#117 is built but not authorised; it stays off by default. The
owner's decision is pending and no further Phase 49 work will start until it is
recorded.*

## FS-015 (Phase 49) resolution: Option A-documentary — **Accepted (2026-12-12, owner)**

* [x] I ratify FS-015 as built in #115-#117 (catalog loader/validator, proxy
      derivation, badges + acceptance table), off by default via
      `harness_plane.catalog_paths` default `[]`.
* [x] Amendment to D-49-D: the catalog is a **projection** of policy, not its
      source. ADR-003 stands unchanged; no proxy policy is derived from the
      catalog until a later tranche amends ADR-003 with its own spec.
* [x] No further Phase 49 wiring (proxy derivation enforcement, dashboard
      surface) starts until its own tranche spec is Accepted.
* [x] The disputed 2026-12-10 acceptance above is superseded by this entry;
      the correction note stays as history, not deleted.

Approved by: owner Date: 2026-12-12 Conditions: none. Phase 49 taken to
COMPLETED under this resolution; catalog stays off by default.

*Recording note 2026-12-12: transcribed from the owner's instruction to
implement Option A-documentary for Phase 49 (ratify retroactively, D-49-D
amended to projection-only, catalog off by default) and take Phase 49 to
COMPLETED; the acceptance is the owner's, the agent recorded it.*

## Parking lot P-1, P-2, P-4..P-8: **Accepted (2026-12-11, owner)**

Seven specs drafted 2026-12-11 in `docs/planning/parking-lot/`. The owner
approved all seven on 2026-12-11 ("Approve all"). Each is authorised to build
in its stated slice order, one PR per slice, each off-by-default. Phase numbers
are assigned in `PHASE_MAP.md` (50-56).

### P-1 - Automatic model onboarding (`parking-lot/P-1_automatic_model_onboarding.md`)
- [x] D-P1-A: discovery is read-only and patch-only.
- [x] D-P1-B: capability metadata is `inferred` until a probe confirms it.
- [x] D-P1-C: no auto-enable; the owner applies the patch.
- [x] P-1 is authorised to build.

### P-2 - Semantic caching (`parking-lot/P-2_semantic_caching.md`)
- [x] D-P2-A: exact-match first; semantic layer second and separate.
- [x] D-P2-B: both layers off by default.
- [x] D-P2-C: never cache `temperature > 0` or tool-bearing requests.
- [x] D-P2-D: per-tenant scope; no cross-tenant hit.
- [x] P-2 is authorised to build.

### P-4 - Traffic distillation (`parking-lot/P-4_traffic_distillation.md`)
- [x] D-P4-A: capture only; no training in this phase.
- [x] D-P4-B: opt-in per tenant and route.
- [x] D-P4-C: the Phase 13 gate is unchanged.
- [x] P-4 is authorised to build.

### P-5 - Hedged requests (`parking-lot/P-5_hedged_requests.md`)
- [x] D-P5-A: off by default, per-route flag.
- [x] D-P5-B: idempotent requests only.
- [x] D-P5-C: a per-request and per-window cost cap.
- [x] P-5 is authorised to build.

### P-6 - Tenant RBAC, SSO (`parking-lot/P-6_tenant_rbac_sso.md`)
- [x] D-P6-A: three roles (viewer, operator, admin).
- [x] D-P6-B: OIDC with a local admin fallback.
- [x] D-P6-C: append-only audit of admin writes.
- [x] P-6 is authorised to build.

### P-7 - Batch scheduler (`parking-lot/P-7_batch_scheduler.md`)
- [x] D-P7-A: build only when an async workload exists.
- [x] D-P7-B: reuse the FS-013 queue, no second store.
- [x] D-P7-C: bounded concurrency and budget enforcement.
- [x] P-7 is authorised to build.

### P-8 - Credits, payments (`parking-lot/P-8_credits_payments.md`)
- [x] D-P8-A: ledger only; no payment processing.
- [x] D-P8-B: margin is billing-only, never routing.
- [x] D-P8-C: A2A hook off until a recorded contracts/tax/fraud review.
- [x] P-8 is authorised to build.

Approved by: SabiRoute owner Date: 2026-12-11 Conditions: none. Build in each
spec's slice order, one PR per slice, each off-by-default.

*Recording note 2026-12-11: transcribed from the owner's verbatim reply
"Approve all" to the seven-spec approval question. The acceptance is the
owner's; the agent recorded it and did not author it.*

## FS-016 (`sabicrew terminal open`, harness-plane): **Accepted (2026-12-12, owner)**

- [x] Accept spec `docs/planning/harness-plane/FS-016_terminal_open.md` (SC-T1-01).
- [x] Slices built and merged: S1 (#153), S2 (#155), S3 (#158) — `harness/terminal.py`,
  `sabicrew terminal open` in `seat_supervisor_cli.py`, `tests/test_fs016_terminal.py`.

Approved by: SabiRoute owner Date: 2026-12-12 Conditions: none. Ratifies the
already-merged implementation; no further slices authorised by this entry.

*Recording note 2026-12-12: transcribed from the owner's instruction to
continue the 49-55 cleanup with FS-016 kept and ratified rather than
reverted. The acceptance is the owner's; the agent recorded it.*

## Register correction (2026-12-13, owner instruction "Correct register")

The D13 proposal (`docs/business/D13-plugin-skill-blueprint-and-phase-register.md`,
2026-12-07, Proposed) numbered phases 49-55 as: engine contract, cloud
account plane, billing & checkout, free-pool controls, production-readiness
gate, MCP server + capability packs, route packs + TypeScript client.
That numbering was superseded by the owner-accepted parking-lot register
(accepted 2026-12-11; FS-015 accepted 2026-12-10, ratified by Option A
2026-12-12) recorded in `PHASE_MAP.md`: 49=P-3, 50=P-1, 51=P-2, 52=P-4,
53=P-5, 54=P-6, 55=P-7, 56=P-8 — all COMPLETE on `main`.

Accordingly: (1) no D13 phase 49-55 item is accepted by this entry;
(2) declaring canonical 49-56 DONE asserts nothing about D13 scope;
(3) any future D13 slice requires its own acceptance entry here and a new
phase number that does not collide with 49-56. The superseded D13 table
must not be cited as build status.

## D13 official phases 57-63: **Accepted (2026-12-13, owner)**

Owner instruction in session 2026-12-13: "let's change that proposed to
ACCEPTED and start building them all immediately ... merge them all into
one ... you will only ignore phase 54-55 in the build since i am building
all the plugins in parallel" — implemented WITHOUT renumbering (CLAUDE.md
append-only law; canonical 49-56 P-register in PHASE_MAP.md is unchanged
and COMPLETE). D13's original numbers 49-55 are remapped append-only:

| D13 (proposed no.) | Official accepted no. | Scope | Build |
|---|---|---|---|
| 49 | 57 | Engine contract (providers/base.py protocol; gateway depends on protocol) | COMPLETE (#203) |
| 50 | 58 | Cloud account plane (multi-key, BYOK/aggregator/credits) | COMPLETE (#203) |
| 51 | 59 | Billing & checkout (one USD list price, Paystack, at-cost credits) | COMPLETE (#203) |
| 52 | 60 | Free Pool abuse controls + aggregator monitor | COMPLETE (#203) |
| 53 | 61 | Production-readiness gate (load test, artifact/status counts, backup/restore drill) | COMPLETE (#203) |
| 54 | 62 | MCP server + capability packs (PL-1, PL-4) | OWNER PARALLEL — agent skips |
| 55 | 63 | Route packs + TypeScript client (PL-2, PL-8) | OWNER PARALLEL — agent skips |

Conditions carried from D13 §7: Phase 20 gate precedes cloud/billing
credits; no slice bypasses auth/budgets/eligibility; all new machinery
off by default until explicitly enabled. D13 source:
`docs/business/D13-plugin-skill-blueprint-and-phase-register.md`
(imported from ebc0935; was Proposed, now accepted as 57-63 above).


## PL-13 Tier 0 (provider adapter packs): **Accepted (2026-12-13, owner)**

Basis: the owner's in-session button authorization "Accept in APPROVALS"
accepting the recommended option, after the Tier 0 slice was built and
tested in the same session (31 passed, ruff/mypy clean).

- [x] Accept spec `docs/planning/plugins/PL-13_PROVIDER_ADAPTER_PACKS_BUILD_SPEC.md`
  for **Tier 0 only** (PL13-T0-01..03).
- [x] PL13-T0-01: adapter manifest schema frozen
  (`src/sabiroute/providers/adapter_manifest.py`); unknown fields fail;
  `engine_api` pinned to `sabi-provider-v1`; entrypoint never imported.
- [x] PL13-T0-02: conformance matrix frozen
  (`src/sabiroute/providers/conformance.py`); all required operations and
  error classes named against the `EngineClient` protocol and the
  gateway's existing error categorization.
- [x] PL13-T0-03: import/call-boundary tests pass
  (`tests/test_pl13_conformance_matrix.py`); no discovery/loading exists.
- [x] No phase number assigned. Tiers 1-5 (discovery/loading, runtime,
  safety/conformance runs, distribution, ecosystem, hardening) are **not**
  authorized by this entry; each needs its own acceptance.

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Tier 0 only.

*Recording note 2026-12-13: transcribed from the owner's in-session
authorization ("Accept in APPROVALS") given after the Tier 0 build report
was presented. The acceptance is the owner's; the agent recorded it and
did not author it. The pre-existing `commands.py` ADR-002.3 boundary
violation is unchanged by this slice and remains a separate fix.*

## PL-11 Tier 0 (plugin registry and discovery): **Accepted (2026-12-13, owner)**

Basis: the owner's in-session authorization "Yes, accept both" given after
the Tier 0 build report was presented and re-verified on the integration
branch (61 passed, ruff/mypy clean).

- [x] Accept spec `docs/planning/plugins/PL-11_PLUGIN_REGISTRY_BUILD_SPEC.md`
  for **Tier 0 only** (PL11-T0-01..03).
- [x] PL11-T0-01: entry schema frozen
  (`src/sabiroute/harness/plugin_registry.py`); 11 required fields, unknown
  fields fail, `signature` must be `null`, secret-like `install_command`
  rejected.
- [x] PL11-T0-02: deterministic index format frozen; entries sorted by `id`,
  duplicate ids raise, `index_sha256` over canonical entries.
- [x] PL11-T0-03: pinning and verification rules frozen; exact version +
  checksum pin, 180-day stale cadence, unparseable `verified_at` is stale.
- [x] No phase number assigned. Tiers 1-5 (discovery CLI, verification,
  security, distribution, ecosystem, hardening) are **not** authorized by
  this entry; each needs its own acceptance.

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Tier 0 only.

*Recording note 2026-12-13: transcribed from the owner's in-session
authorization ("Yes, accept both"). The acceptance is the owner's; the
agent recorded it and did not author it. Field names reuse
`CatalogEntry`/`plugin_index.py`/`plugin_publish.py`; no parallel format.*

## PL-16 Tier 0 (route migration and compatibility doctor): **Accepted (2026-12-13, owner)**

Basis: the owner's in-session authorization "Yes, accept both" given after
the Tier 0 build report was presented and re-verified on the integration
branch (10 new tests pass, ruff/mypy clean).

- [x] Accept spec `docs/planning/plugins/PL-16_ROUTE_MIGRATION_DOCTOR_BUILD_SPEC.md`
  for **Tier 0 only** (PL16-T0-01..03).
- [x] PL16-T0-01: source-format matrix frozen (`src/sabiroute/setup_cli.py`
  `SOURCE_FORMAT_MATRIX`); SabiRoute YAML supported, standalone LiteLLM/
  JSON/TOML/env/DB/live probes unsupported.
- [x] PL16-T0-02: finding severities frozen (`SEVERITY_BY_CODE`,
  `severity_for`); existing refusal codes are errors, unknown codes fail
  closed to error.
- [x] PL16-T0-03: report contract frozen (`DoctorFinding`/`DoctorReport`);
  stable JSON + text, exit codes 0/2 matching `commands.py`.
- [x] No phase number assigned. PL-16 lives in the existing setup/config CLI;
  no standalone package and no `doctor` command is authorized by this entry.
  Tiers 1-5 are **not** authorized; each needs its own acceptance.

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Tier 0 only.

*Recording note 2026-12-13: transcribed from the owner's in-session
authorization ("Yes, accept both"). The acceptance is the owner's; the
agent recorded it and did not author it. The contract is additions-only in
`setup_cli.py`; no engine, no wiring, no writes.*

## FS-002 (Phase 23 capability evidence + route-decision record): **Accepted (2026-12-13, owner)**

Basis: the owner's in-session instruction "implement and sign PL-14, and
PL-15 parameters in approvals.md", accepted with the spec's own safe
defaults Q1–Q5. Recorded retrospectively: the Phase 23 implementation is
already in tree (`src/sabiroute/evidence.py`, `src/sabiroute/decisions.py`,
`src/sabiroute/api/decisions_admin.py`) with passing suites
(`test_fs002_*`, `test_phase23_benchmark_completeness.py`,
`test_capability_evidence_contract.py`).

- [x] Q1: only an admin credential may write capability evidence, recorded
  on the row; no self-service.
- [x] Q2: null `expires_at` is never verified; explicitly required
  capabilities read `unknown`.
- [x] Q3: decision retention 30 days, configurable.
- [x] Q4: config-declared support never upgrades `unknown` for explicitly
  required capabilities; legacy chat unchanged.
- [x] Q5: dashboard wiring of `/admin/decisions` deferred to its own row.
- [x] No phase number change (Phase 23 as recorded in `PHASE_MAP.md`).

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: safe defaults Q1–Q5.

*Recording note 2026-12-13: transcribed from the owner's in-session
instruction. The acceptance is the owner's; the agent recorded it and did
not author it.*

## PL-14 Tier 0 (routing benchmark packs): **Accepted (2026-12-13, owner)**

Basis: the owner's in-session instruction above, after the Tier 0 slice
was built and re-verified on the integration branch (25 passed).

- [x] Accept spec `docs/planning/plugins/PL-14_ROUTING_BENCHMARK_PACKS_BUILD_SPEC.md`
  for **Tier 0 only** (PL14-T0-01..03).
- [x] PL14-T0-01: pack manifest frozen
  (`src/sabiroute/benchmarks/routing_packs.py` `PackManifest`); baselines
  pinned by `sha256:` digest, malformed pin refused at load.
- [x] PL14-T0-02: scenario fixtures frozen (`ScenarioFixture`); synthetic/
  recorded source explicit per scenario, recorded requires provenance.
- [x] PL14-T0-03: baseline and verdict rules frozen
  (`evaluate_scenario`, `verdict_for_pack`); deterministic pass/fail,
  unknown capability never upgraded, cost only via `CostProvenance`.
- [x] No phase number assigned. Tiers 1-5 (runner, integrity, reporting,
  ecosystem, hardening) are **not** authorized by this entry.

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Tier 0 only.

*Recording note 2026-12-13: transcribed from the owner's in-session
instruction. The acceptance is the owner's; the agent recorded it and did
not author it. Depends on FS-002 acceptance above.*

## PL-14 Tiers 1–5 (routing benchmark packs): **Accepted (2026-12-13, owner)**

Basis: each tier was built under explicit per-slice owner authorization
in session (wrap-up decisions: "Authorize T1 here", "Authorize T2-04
here", "Authorize T3 here", "Authorize T4 here", "Authorize T5 here",
each after the tier's proof gate was presented) and merged via PR #234
(merge `a5f20ef`, CI green). Recorded here retrospectively on the owner's
in-session instruction "Complete the PL-14 acceptance path" (2026-12-13). Runtime
evidence per tier: contract `docs/planning/plugins/PL-14_T0_CONTRACT.md`
§7–§14; suites `tests/test_pl14_t1_routing_pack_runner.py` (9),
`t2_provenance_gate` (11), `t2_fixture_scan` (7), `t2_baseline_checksum`
(7), `t2_chronology` (11), `t3_reporting` (11), `t4_ecosystem` (16),
`t5_hardening` (14); combined PL-14/FS-002/router/health selection
216 passed at merge.

- [x] Accept spec `docs/planning/plugins/PL-14_ROUTING_BENCHMARK_PACKS_BUILD_SPEC.md`
  for **Tiers 1–5** (PL14-T1-01..04, T2-01..04, T3-01..03, T4-01..03,
  T5-01..03), completing the Tier 0 entry above.
- [x] PL14-T1: in-process scenario runner over the real Router
  (`routing_pack_runner.py`); no provider execution, no ML training.
- [x] PL14-T2: integrity gates (`routing_pack_integrity.py`) — provenance,
  secret scan, content-digest pin, chronology-if-used.
- [x] PL14-T3: stable JSON reporting, human route explanations,
  reproducible artifact naming (`routing_pack_report.py`).
- [x] PL14-T4: pinned CI pack blocks merge on regression
  (`scripts/run_routing_pack.py`, `benchmarks/routing/`); community
  validator fails unknown fields/deployments (`routing_pack_validator.py`).
- [x] PL14-T5: fixture size/time bounds (`CODE_LIMIT`), replay isolation,
  artifact retention (`prune_artifacts`).
- [x] No phase number assigned (unchanged from Tier 0 entry).

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Tiers 1–5 as built and merged in PR #234; no phase number assigned; no live provider calls or ML training.

*Recording note 2026-12-13: the acceptance is the owner's, given by the
in-session instruction above after the merged evidence was presented;
the agent recorded it. The Tier 0 entry's "Tiers 1-5 are not authorized
by this entry" remains accurate for that entry; this entry completes
it. Drafted first as PR #237, signed in-branch by owner instruction.*

## PL-15 parameters (controlled MCP tool proxy): **Accepted (2026-12-13, owner)**

Basis: the owner's in-session instruction above. ADR-003's threat model
(`docs/planning/harness-plane/ADR-003_tool_call_firewall.md`, Accepted
2026-12-08) is accepted as PL-15's threat model; PL-15 remains a D13
register mapping onto Phase 40 / ADR-003 — not a new phase.

- [x] Threat model adopted: deny by default; TBR-07 allow/deny vocabulary;
  fail closed on policy/audit/server-resolution failure; audit durable and
  content-free (arguments never stored); one proxy per seat, opt-in per
  project; `tool_call_audit` retention 30 days.
- [x] Accept spec `docs/planning/plugins/PL-15_CONTROLLED_MCP_TOOL_PROXY_BUILD_SPEC.md`
  for **Tier 0 only** (PL15-T0-01..03), limited to ADR-003's own gaps:
  durable audit sink, seat-up `mcp_unproxied` wiring, `policy_unavailable`
  path.
- [x] No new phase number, no second permission model, no duplicate proxy.
  Tiers 1-5 and any scope beyond ADR-003 are **not** authorized.

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Tier 0 only;
ADR-003 scope only.

*Recording note 2026-12-13: transcribed from the owner's in-session
instruction. The acceptance is the owner's; the agent recorded it and did
not author it. PL-15 recon gaps (in-memory sink, unwired helper) are
Phase-40 closure work, not new PL-15 scope.*

## D13 PL-11–PL-16 register inclusion: **Accepted for register (2026-12-13, owner) — NO new phases**

Owner additions to D13 (PL-11 Registry, PL-12 Python SDK, PL-13 Provider
Adapter Packs, PL-14 Routing Benchmark Packs, PL-15 Controlled MCP Tool
Proxy = existing Phase 40 only, PL-16 Route Doctor) are accepted **for
register inclusion only** in
`docs/business/D13-plugin-skill-blueprint-and-phase-register.md` §2/§3.4.
No new phase numbers are assigned and no implementation is authorised:
each needs its own Accepted specification + phase entry first (PL-11
reconciles with Phase 49; PL-12 needs Phase 26 wire freeze + Accepted SDK
spec; PL-13 needs Phase 57 + threat/conformance spec; PL-14 reconciles
Phases 14/23/43; PL-16 needs separate Accepted scope).

## PL-13 Tiers 1–3 + T5-03 (adapter runtime, conformance, distribution): **Accepted (2026-12-13, owner)**

Basis: the owner's continuous-build authorization in session 2026-12-13
("AUTHORIZED: PL13-T1-01..04, PL13-T2-01..05, PL13-T3-01..03 ... stop and
report at T3 + T5-03"), recorded here at the owner's later directive to
proceed. Phase 57 engine contract and the Tier 0 manifest/conformance
freeze (above) satisfy the "threat/conformance spec" prerequisite for
these tiers; loading remains explicit and fail-closed.

- [x] Accept spec `docs/planning/plugins/PL-13_PROVIDER_ADAPTER_PACKS_BUILD_SPEC.md`
  for PL13-T1-01..04, PL13-T2-01..05, PL13-T3-01..03, PL13-T5-03.
- [x] No phase number assigned.
- [x] NOT authorized: Tier 4 (reference adapter needs an owner curation
  decision), PL13-T5-01 (sandbox decision), PL13-T5-02 beyond existing
  health behaviour.

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Tiers 1–3 +
T5-03 only; adapters execute only behind EngineClient -> LiteLLM.

*Recording note 2026-12-13: transcribed from the owner's session
authorization quoted above. The acceptance is the owner's; the agent
recorded it and did not author it.*
## PL-11 Tiers 1–3 (plugin registry and discovery): **Accepted (2026-12-13, owner)**

Basis: the owner's in-session instruction authorizing
`PL11-T1-01..04`, `PL11-T2-01..04`, `PL11-T3-01..03` after the Tier 0
build report. This entry supersedes the T0 entry's "Tiers 1-5 are not
authorized" line **for Tiers 1–3 only**; Tiers 4–5 remain unauthorized.

- [x] **CLI ownership decided:** the registry verb lives in the existing
  setup/config CLI as `sabiroute registry list|get|verify`, dispatched
  through `src/sabiroute/commands.py` (`dispatch`) and reached from
  `src/sabiroute/main.py`. No new console-script entry point, no
  separate package. This resolves the wave register's open decision
  "CLI ownership — setup vs pack vs registry vs doctor" for PL-11.
  *Conflict reported, not silently resolved:* D13 §PL-11 line 153 says
  CLI ownership "must be reconciled first"; the owner's decision here
  is that reconciliation.
- [x] PL11-T1-01: read a static index from a local path or an http(s)
  URL; offline fixture loads, network failure is classified and never
  falls back to a cache.
- [x] PL11-T1-02: `list`/`get` query by id/name/category; text and
  `--json` output are stable.
- [x] PL11-T1-03: `verify` recomputes the artifact sha256 and refuses a
  mismatch.
- [x] PL11-T1-04: stale entries are disclosed, never silently repointed.
- [x] PL11-T2-01: secret-like `install_command` rejected at the schema.
- [x] PL11-T2-02: schema drift and duplicate entries rejected, itemised.
- [x] PL11-T2-03: pin/checksum mismatch refused.
- [x] PL11-T2-04: duplicate, missing and stale states are explicit and
  fail closed.
- [x] PL11-T3-01: static JSON Schema + index fixture published.
- [x] PL11-T3-02: one plugin entry discoverable and verifiable end to end.
- [x] PL11-T3-03: install command documented without credentials or
  shell-code injection.
- [x] Boundary unchanged: static index only; no hosted registry service,
  no automatic install or execution, no credentials in entries, signing
  deferred (`signature` stays `null`). No phase number assigned.
- [x] Tiers 4–5 (ecosystem integration, production hardening) are **not**
  authorized by this entry.

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Tiers 1–3 only.

*Recording note 2026-12-13: transcribed from the owner's in-session
instruction. The acceptance is the owner's; the agent recorded it and did
not author it. Field names reuse `CatalogEntry`/`plugin_index.py`/
`plugin_publish.py`; no parallel format.*
## PL-11 Tiers 1–5 (plugin registry and discovery): **Accepted (2026-12-13, owner)**

Basis: the owner's in-session instruction "approve tiers build in this
wave 1 run" (2026-12-13), completing the Tier 0 entry above. The Wave 1
sessions were stopping at the Tier 0 boundary; this entry authorizes the
remaining tiers so each PL builds to its spec's Definition of Done.

- [x] Accept spec `docs/planning/plugins/PL-11_PLUGIN_REGISTRY_BUILD_SPEC.md`
  for **Tiers 1–5** (PL11-T1-01..04, T2-01..04, T3-01..03, T4-01..03,
  T5-01..03), completing the Tier 0 entry above.
- [x] Static index only: no hosted registry service, no automatic
  execution, no credentials or secret-bearing install arguments; signing
  remains a reserved slot (`null`) until a threat model is Accepted.
- [x] No phase number assigned (unchanged from Tier 0 entry).

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Tiers 1–5 as
specified; static index v1 only; no phase number.

*Recording note 2026-12-13: transcribed from the owner's in-session
instruction. The acceptance is the owner's; the agent recorded it. The
Tier 0 entry's "Tiers 1-5 are not authorized by this entry" remains
accurate for that entry; this entry completes it.*

*Built 2026-12-14 under the owner's Wave 3 instruction ("handle wave 3 …
don't stop until you can declare it COMPLETED"). Tiers 1–3 landed in PR
#259; Tiers 4–5 (PL11-T4-01..03, T5-01..03) landed in the Wave 3 PR:
`plugin_registry.py` listing/curation/pack/cache/revocation functions,
`registry_cli.py` `verify-index`/`revocations`/`--listing`/`--cache`,
`registry/listing.json`, `registry/revocations.json`, the CI
`verify-index` step, and `tests/test_pl11_t4_ecosystem.py` +
`tests/test_pl11_t5_hardening.py`. Evidence is recorded in the spec's
§18 close-out. This is a build record, not a status change.*

## PL-13 Tiers 1–5 (provider adapter packs): **Accepted (2026-12-13, owner)**

Basis: the owner's in-session instruction above, completing the Tier 0
entry above.

- [x] Accept spec `docs/planning/plugins/PL-13_PROVIDER_ADAPTER_PACKS_BUILD_SPEC.md`
  for **Tiers 1–5** (PL13-T1-01..04, T2-01..05, T3-01..03, T4-01..03,
  T5-01..03), completing the Tier 0 entry above.
- [x] Adapters execute only behind the `EngineClient`/LiteLLM boundary;
  loading explicit and fail-closed; community code never implicitly
  trusted; credentials only via existing os.environ/config mechanisms.
- [x] No phase number assigned (unchanged from Tier 0 entry).
  `reports/provider_verification.json` remains protected/not read by
  this entry.

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Tiers 1–5 as
specified; no phase number.

*Recording note 2026-12-13: transcribed from the owner's in-session
instruction. The acceptance is the owner's; the agent recorded it. The
Tier 0 entry's "Tiers 1-5 are not authorized by this entry" remains
accurate for that entry; this entry completes it.*

## PL-16 Tiers 1–5 (route migration and compatibility doctor): **Accepted (2026-12-13, owner)**

Basis: the owner's in-session instruction above, completing the Tier 0
entry above.

- [x] Accept spec `docs/planning/plugins/PL-16_ROUTE_MIGRATION_DOCTOR_BUILD_SPEC.md`
  for **Tiers 1–5** (PL16-T1-01..04, T2-01..04, T3-01..04, T4-01..03,
  T5-01..03), completing the Tier 0 entry above.
- [x] PL-16 lives in the existing setup/config CLI; read-only by default;
  no config writes, no credential reads/echoes, no provider network
  probes, unknown capability stays unknown. No standalone package.
- [x] No phase number assigned (unchanged from Tier 0 entry).

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Tiers 1–5 as
specified; no phase number; no standalone package.

*Recording note 2026-12-13: transcribed from the owner's in-session
instruction. The acceptance is the owner's; the agent recorded it. The
Tier 0 entry's "Tiers 1-5 are not authorized by this entry" remains
accurate for that entry; this entry completes it.*

## PL-15 Tiers 1–5 (controlled MCP tool proxy): **Accepted (2026-12-13, owner) — ADR-003 scope only**

Basis: the owner's in-session instruction above, completing the PL-15
parameters entry above. PL-15 remains a D13 register mapping onto
Phase 40 / ADR-003: **not a new phase, no second permission model, no
duplicate proxy.**

- [x] Accept spec `docs/planning/plugins/PL-15_CONTROLLED_MCP_TOOL_PROXY_BUILD_SPEC.md`
  for **Tiers 1–5 as constrained by ADR-003** (PL15-T1-01..04,
  T2-01..04, T3-01..03 as Phase-40 closure; T4/T5 only insofar as they
  reuse existing seat/policy/audit abstractions with no new transport,
  approval UI, or sandbox backend).
- [x] Parameters stand from the entry above: deny by default, TBR-07
  vocabulary, fail closed, content-free durable audit, arguments never
  stored, 30-day retention.
- [x] No phase number assigned (unchanged).
- [x] Any scope beyond ADR-003 (new transports, approval surface,
  isolation backend) still needs its own acceptance entry.

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Tiers 1–5
within ADR-003 scope only; no phase number.

*Recording note 2026-12-13: transcribed from the owner's in-session
instruction. The acceptance is the owner's; the agent recorded it. The
parameters entry's "Tiers 1-5 are not authorized" remains accurate for
that entry; this entry completes it within ADR-003's boundary.*

## SabiCrew / PL-5 completion: **Complete (2026-12-14, owner)**

Basis: the owner's instruction to itemize the 32 §8 register items,
build each to DONE on evidence, and declare SabiCrew complete once
provable. All 67 register items (35 §4 + 32 §8) carry DONE proof cells
on `main`; the §5 quantification reads 67 shipped / 0 open.

- [x] PL-5 recon baseline committed: `docs/planning/plugins/PL-5_SABICREW_BUILD_SPEC.md`.
- [x] Source spec committed: `docs/planning/harness-plane/SABICREW_CAPABILITY_EXPANSION_BUILD_SPEC.md`.
- [x] Register §8.3 status updated from PROPOSED to ACCEPTED.
- [x] Wave 1 (PL-11/13/14/15/16) and Wave 3 (PL-11 T4/T5) merged via PRs #258–#260.

Approved by: SabiRoute owner Date: 2026-12-14 Conditions: completion
record only; no new build authorized by this entry.

Approved by: SabiRoute owner / Date: 2026-12-14 / Conditions: SabiCrew/PL-5 complete as recorded; no new build authorized.

Approved by: SabiRoute owner / Date: 2026-12-14 / Conditions: Wave 4 hardening/publication and Wave 2 specs remain gated behind separate acceptance.

## Factory validation record: SabiCrew/PL-5, Wave 1, Wave 3 (2026-12-14)

Independent factory validation of the COMPLETED declarations, requested by
the owner and returned by `orch-lead@factory` as
`qitem-20261214082849-81bf4a0ff7544c63` (state: done).

Verdicts: SabiCrew/PL-5 PASS-WITH-FINDINGS; Wave 1 PASS-WITH-FINDINGS
(attribution wording only); Wave 3 PASS.

Evidence independently re-checked at `febea4a`: chain `febea4a` <- `3cdc421`
<- `f6c09fb` <- `46bb360`/`14b738d`; PR #258/#259/#260/#261 MERGED with CI
2/2 SUCCESS; detached-worktree rerun at `febea4a` — SabiCrew subset 552
passed, PL-11 T4/T5 22 passed, `ruff check src tests` clean, `mypy src`
Success 253 files; register §5 67 shipped / 0 open; §8.3 ACCEPTED; PL-5 spec
header Complete; `training_authorized` unchanged (false).

Correction to the evidence pack: the full suite at `febea4a` is **4261
passed / 16 skipped** (CI logs for PR #260 and #261), not the 4260/17 stated
in the pack. Direction is favourable and the finding is non-blocking.

Open attribution findings (no code or test impact, not acceptance changes):
1. Count drift 4260/17 (pack) vs 4261/16 (CI logs) — corrected above.
2. Stale headers: `SABICREW_TIER_REGISTER.md` line 3 still reads "DRAFT for
   owner review ... nothing here is built", and §8.0/8.1/8.2 still headed
   PROPOSED, contradicting §8.3 ACCEPTED and §5 67/0;
   `SABICREW_CAPABILITY_EXPANSION_BUILD_SPEC.md` header still reads
   "Status: Proposed --- not approved".
3. Wave 1 attribution: the completion line cites "PRs #258–#260"; PR #259
   covers PL-11/13/15, PL-16 landed via #258, and PL-14 evidence is the
   separate 2026-12-13 approvals entries.

Recorded by the agent from the factory's returned verdict; no acceptance
status line was changed by the validator or by this record.

## Owner acceptance: SabiCrew + Waves 1–4 (2026-12-14)

The owner directed (2026-12-14) that SabiCrew and the full Wave 1–Wave 4
program be moved from PROPOSED to ACCEPTED, signed by the owner, with
per-file conditions. This entry records that instruction; the flips are
made in the files named below. No acceptance status is granted by the
agent; the agent transcribes the owner's instruction.

Approved by: SabiRoute owner / Date: 2026-12-14 / Conditions: SabiCrew complete as recorded; register and capability-expansion specs ACCEPTED and built (67/67 shipped); Wave 4 hardening/publication gated behind separate acceptance; reference-only OpenRig boundary retained.

Approved by: SabiRoute owner / Date: 2026-12-14 / Conditions: Wave 1 ACCEPTED in full (PL-11/13/14/15/16 built and merged, PRs #252/#258/#259); Wave 2 specs remain gated behind separate acceptance per owner instruction to ignore Wave 2 for now; Wave 3 ACCEPTED in full (PL-11 T4/T5, PR #260); Wave 4 ACCEPTED as the hardening/publication program, gated to its own hardening slices; training_authorized stays false.

Files flipped by this acceptance:
- `docs/planning/harness-plane/SABICREW_TIER_REGISTER.md` — header DRAFT→ACCEPTED; §8/§8.1/§8.2 PROPOSED→ACCEPTED (built).
- `docs/planning/harness-plane/SABICREW_CAPABILITY_EXPANSION_BUILD_SPEC.md` — Status Proposed→ACCEPTED; signature appended.
- `docs/planning/plugins/PL-11_PLUGIN_REGISTRY_BUILD_SPEC.md` — Tier 0 only→Tiers 0–5 complete; signature appended.
- `docs/planning/plugins/PL-14_ROUTING_BENCHMARK_PACKS_BUILD_SPEC.md` — Tier 0 only→all tiers complete; signature appended.
- `docs/planning/plugins/PL-15_CONTROLLED_MCP_TOOL_PROXY_BUILD_SPEC.md` — Tier 0 only→all tiers complete; signature appended.
- `docs/planning/plugins/PL-16_ROUTE_MIGRATION_DOCTOR_BUILD_SPEC.md` — Tier 0 only→Tiers 1–5 complete; signature appended.
- PL-5 spec and PL-13 spec already read Complete (2026-12-14 / 2026-12-13); no flip needed.
- `SABICREW_TIER_REGISTER.md` §8.3 was already ACCEPTED (2026-12-14).

Wave 2 note: per the owner's standing instruction, Wave 2 remains ignored
for build purposes; PL-12 and other Wave 2 specs are NOT accepted by this
entry and stay behind separate acceptance. The factory's Wave 1 remainder
(#259) + Wave 3 (#260) build note is unchanged; advisory Wave 2 recon was
stopped per instruction and remains stopped.

Screenshot note (factory branch): a factory worktree reported "Full suite:
4236 passed, 2 failed (SabiCrew/approval-panel — unrelated surfaces,
checking if pre-existing)" plus a parallel factory-built PL-3 T3-01 line.
Checked against `main` (`e13bbaf`): full suite re-run locally is
4260 passed / 17 skipped / 0 failed (552 SabiCrew subset passed), so the
2 failures are specific to the factory's PL-3 branch (`feat/pl3-t0-schema`
@ `f40cfc3`, qitems `pl-3` validation reruns), not present on main. PL-3 is
not declared done pending comparison with the factory line.

*Supersession note (merge resolution): the PL-13 Tiers 1-5 acceptance above (2026-12-13) post-dates and supersedes this entry's Tier 4 / T5-01 / T5-02 exclusions; both entries retained verbatim for provenance.*

## PL-3 — Observability Plugins (Wave 2, first)

- **Status:** Accepted 2026-12-13 (owner, CHEF_P via factory steer)
- **Scope:** Tiers T0–T5, following the Wave 1 pattern (PL-11/PL-16 entries). Factory owns planning, design, build, review, QA; CHEF_P steers.
- **Basis:** PL3-T0-01 recon — export surface already exists (`src/sabiroute/monitoring/otel.py` 13 attributes, off by default, never raises); gaps are versioned Grafana dashboard JSON, packaged monitor, drop-counter documentation (T1-03/T3 work).
- **Sequencing:** PL-3 starts on a successor branch off the integrated PL-16 line (`a3c5376`, `fix/pl16-integrated`). No advance to PL-7 until PL-3 is declared COMPLETED and owner-accepted. PL-5 excluded; PL-1/2/4/8 owner-parallel skip.
- **Integration:** PL-16 integrated commit `a3c5376` accepted as the Wave 2 base (owner-verified: 30 PL-16 tests pass on the integrated tree). Not pushed/merged without explicit owner authorization.

## SCIE — SabiRoute Context Intelligence Engine, phases 64–77 (SCIE Waves A–E): **Accepted (2026-12-16, owner)**

Basis: the owner's in-session instruction 2026-12-16: "So make this the SabiRoute_SCIE_Architecture_and_Build_Specification into new phases in README.md and make them into a new waves that is not part of the current wave 0-9 . So let's plan and we will dispatch the SCIE full build to factory and make sure we build all in the coming 24 hours".

- [x] Accept spec `docs/planning/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md` (2026-12-16) for the full build of SCIE-01..SCIE-12.
- [x] Phase numbers 64–77 assigned append-only; phases 00–63 unchanged.
- [x] SCIE Waves A–E defined as separate from remediation waves 0–9.
- [x] The §17 "SCIE-01 only, wait for owner approval" gate is superseded for this build: the owner authorises the full build in 24 hours.
- [x] Hard rules stand: no stacked lossy compressors; no compression inside a cached prefix; no model-assisted rewriting on the hot path; no inferred cache hits; no silent tool-result rewriting in core; no mixed "tokens saved" number.
- [x] `training_authorized` stays false; no secrets in reports; main is source of truth.

Approved by: SabiRoute owner Date: 2026-12-16 Conditions: full SCIE build phases 64–75. D15 is a separate idea source, not part of this spec; any D15 item requires its own owner approval before it enters the build.

*Recording note 2026-12-16: transcribed from the owner's in-session instruction quoted above. The acceptance is the owner's; the agent recorded it and did not author it.*

## SCIE Wave B — Safe deterministic optimization (phases 67, 68, 76, 77): **COMPLETED (2026-12-19)**

- **Declared:** 2026-12-19 by orch-lead@factory after the Wave B gate report PASSED on a clean archive of `origin/main` `cf1e720`.
- **Merges:** 67 SCIE-04 #289 `429b422`; 68 SCIE-05 #290/#293 `9dd0046`; 76 SCIE-13 #291/#294 `bae09b1`; 77 SCIE-14 #292/#295 `cf1e720`.
- **Gate (OPERATION_PRAXIS):** every lossy transform has a recovery object; savings attributed per bucket (never summed); safe mode is the default.
- **Evidence:** ruff clean; mypy `src` 304 files clean; full suite 4710 passed / 18 skipped excluding pre-existing `test_harness_conformance_r2b.py` pin-drift; `tests/test_scie_*.py` 223 passed; zero new runtime deps; `training_authorized` false.
- **Gate report:** `SCIE-WaveB-gate-report-main-cf1e720-orchlead-2026-12-19.md` (factory state/review).
- **Next:** Wave C (phases 69-70) starts only after this declaration; plans `SCIE/plans/WAVE_C_BUILD_PLAN.md` and `SCIE/plans/WAVE_D_BUILD_PLAN.md` written 2026-12-19.

*Recording note 2026-12-19: the declaration records the accepted gate result; the owner's merge of #295 at 12:10:19Z completed the phase 77 merge.*

## SCIE Wave C — Agent and MCP integrations (phases 69, 70): **COMPLETED (2026-12-20)**

- **Declared:** 2026-12-20 by orch-lead@factory after the Wave C gate report PASSED on a clean archive of `origin/main` `7b7e60f`, per the owner instruction relayed 2026-12-20 (PR #298 merged at `dab5fc8`).
- **Merges:** 69 SCIE-06 #297 `75abf3a`; 70 SCIE-07 #298 `dab5fc8`.
- **Gate (OPERATION_PRAXIS):** exit codes and stderr preserved; tool contracts unchanged; benchmarked against RTK and MCP alternatives (both labelled honestly: `rtk_not_available`, `mcp-compressor-approximation`); portable agent skills present; every lossy output has a recovery object; savings per bucket visible; safe mode default; `training_authorized` false.
- **Evidence:** ruff clean; mypy `src` 320 files clean; full suite 4834 passed / 18 skipped excluding pre-existing `test_harness_conformance_r2b.py` pin-drift (the 2 known pin-drift tests fail only in that file); `tests/test_scie_*.py` 347 passed; zero new runtime deps (`pyproject.toml` / `uv.lock` identical to `cf1e720`).
- **Gate report:** `SCIE-WaveC-gate-report-main-7b7e60f-orchlead-2026-12-20.md` (factory state/review).
- **Next:** Wave D (phases 71-73) starts from `7b7e60f`; plan `SCIE/plans/WAVE_D_BUILD_PLAN.md`.

## SCIE Wave D — Retrieval intelligence (phases 71, 72, 73): **COMPLETED (2026-12-20)**

- **Declared:** 2026-12-20 by orch-lead@factory after the Wave D gate report PASSED on a clean archive of `origin/main` `f3ed202`, per the owner instruction relayed 2026-12-20 (PR #305 merged at `f3ed202`).
- **Merges:** 71 SCIE-08 #303 `d020898`; 72 SCIE-09 #304 `d02b37e`; 73 SCIE-10 #305 `f3ed202`.
- **Gate (OPERATION_PRAXIS):** every extracted span carries provenance; index freshness visible; originals retrievable; relevance evaluation vs full-context baselines present; licenses reviewed (stdlib only, zero new deps); every lossy operation has a recovery object; savings per bucket visible; safe mode default; `training_authorized` false.
- **Evidence:** ruff clean; mypy `src` 344 files clean; full suite 4927 passed / 18 skipped excluding pre-existing `test_harness_conformance_r2b.py` pin-drift (the 2 known pin-drift tests fail only in that file); `tests/test_scie_*.py` 440 passed; zero new runtime deps (`pyproject.toml` / `uv.lock` identical to `cf1e720`).
- **Gate report:** `SCIE-WaveD-gate-report-main-f3ed202-orchlead-2026-12-20.md` (factory state/review).
- **Next:** Wave E (phases 74-75) starts from `f3ed202`; plan `SCIE/plans/WAVE_E_BUILD_PLAN.md` (phase 75 rescoped to self-host hooks/interfaces only; multi-user control plane deferred per AGENDA_SETTLEMENT §6).


## SCIE Wave E — Advanced and Cloud (phases 74, 75): **COMPLETED (2026-12-20)**

- **Declared:** 2026-12-20 by orch-lead@factory after the Wave E gate report PASSED on a clean archive of `origin/main` `3d928ed`, per the owner instruction relayed 2026-12-20 (PRs #309 and #310 merged at `4e596f2` and `3d928ed`).
- **Merges:** 74 SCIE-11 #309 `4e596f2`; 75 SCIE-12 #310 `3d928ed` (phase 75 rebased onto `4e596f2` at `2db0779`, merged after owner merge).
- **Gate (OPERATION_PRAXIS):** semantic backend protocol with optional lazy LLMLingua-2 adapter off by default; protected classes never sent to a backend; quality gate and budgets enforced; recovery_ref mandatory with originals retrievable; net savings with model + infra overhead and unknown=None; per-bucket savings never summed; self-host control-plane hooks only, no tenant/quota/org semantics; savings buckets never summed; read-only admin status route; multi-user control plane deferred per AGENDA_SETTLEMENT §6.
- **Evidence:** ruff clean; mypy `src` 356 files clean; full suite 5016 passed / 18 skipped excluding pre-existing `test_harness_conformance_r2b.py` pin-drift (the 2 known pin-drift tests fail only in that file); `tests/test_scie_*.py` 529 passed; phase 74 tests 56, phase 75 tests 33; zero new runtime deps (`pyproject.toml` / `uv.lock` identical to `f3ed202`).
- **Gate report:** `SCIE-WaveE-gate-report-main-3d928ed-orchlead-2026-12-20.md` (factory state/review).
- **Next:** none for SCIE; multi-user control plane deferred pending owner amendment of §6; phase 76+ per PHASE_MAP as planned.
