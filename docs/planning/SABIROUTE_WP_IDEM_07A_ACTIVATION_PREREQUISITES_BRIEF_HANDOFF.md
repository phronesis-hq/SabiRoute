# SabiRoute — Activation-Prerequisites Owner-Decision Brief: File-by-File Handoff

**Task:** S4-D2-04 / S4R-01 Activation Prerequisites — Consolidated Owner-Decision
Brief (READ-ONLY DESIGN, NO CODE). Date 2026-12-31.
**Constraint honoured:** documentation only — one new brief Markdown file plus this
handoff; no source/test/config/schema/dependency/secret changes; no live or production
calls; no activation; no SabiCrew access; no Git mutation of any kind.

## 1. Git state

| | Initial | Final |
|---|---|---|
| Branch | `main` | `main` (unchanged) |
| HEAD | `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` | same (unchanged) |
| `git status --porcelain` | 352 lines (deliberately dirty) | 354 (+2: the new brief and this handoff, both untracked) |
| `git diff --check` | clean | clean (exit 0) |

All pre-existing tracked/untracked changes preserved. No staging, commit, branch,
stash, checkout or clean operations.

## 2. Files read (evidence base)

| File | Symbols / sections used |
|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_07A_PROVENANCE_ACTIVATION_READINESS_ASSESSMENT.md` (156 lines) | §2 restart-loss table (l.55-73), §3 prerequisite table P1–P6 (l.75-84), §4 fallthrough audit (l.86-110), §5 minimum set + residual risks (l.112-128) |
| `docs/planning/SABIROUTE_WP_IDEM_07A_PHASE2_OFFLINE_SIGNER_CALL_SITE_WIRING_HANDOFF.md` | §3 changed files, §4 fail-closed matrix, §6 residual risks (in-process registry) |
| `docs/planning/SABIROUTE_WP_IDEM_07A_PHASE2_GAP_CLOSURE_HANDOFF.md` | P5 closure + owner acceptance record (2026-12-31) |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4_D2_04_LONG_TERM_ADMISSION_PROVENANCE_AND_EVIDENCE_CUSTODY_OWNER_DECISION_BRIEF.md` (1037 lines) | §5 evidence-store options 1–3 (l.431-583), §6 standing-decisions reconciliation (l.584-627), §7 recommendations (l.629-671), §8 decisions A–G questions/options (l.673-802), §8A Owner Decision Record A–G (l.804-875), §8B Phase 0 acceptance (l.877-898) |
| `docs/planning/SABIROUTE_WP_IDEM_07A_QUARANTINE_PERSISTENCE_AND_RETENTION_DESIGN_PROPOSAL.md` (68 lines) | §1 problem/Gaps 2–3, §2.1-2.4 state/reason/snapshot/retention, §3 proposed schema (NOT applied), §4 OD-1–OD-4 (l.58-65) |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4_D2_04_LONG_TERM_ADMISSION_PROVENANCE_IMPLEMENTATION_PLAN.md` (373 lines, outline + schema mentions) | §2.2 record schema binding, §5 dependency/schema/migration requirements (l.178+), §6 Phase 2 "Real HSM/KMS/WORM" (l.268+), §9 pending authorizations |
| `src/sabiroute/provenance.py` | `AdmissionRecord` fields l.51-68, `canonical_json`/`canonical_record_digest` l.135-142, `SignedAdmissionRecord` (record/signature/signer_key_id/protocol_version/canonical_record_digest) l.146-163, `InMemorySigner` key_id default l.217-237 |
| `src/sabiroute/queue/provenance_wiring.py` | in-process components and `_registry` (referenced via assessment §2; not re-read this pass) |
| Both registers (`SabiRoute OSS v1 — Evidence-First Release Inventory Audit/`) | Phase 2 / readiness / gap-closure / acceptance note locations; OPEN statuses of S4-D2-04, S4R-01, IDEM-07AR-01, S4R-08, S4-D2-05 |

## 3. Files created

| File | Content |
|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_07A_PROVENANCE_ACTIVATION_PREREQUISITES_OWNER_DECISION_BRIEF.md` (new) | The deliverable: four prerequisite decision clusters (P1 durable storage, P2 key custody, P3 startup installation owner/restart strategy, P4/P6 retention/disposal OD-1–OD-4), each with the concrete question, 2–3 options with tradeoffs (protected/not protected, availability/cost/operator burden, interaction with decisions A–G), a recommendation, the schema/migration or infrastructure change flagged PROPOSED — NOT APPLIED, and the failure behaviour if not decided; ordered minimum approval set (P1→P2→P3; P5 closed/accepted; P4/P6 before long-running operation); what can safely wait; explicit design-proposal-only / activation-unauthorized status statement. |
| `docs/planning/SABIROUTE_WP_IDEM_07A_ACTIVATION_PREREQUISITES_BRIEF_HANDOFF.md` (this file) | Standalone handoff report: Git state, files read/created, symbols/line ranges, pending owner decisions, residual risks. |

No other file was created, modified or deleted.

## 4. Commands and exit codes

| Command | Exit |
|---|---|
| `git rev-parse HEAD` (initial and final) | 0 — `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` both times |
| `git status --porcelain \| wc -l` | 0 — 352 initial, 354 final (+2 untracked docs) |
| `git diff --check` | 0 — clean |
| `ls docs/planning/`, `grep`/`wc -l` over source docs | 0 |

No tests, no linters, no services, no database, no network calls — documentation only.

## 5. Pending owner decisions (unchanged by this pass; all OPEN)

1. **P1** — durable signed-record/evidence/WORM storage: concrete shape within recorded
   decisions A/D (recommendation: external log + WORM canonical, local references only;
   schema PROPOSED, not applied).
2. **P2** — concrete key-custody model within recorded decision B (KMS vs HSM vs
   external signing service) + rotation/revocation/recovery mechanics + provisioning.
3. **P3** — startup installation owner, enable/disable mechanism, restart strategy
   (recommendation: dormancy until P1+P2; explicit installer behind an owner-authorized
   flag after; auto-install rejected).
4. **P4/P6** — OD-1, OD-2, OD-3, OD-4, plus the four items the brief lists as still
   undecided (authorization-record location, legal-hold interaction, extension to newly
   blocked rows, disposal-proof format).
5. Standing: activation itself remains unauthorized; S4-D2-04, S4R-01, IDEM-07AR-01,
   S4R-08, S4-D2-05 remain OPEN; no IDs redefined, no findings closed.

## 6. Residual risks

- The brief is a design proposal; none of its options, schemas or recommendations is
  implemented, applied, provisioned or accepted. Acting on any of them without a fresh
  owner authorization would violate the standing constraints.
- Option tables compress tradeoffs from the source decision brief; the source documents
  remain authoritative where they are more detailed.
- The prerequisite numbering in this brief follows the owner's acceptance-message
  mapping (P1/P2/P3/P4-P6); the readiness assessment used a slightly different P1–P6
  split. The brief states the mapping explicitly to avoid ID confusion.
- No register note was appended this pass (the task authorised the brief + handoff
  only); a future register note may reference this brief when the owner rules on any
  cluster.

**Update (2026-12-31, decision pass):** the owner ruled on all four clusters
(P1 Option 2; P2 Option 1; P3 Option 1 end state, dormancy until then, Option 3
rejected; OD-1–OD-4 all Option 1) and confirmed the four "remains undecided" items
as unresolved owner questions. The brief now carries DECIDED markings per cluster,
and one additive dated decision note was appended to each register
(`SABIROUTE_MASTER_SECURITY_REGISTER.md`, `SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`).
This is a decision record only: activation, schema/migration, infrastructure
provisioning and implementation remain separately unauthorized; §5 item 5's
standing constraints are unchanged; all findings remain OPEN.