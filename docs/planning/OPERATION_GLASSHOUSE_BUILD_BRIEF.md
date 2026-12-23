# Operation Glasshouse — design & build brief (DRAFT)

**Operation:** Operation Glasshouse — SABIROUTE Multi-Provider Aggregation, Cloud Account Plane & Commercial Architecture
**Status:** DRAFT (2026-12-21) — design/build index for dev.design → builder handoff. It is **not** an accepted scope spec: every slice below still needs its own accepted scope spec in `docs/planning/APPROVALS.md` before code (D13 rule, AR-OD-A9).
**Basis:** `artifacts/multi-source-audit-2026-12-21/01–13` (13 §2 authoritative; errata pointers on 10/11), `docs/research/dashboard-synthesis-2026-12-21/` (docs 04–10, `CONSOLIDATED_OWNER_DECISION_REGISTER.md` §0 — 48/48 answered), `docs/planning/C0_SOURCE_TYPING_SCOPE_SPEC.md`, `docs/planning/S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md`.
**Existing code:** C0 committed `e3c0730` on branch `feat/operation-compass-c0-source-typing` (branched from `main` @ `d69e799`; **branch name says Compass — scope is Glasshouse**; not merged, not pushed). S0 spec is a DRAFT, not accepted.

## 1. Tech stack (fixed)

| Layer | What | Where |
|---|---|---|
| Runtime | Python ≥3.11 <3.14, FastAPI, Pydantic v2 | `pyproject.toml` |
| Persistence | SQLAlchemy 2.x Core, SQLite (tests) + PostgreSQL; migrations in `SCHEMA_MIGRATIONS` | `src/sabiroute/security/store.py` (ends `0009`; S0 adds `0010`, `0011`) |
| Model execution | LiteLLM proxy, config-driven deployments; SabiRoute decides, LiteLLM executes | `config/config.yaml`, `src/sabiroute/providers/`, `routing/`, `gateway.py` |
| Engine modules | accounts, wallets, checkout, credits, margins, keys | `src/sabiroute/cloud/`, `billing/`, `credits.py`, `margins.py`, `security/keys.py` |
| Console | vanilla JS SPA, no build step | `web/dashboard/` |
| Tests | pytest, `ruff`, `mypy src`; Postgres dialect-guarded migration tests | `tests/` |

## 2. Global invariants (every slice)

- **D02:** $5 plan, USD list price, Paystack, never-expiring top-ups, no percentage fee.
- `CreditLedger` is canonical (AR-OD-A1). Money in integer micro-USD; no floats across module boundaries. `ROUND_HALF_UP` everywhere; negative cost refused before conversion (AR-OD-A2 / CR-OD-W2).
- Flags default false: `cloud_account.enabled`, `billing.enabled` (`BillingSettings.enabled`), `console.writes_enabled`. Every cloud route returns 403 when its flag is off.
- **TBR-14:** only the six key-lifecycle console write routes; no new write route. Per-key `allowed_providers` (CR-OD-W7) rides on the existing issue/rotate routes only.
- **Order:** Phase 20 → 58 → 59. Phase 20 = local/self-hosted only, public exposure declined (AR-OD-A4). Phases 58/59 are implemented, not production (AR-OD-A6). Ledger work lands at/after S3/WP-04; legal text before any live money.
- No provider SDK calls added; additive migrations only (no column altered/dropped); no new phase number; `main` is the only base (OD-G2); implementer does not edit `PHASE_MAP.md`, `APPROVALS.md` or accepted docs; no merge/rebase/push without owner instruction.

## 3. Runs

Order accepted in AR-OD-A8: **C0 → S0 → S1 → S2 → S3 → (S4a/S4b) → S5/S6/S8/S10 → rest**.

| Run | Slice | Scope | Priority | Phase owner | Status / gate |
|---|---|---|---|---|---|
| WP-00 | — | Governance preconditions (strategy docs, branch, Phase 20/61, Phase 15 entry) | Gate | — | Owner acts — G1/G2, A4, A6, TBR-19 all answered |
| C0 | 0 | Source typing: `DeploymentConfig.source_type` + `aggregator`, `credential_owner`, `price_source`; label `sabiroute-openrouter`; off-by-default `SourceFilter`; env-only secrets | First | Phase 57 boundary | **Built** — `e3c0730` on branch, unmerged; APPROVALS entry still to append; branch name to correct |
| WP-01 | S0 | Account persistence: 5 tenant tables + 3 nullable ownership columns on `sabiroute_api_keys`; revisions `0010`, `0011`; `security/tenancy_store.py`; no route | Next | Phase 58 | **Spec drafted (DRAFT)** — owner acceptance needed |
| WP-02 | S1 | Sessions, members, six roles (CR-OD-R1), human auth, invitation token issue/accept, server-enforced RBAC (OD-R1/R2/R5/R6/R7) | High | Phase 58 / Phase 09 | Spec needed; after S0 |
| WP-03 | S2 | Tenant-scoped keys + optional per-key `allowed_providers` (CR-OD-W7: `None` = unrestricted, set = fail-closed before selection, validated at issue/rotate against C0 identities, never upstream identity) | High | Phase 58 / Phase 09 | Spec needed; after S1; no new write route |
| WP-04 | S3 | Workspace budgets (`limit_usd`, `reset_interval`; lifetime > monthly > weekly > daily) + single evaluation order (budgets first; per-key budgets kept) | High | Phase 10 | Spec needed; after S2 |
| WP-05 | S4a | Wallet ledger (CreditLedger canonical, named rounding, overdraft lock, durable idempotency), checkout hardening (persisted intents, verify-by-reference, signed webhook, credit-once), entitlement wiring (unknown cost ≠ zero) | Critical | Phase 59 (+56; Phase 20 gate) | After S3; requires accepted C2/C3/C4 specs + legal text |
| WP-06 | S4b | Legal, pricing, disclosure pages | Before live money | Phase 59 | Spec needed |
| WP-07 | S5 | Activity analytics (tenant) — OD-X1 | Medium | Phase 15 / 07 | After S2/S3 |
| WP-08 | S6 | Notifications: email + FS-002 webhook events — OD-N1–N3 | Medium | FS-002 | After S1 |
| WP-14 | S7 | Guardrail policy container — OD-G3 | Conditional | proposed | Conditional; needs spec + decision |
| WP-09 | S8 | Privacy + ZDR enforcement — OD-P2, OD-P5 | Medium | proposed | After S1 |
| WP-13 | S9 | Plans / quotas (OD-W1; after C2/C3 acceptance) | Conditional | proposed | Conditional |
| WP-10 | S10 | Org settings, audit viewer, exports — OD-X1 | Medium | proposed | After S1 |
| WP-11 | — | Free Pool org allowance (Phase 60 addendum) | Medium | Phase 60 | After S0 |
| WP-12 | — | Operator console polish + a11y | Medium | Phase 15 (TBR-19 overlap) | Covered by Operation Lantern |
| WP-15 | — | Tenant BYOK credential plane | Out | — | **Out of v1** unless OD-P1 revised |

## 4. Per-run engineering brief

### C0 — Source typing (built, `e3c0730`)
- Config: `DeploymentConfig` fields `source_type` (`first_party|upstream_aggregator|local|byok`), `aggregator`, `credential_owner`, `price_source`; validated at load; absent = `first_party`; unknown refused. `source_type: upstream_aggregator` + `credential_owner: sabiroute` requires `os.environ/…`; literal key refused without echoing it.
- Labelled: `sabiroute-openrouter` = `upstream_aggregator` / `openrouter` / `sabiroute` / `config_declared` in `config/config.yaml` + `config/litellm-proxy.example.yaml`; no other deployment relabelled.
- Routing: `SourceTypingSettings.enabled=false`; optional route `allowed_source_types`; `SourceFilter` excludes with `source:<declared>`; never inspects real upstream identity.
- Files: `config/models.py`, `providers/base.py`, `providers/registry.py`, `routing/policies.py`, `routing/router.py`, `gateway.py`, `api/completions.py`, both configs, `tests/test_c0_source_typing.py` (15 tests). Full suite 5042 passed, 11 skipped (excluding known pin-drift `test_harness_conformance_r2b.py`); ruff/mypy clean.
- Open: append C0 acceptance entry (Phase 57 boundary) to `APPROVALS.md`; rename branch from `operation-compass` to Glasshouse if owner directs; merge/push only on owner instruction.

### WP-01 / S0 — Account persistence (spec drafted: `S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md`)
- Tables: `sabiroute_organisations`, `sabiroute_workspaces` (one default per org, `mode` `byok|aggregator|credits` no behaviour), `sabiroute_members` (`invited|active|disabled`), `sabiroute_member_roles` (six CR-OD-R1 roles; org/workspace scope pairing enforced), `sabiroute_invitations` (no token issued). Add `organisation_id`, `workspace_id`, `owner_member_id` (all NULL) to `sabiroute_api_keys`; NULL = legacy key; no backfill.
- Migrations: `0010-s0-account-tenancy`, `0011-s0-api-key-ownership`; idempotent; SQLite + Postgres; registered in schema groups/`check_schema`.
- New module: `src/sabiroute/security/tenancy_store.py` — frozen dataclasses, `TenancyStore` protocol + SQLAlchemy implementation; `create_organisation` atomically creates the default workspace; every lookup org-scoped; never constructed by `main.py`/`gateway.py`/routers.
- Out of scope: sessions, passwords, tokens, routes, RBAC enforcement, wallet/ledger/checkout, console. No API change; flags stay false.
- Tests: `tests/test_s0_account_persistence.py` (new), extend `tests/test_store_migrations.py`; legacy key rows unchanged; no route change (OpenAPI contract); full suite + ruff + mypy.

### WP-02 / S1 — Sessions, members, roles, human auth
- Scope: member invites with token issue/accept, session login/logout, six-role matrix (org_owner, org_admin, org_viewer, workspace_admin, workspace_member, workspace_viewer) enforced server-side; auth per OD-R2; MFA per OD-R4; no SSO/SCIM (OD-R3).
- Elements: additions to `tenancy_store.py`; auth module; API routes behind `cloud_account.enabled` (default off → 403); RBAC matrix tests per role × workspace; audit rows.

### WP-03 / S2 — Tenant-scoped keys + `allowed_providers`
- Scope: key ownership (`organisation_id`, `workspace_id`, `owner_member_id`) wired; tenant listing own-vs-all by role; new per-key `allowed_providers` with `allowed_models` semantics: `None` = unrestricted, set = fail-closed at eligibility before selection; validated at issue/rotate against C0 declared provider/source identities; never the actual upstream identity; unknown stays unknown.
- Constraints: routes ride on the existing TBR-14 six key-lifecycle routes only; no new write route.

### WP-04 / S3 — Workspace budgets + evaluation order
- Scope: policy objects `limit_usd` + `reset_interval`; ordering lifetime > monthly > weekly > daily; single evaluation order with budgets first; per-key budgets preserved (OD-C1–C4).

### WP-05 / S4a — Ledger, checkout, entitlement
- Wallet: `CreditLedger` canonical; integer micro-USD; `ROUND_HALF_UP`; negative cost refused before conversion; durable idempotency (unique reference); overdraft lock; property tests for balance invariants; crash-replay.
- Checkout: persisted intents; Paystack verify-by-reference; signed webhook; credits granted exactly once on verified payment (never on client return alone); refunds/disputes as adjustment rows with `supersedes` (no row edits).
- Entitlement: wallet/credit is an additional entitlement, never a bypass of budgets; spend written from cost provenance after settlement; unknown cost not zero. Flag-gated; Phase 59 + Phase 56 reconciliation; Phase 20 gate.

### WP-06 / S4b — Legal, pricing, disclosure
- Public pages and text needed before any live money; owner-approved wording (owner answers pending for terms/refunds text).

### WP-07 / S5 — Activity analytics
- Tenant activity views fed by request/trace rows (no prompts/completions).

### WP-08 / S6 — Notifications
- Email + FS-002 signed webhook events (OD-N1–N3); event catalogue, retry, idempotency.

### WP-09 / S8 — Privacy + ZDR enforcement
- Default content-off; privacy settings; ZDR routing exclusion; proof that no content is stored.

### WP-10 / S10 — Org settings, audit viewer, exports
- Org/workspace settings surface, audit viewer, CSV/JSON exports with role checks.

### WP-11 — Free Pool org allowance
- Phase 60 addendum; org-level allowance keyed by `organisation_id`; after S0.

### WP-14 / S7, WP-13 / S9, WP-15
- WP-14 guardrail policy container (OD-G3) and WP-13 plans/quotas (OD-W1) are conditional and need a decision + spec first. WP-15 tenant BYOK is out of v1 unless OD-P1 is revised.

## 5. Acceptance evidence (every slice)

1. Accepted spec in `APPROVALS.md` (owner) before code.
2. Tests: new unit/integration + SQLite and PostgreSQL migration (where schema changes) + regression of touched suites; `ruff` + `mypy src` clean.
3. Flag-off proof: with default config, new routes are absent/403 and no existing behaviour changes.
4. No new write route; TBR-14 six routes unchanged; no existing column altered.
5. Rollback note (additive schema = harmless; revert commit) and evidence pack.

## 6. Handoff

- dev.design: `docs/research/dashboard-synthesis-2026-12-21/07_SABIROUTE_DASHBOARD_INFORMATION_ARCHITECTURE.md`, `08_SABIROUTE_DASHBOARD_UX_SPEC.md`, `04_SABIROUTE_ACCOUNT_AND_DASHBOARD_PRODUCT_SPEC.md`, `05_SABIROUTE_SETTINGS_CATALOG.md`, `06_SABIROUTE_WALLET_AND_BILLING_SPEC.md`.
- builder: `artifacts/multi-source-audit-2026-12-21/04_CLOUD_IMPLEMENTATION_BLUEPRINT.md`, `11_UNIFIED_IMPLEMENTATION_READINESS_MATRIX.md`, `13_OWNER_ACCEPTANCE_AND_ERRATA_CHECKPOINT.md`, `docs/planning/C0_SOURCE_TYPING_SCOPE_SPEC.md`, `docs/planning/S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md`, this brief; one slice at a time in AR-OD-A8 order.
