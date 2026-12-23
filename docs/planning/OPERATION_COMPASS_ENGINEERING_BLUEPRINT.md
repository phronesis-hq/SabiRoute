# Operation Compass — Engineering Blueprint (DRAFT)

**Status:** DRAFT engineering blueprint — planning only. This file does **not** accept a scope spec, create a phase number, enable a flag, authorize implementation, or amend any accepted governance document, spec, `APPROVALS.md`, or `PHASE_MAP.md`.

**Date:** 2026-12-22
**Owner:** CHEF_P
**Purpose:** the execution blueprint for **Operation Compass — the customer-facing SabiRoute cloud webapp**: the new tenant pages (Overview, Activity, Keys, Budgets, Wallet & Billing, Members, Notifications, Privacy, Audit, Settings), sign-in/sign-up, and the shared design system, per the 20 Compass research/synthesis documents. Compass consumes accepted Operation Glasshouse backend slices as dependencies; it does **not** own the operator console (Operation Lantern) or the multi-provider/account/billing backend (Operation Glasshouse).

**Scope correction (owner direction, 2026-12-22):** earlier drafts called S0–S10 "Compass slices" and wired Compass gates into Glasshouse `G-WP-*` / Lantern `L-WP-*` work. That framing was wrong and is superseded here. Compass build slices are `C-WP-01`–`C-WP-10`; Glasshouse remains the backend/commercial build stream (`G-WP-*`), and Lantern remains the Phase 15 operator-console upgrade (`L-WP-*`, TBR-19, `web/dashboard/`). The product synthesis states the separation: tenancy pages are new customer pages, the 21-page operator console stays operator-only and is not reused for customers, and shared components are extracted so both surfaces look like one product (`docs/research/dashboard-synthesis-2026-12-21/SABIROUTE_PRODUCT_SYNTHESIS.md:52`; `07_SABIROUTE_DASHBOARD_INFORMATION_ARCHITECTURE.md:71-84`).

**Precedence when sources disagree:** owner instruction and accepted governance (`APPROVALS.md`, `PHASE_MAP.md`, D02, D13, TBR-14, TBR-19) > `artifacts/multi-source-audit-2026-12-21/13_OWNER_ACCEPTANCE_AND_ERRATA_CHECKPOINT.md` §2 errata > consolidated owner decision register v1.2 > verified code at HEAD > Compass research/synthesis documents > this blueprint's proposals. Where sources are silent, this blueprint marks **`PROPOSED — owner confirmation needed`** and does not treat the proposal as a decision.

---

## 1. Verified-state register

### 1.1 Repository snapshot at start

| Fact | Evidence / state |
|---|---|
| Branch | `feat/operation-compass-c0-source-typing` |
| HEAD | `e3c0730` — `feat(c0): source typing metadata and off-by-default source filter` |
| Base | `main @ d69e799`; branch not merged, not pushed, no rebase |
| Dirty tracked files | `docs/planning/APPROVALS.md`, `docs/planning/C0_SOURCE_TYPING_SCOPE_SPEC.md`, `.impeccable/config.json`, `src/sabiroute/main.py`, `src/sabiroute/security/store.py`, `web/dashboard/index.html`, `web/dashboard/dashboard.css`, `web/dashboard/dashboard.js`, `scripts/phase15_a11y_tree_verify.mjs`, and tests for S0, schema/migrations, usage source, Phase 15, and TBR-19 Wave 1/Wave 2 — uncommitted work from separate owner instructions; preserve, do not revert |
| Untracked | Compass research package (`docs/research/dashboard-synthesis-2026-12-21/`), `S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md`, `S1_SESSIONS_AUTH_SCOPE_SPEC.md`, `TBR-19_WAVE1_SCOPE_SPEC.md`, `TBR-19_WAVE2_SCOPE_SPEC.md`, operation briefs, artifact ledgers/evidence, and many prior artifacts — preserved, not touched by this blueprint |
| Target file | `docs/planning/OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md` (this file) — the only file changed by the current docs-only correction |

**Do not** switch branches, stage, commit, merge, rebase, push, revert, or edit the dirty files. They predate this blueprint and some are required by separate owner instructions.

### 1.2 Existing code surfaces (verified in this tree)

| Surface | What exists today | Evidence |
|---|---|---|
| Operator console shell (Lantern surface) | Static zero-build console mounted at `/admin/dashboard`; `index.html` is a 44-line shell with rail, stage, announcer, toast. | `src/sabiroute/api/dashboard.py:29`, `:41-52`; `web/dashboard/index.html` |
| Operator console assets | Vanilla JS SPA: `dashboard.js` 6,265 lines, `dashboard.css` 2,055 lines. | `web/dashboard/dashboard.js`; `web/dashboard/dashboard.css` |
| Operator console navigation | 21 views in `VIEWS` (the operator/admin surface); hash routing reads `#<view-id>` and falls back to `overview`. | `web/dashboard/dashboard.js:145`, `:6106` |
| Operator API | `router = APIRouter(prefix="/admin", ...)`; existing key-lifecycle routes include `GET/POST /admin/api-keys` (`:1326`, `:1416`), rotate (`:1443`), revoke (`:1542`), rate-limit (`:1568/1601/1620`), budget (`:1797/1832/1855`). | `src/sabiroute/api/admin.py:63`, `:1326-1855` |
| Console write gate | `ConsoleSettings.writes_enabled=False` default; operator console writes are limited to the accepted TBR-14 key-lifecycle route set (count discrepancy recorded in §9 row 8). | `src/sabiroute/config/models.py:699`; `docs/planning/APPROVALS.md:228-247` |
| S0 account persistence (Glasshouse, Phase 58) | Five tenant tables (`sabiroute_organisations`, `sabiroute_workspaces`, `sabiroute_members`, `sabiroute_member_roles`, `sabiroute_invitations`) and three nullable ownership columns on `sabiroute_api_keys`; revisions `0010-s0-account-tenancy` and `0011-s0-api-key-ownership`; `SqlTenancyStore`/`open_tenancy_store`; no route or request-path import. | `src/sabiroute/security/store.py:496`, `:501`; `src/sabiroute/security/tenancy_store.py:313`, `:671`; `artifacts/operation-glasshouse-wp01-s0-2026-12-22/COMPLETED_LEDGER.md:25-38` |
| S1 auth/roles (Glasshouse, proposed) | Spec is DRAFT; no `admin/auth/login`, session, role, or org/workspace route implementation found in `src/sabiroute`. | `docs/planning/S1_SESSIONS_AUTH_SCOPE_SPEC.md:4`; verified search in tree |
| Cloud/account/billing modules | In-memory/off-by-default slices exist (`cloud/accounts.py`, `billing/wallets.py`, `billing/checkout.py`, `credits.py`, `quotas.py`); not wired to a persisted customer API or UI. | `docs/research/dashboard-synthesis-2026-12-21/SABIROUTE_COMPETITOR_TO_PRODUCT_MAPPING.md` §1; prior verified code anchors |
| Customer webapp | **None.** No customer sign-in, sign-up, org/workspace switcher, member list, wallet, budgets, activity analytics, notifications, privacy, customer audit, or settings UI exists. `main.py` mounts SabiChat at `/app` (`:565`) and the operator dashboard at `/admin/dashboard` (`:568`); `web/dashboard/landing.html` is a demo surface, not the customer app (`:13`). | `src/sabiroute/main.py:565`, `:568`; `web/dashboard/landing.html:13`; mapping §1 |
| Lantern Wave 1 | Implemented in working tree, uncommitted, gate PASS per ledger; operator-only, unchanged by Compass. | `docs/planning/APPROVALS.md:1265`; `artifacts/phase15-wave1-2026-12-22/LEDGER.md` |
| Lantern Wave 2 | Accepted and build instruction given 2026-12-22; separate Lantern wave, not a Compass slice; not verified by this Compass blueprint. | `docs/planning/APPROVALS.md:1289-1303` |

### 1.3 Flags at HEAD (all default off)

| Flag / default | State | Invariant |
|---|---|---|
| `cloud_account.enabled` | false | Stays false until owner explicitly activates a slice after acceptance. |
| `billing.enabled` | false | Stays false until owner explicitly activates billing after acceptance and legal gates. |
| `console.writes_enabled` | false | TBR-14 operator console only; Compass customer writes are not enabled by this flag. |
| `source_typing.enabled` | false | C0 source typing default; absent `source_type` = `first_party`. |

### 1.4 Current-document status (record, do not re-ask)

| Document / stream | Status now | Consequence for Compass |
|---|---|---|
| Operation Glasshouse **C0** source typing | **Accepted 2026-12-22** (`APPROVALS.md:1308`); committed `e3c0730`; phase number pending owner assignment (AR-OD-A9). It is a Glasshouse backend slice; legacy approval wording calling it "first Operation Compass slice" is superseded by the current scope correction. | Done backend prerequisite; not a Compass webapp slice. |
| Operation Glasshouse **S0** account persistence | **Accepted 2026-12-22, Phase 58** (`APPROVALS.md:1326`; spec header `S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md:4`); gate **PASS / BUILT** in working tree, uncommitted, no commit (`artifacts/operation-glasshouse-wp01-s0-2026-12-22/COMPLETED_LEDGER.md:6`). | Persistence foundation is built; still **no API route or UI**, so Compass cannot wire tenant pages from S0 alone. |
| Operation Glasshouse **S1** sessions/roles | **DRAFT — NOT ACCEPTED** (`S1_SESSIONS_AUTH_SCOPE_SPEC.md:4`); no phase number; no S1 code. | Blocks live auth, roles, invitations, members, org/workspace settings, and tenant-scoped UI. |
| Operation Glasshouse **S2–S10** | Proposed only; no accepted scope specs; no phase numbers. S7 guardrails and S9 plans remain conditional/deferred; S4b text/subprocessor items remain conditional on owner approvals. | Compass slices consume these as dependencies; no Compass slice may invent their backend contracts. |
| Operation Glasshouse brief | **DRAFT** (`OPERATION_GLASSHOUSE_BUILD_BRIEF.md:1-4`); every backend slice still needs its own accepted scope spec in `APPROVALS.md`. | Reference for dependencies only; not a Compass build authorization. |
| Operation Lantern **Wave 1** (WP-05, WP-06A) | **Accepted 2026-12-22** (`APPROVALS.md:1265`); implemented in working tree, uncommitted, gate PASS; **unchanged** by Compass. | Operator console only; not a Compass slice. |
| Operation Lantern **Wave 2** (WP-04, WP-03) | **Accepted 2026-12-22**, build instruction given (`APPROVALS.md:1289`); separate Lantern ledger governs. Waves 3–4 and WP-06B/WP-11 not accepted. | Operator console only; not a Compass slice. |
| Operation Lantern brief / TBR-19 | Brief **DRAFT** (`OPERATION_LANTERN_BUILD_BRIEF.md:1-4`); TBR-19 direction accepted; each wave needs its own accepted scope spec. | Reference for operator-only console; Compass does not edit `web/dashboard/` without a Lantern wave. |
| Compass research package (20 docs) | **PLANNING INPUT** — research/synthesis; no implementation authorized by any Compass doc. | Source for page inventory, routes, UX, settings, API contracts, and feature priorities. |
| Consolidated register | 48/48 decisions answered; 6 conditional on owner text/subprocessor approval; answers are not themselves accepted scope specs. | Slice specs must apply the answers; no re-asking. |
| Compass build slices `C-WP-01`–`C-WP-10` | **PROPOSED in this blueprint; no accepted scope spec, no phase number, no customer UI code.** | Every slice still requires owner scope-spec acceptance in `APPROVALS.md`. |

---

## 2. Locked invariants

1. **Three-operation separation.** Compass is the customer-facing cloud webapp only. Operation Lantern owns the Phase 15 operator/admin console (`web/dashboard/`, TBR-19). Operation Glasshouse owns multi-provider aggregation, cloud account persistence, auth/session backend, budgets/wallet/ledger/checkout, notifications/privacy backend, and commercial backend slices. No `L-WP-*` or `G-WP-*` run is presented as Compass's own build run.
2. **Owner acceptance per Compass slice.** Every `C-WP-*` slice starts only after its own scope spec is Accepted in `docs/planning/APPROVALS.md`. Phase numbers are assigned by the owner only at acceptance (AR-OD-A9); this blueprint assigns none and records no acceptance.
3. **Flags stay off.** `cloud_account.enabled`, `billing.enabled`, `console.writes_enabled`, and `source_typing.enabled` remain default-false until explicit owner activation. Every gated cloud route returns 403 when off.
4. **D02 and money rules.** USD list price, Paystack at checkout, $5/month plan, at-cost inference, zero token markup, never-expiring top-ups, no expiring credits, separate disclosed processor fees. `CreditLedger` is canonical (AR-OD-A1); money is integer micro-USD; `ROUND_HALF_UP` everywhere (AR-OD-A2/CR-OD-W2); legal text before live money.
5. **Phase order and accepted console scope unchanged.** Phase 20 → 58 → 59 sequence unchanged; TBR-14 six/seven-route wording erratum remains governed by accepted TBR-14 scope; no new operator write route; no reopening D02/TBR-14.
6. **Deferrals unchanged.** S7 guardrails (`G-WP-14`) and S9 plans/quotas (`G-WP-13`) remain conditional/deferred; no Compass guardrail tab, plans UI, quota UI, or BYOK credential UI in v1 unless the owner explicitly revises the decision. BYOK v1 remains out per CR-OD-P1.
7. **No competitor copying.** Only public competitor surfaces were observed; authenticated competitor UX is unverified (F-76). Copy behavior worth copying, not appearance; do not fabricate screenshots or states.
8. **Server enforces; UI reflects.** One `authorize(capability, resource)` in the backend; tenant from session/key never request body; cross-tenant IDs return 404; role×route matrix tests; every non-GET audit row; secrets shown once then masked; no secrets in logs/URLs.
9. **Privacy default off.** No prompt/completion stored unless explicit opt-in and audited; ZDR fails closed; training/data-use opt-in stays held.
10. **Honest UI states.** No fake zero; empty, loading, 403, 404, error, partial/estimated states are distinct; every metric shows its source/provenance; refusals name the exact limit and responsible role.
11. **No Compass edits to operator console or backend.** Compass changes its own customer webapp assets and Compass-specific UI tests/docs only. Backend/schema/API changes belong to an accepted Glasshouse slice. Extracting shared components into the operator console requires a Lantern-authorized wave.
12. **No git action.** Stay on `feat/operation-compass-c0-source-typing` @ `e3c0730`; no branch, commit, merge, rebase, or push.
13. **Evidence protocol intact.** A slice is COMPLETE only with owner acceptance plus green gate evidence; an agent's tests are not acceptance. Owner records final declarations in `APPROVALS.md`/`PHASE_MAP.md`.

---

## 3. Operation boundaries, corrected scope and gate map

### 3.1 Corrected three-operation scope table

| Operation | Mission and owned surface | Own build/run IDs | Primary sources | Explicitly not | Current state |
|---|---|---|---|---|---|
| **Operation Compass** | Build the full **customer-facing SabiRoute cloud webapp**: customer tenancy pages Overview, Activity, Keys, Budgets, Wallet & Billing, Members, Notifications, Privacy, Audit, Settings; sign-in/sign-up/invitation acceptance; shared customer design system. Consumes accepted Glasshouse APIs. | **`C-WP-01`–`C-WP-10`** (proposed in this blueprint; each needs accepted `APPROVALS.md` scope spec). No Compass-owned `G-WP`/`L-WP` IDs. | 20 Compass docs (`01`–`12`, register, inventory, mapping, gap analysis, readiness matrix, product synthesis); `SABIROUTE_PRODUCT_SYNTHESIS.md:52`; docs `07`/`08`/`09`. | The operator console; the gateway/aggregation backend; account/billing persistence or money backend; Lantern waves. | No accepted Compass slice; no customer UI code. Shared design/system foundation (`C-WP-01`) is first proposed. |
| **Operation Lantern** | Upgrade the **Phase 15 localhost operator/admin console** under TBR-19 in `web/dashboard/` — the 21 operator pages behind admin key/OIDC. | **`L-WP-xx`** / TBR-19 waves; Wave 1 `L-WP-05`/`L-WP-06A`; Wave 2 `L-WP-04`/`L-WP-03`. | `OPERATION_LANTERN_BUILD_BRIEF.md`; `TBR-19_phase15_console_upgrade.md`; `TBR-19_WAVE1_SCOPE_SPEC.md`; `TBR-19_WAVE2_SCOPE_SPEC.md`; `APPROVALS.md:1265`, `:1289`. | Customer tenancy pages; customer auth; Glasshouse backend. | Wave 1 accepted 2026-12-22, implemented uncommitted, unchanged; Wave 2 accepted/build instruction given; Waves 3–4/WP-06B/WP-11 gated. |
| **Operation Glasshouse** | Build the **multi-provider aggregation, cloud account plane, and commercial backend**: source typing/aggregation, persistence, sessions/roles, tenant keys, budgets, wallet/ledger/checkout, legal backends, activity analytics APIs, notifications, privacy, org/audit backend. | **`G-C0`** and **`G-WP-00`–`G-WP-15`** per Glasshouse brief/readiness matrix; backend scope specs in `APPROVALS.md`. | Glasshouse brief; `artifacts/multi-source-audit-2026-12-21/01–13`; Compass docs `04`–`10`; readiness matrix WP-00–WP-15. | Customer-facing page implementation; operator console UI; Compass page ownership. | C0 committed `e3c0730`; S0 accepted Phase 58 and built uncommitted; S1 DRAFT; S2–S10 proposed; S7/S9 conditional. |

**Shared components are not a fourth build stream.** Compass owns the customer shared component library and extracts patterns (filter bar, metric card, data table, empty/error/loading state, dialog, scope chip) from `web/dashboard/` conventions so both surfaces look like one product; applying those extractions to the operator console is a Lantern-wave change and is not part of Compass.

### 3.2 Dependency and gate map (Glasshouse backend → Compass customer slices)

| Glasshouse slice / status | Backend surface consumed by Compass | Compass slices that depend on it | Gate / current availability |
|---|---|---|---|
| **C0** — built `e3c0730` | Declared source typing, source filter off by default, aggregator label; supports source-aware display if Activity shows it. | No hard UI dependency; informational for Activity source labels in `C-WP-03`. | Accepted 2026-12-22; phase pending; not a Compass slice. |
| **S0 / G-WP-01** — Phase 58, built uncommitted | Organisations, workspaces, members, roles, invitations tables; nullable key ownership columns; store only. | Foundation for `C-WP-02`, `C-WP-04`, `C-WP-05`, `C-WP-06`, `C-WP-07`, `C-WP-08`, `C-WP-09`, `C-WP-10`. | Accepted/build PASS; no API/UI route yet; necessary but not sufficient. |
| **S1 / G-WP-02** — DRAFT | Human sessions, login/logout/me, invitations, org/workspace/member roles, `authorize`, account/org/workspace APIs. | `C-WP-02` (live auth/scope switcher) and the auth/role gate for every other customer slice; `C-WP-03`–`C-WP-10` read/write role enforcement. | **Not accepted**; spec `S1_SESSIONS_AUTH_SCOPE_SPEC.md:4`; no phase/code. |
| **S2 / G-WP-03** — proposed | Tenant-scoped keys, key detail/last-used, role-aware key routes, optional `allowed_providers` (CR-OD-W7); TBR-14 route set unchanged. | `C-WP-04` primary; `C-WP-03`/`05`/`06`/`07`/`10` for tenant key scope/filters. | No accepted S2 spec; waits S1. |
| **S3 / G-WP-04** — proposed | Workspace budgets, interval ordering, evaluation before key budget, typed refusal, progress data. | `C-WP-05` primary; `C-WP-03` budget-related refusal context; `C-WP-04` key budget context only where covered. | No accepted S3 spec; waits S2; CR-OD-C1–C4. |
| **S4a / G-WP-05** — proposed | Wallet, append-only ledger, checkout intent persistence, Paystack verify/webhook, invoices/adjustments. | `C-WP-06` primary. | No accepted S4a spec; Phase 20 record, legal, flags. |
| **S4b / G-WP-06** — proposed | Legal, pricing, disclosure content; owner-approved text and subprocessor naming. | `C-WP-06` (pricing/legal pages and billing UI copy); `C-WP-09` (privacy/disclosure text). | Owner-approved text/subprocessor conditional; legal before live money. |
| **S5 / G-WP-07** — proposed | Activity overview/trends/explore endpoints, URL filters, CSV export authorization, trace drill-down data, source/provenance fields. | `C-WP-03` primary; Overview headline. | No accepted S5 spec; waits S1/S2 (and S3 where budget context needed). |
| **S6 / G-WP-08** — proposed | Notification channels/config, event subscriptions, delivery state, test send, email transport, FS-002 extension. | `C-WP-08` primary; account notifications settings in `C-WP-07`/`10` where scoped. | No accepted S6 spec; OD-N1/N2; email subprocessor approval. |
| **S8 / G-WP-09** — proposed | Workspace privacy settings, content-logging opt-in default off, retention, ZDR/data-collection enforcement. | `C-WP-09` primary. | No accepted S8 spec; legal sign-off; CR-OD-P2/P3/P5. |
| **S10 / G-WP-10** — proposed | Org settings, audit viewer/export, scoped management keys, security/session settings. | `C-WP-10` primary; advanced Settings tabs in `C-WP-07`; `C-WP-06` billing profile. | No accepted S10 spec; OD-X1; CR-OD-M1 no public `/api/v1` in v1. |
| **WP-11** — proposed (Phase 60 controls exist) | Free Pool org allowance/eligibility for signup/free allowance. | `C-WP-02` only if self-serve signup attaches a Free Pool allowance. | Owner confirmation needed; no accepted signup contract present. |
| **S7 / G-WP-14** — conditional/deferred | Guardrail policy container and policy log. | No Compass guardrails tab/page; `C-WP-03` stays Overview/Trends/Explore only. | **Defer**; explicit owner opt-in + accepted S7 spec required. |
| **S9 / G-WP-13** — conditional/deferred | Plan/quota buckets and cycle grants. | No Compass plans/quota UI; `C-WP-06` shows only D02 pricing/plan copy approved for the pricing page. | **Defer**; owner opt-in required; no expiring credits. |
| **S15 / G-WP-15** — conditional/deferred | BYOK credential plane. | No Compass BYOK UI in v1. | CR-OD-P1 says no v1; owner opt-in required. |

### 3.3 Explicit authority statement

**This blueprint never itself authorizes a build that lacks its Gate.** A builder must stop if the Compass slice's accepted spec in `APPROVALS.md` is absent, if its accepted phase assignment (where the owner requires one) is absent, if a dependent Glasshouse slice is not accepted/built, or if a conditional owner text/subprocessor approval is absent. For S7/S9/S15 the default is **defer**, not build. For `C-WP-06` live money, Phase 20 record + accepted S4a/S4b + owner-approved legal text are hard preconditions.

---

## 4. Compass page inventory, routes, roles and shared design system

### 4.1 Customer page inventory and slice map

The canonical customer page list is the product synthesis (`SABIROUTE_PRODUCT_SYNTHESIS.md:52`): Overview, Activity (Overview/Trends/Explore), Keys, Budgets, Wallet & Billing, Members, Notifications, Privacy, Audit, Settings, plus sign-in/sign-up and shared design system. Doc 07 supplies the detailed inventory (`07_...IA.md:71-84`). Route strings below are target shapes from doc 07; the final customer route namespace/prefix is **`PROPOSED — owner confirmation needed` in the accepted `C-WP-01` spec** because the customer app is a separate surface and must not collide with `/app` (SabiChat, `main.py:565`) or `/admin/dashboard` (operator console, `main.py:568`).

| Customer page family | Target route(s) (doc 07 shape; final in C-WP-01 spec) | Primary roles | Compass slice | Glasshouse dependency | Current UI state |
|---|---|---|---|---|---|
| Sign-in / sign-up / invitation accept / org-workspace switcher | `/sign-in`, `/sign-up`, `/invitations/accept`, scope chip/switcher | public / authenticated member | `C-WP-02` | S0 built; S1 DRAFT; sign-up contract & WP-11 if Free Pool | None |
| Overview | `/` or `/overview` | all roles, scoped | `C-WP-03` | S1, S2, S5 | None |
| Activity (Overview / Trends / Explore; trace drill-down) | `/activity?tab=overview|trends|explore`; trace detail from filtered rows | all roles scoped; export owner/org roles | `C-WP-03` | S1, S2, S5; C0 source metadata informational | None; Guardrails absent (S7 deferred) |
| Keys | `/keys`, `/keys/{key_id}` | WMember own, WAdmin workspace, org roles all | `C-WP-04` | S1, S2; S3 for workspace budget context if accepted | None; operator `#keys` is Lantern-only |
| Budgets | `/budgets` (or `/spend/budgets` per doc 07) | all view; Owner/OAdmin edit | `C-WP-05` | S1, S2, S3 | None |
| Wallet & Billing | `/wallet`, `/wallet/top-up`, `/wallet/invoices` | Owner/OAdmin/OViewer; top-up Owner or delegated OAdmin | `C-WP-06` | S1, S2, S4a, S4b; Phase 20 gate; legal text | None |
| Members | `/members` (org and workspace views) | Owner/OAdmin; WAdmin workspace view | `C-WP-07` | S1; S2 for workspace scope | None |
| Notifications | `/notifications` | Owner/OAdmin view; Owner config | `C-WP-08` | S1, S6; email subprocessor text | None; operator `#webhooks` is Lantern-only |
| Privacy | `/privacy` (workspace privacy settings + disclosure) | workspace admins read; OAdmin/Owner write per setting | `C-WP-09` | S1, S8; S4b legal/disclosure text | None |
| Audit | `/audit` | Owner/OAdmin/OViewer | `C-WP-10` | S1, S10; OD-X1 | None |
| Settings (org/workspace/account) | `/settings`, `/settings/members`, `/settings/workspaces`, `/settings/billing`, `/settings/management-keys`, `/settings/security`, `/settings/account` | Owner/OAdmin/OViewer/WAdmin/self per setting | `C-WP-07` (general/members/account) + `C-WP-10` (audit/management/security) + `C-WP-06` (billing profile) | S1, S2, S4a, S10 | None |
| Public pricing / legal / disclosure pages | `/pricing`, `/terms`, `/refunds`, privacy/disclosure linked from sign-up and checkout | public | `C-WP-06` (pricing/legal) + `C-WP-09` (privacy disclosure) | S4b owner-approved text; S4a/S8 content contracts | None; must publish before live money |
| Shared design system / components | no route; component library + tokens | all | `C-WP-01` | none for customer-only library; operator extraction needs Lantern wave | None |
| Operator console pages | `/admin/dashboard` 21 hash views | operator admin key/OIDC only | **Not Compass** — Lantern `L-WP-*` | operator backend/API as already accepted | Existing; Wave 1 unchanged; Wave 2 accepted/build; operator-only |

**Customer vs operator boundary:** doc 07's operator-flavored routes (`/routing`, `/traces` as a full operator workspace, `/webhooks`, operator health pages) are not customer pages. Customer Activity may drill into read-only request/trace rows supplied by the accepted S5/Activity contract; the 21-page operator console remains behind operator auth and is never shown to tenant roles (`SABIROUTE_PRODUCT_SYNTHESIS.md:52`; doc 07 §7).

### 4.2 Role → customer page visibility (doc 07 §5; role names CR-OD-R1)

| Page / capability | Owner | OAdmin | OViewer | WAdmin | WMember | WViewer |
|---|---|---|---|---|---|---|
| Overview | ✓ | ✓ | ✓ | ✓ | own/workspace | workspace |
| Activity tabs | ✓ | ✓ | ✓ | workspace | workspace metadata | workspace |
| Activity export | ✓ | ✓ | ✓ | ✗ | ✗ | ✗ |
| Trace drill-down | ✓ | ✓ | ✓ | workspace | own only | workspace metadata |
| Budgets view | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Budgets edit | ✓ | ✓ | ✗ | ✗ | ✗ | ✗ |
| Wallet | ✓ | ✓ | ✓ | ✗ | ✗ | ✗ |
| Wallet top-up | ✓ | ✓ delegated | ✗ | ✗ | ✗ | ✗ |
| Keys all | ✓ | ✓ | ✓ | workspace | own | workspace view |
| Keys create/rotate/revoke | ✓ | ✓ | ✗ | ✓ | own (create only where allowed by accepted spec) | ✗ |
| Notifications config | ✓ | ✓ | ✗ | ✗ | ✗ | ✗ |
| Workspace settings edit | ✓ | ✓ | ✗ | ✓ | ✗ | ✗ |
| Org settings | ✓ | ✓ | view | ✗ | ✗ | ✗ |
| Audit log | ✓ | ✓ | ✓ | ✗ | ✗ | ✗ |
| Operator pages | operator only | ✗ | ✗ | ✗ | ✗ | ✗ |

Exact capabilities are fixed by the accepted S1 capability matrix and the per-slice accepted Compass specs; this table is the IA target, not an authorization to write routes.

### 4.3 Shared design system and UX contracts (doc 07/08)

- **Components to extract/share:** filter bar with URL-persisted state and active chips; metric cards with value, delta, source badge, and row link; data tables; budget row with accessible progress bar; key row and one-time reveal modal; ledger table with signed tabular numerals; role-gated control; scope chip; empty/loading/error/403/404 states; confirmation dialog; auth forms; settings forms. `08_...UX_SPEC.md:68-117`.
- **Journeys J1–J8** from doc 08 (`08_...UX_SPEC.md:22-66`) are the acceptance scenarios: create key, rotate, revoke, set budget, top up wallet, invite member, investigate spend spike, review audit. Each Compass spec maps its journeys to tests/QA.
- **Truth and honesty:** every displayed number links to its source rows; estimated vs provider-reported is visible; no green where evidence is missing; empty is never rendered as zero; refusal names limit/scope/role; secrets appear once; dates in user timezone with UTC tooltip.
- **Accessibility:** WCAG 2.1 AA; keyboard reachable; visible focus; tables with headers; chart data table/summary; contrast ≥4.5:1; modal focus trap/Escape/return; reduced motion; a11y check count set in the accepted slice spec.
- **No new user-visible dependency or secret in assets:** customer app is static web assets; no admin key in customer browser storage; no competitor screenshots/appearance copied; no secret/token in URL or logs.

### 4.4 Auth, routes, and backend contract boundary

- Compass customer pages consume the account/auth/governance contract in doc 09 (`09_...API_SPEC.md` §3–§10): session cookie auth, tenant from session, `authorize(capability, resource)`, typed errors (`unauthenticated`, `forbidden`, `not_found`, `conflict`, `validation_error`, `rate_limited`), paginated lists, idempotency for money/identity POSTs, audit rows.
- Doc 09 endpoints are **Glasshouse backend slice contracts**, not Compass-owned routes. If a customer UI needs a contract change, the builder stops and requests it in the relevant Glasshouse slice spec; Compass does not add backend routes.
- Sign-up is not fully specified in doc 09 §3 (login/logout/me/invitations/sessions are listed). `C-WP-02` must define the sign-up/reset contract in its accepted scope spec and pair it with an accepted Glasshouse S1/appropriate slice; mark `PROPOSED — owner confirmation needed` until then.
- Customer app never calls operator `/admin/*` endpoints with `SABIROUTE_ADMIN_KEY` or OIDC operator credentials; operator console pages are never rendered for tenant roles.

---

## 5. Compass build slices (`C-WP-01`–`C-WP-10`)

> **Gate common to every slice:** owner-accepted `C-WP-xx` scope spec in `docs/planning/APPROVALS.md`; owner assigns any phase number at acceptance (AR-OD-A9); dependent Glasshouse slice(s) accepted and built; required decisions answered; flags remain false unless explicitly activated; no operator-console edits; no backend/schema/API changes outside an accepted Glasshouse slice. Each slice's spec must include page inventory, routes, role×page matrix, components, API dependency contract, states, a11y, tests, evidence path, rollback, and owner open items.

### C-WP-01 — Customer webapp foundation: shell, shared design system, route/IA registry

- **Objective/scope fence:** create the customer webapp's static foundation: separate customer asset bundle/customer shell, scope navigation, route/IA registry, shared design-system tokens/components, and honest empty/loading/403/404/error/disabled states. No live auth, no backend/database change, no operator-console edit, no copied competitor UI.
- **Pages/routes:** shell and route map for all customer page families in §4.1; auth page layout shells may be present but must not pretend to authenticate; when `cloud_account.enabled=false`, show an honest disabled/not-enabled state or hide customer nav per accepted spec—do not serve fake data.
- **Sources:** product synthesis `:52`; doc 07 §1–§8; doc 08 §1–§8; doc 09 §1–§2 conventions; mapping §1 (no customer frontend exists).
- **Dependencies:** **none required from Glasshouse for the static foundation** (S0 schema exists but is not needed for shell/components). If extracting components into `web/dashboard/`, that portion requires a Lantern wave and is excluded here.
- **Current buildability:** buildable now **only after** owner accepts a `C-WP-01` scope spec; no backend dependency.
- **Deliverables/evidence:** customer asset path and route namespace fixed; component library/tokens; route table; no-secret/no-admin-key scan; a11y automated checks; dark/light 1440/390 screenshots; tests proving operator `/admin/dashboard` unchanged and legacy hashes untouched; evidence under owner-approved path.
- **Gate:** accepted `C-WP-01` spec; no phase assigned by this blueprint.

### C-WP-02 — Authentication, sign-up, invitations, session and scope switcher

- **Objective/scope fence:** customer sign-in, sign-up, invitation acceptance, sign-out, session-expiry/step-up UX, org/workspace scope switcher, and auth guards. No operator OIDC/admin-key UI; no billing; no member administration beyond invitation acceptance (that is C-WP-07).
- **Pages/routes:** `/sign-in`, `/sign-up`, `/invitations/accept?token=...` [PROPOSED final paths in C-WP-01], auth-required redirect/return, scope switcher in shell.
- **Sources:** doc 07 §2/§5; doc 08 J6/J5-adjacent security UX; doc 09 §3; doc 04 personas/FR-A; CR-OD-R1, R2, R5; S1 scope spec (DRAFT).
- **Dependencies:** S0 (built) as schema foundation; **S1/G-WP-02** for sessions, role model, invitations, org/workspace identity; **WP-11** if sign-up attaches Free Pool allowance; sign-up/reset backend contract must be accepted in S1 or a named Glasshouse slice.
- **Current buildability:** page shells/components only after `C-WP-01`; **live login/sign-up/invitation/session/scope waits for accepted and built S1** (currently DRAFT, no code).
- **Deliverables/evidence:** contract tests against accepted S1 routes; role×route auth guards; session/CSRF/same-site behavior as accepted; no-secret scan; a11y and mobile screenshots; no admin key in customer storage.
- **Gate:** accepted `C-WP-02` + accepted/built S1 + owner answers (role names, auth method, invite authority, signup scope); no live UI until backend routes exist.

### C-WP-03 — Overview and Activity (customer analytics)

- **Objective/scope fence:** customer Overview and Activity tabs Overview/Trends/Explore with URL-persisted filters, source/provenance labels, trace drill-down from filtered rows, and org-role CSV export UI. No guardrails tab (S7 deferred), no operator routing/health pages, no fake zero.
- **Pages/routes:** `/` or `/overview`; `/activity?tab=overview|trends|explore`; read-only trace detail subview; export control gated to Owner/OAdmin/OViewer.
- **Sources:** doc 07 §2–§5/§7; doc 08 J7; doc 09 §10; doc 04 FR-E; synthesis promises; CR-OD-X1; C0 source metadata informational.
- **Dependencies:** S1 for auth/roles; S2 for tenant-scoped keys/filters; **S5/G-WP-07** for activity/analytics/trace data and export authorization; S3 only where budget context is displayed. Existing operator `/admin/usage` endpoints are not a customer contract.
- **Current buildability:** layout, filter bar, cards, tables, and honest empty/loading/error states can be built after `C-WP-01` against the doc 09 §10 contract; **live data/export waits for S5 accepted and built** (plus S1/S2).
- **Deliverables/evidence:** URL-state contract tests (tabs preserve filters; invalid params ignored); source/estimated labels; role-filtered data tests; CSV audit/export tests; J7 journey; a11y.
- **Gate:** accepted `C-WP-03` + accepted/built S1/S2/S5; OD-X1 export policy applied.

### C-WP-04 — Keys (customer tenant keys)

- **Objective/scope fence:** permission-aware customer Keys list/detail, create/reveal/rotate/revoke, model/provider allowlists, rate limit and key budget display/edit per accepted contracts. Secrets shown once then masked; no digest in DOM; no operator console write UI; TBR-14 route set untouched.
- **Pages/routes:** `/keys`, `/keys/{key_id}`; create/rotate reveal modal; confirmation for revoke.
- **Sources:** doc 07 §5/§3; doc 08 J1–J3, §3.4; doc 09 §5; doc 04 FR-B; FS-003; CR-OD-W7, R1/R2/R5/R6/R7; TBR-14 unchanged.
- **Dependencies:** S0 ownership columns built; **S1** for auth/roles; **S2/G-WP-03** for tenant-scoped key routes, key detail/last-used, role-aware routes, optional `allowed_providers`; S3 for workspace budget context only if the accepted UI shows it.
- **Current buildability:** page/component scaffolding after `C-WP-01`; **live key list/create/rotate/revoke waits for S1+S2 accepted and built**; customer writes require accepted `C-WP-04` scope and backend authorization, not TBR-14 flag.
- **Deliverables/evidence:** route×role matrix; cross-tenant 404; one-time secret tests; no secret/digest in DOM/log; provider/model allowlist validation; legacy key behavior unchanged; J1–J3.
- **Gate:** accepted `C-WP-04` + accepted/built S1/S2; TBR-14 unchanged; no new operator route.

### C-WP-05 — Budgets (customer workspace budgets)

- **Objective/scope fence:** customer Budgets page with interval-ordered workspace budgets, progress bars, reset time, edit/delete for Owner/OAdmin only, refusal explanations naming the limiting layer/interval; read-only for other roles. No guardrail policy container (S7 deferred), no plans/quota UI (S9 deferred).
- **Pages/routes:** `/budgets` (or `/spend/budgets` per doc 07); add/edit/delete confirmation states.
- **Sources:** doc 07 §5/§3; doc 08 J4, §3.3; doc 09 §6; doc 04 FR-C; CR-OD-C1–C4; AR-OD-A7/CR-OD-P1 (BYOK excluded).
- **Dependencies:** S1; S2; **S3/G-WP-04** for budget tables, ordering validation, evaluation order, typed 403 `budget_exceeded`, progress/reset data, budget threshold events if accepted.
- **Current buildability:** layout/progress/empty/error states after `C-WP-01`; **live budgets and refusal states wait for S3 accepted and built** (with S1/S2).
- **Deliverables/evidence:** interval-ordering validation UI; accessible progressbar; role edit tests; refusal copy matching backend error; J4 journey; a11y.
- **Gate:** accepted `C-WP-05` + accepted/built S1/S2/S3; CR-OD-C answers applied.

### C-WP-06 — Wallet & Billing UI plus public pricing/legal pages

- **Objective/scope fence:** customer wallet balance, append-only ledger table, top-up flow (Paystack redirect/return/verify pending/verified/failed states), invoices/receipts, low-balance messaging, billing profile display, and public pricing/legal/disclosure pages required before live money. No live checkout until legal text and Phase 20 gate are satisfied; no expiring credits; no auto-recharge; no plan/quota surfaces unless S9 is separately authorized.
- **Pages/routes:** `/wallet`, `/wallet/top-up`, `/wallet/invoices`, `/pricing`, `/terms`, `/refunds`, privacy disclosure link; billing profile in Settings (`/settings/billing`).
- **Sources:** doc 06 (money model, ledger, checkout, refunds); doc 07 §3/§5; doc 08 J5; doc 09 §7; doc 04 FR-D; D02; AR-OD-A1/A2/A4/A6; CR-OD-W1–W8, L1/L2/W5; synthesis §6.
- **Dependencies:** S1; S2; **S4a/G-WP-05** wallet/ledger/checkout/invoices/adjustments; **S4b/G-WP-06** owner-approved pricing/legal/disclosure text; Phase 20 → 58 → 59 order and AR-OD-A4 local/self-hosted gate; owner text/subprocessor approvals (conditional items).
- **Current buildability:** static layout and ledger/table components after `C-WP-01`; public pages may be laid out but **must not publish owner-unapproved legal copy**; **live balance/checkout/top-up waits for S4a + S4b + Phase 20 record + explicit flag activation**.
- **Deliverables/evidence:** ledger table/CSV role rules; integer micro-USD display; idempotency/replay UI states; refund/chargeback messaging; legal publication checklist; no secret/payment key in client; J5; a11y.
- **Gate:** accepted `C-WP-06` + accepted/built S1/S2/S4a/S4b + Phase 20 record + owner-approved legal text + flags activated only by owner.

### C-WP-07 — Members, roles, and core org/workspace/account settings

- **Objective/scope fence:** customer Members page (org/workspace roster, invite/resend/revoke, role assignment, remove/demote with last-owner and self-protection messaging), workspace/org general settings, and account profile/timezone settings. Advanced audit/management-key/security tabs are C-WP-10; privacy is C-WP-09; notifications is C-WP-08; billing profile is C-WP-06.
- **Pages/routes:** `/members`; `/settings`, `/settings/members`, `/settings/workspaces`, `/settings/account`; invitation dialog; role select; 403/404/conflict states.
- **Sources:** doc 07 §2/§5; doc 08 J6; doc 09 §4; doc 05 §1–§3/§5; doc 04 FR-A; CR-OD-R1/R5/R6/R7.
- **Dependencies:** S0 built; **S1/G-WP-02** for sessions, invitations, org/workspace/member role APIs; S2 for workspace scoping; **S10/G-WP-10** for any org setting/management/billing/security surface not delivered by S1—those remain in C-WP-10/C-WP-06 and are not faked here.
- **Current buildability:** tables/dialogs/forms after `C-WP-01`; **live roster/invitations/roles/settings wait for S1 accepted and built**; unsupported setting tabs remain disabled with honest explanation until their backend slice is accepted.
- **Deliverables/evidence:** role×action matrix; last-owner conflict tests; cross-tenant 404; audit row on writes; invitation expiry/revoke states; J6; a11y.
- **Gate:** accepted `C-WP-07` + accepted/built S1 (+ S2/S10 for any included settings); owner role/invite decisions applied.

### C-WP-08 — Notifications

- **Objective/scope fence:** customer notification channels, event subscriptions, recipients, delivery state, test send, masked webhook/email secrets, opt-out states. No email provider implementation in Compass; backend delivery belongs to S6.
- **Pages/routes:** `/notifications`; account notification settings within `/settings/account` per accepted spec.
- **Sources:** doc 07 §3/§5; doc 09 §8; doc 05 §8; doc 04 FR-F; CR-OD-N1/N2; FS-002.
- **Dependencies:** S1; **S6/G-WP-08** for channels/event config/delivery/test-send/FS-002 extension; email subprocessor owner approval.
- **Current buildability:** layout/masked-secret components after `C-WP-01`; **live channel config and delivery state wait for S6 accepted and built** (+ S1); no Slack UI in v1 unless owner revises.
- **Deliverables/evidence:** secret-mask tests; role config/view tests; delivery state/empty/error states; test-send audit; a11y.
- **Gate:** accepted `C-WP-08` + accepted/built S1/S6 + email subprocessor/conditional text approvals.

### C-WP-09 — Privacy settings and disclosure

- **Objective/scope fence:** workspace privacy settings UI (content logging opt-in default off, visibility, retention, ZDR requirement, allowed data collection) and customer-facing privacy/subprocessor disclosure page. Training/product-improvement opt-in stays held; no content logging UI that implies default-on.
- **Pages/routes:** `/privacy` (workspace settings + disclosure); `/settings/privacy` [PROPOSED route merge per C-WP-01]; linked from sign-up/checkout.
- **Sources:** doc 05 §7; doc 07 §2/§5; doc 09 §8; doc 04 FR-G; synthesis privacy promise; CR-OD-P2/P3/P5; owner legal sign-off.
- **Dependencies:** S1; **S8/G-WP-09** for privacy settings, content logging opt-in, retention, ZDR/data-collection enforcement; **S4b** for legal/disclosure text; owner legal sign-off; no default-on setting.
- **Current buildability:** settings form/empty states after `C-WP-01`; **live privacy enforcement and publication wait for S8 + legal sign-off**.
- **Deliverables/evidence:** default-off UI proof; opt-in audit/visibility states; ZDR/data-collection copy matches backend enforcement; no content in logs; disclosure approval record; a11y.
- **Gate:** accepted `C-WP-09` + accepted/built S1/S8 + legal sign-off; training stays held.

### C-WP-10 — Audit, exports, management keys and security settings

- **Objective/scope fence:** customer Audit viewer/export, scoped management-key UI per accepted contracts (no public `/api/v1` in v1), security/session settings, MFA placeholder only if owner keeps deferral, and remaining Settings tabs. No operator audit/admin console; no public management API; no secret readback.
- **Pages/routes:** `/audit`; `/settings/audit`, `/settings/management-keys`, `/settings/security`; export confirmation.
- **Sources:** doc 07 §3/§5; doc 08 J8; doc 09 §9/§4; doc 05 §1/§5; doc 04 FR-H; CR-OD-X1, M1, R3, R4.
- **Dependencies:** S1; S2; **S10/G-WP-10** for audit API/export, org settings, scoped management keys, security/session settings; S4a only for billing-profile links if shown.
- **Current buildability:** audit table/export/confirm components after `C-WP-01`; **live audit/export/management keys/security settings wait for S10 accepted and built** (+ S1/S2); OD-M1 keeps public API out.
- **Deliverables/evidence:** export authorization/audit tests; role matrix (Owner/OAdmin/OViewer read/export); no secret readback; cross-tenant 404; J8; a11y.
- **Gate:** accepted `C-WP-10` + accepted/built S1/S2/S10; OD-X1/OD-M1/R3/R4 applied.

---

## 6. Current state: what Compass can build now vs what must wait

### 6.1 Accepted/completed dependencies (as verified)

- **C0** is done at `e3c0730` (Glasshouse source typing; phase pending); no Compass UI dependency blocks on it.
- **S0** account persistence is **Accepted Phase 58** and **BUILT** in the working tree (uncommitted), gate PASS. It provides tables/store only; **no API route and no UI**.
- **S1** is **DRAFT — NOT ACCEPTED**; no S1 code. Therefore live auth/session/roles/org/member APIs are unavailable.
- **S2–S10** have no accepted scope specs and no build; S7/S9/S15 remain deferred/conditional.
- **Lantern Wave 1** is accepted and implemented uncommitted, unchanged; Wave 2 accepted/build instruction given; both are operator-console work and are not Compass build runs.
- **Compass customer webapp:** no code exists in this tree. No Compass slice is accepted.

### 6.2 Buildability table

| Work item | Buildable now after accepted Compass spec? | Must wait for |
|---|---|---|
| Customer shell, route/IA registry, shared design system/components, honest disabled/empty/error states (`C-WP-01`) | **Yes — frontend-only**, subject to accepted `C-WP-01` spec; no Glasshouse backend dependency. | Owner `C-WP-01` scope-spec acceptance; route namespace/asset-path confirmation. |
| Auth page shells/layout (`C-WP-02` layout only) | Yes, after `C-WP-01`; must not imply live login. | Live sign-in/up/invitation/session: accepted/built S1 (and signup contract/Free Pool decision if applicable). |
| Overview/Activity layout, filters, cards, tables, empty/error states (`C-WP-03`) | Yes as contract-shaped UI, no fake data. | Live data/export/trace drill: accepted/built S1 + S2 + S5. |
| Keys page layout/reveal modal/forms (`C-WP-04`) | Yes as contract-shaped UI. | Live key reads/writes: accepted/built S1 + S2; CR-OD-W7 applied. |
| Budgets layout/progress/forms (`C-WP-05`) | Yes as contract-shaped UI. | Live budget data/write/refusal: accepted/built S1 + S2 + S3. |
| Wallet/Billing layout and public page shells (`C-WP-06`) | Layout only; no live money. Legal copy requires owner approval. | Live balance/ledger/checkout: accepted/built S4a + S4b, Phase 20 record, flag activation; legal text/subprocessor approvals. |
| Members/roles/settings forms (`C-WP-07`) | Layout/form components after `C-WP-01`. | Live roster/invitations/roles/settings: accepted/built S1 (+ S10 for tabs beyond S1). |
| Notifications layout/masked-secret forms (`C-WP-08`) | Yes as contract-shaped UI. | Live channels/delivery/test send: accepted/built S1 + S6; email subprocessor approval. |
| Privacy settings/disclosure layout (`C-WP-09`) | Layout after `C-WP-01`; no default-on claim. | Live privacy/ZDR/content-logging and disclosure publication: accepted/built S1 + S8 + legal sign-off. |
| Audit/export/management keys/security layout (`C-WP-10`) | Yes as contract-shaped UI. | Live audit/export/management keys/security: accepted/built S1 + S2 + S10. |
| Guardrails tab, plans/quotas UI, BYOK UI | **No — deferred/out of v1.** | Explicit owner revision of S7/S9/CR-OD-P1 plus accepted backend/UI scope specs. |
| Operator console pages/changes | **No — Lantern only.** | Accepted Lantern wave (`L-WP-*`) and TBR-19 gate; shared extraction only via that route. |

**Bottom line:** Compass can start a customer-frontend-only foundation slice now **once the owner accepts its Compass scope spec**, because the shell/shared components need no Glasshouse API. Everything that reads or mutates tenant data must wait for the relevant accepted/built Glasshouse slice (starting with S1), and every slice remains formally unaccepted until recorded by the owner.

---

## 7. Decision traceability

### 7.1 Compass slice → decisions and backend dependencies

| Compass slice | Glasshouse dependency | Primary decisions / references | Notes |
|---|---|---|---|
| C-WP-01 | None (static frontend); operator extraction needs Lantern wave | CR-OD-G1/G2; AR-OD-A9; product synthesis `:52`; doc 07/08 | Customer-only design system and shell; no operator console edits. |
| C-WP-02 | S0; **S1**; WP-11 if signup Free Pool | CR-OD-R1, R2, R3, R4, R5, R7; CR-OD-U1; AR-OD-A9/A8 | Role names/session method/invite authority; SCIM defer; MFA placeholder. |
| C-WP-03 | S1; S2; **S5**; C0 informational | CR-OD-X1; CR-OD-U1; AR-OD-A1; AR-OD-A9 | Export org roles only/audited; no guardrails until S7. |
| C-WP-04 | S1; S2 | CR-OD-W7; CR-OD-R1/R2/R5/R6/R7; CR-OD-U1; TBR-14 unchanged | TBR-14 operator route set unchanged; customer key UI consumes S2. |
| C-WP-05 | S1; S2; **S3** | CR-OD-C1–C4; CR-OD-P1/AR-OD-A7; CR-OD-U1; AR-OD-A9 | BYOK excluded; typed `budget_exceeded`; interval order. |
| C-WP-06 | S1; S2; **S4a; S4b**; Phase 20 | AR-OD-A1, AR-OD-A2/CR-OD-W2, AR-OD-A4, AR-OD-A6; CR-OD-W1–W8, L1/L2/W5; D02 | ROUND_HALF_UP; min $5; included credit deferred; legal before money; flags off. |
| C-WP-07 | S1; S2; S10 for advanced tabs | CR-OD-R1/R5/R6/R7; CR-OD-U1; AR-OD-A9 | Last-owner/self-protection; role-gated controls; no unsupported tabs. |
| C-WP-08 | S1; **S6** | CR-OD-N1–N3; CR-OD-L3/X3 (subprocessor text); CR-OD-U1 | Email + FS-002 custom webhook; Slack later; subprocessor approval. |
| C-WP-09 | S1; **S8**; S4b legal | CR-OD-P2, P3 (held), P5; CR-OD-L1/L3; CR-OD-X2 | Default off; training held; legal sign-off. |
| C-WP-10 | S1; S2; **S10** | CR-OD-X1; CR-OD-U1; CR-OD-M1; CR-OD-R3/R4; AR-OD-A9 | Audit/export, scoped management keys; no public `/api/v1`; SCIM/MFA defer/placeholder. |

### 7.2 Competitive findings → Compass slice (feature inventory/gap analysis)

| Capability (feature IDs) | Compass slice / disposition | Rationale |
|---|---|---|
| Org → workspace → member → roles; invitations; member views (F-01–F-08, F-12, F-14, F-18) | `C-WP-02`/`C-WP-07`; backend S0/S1/S2/S10 | Adopt hierarchy and team governance; own six-role set; not plan-gated; persistence exists only as S0 tables. |
| Workspace budgets + interval ordering + named refusal (F-31/32/58) | `C-WP-05`; backend S3 | Adopt single evaluation order and typed 403 naming broadest interval. |
| Activity Overview/Trends/Explore + URL filters + drill-down (F-36–F-39/42/43) | `C-WP-03`; backend S5 | Adopt read-only on existing telemetry; guardrails later; no operator routing pages. |
| Wallet/ledger/top-ups/checkout/never-expiring credit/legal (F-21/24/26/27/29/30/34, F-69/70/73) | `C-WP-06`; backend S4a/S4b | At-cost integer micro-USD, Paystack, verified checkout, legal before money; no expiring credit. |
| Key lifecycle + allowlists + rate limits (F-13/15/19/51) | `C-WP-04`; backend S2 + existing routes | Keep digest-only, one-time secret, tenant-scoped; `allowed_providers` per CR-OD-W7; TBR-14 operator semantics unchanged. |
| Notifications email/custom webhook (F-53/54/56) | `C-WP-08`; backend S6 | Email + FS-002 custom webhook; Slack later; subprocessor approval. |
| Privacy default not storing content, opt-in logging, ZDR, disclosure (F-49/63/69/70) | `C-WP-09`; backend S8 + S4b | Adopt default-off; ZDR fail-closed; training held; legal disclosure. |
| Guardrails policy container (F-57) | **Deferred; no Compass tab** | Reuse per-key fields first; S7 requires explicit owner opt-in. |
| Plans/quotas (F-22/25) | **Deferred; no Compass plans UI** | Owner must opt into S9; no expiring plan credits; pricing page only D02 copy. |
| Management keys/audit/export (F-17/18/43) | `C-WP-10`; backend S10 | No public `/api/v1` in v1; audit export org roles only/audited. |
| Shared design system/accessible states (F-74 operator pattern; G-21/G-22) | `C-WP-01` | Shared customer components; operator polish remains Lantern. |
| BYOK credential plane (F-60) | **Out of v1**; no Compass UI | CR-OD-P1 default no; S15 conditional only if owner revises. |

### 7.3 Source authority per slice

- `C-WP-01`: doc 07 ± doc 08; product synthesis `:52`; doc 04 §8–§9 principles; mapping §1.
- `C-WP-02`: doc 09 §3; doc 04 personas/FR-A; doc 07 §5; doc 08 §6; S1 spec when accepted.
- `C-WP-03`: doc 09 §10; doc 07 §2–§5; doc 08 J7; doc 04 FR-E; S5 spec when accepted.
- `C-WP-04`: doc 09 §5; doc 08 J1–J3; doc 04 FR-B; doc 05 §4; S2 spec when accepted.
- `C-WP-05`: doc 09 §6; doc 08 J4; doc 04 FR-C; doc 05 §2; S3 spec when accepted.
- `C-WP-06`: doc 06; doc 09 §7; doc 08 J5; doc 04 FR-D; doc 05 §1/§5; S4a/S4b specs when accepted.
- `C-WP-07`: doc 09 §4; doc 08 J6; doc 04 FR-A; doc 05 §1–§3; S1 (and S10 where applicable) specs.
- `C-WP-08`: doc 09 §8; doc 05 §8; doc 04 FR-F; S6 spec.
- `C-WP-09`: doc 09 §8; doc 05 §7; doc 04 FR-G; S8 spec; S4b text.
- `C-WP-10`: doc 09 §9/§4; doc 08 J8; doc 04 FR-H; doc 05 §1/§5; S10 spec.

---

## 8. Verification and completion protocol

### 8.1 Commands (run from repo root; `.venv` as present)

```bash
# Existing backend + contract suites (replace/adjust exact files as the accepted slice names them)
./.venv/bin/python -m pytest tests -q -p no:cacheprovider --ignore=tests/test_harness_conformance_r2b.py

# Static checks
./.venv/bin/ruff check .
./.venv/bin/mypy src

# Customer webapp JS syntax check — path fixed by C-WP-01 accepted spec [PROPOSED]
node --check web/compass/<customer-app>.js

# Compass browser/a11y check — use the accepted customer URL, not the operator console URL [PROPOSED]
node scripts/<compass-a11y-check>.mjs --url <accepted-customer-url>
```

No secret or environment value is committed; use owner-provided test env only. Operator-console checks (`web/dashboard/`, `scripts/phase15_a11y_tree_verify.mjs`) gate Lantern waves, not Compass customer pages.

### 8.2 Per-slice gate checklist

- [ ] Accepted `C-WP-xx` scope spec in `docs/planning/APPROVALS.md`; owner assigned any phase at acceptance (AR-OD-A9); no phase invented by blueprint.
- [ ] Dependent Glasshouse slice(s) accepted and built; their gate evidence recorded; flags remain off unless explicitly activated.
- [ ] Required owner decisions/text/subprocessor approvals recorded; no re-asking of answered decisions.
- [ ] Customer UI only: no backend/schema/API changes, no operator `web/dashboard/` changes, no TBR-14 changes; if a backend change is needed, stop and route it through an accepted Glasshouse spec.
- [ ] Tests: slice-specific unit/contract/route×role/cross-tenant 404/audit/secret-scan; full suite green (excluding known pin-drift `test_harness_conformance_r2b.py` only if still pre-existing and documented).
- [ ] `ruff check .` clean; `mypy src` clean; `node --check` clean for customer JS.
- [ ] Flags-off proof: `cloud_account.enabled`, `billing.enabled`, `console.writes_enabled`, `source_typing.enabled` remain default; gated routes 403/absent; no admin key in customer storage/URL.
- [ ] For UI: a11y checks pass (count recorded in accepted spec); dark/light 1440 px and 390 px screenshots; J1–J8 journeys covered where applicable; no fake zero/estimated mislabel.
- [ ] Evidence paths recorded; rollback note; owner status sign-off (owner act, never builder edit).

### 8.3 COMPLETED ledger protocol (append in the slice evidence/status record; owner records final declarations in `APPROVALS.md`/`PHASE_MAP.md`)

| Slice | Operation / Run ID | Spec accepted (date/ref) | Commands run | Evidence path(s) | Gate result | Date | Notes |
|---|---|---|---|---|---|---|---|
| C-WP-01 | Compass / `C-WP-01` | PENDING — no Compass scope spec accepted | | | PENDING | | First proposed; no backend dependency |
| C-WP-02 | Compass / `C-WP-02` | PENDING | | | PENDING | | waits S1; signup contract open |
| C-WP-03 | Compass / `C-WP-03` | PENDING | | | PENDING | | waits S1/S2/S5 |
| C-WP-04 | Compass / `C-WP-04` | PENDING | | | PENDING | | waits S1/S2 |
| C-WP-05 | Compass / `C-WP-05` | PENDING | | | PENDING | | waits S1/S2/S3 |
| C-WP-06 | Compass / `C-WP-06` | PENDING | | | PENDING | | waits S4a/S4b + Phase 20 + legal |
| C-WP-07 | Compass / `C-WP-07` | PENDING | | | PENDING | | waits S1 (+S10 for advanced tabs) |
| C-WP-08 | Compass / `C-WP-08` | PENDING | | | PENDING | | waits S1/S6 + subprocessor |
| C-WP-09 | Compass / `C-WP-09` | PENDING | | | PENDING | | waits S1/S8 + legal |
| C-WP-10 | Compass / `C-WP-10` | PENDING | | | PENDING | | waits S1/S2/S10 |
| C0 | Glasshouse (reference only) | Accepted 2026-12-22 — `APPROVALS.md:1308`; phase pending | committed `e3c0730`; prior reported suite 5042 passed/11 skipped | commit `e3c0730`; `tests/test_c0_source_typing.py` | BUILT | 2026-12-22 | not a Compass webapp slice; unmerged/unpushed |
| S0 / G-WP-01 | Glasshouse (reference only) | Accepted 2026-12-22 — Phase 58 — `APPROVALS.md:1326`; spec `:4` | full suite excl pin-drift 5076 passed/11 skipped; focused 173 passed; PG 20 passed; ruff/mypy clean; rollback proof | `artifacts/operation-glasshouse-wp01-s0-2026-12-22/` | PASS / BUILT | 2026-12-22 | uncommitted on `e3c0730`; no route/UI; not a Compass slice |
| L-WP-05 / L-WP-06A | Lantern Wave 1 (reference only) | Accepted 2026-12-22 — `APPROVALS.md:1265` | targeted 124 passed; dashboard-reading 198 passed; full suite 5070 passed/2 pre-existing failures/11 skipped; ruff clean; mypy 356 files; node check OK; a11y 19/19; live harness 0 console errors/0 failed admin reads | `artifacts/phase15-wave1-2026-12-22/LEDGER.md`; shots/a11y JSON | GATE PASS | 2026-12-22 | operator console only; uncommitted; unchanged; not a Compass slice |
| L-WP-04 / L-WP-03 | Lantern Wave 2 (reference only) | Accepted 2026-12-22 — `APPROVALS.md:1289`; build instruction given | see separate Lantern ledger/record (not verified by this blueprint) | `docs/planning/APPROVALS.md:1289-1303` | SEE LANTERN RECORD | 2026-12-22 | operator console only; not a Compass slice |

**Ledger rules:** append rows; never rewrite history; a slice is COMPLETE only when its gate evidence passes and its own owner acceptance entry exists. Operation Compass is COMPLETE only when every non-conditional `C-WP-01`–`C-WP-10` slice is COMPLETE and the owner records the final declaration in `APPROVALS.md`/`PHASE_MAP.md`. Lantern and Glasshouse completion are separate; conditional S7/S9/S15 remain COMPLETE-as-deferred only when the owner records deferral.

### 8.4 Completion rules

- Green tests are not acceptance; owner records acceptance and phase assignment.
- Do not claim a Compass slice works live when its Glasshouse dependency is only proposed/DRAFT or a flag is off; state "contract-shaped UI; live data/write waits for Sx" honestly.
- Do not mark an operator console surface as Compass-complete; Lantern waves have their own gates and ledger.

---

## 9. Contradictions and errata

| # | Conflict / issue | Sources | Resolution / winner | Effect |
|---|---|---|---|---|
| 1 | Rounding: HALF_EVEN recommendation vs HALF_UP; wallets.py currently uses `to_integral_value()` then negative check | doc 06 §2.1; CR-OD-W2; AR-OD-A2; `13...md` E-2; `billing/wallets.py:23-24`; `margins.py:95-97` | **ROUND_HALF_UP everywhere**; ROUND_HALF_EVEN withdrawn; negative check before conversion; no code change yet — future S4a | `C-WP-06` must display/reflect the backend's HALF_UP behavior; Glasshouse S4a changes backend. |
| 2 | Sequencing: architecture blueprint money-before-tenancy vs research tenancy-before-money | register C-02; AR-OD-A8; Glasshouse brief | **C0 → S0(G-WP-01) → S1 → S2 → S3 → S4a/S4b → S5/S6/S8/S10 → rest; ledger at/after S3/WP-04** | Compass slice order follows its dependencies; backend order remains Glasshouse. |
| 3 | Phase 20 gate status: assumed open vs confirmed local/self-hosted only | register C-03; AR-OD-A4; `13...md` §1 | **AR-OD-A4 answered: gates stay false; local/self-hosted only; public exposure declined**; legal text before live money | `C-WP-06` live money waits Phase 20 record + S4b + flags activation. |
| 4 | `OD-A1` identifier collision | register C-04 | Use `CR-OD-*` / `AR-OD-A*`; source registers unchanged | Blueprint uses prefixed IDs. |
| 5 | Count "34 decisions" vs 32 original; unresolved count 48 | README/register §11; doc 13 §4 | **32 original + 7 new CR + 9 AR = 48**, all answered in register v1.2 | Record 48, no re-ask; 6 conditional on owner text/subprocessor approval. |
| 6 | C0 status/scope: legacy approval wording calls C0 "first Operation Compass slice"; branch name says Compass; actual scope is Glasshouse source typing | `APPROVALS.md:1308-1321`; `C0_SOURCE_TYPING_SCOPE_SPEC.md`; owner scope correction 2026-12-22 | **C0 is an accepted Glasshouse backend slice, committed `e3c0730`; branch name and legacy wording are misnomers; no Compass build slice is C0** | Do not cite C0 as Compass's own build run; do not edit APPROVALS to "fix" wording without authority. |
| 7 | S0 status: old blueprint said DRAFT/no phase; current spec/APPROVALS say Accepted Phase 58 and ledger says BUILT uncommitted | `S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md:4`; `APPROVALS.md:1326`; `artifacts/.../COMPLETED_LEDGER.md:6` | **S0 is accepted Phase 58, built uncommitted, no commit; still no API/UI route**; S1 is now the DRAFT blocker | Compass can rely on S0 schema only; live customer UI waits S1+. |
| 8 | TBR-14 route count: Compass/briefs say "six routes"; APPROVALS says "seven existing key-lifecycle routes"; actual route list has more read/write key paths | user/briefs; `APPROVALS.md:236`; `src/sabiroute/api/admin.py:1326-1855` | **Accepted TBR-14 scope text/route list governs for the operator console; no new route, no expansion; count discrepancy flagged to owner** | `C-WP-04` customer keys consume S2, not TBR-14; do not invent "six" as a route count. |
| 9 | WP ID collisions: Glasshouse `WP-01..WP-15`, Lantern `WP-01..WP-11`, old Compass `S0–S10` | Glasshouse brief §3; Lantern brief §3; old Compass blueprint | **Three-operation IDs:** `G-WP-xx`/`G-C0` Glasshouse, `L-WP-xx` Lantern, `C-WP-xx` Compass; `S0–S10` are Glasshouse planning labels only. | Blueprint labels all three explicitly; no L/G ID presented as Compass's own. |
| 10 | Doc 10 S4 single slice vs Glasshouse S4a/S4b split | doc 10 §S4; Glasshouse brief; readiness matrix | **Glasshouse/readiness wins**: S4a wallet/checkout/backend = `G-WP-05`; S4b legal/pricing/disclosure = `G-WP-06`; legal before live money | `C-WP-06` depends on both; legal text is separate gate. |
| 11 | Doc 10 S0/S1/S2 labels vs current S0 rename/WP-01 collision | TBR-19 `WP-01` vs research `WP-01` | S0 spec disambiguation: S0 = account persistence; TBR-19 WP-01 = Lantern corrective fix | Use slice names + run IDs. |
| 12 | Baseline counts stale: doc 04 baseline `d69e799`/380 test files/21 pages vs current branch | docs 04/10/11; current tree | **Current tree verified**: 21 operator `VIEWS` (`dashboard.js:145`), hash route `:6106`, 44-line shell, 6,265-line JS, 2,055-line CSS; S0 revisions `0010/0011` (`store.py:496`, `:501`) | Update slice specs; do not cite stale line counts. |
| 13 | Old blueprint conflated Compass with Glasshouse/Lantern: called S0–S10 Compass slices, put auth pages as additive operator-console hash routes, and called Wallet pages "Glasshouse UI" | prior `OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md`; owner scope correction 2026-12-22; `SABIROUTE_PRODUCT_SYNTHESIS.md:52` | **Current owner direction wins:** Compass owns the customer webapp and `C-WP-01`–`C-WP-10`; Glasshouse owns backend S0–S10/`G-WP`; Lantern owns operator console/`L-WP`; customer app is a separate surface, not additive operator hashes. | This rewrite supersedes the old framing; operator console remains operator-only. |
| 14 | `cloud_account.enabled` vs setting catalog name `cloud_plane_enabled` | doc 05 S-WS-09; config/code verified flags | **Actual code flag is `cloud_account.enabled`**; setting catalog name is explanatory only; system/operator-only, never UI-editable | Compass reads/displays disabled state; never toggles it. |
| 15 | Existing operator console already shows keys/webhooks/overview; risk of treating those as customer pages | `web/dashboard/` 21 views; doc 07 §7; synthesis `:52` | **Operator console stays operator-only behind admin key/OIDC; customer pages are new and role-filtered; shared components extracted, not reused pages** | `C-WP-03`/`04`/`08`/`10` do not bind customer users to `/admin/dashboard`. |

---

## 10. Coding-agent execution protocol

### 10.1 Kickoff card (for a Compass slice)

```text
Operation: Operation Compass — customer-facing cloud webapp only (not operator console; not Glasshouse backend).
Branch / HEAD: feat/operation-compass-c0-source-typing @ e3c0730; no branch, commit, merge, rebase or push.
Scope: only the owner-accepted C-WP-xx slice in docs/planning/APPROVALS.md; do not edit APPROVALS.md, PHASE_MAP.md, accepted docs/specs, operator web/dashboard/, Glasshouse backend/schema/API, or tests outside the accepted slice.
Current state: C0 done e3c0730 (Glasshouse); S0 accepted Phase 58, built uncommitted (no route/UI); S1 DRAFT-NOT ACCEPTED; S2–S10 proposed; S7/S9/S15 deferred/conditional; Lantern Wave 1 unchanged/operator-only; no customer UI code.
Gate: accepted C-WP-xx spec + owner-assigned phase (if any) + dependent G-WP slices accepted/built + required owner text/subprocessor approvals.
Dependencies: C-WP-01 none; C-WP-02 S1; C-WP-03 S1/S2/S5; C-WP-04 S1/S2; C-WP-05 S1/S2/S3; C-WP-06 S1/S2/S4a/S4b/Phase20; C-WP-07 S1 (+S10); C-WP-08 S1/S6; C-WP-09 S1/S8; C-WP-10 S1/S2/S10.
Commands: ./.venv/bin/python -m pytest tests -q -p no:cacheprovider --ignore=tests/test_harness_conformance_r2b.py ; ./.venv/bin/ruff check . ; ./.venv/bin/mypy src ; node --check web/compass/<customer-app>.js (path fixed by C-WP-01 spec) ; accepted customer a11y check.
Stop if: C-WP spec missing/DRAFT; dependent Glasshouse slice not accepted/built; conditional text/subprocessor approval absent; flag activation required without owner instruction; a change would touch operator console/Glasshouse backend without an accepted slice; dirty protected files would be touched; phase number invented; customer UI would use operator admin key/OIDC or fake data.
```

### 10.2 Read order for a builder starting a slice

1. This blueprint §1–§3, the page/role map §4, and the slice contract §5.
2. `CONSOLIDATED_OWNER_DECISION_REGISTER.md` §0 (answers/residuals) and doc 11 §4–§9 only for the slice's decisions.
3. The slice's accepted `C-WP-xx` scope spec (when present), the relevant Compass docs 04–09 sections named in §7.3, and the dependent Glasshouse slice spec/status.
4. Verified code anchors in §1 and the slice's customer files; read tests before editing.
5. If an answer/source is silent, stop and add a **PROPOSED — owner confirmation needed** note to the slice spec draft; do not invent a setting, route, status code, or schema constraint.

### 10.3 Work method

- **One Compass slice at a time.** Do not start the next slice until the current gate passes and its acceptance/status entry exists; do not batch slices.
- Preserve dirty working-tree changes; never switch branch, commit, merge, rebase, or push without explicit owner instruction. Keep C0 commit `e3c0730`; keep S0/S1/Wave specs and artifacts as found.
- **Frontend only:** Compass edits customer webapp assets, Compass docs/tests. Backend/schema/API belongs to Glasshouse accepted specs; operator console belongs to Lantern accepted waves. Do not touch `web/dashboard/` or `src/sabiroute/` for a Compass slice.
- Customer app must be a separate static surface with its own route namespace; never serve customer pages from the operator console mount or expose admin-key flows to tenants.
- Server enforces authorization; UI reflects; never show fake zeros or unapproved legal text; secrets shown once/masked; no content logging default-on.
- For UI slices: follow the accepted customer UI stack (static, no secret-bearing build artifact); no new user-visible dependency unless accepted; add a11y checks and dark/light 1440/390 screenshots; verify operator `/admin/dashboard` remains unchanged.
- If a slice would require changing an accepted invariant, TBR-14 route set, flag default, Glasshouse contract, or accepted doc: **stop and ask the owner**; record as `PROPOSED — owner confirmation needed`, isolated from the rest.

### 10.4 Evidence and reporting

- Store evidence under the slice's accepted evidence path (or `artifacts/operation-compass/<slice>/` if the owner approves `[PROPOSED — owner confirmation needed]`); include test logs, contract/screenshot/a11y JSON, flag-off proof, no-secret scan, no-operator-diff proof, rollback note.
- Fill the COMPLETED ledger row; mark status honestly (`PENDING`, `DEFERRED`, `BLOCKED`, `COMPLETE`); never claim COMPLETE without owner acceptance entry.
- Final report to owner: file path, sections changed, slices covered, checks run, open `[BE-check]`/owner items, and explicit statement that no implementation/code/schema/test/config edits were made outside the blueprint.

---

**End of blueprint draft. No implementation, no code/schema/test/config change, no branch/commit/merge/rebase/push, no new phase number, and no edit to `APPROVALS.md`, `PHASE_MAP.md`, accepted docs, or specs was performed by this file's author.**
