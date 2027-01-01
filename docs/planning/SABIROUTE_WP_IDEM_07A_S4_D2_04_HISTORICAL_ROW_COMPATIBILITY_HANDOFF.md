# S4R-08 / S4-D2-04 — Historical-Row Compatibility Analysis (READ-ONLY, evidence only)

Date: 2026-12-31. Branch `main`, HEAD `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` — verified unchanged before and after this analysis; worktree dirty (pre-existing); no Git mutation of any kind.

Supersedes nothing; linked from nothing yet; sits with the other `docs/planning/` handoffs. Written under the verbatim owner instruction: "SabiRoute — S4R-08 / S4-D2-04 Historical-Row Compatibility Analysis (READ-ONLY, NO CODE) … Deliverable: standalone Markdown gap report … narrow additive register note only if a gap is confirmed."

All labels below are STATIC-ANALYSIS FINDING (read from source; no runtime execution, no real queue queried or mutated, per scope).

## 1. Git state

| | Initial | Final |
|---|---|---|
| Branch | main | main |
| HEAD | c961d9a3a70d5ab82a1c78ced8ed586f010cda33 | c961d9a3a70d5ab82a1c78ced8ed586f010cda33 |
| Worktree | dirty (pre-existing) | dirty (pre-existing + this file + additive register notes) |
| Git mutations | none | none |

## 2. Baseline — legacy shapes and rules referenced in registers/handoffs

From `SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` §11.3–11.5 and §5.x, and `SABIROUTE_MASTER_SECURITY_REGISTER.md` §5.1:

Legacy shapes named by the registers:
1. **Legacy NULL rows** — rows predating the `execution_scope` column; both `execution_scope` and `admission_origin` are NULL (§11.3).
2. **Historical admin-like rows persisted as ordinary** — admin jobs admitted before WP-IDEM-07A-S1 that carry ordinary scope/origin, "indistinguishable from ordinary completion rows" (§11.4 residual; Security Register S4-D2-04).
3. **Ambiguous / unclassified rows** — anything whose scope/origin pair cannot be trusted (§11.5 decision 2).

Governing rules (owner policy §11.5, decisions 1–10): historical ordinary/admin-like rows without trustworthy provenance are **quarantined indefinitely, never replayed**; ambiguous jobs quarantined indefinitely pending review; replay only via owner-approved reconciliation tied to the **exact queue ID**; **no automatic backfill or provenance inference**; preserve immutable snapshot and quarantine reason until a signed retention/disposal policy exists.

## 3. Catalogue — current containment/replay logic vs legacy shapes

All line ranges from the working tree at HEAD `c961d9a3` (files carry pre-existing uncommitted changes; ranges verified against the tree as it stands).

| Symbol | Location | Behavior toward legacy shapes |
|---|---|---|
| `_origin_pair_valid` | `src/sabiroute/queue/eligibility.py:26-33` | Exact-pair match only: `ordinary`↔`ordinary_completion_v1`, `admin_unkeyed`↔`admin_job_v1`, `durable`↔`durable_idempotency_v1`. Anything else — including `(NULL, NULL)`, `(ordinary, NULL)`, mismatched pairs — returns `False`. |
| `is_origin_provenance_eligible` | `eligibility.py:36-44` | Fail-closed on any invalid pair; also `False` for `state == "replaying"`. |
| `is_replay_eligible` | `eligibility.py:47-85` | Requires `pending` + provenance-eligible + `execution_scope == "ordinary"` + parseable non-expired `expires_at`; optional `provenance_verifier` must return `status == "verified"` when supplied. |
| `_row` column fallbacks | `src/sabiroute/queue/store.py:186-194` | Missing `execution_scope`/`admission_origin` columns (pre-ALTER databases) load as `None`, feeding the fail-closed pair check above. |
| Column backfill | `store.py:247-255` | `ALTER TABLE … ADD COLUMN … TEXT` with **no DEFAULT** — legacy rows keep NULL values; no inference, no backfill. |
| `QueueStore._enqueue` validation | `store.py:297-316, 327-366` | New admissions: durable path rejects `ordinary`/`admin_unkeyed` scopes (`trusted_admission_required`, `store.py:307-308`); scope/origin must match exactly (`invalid_admission_origin`). `enqueue_admin_job` raises `admin_replay_not_supported` unconditionally (`store.py:470-484`). |
| `purge` | `store.py:488-510` | Skips rows that are not provenance-eligible and admin-scope rows: legacy NULL rows are **never expired, never deleted** — they persist indefinitely. |
| `drain_one` expiry branch | `store.py:704-716` | Expired legacy row: only marked `expired` if provenance-eligible; otherwise **stays `pending`** — never marked FAILED (the §11.3 residual "legacy NULL rows could be marked FAILED" is closed in code). |
| `drain_one` claim gate | `store.py:716-727` | `is_replay_eligible` gate before any `REPLAYING` transition; legacy rows never claimed. |
| `drain` blocked classification | `store.py:815-830, 862, 881` | Legacy rows land in `blocked` (live) or `expired_blocked` (expired); reported in the drain result, never replayed, never state-changed. |
| `pause`/`resume` | `store.py:621-665` | Admin-scope refused outright; `resume` additionally refuses non-provenance-eligible rows (`ambiguous_or_unverified_origin`) and re-checks scope/origin atomically (`origin_changed_during_resume`). |
| `scheduler.run_pending` | `src/sabiroute/queue/scheduler.py:104-108` | Refuses any non-provenance-eligible pending row into `report.refused`; legacy rows never reach the executor. (`_run_one`'s direct-executor branch, `scheduler.py:86-93`, is unreachable for legacy rows because of this filter.) |
| `_replay_entry` scope gate | `src/sabiroute/commands.py:544-547` | Direct replay: `execution_scope` outside `(ordinary, admin_unkeyed)` returns `False`; `admin_unkeyed` returns `False`; ordinary path re-verifies against a fresh store read plus optional verifier (`commands.py:549-575`) and requires durable PostgreSQL authority (`commands.py:590-593`). |
| `provenance.verify` hooks | `src/sabiroute/provenance.py:203-205, 352-364` | `OfflineAdmissionVerifier` is an offline fake; see Gap 1 below. |

**Verdict (STATIC-ANALYSIS FINDING):** all three legacy shapes are **rejected, not quarantined-with-reason and not misclassified** by the current logic — they are excluded from every replay, expiry, deletion, resume and scheduler path by fail-closed pair checks. No path marks a legacy row FAILED or replays it.

## 4. Confirmed gaps

**Gap 1 — provenance verifier is optional and unwired in production paths.** `provenance_verifier` is a keyword parameter (`eligibility.py:52`, `commands.py:513`) that callers may omit; grep found no production call site in `src/sabiroute/` that supplies one (only tests/embedders per the comment at `commands.py:541-542`). Consequence: the *only* enforcement over a row that already carries a syntactically valid `(ordinary, ordinary_completion_v1)` pair is the string check itself, which is client-mutable in SQLite — the known S4R-01/S4-D2-04 containment limitation. Legacy NULL rows are safe regardless, but the "historical admin-like rows persisted as ordinary" shape (§11.4) is only distinguishable once a real verifier is wired.

**Gap 2 — no persisted quarantine state or quarantine reason.** There is no `quarantine` state constant (`store.py:33-39`: pending/replaying/delivered/failed/expired/paused/cancelled) and no quarantine-reason or snapshot column in the schema (`store.py:60-80`). "Quarantined indefinitely" is implemented as *implicitly blocked*: legacy rows remain `pending` forever and appear in the drain `blocked` list per run. Owner decision §11.5 item 6 ("preserve immutable snapshot and quarantine reason") has no schema backing; adding one is a schema change and therefore an owner decision, not implemented here.

**Gap 3 — indefinitely blocked legacy rows accumulate.** Because `purge` and the expiry branch skip non-eligible rows (`store.py:492-494, 503-505, 716`), legacy rows — including expired ones — are never removed. Consistent with "quarantine indefinitely," but with no retention/disposal path yet (a signed retention/disposal policy is prerequisite per §11.5 item 6).

## 5. Owner decisions needed (NOT implemented — out of scope here)

1. Whether/how historical rows are reconciled — per §11.5 items 1–3, this is owner reconciliation tied to the exact queue ID; no automatic backfill or provenance inference is or may be implemented without a fresh owner decision.
2. Wiring a production `ProvenanceVerifier` (Gap 1) — requires real signing/evidence infrastructure (Phase 1+ per the Phase 0 acceptance note; separate owner authorization).
3. A persisted quarantine state/reason and snapshot (Gap 2) — schema change, owner authorization required.
4. Retention/disposal policy for indefinitely blocked rows (Gap 3) — §11.5 item 6 prerequisite.

## 6. Files read (all read-only)

- `src/sabiroute/queue/eligibility.py` (full)
- `src/sabiroute/queue/store.py` (schema, `_row`, `_enqueue`, enqueue paths, `purge`, `pause`/`resume`, `drain_one`, `drain`)
- `src/sabiroute/queue/scheduler.py` (`_run_one`, `run_pending`)
- `src/sabiroute/queue/jobs.py` (admin admission rejection, grep-verified)
- `src/sabiroute/commands.py` (`_replay_entry`)
- `src/sabiroute/provenance.py` (verifier protocol/fakes, grep-verified)
- `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` (§11.3–11.5, S4-D2 rows, 2026-12-31 entries)
- `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md` (§5.1, S4-D2-04/S4R-01 rows)
- `tests/test_s4_d2_admin_replay_containment.py`, `tests/test_fs013_offline_queue.py`, `tests/test_s4_d2_phase0_provenance.py` (grep for legacy fixtures only; not executed)

## 7. Files changed by this analysis

- This report (created).
- One narrow additive dated note appended to each register (see §8); no prior text altered, no IDs redefined, no statuses closed.

## 8. Register note

Gap 1 and Gap 2 are confirmed by static analysis; a narrow additive note was appended to both registers recording the three gaps and the owner decisions needed. All finding statuses (S4-D2-04, S4R-01, IDEM-07AR-01, S4-D2-05, S4R-08) are unchanged and open.

## 9. Residual risks

- Static analysis only: no runtime execution against real or synthetic historical queues was performed (prohibited by scope); the "rejected, never replayed" verdict holds for the code paths read, not for paths a future change might add.
- Line ranges refer to the dirty working tree, not the committed HEAD blob; a future commit of the pre-existing changes could shift them.
- Gap 1 means the containment of *forged valid-looking* ordinary pairs rests entirely on unwired verifier infrastructure — the historical admin-rows-persisted-as-ordinary shape remains indistinguishable until then.
- This report does not prove behavior on any real historical database; "real historical database compatibility" stays unproven in both registers.

Next step: none authorized beyond this analysis. Gaps 1–4 are owner decisions.