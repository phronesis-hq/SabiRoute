# S0 — Account persistence scope spec (for owner acceptance)

**Name disambiguation:** this is the S0 account-persistence slice (research readiness matrix WP-01; AR-OD-A8 order C0 → S0/WP-01 → WP-02 → WP-03 → WP-04), renamed S0 to avoid the TBR-19 Phase 15 console "WP-01" in `APPROVALS.md`. The body below still refers to the slice as WP-01; both names mean this document only.
**Status:** Accepted (2026-12-22, owner) — Phase 58 (assigned under AR-OD-A9); recorded in `docs/planning/APPROVALS.md` ("Operation Glasshouse S0 — Account persistence").
**Date:** 2026-12-22 · **Owner:** SabiRoute owner
**Base:** `main` @ `d69e799` (only base branch, CR-OD-G2); `feat/sabiroute-routing-foundation` stale, not used.
**Planning track:** C0 → **WP-01** → WP-02 → WP-03 → WP-04 (CR-OD-A1, AR-OD-A8). Ledger work lands at or after WP-04; not in this slice.
**Decisions applied:** CR-OD-A1 (planning track), AR-OD-A9 (phase number at acceptance), AR-OD-A8 (order), AR-OD-A1 (ledger canonical — respected by excluding wallet completely), CR-OD-G1 (repo docs govern), CR-OD-G2.
**Effort:** estimate, not a measurement: 3–4 ideal days.
**Greenfield note:** the owner's verdict on a greenfield build is not recorded in the register; this spec assumes the existing codebase at `d69e799` is the base.

## 1. Goal

Persist the smallest tenant foundation the later slices need: organisation → workspace → member → key ownership records. This is **additive schema plus a store module** that no request path uses yet. There is **no wallet, no ledger, no billing, no checkout, no API route, no console change, and no write-route change**. The existing in-memory slices (`cloud/accounts.py`, `billing/`, `credits.py`, `quotas.py`) are untouched and stay behind their flags.

## 2. Verified starting point (at `d69e799`)

| Fact | Evidence |
|---|---|
| Persistence is SQLAlchemy over SQLite (tests) and PostgreSQL; schema revisions are recorded in `SCHEMA_MIGRATIONS`, currently ending at `0009-fs006-memory-injected` | `src/sabiroute/security/store.py:354-374` |
| Tables are `Table(...)` definitions on `_METADATA`; existing gateway table `sabiroute_api_keys` has `key_id`, `key_hash`, `project_id`, `name`, `created_at`, `revoked_at`, `metadata_json`, `lineage_id`, nullable `allowed_models` | `src/sabiroute/security/store.py:47-63` |
| Schema revisions are applied idempotently via `_apply_schema_migrations` / `apply_schema_migrations` with an advisory lock on PostgreSQL | `src/sabiroute/security/store.py:507-532`, `:683-711` |
| Schema groups (`resolve_schema_groups`), `_group_tables`, `check_schema`, and the Core-vs-Full product-table guard exist and are tested | `src/sabiroute/security/store.py:557-665`, `:1014`; `tests/test_store_migrations.py` |
| No table or migration exists for organisations, workspaces, members, roles, invitations or key ownership | grep; `SCHEMA_MIGRATIONS` above |
| Phase 58 cloud account store is in-memory, `cloud_account.enabled=false` by default, and not persisted | `src/sabiroute/cloud/accounts.py:26-114`; `config/models.py` `CloudAccountSettings` |
| Persistence/repository smoke tests exist for the API key store | `tests/test_chat_store_persistence.py`, `tests/test_store_method_branches.py`, `tests/test_store_migrations.py` |

## 3. Scope

### 3.1 New tables (all prefixed `sabiroute_`, all additive)

| Table | Columns (nullable unless stated) | Constraints / indexes |
|---|---|---|
| `sabiroute_organisations` | `id` String(36) PK; `name` String(128) NOT NULL; `slug` String(64) NOT NULL; `status` String(16) NOT NULL default `active`; `created_at` timestamptz NOT NULL | UNIQUE `slug`; `status` in (`active`, `archived`) checked in store |
| `sabiroute_workspaces` | `id` String(36) PK; `organisation_id` String(36) FK→organisations.id NOT NULL; `name` String(128) NOT NULL; `slug` String(64) NOT NULL; `is_default` Boolean NOT NULL default false; `mode` String(16) NULL (same vocabulary as `AccountMode`: `byok`/`aggregator`/`credits`, no behaviour attached); `created_at` NOT NULL; `archived_at` NULL | UNIQUE (`organisation_id`, `slug`); index `organisation_id`; one default workspace per organisation enforced in the creating transaction |
| `sabiroute_members` | `id` String(36) PK; `organisation_id` String(36) FK NOT NULL; `email` String(254) NOT NULL (stored lower-cased); `password_hash` String(255) NULL; `status` String(16) NOT NULL default `invited` (`invited`/`active`/`disabled`); `created_at` NOT NULL | UNIQUE (`organisation_id`, `email`); index `organisation_id` |
| `sabiroute_member_roles` | `id` String(36) PK; `organisation_id` String(36) FK NOT NULL (tenant scope column); `member_id` String(36) FK→members.id NOT NULL; `scope_type` String(16) NOT NULL (`org`/`workspace`); `scope_id` String(36) NOT NULL; `role` String(32) NOT NULL; `created_at` NOT NULL | UNIQUE (`member_id`, `scope_type`, `scope_id`, `role`); `role` vocabulary fixed to the accepted CR-OD-R1 set: `org_owner`, `org_admin`, `org_viewer`, `workspace_admin`, `workspace_member`, `workspace_viewer`; `scope_type`/`role` pairing checked in store (org scope ⇒ org_* role; workspace scope ⇒ workspace_* role) |
| `sabiroute_invitations` | `id` String(36) PK; `organisation_id` String(36) FK NOT NULL; `email` String(254) NOT NULL; `org_role` String(16) NULL; `workspace_ids` JSON NULL; `token_hash` String(64) NULL; `expires_at` NULL; `accepted_at` NULL; `created_by_member_id` String(36) NULL; `created_at` NOT NULL | index (`organisation_id`, `email`); UNIQUE `token_hash` where non-null; no token is issued in this slice |
| `sabiroute_api_keys` (existing) | **ADD** `organisation_id` String(36) NULL; `workspace_id` String(36) NULL; `owner_member_id` String(36) NULL | Nullable additive columns; indexes on each; **no backfill**; NULL = legacy operator key; no FK enforced so legacy rows stay valid |

Naming and types follow the existing store (String ids, JSON for list values so SQLite tests work, timestamptz for times). No existing column is altered, renamed or dropped.

### 3.2 Schema revisions

| Revision | Description |
|---|---|
| `0010-s0-account-tenancy` | Create the five `sabiroute_` tenant tables |
| `0011-s0-api-key-ownership` | Add nullable `organisation_id`, `workspace_id`, `owner_member_id` to `sabiroute_api_keys` |

- Table objects are added to `_METADATA` and registered in the schema-group table sets so they exist in the Core and Full groups and are expected by `check_schema`.
- Column addition uses the existing defensive pattern (`_migrate_api_key_columns`-style: add only if absent, PostgreSQL `IF NOT EXISTS`, SQLite inspector path).
- Idempotent on re-run; advisory lock respected; no data backfilled; no zero-byte placeholder or unrelated table touched.

### 3.3 Store module (new, no HTTP caller)

`src/sabiroute/security/tenancy_store.py`:
- Frozen dataclasses: `Organisation`, `Workspace`, `Member`, `MemberRoleGrant`, `Invitation` (no secrets in `repr`).
- `TenancyStore` protocol plus a SQLAlchemy implementation on the passed engine (works for SQLite tests and PostgreSQL).
- Methods limited to what the tests need to prove round-trip and invariants: `create_organisation(name, slug)` which atomically creates the organisation **and its default workspace**; `get_organisation`, `create_workspace`, `get_workspace`, `list_workspaces`, `create_member(organisation_id, email)`, `get_member_by_email`, `grant_role`, `list_roles(member_id)`, `create_invitation(...)`, `list_invitations`. No accept flow, no password hashing, no token issuing, no login.
- Every lookup that names an organisation scopes by `organisation_id`; a workspace id from another organisation returns `None`.
- The store is not constructed in `main.py`, `gateway.py` or any router.

## 4. Exact files and modules

| File | Change |
|---|---|
| `src/sabiroute/security/store.py` | Add the five `Table` definitions; add columns to `_API_KEYS`; add `_migrate_api_key_ownership_columns`; add revisions `0010`, `0011` to `SCHEMA_MIGRATIONS`; register tables in `_group_tables`/`check_schema` expectations |
| `src/sabiroute/security/tenancy_store.py` (new) | Dataclasses, protocol, SQLAlchemy implementation |
| `tests/test_s0_account_persistence.py` (new) | Schema, migration, round-trip and invariant tests |
| `tests/test_store_migrations.py` | Extend revision/guard tests; existing tests unchanged |
| `docs/research/dashboard-synthesis-2026-12-21/CONSOLIDATED_OWNER_DECISION_REGISTER.md` | No edit needed by implementer |

No change to `api/admin.py`, any router, `web/dashboard/`, `config/config.yaml`, `cloud/`, `billing/`, `credits.py`, `quotas.py`, `monitoring/`, `migrations` outside `store.py`'s chain. No new dependency.

## 5. Data model details / invariants

- `create_organisation` inserts organisation + default workspace in one transaction; failure inserts neither.
- At most one `is_default` workspace per organisation (transaction check; race yields a conflict error, not two defaults).
- Slugs and emails are stored normalised (slug lower-kebab, email lower-cased); uniqueness is per organisation for workspace slug and member email.
- Role vocabulary is exactly the six accepted CR-OD-R1 roles; `org_owner` may not be granted to a member of another organisation (organisation column checked).
- Deleting an organisation with workspaces or members is refused (RESTRICT); deleting a member cascades only its role rows.
- Legacy key rows read `NULL` in the three new columns before and after migration; existing `list_keys`/`get` results are unchanged.
- No wallet, ledger, checkout, quota or price row exists in these tables; money is out of scope.

## 6. API

None. No endpoint is added, changed, or exposed. Existing `/admin/api-keys*` (including the six TBR-14 console write routes behind `console.writes_enabled=false`), `/v1/*`, OIDC and admin-key routes behave identically; an OpenAPI/dashboard contract test asserts no route or response model change.

## 7. Permissions

None activated. Operator admin-key/OIDC gating is unchanged; no tenant role is enforced because no tenant route exists. The new tables are reachable only through the store module in tests and operator migration tooling. Flags unchanged and false in config: `cloud_account.enabled`, `billing.enabled`, `console.writes_enabled`. TBR-14 six-route scope unchanged; no new write route.

## 8. Tests and acceptance evidence

| Test | Proves |
|---|---|
| Revisions `0010`, `0011` recorded once; second run is idempotent | migration discipline |
| DDL runs on SQLite and PostgreSQL (existing dialect-guarded pattern); `check_schema` passes; schema-group guards keep Core/Full rules | cross-backend |
| Round-trip create/get for organisation, default workspace, workspace, member, role grant, invitation | persistence works |
| Atomic organisation + default workspace; no partial row on failure | invariant |
| Unique slug (per org for workspaces, global for org slug), unique member email per org, duplicate role rejected, one default workspace | constraints |
| Role vocabulary and scope pairing; org_owner cannot be granted cross-organisation | CR-OD-R1 bounded schema |
| Cross-organisation lookup by workspace id returns None | isolation |
| After `0011`, pre-existing API key rows have three NULLs; existing key-store tests (`test_api_key_validation.py`, `test_store_method_branches.py`, TBR-14 tests `test_tbr14_console_writes.py`) pass unchanged | no regression; legacy keys untouched |
| No route added or changed (OpenAPI/console contract); no flag default changed; `tests/test_p57_engine_contract.py` passes | scope fence |
| Full suite + `ruff` + `mypy` clean | repo gate |

Acceptance evidence pack: migration log for both backends; new and regressed test output; `check_schema` output; OpenAPI diff "no changes"; explicit list of what is **not** proven (no auth, no routes, no wallet).

## 9. Out of scope

Sessions/passwords/hashing, login/logout, invitation token issuing or acceptance (WP-02); any tenant route or RBAC enforcement (WP-02/WP-03); key tenant listing, own-vs-all, `allowed_providers` (WP-03); `CloudAccount` persistence mapping and request-path wiring (later slice; stays in-memory and off); wallet, ledger, checkout, billing, audit (WP-05/WP-10); Free Pool org allowance (WP-11); console changes; any edit to `APPROVALS.md` or `PHASE_MAP.md` by the implementer.

## 10. Rollback

Additive only. Production rollback = revert the commit and stop running the store; new tables and the three NULL key columns are harmless to prior code because nothing reads them and `NULL` is already the legacy meaning. For dev/test databases the reverse SQL (drop the five tables in dependency order; drop the three columns where the dialect supports it or leave them) is documented in the spec PR notes, not shipped as a destructive migration. No existing row is modified by migration or rollback.

## 11. Owner gate

1. Owner accepts this spec in `docs/planning/APPROVALS.md` and assigns the phase number at acceptance (AR-OD-A9).
2. C0 is accepted and implemented first (AR-OD-A8); WP-01 starts after.
3. Implementation runs only after acceptance. Flags stay false: `cloud_account.enabled`, `billing.enabled`, `console.writes_enabled`.
4. Phase 20 → 58 → 59 order untouched; wallet/ledger work is not in this slice.

## 12. Traceability

CR-OD-A1 · AR-OD-A9 · AR-OD-A8 · AR-OD-A1 (excluded here) · CR-OD-R1 (role names) · CR-OD-G1 · CR-OD-G2 · consolidated register §0.1 · readiness matrix WP-01 → §5 columns differ only by store naming (`security/tenancy_store.py`) · research doc 10 §S0 · audit blueprint C1.
