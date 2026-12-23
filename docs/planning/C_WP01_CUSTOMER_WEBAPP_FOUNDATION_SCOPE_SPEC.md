# C-WP-01 — Customer webapp foundation scope spec (for owner acceptance)

**Name disambiguation:** this is **Operation Compass `C-WP-01`**, the first Compass build slice (customer-facing cloud webapp foundation). It is not Operation Glasshouse `G-WP-01` / S0 account persistence, not Operation Lantern `L-WP-01` or any TBR-19 wave, and not a backend slice. Compass build slices are `C-WP-01`–`C-WP-10`; Glasshouse owns backend `G-WP-*` and Lantern owns the operator console `L-WP-*` (`docs/planning/OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md:9`, `:93-103`, `:197-205`).

**Status:** Accepted (2026-12-22, owner) — Phase 78; recorded in `docs/planning/APPROVALS.md` (“Operation Compass C-WP-01 — Customer webapp foundation”). Implementation is authorized by the owner's C-WP-01 build instruction.
**Date:** 2026-12-22 · **Owner:** SabiRoute owner
**Base:** `main @ d69e799` (only base branch, CR-OD-G2); current branch `feat/operation-compass-c0-source-typing` @ `e3c0730`, with uncommitted C0/S0/S1 spec and Lantern Waves 1–2 work preserved. `feat/sabiroute-routing-foundation` is stale, not used.
**Phase (owner-assigned 2026-12-22, AR-OD-A9):** Phase 78 (accepted; originally proposed as the next free number after SCIE 64–77, `docs/planning/PHASE_MAP.md:156`). `PHASE_MAP.md` is not edited by this slice.
**Planning track:** Operation Compass `C-WP-01` first (blueprint §4 `C-WP-01`, `:197-205`); it has **no Glasshouse backend dependency** and creates no API route. Live auth and data consume Glasshouse S1+ in later Compass slices.
**Decisions applied:** CR-OD-G1 (accepted repo docs govern), CR-OD-G2 (`main @ d69e799` only base; no git action without instruction), CR-OD-A1 (per-slice accepted scope spec; Compass planning track), AR-OD-A9 (phase at acceptance), CR-OD-R1/R2/R5 (role names, auth method, invite authority referenced only for the auth-shell boundary — not implemented here), plus `SABIROUTE_PRODUCT_SYNTHESIS.md:52`, research docs 04/07/08/09, and consolidated register §0.1.
**Effort:** estimate, not a measurement: 2–3 ideal days.

---

## 1. Goal

Create the **static, zero-build foundation for the customer-facing SabiRoute cloud webapp**: a separate customer shell, shared customer design-system primitives, the route/IA registry for the customer tenancy pages, static non-submitting auth page shells, and honest disabled/empty/loading/403/404/error states.

Done means: `web/compass/` contains a separate static customer shell and design-system assets with no network calls, no admin key, no operator-console reuse, and no backend changes; every customer route in the IA target resolves through one route registry and renders an honest foundation state; auth pages are labelled shells with no live authentication; static, route-registry, and accessibility tests pass; the operator console (`web/dashboard/`) and Glasshouse backend (`src/sabiroute/`) are byte-unchanged; and the owner has recorded acceptance before any implementation began.

**This slice does not make any customer page live.** It has no Glasshouse backend dependency, no API call, no database change, no flag flip, and no live data. `cloud_account.enabled` and all other flags stay false/default; the shell defaults to an honest disabled/unwired state.

## 2. Verified starting point (current tree)

| Fact | Evidence |
|---|---|
| Repo state | Branch `feat/operation-compass-c0-source-typing`, HEAD `e3c0730`, base `main @ d69e799`; uncommitted C0/S0/S1 spec, Lantern Wave 1/Wave 2, and other owner work preserved; no branch/commit/merge/rebase/push. |
| Operator console (Lantern surface, do not edit) | Static zero-build console mounted at `/admin/dashboard`; `web/dashboard/index.html` is 44 lines; `web/dashboard/dashboard.js` is 6,504 lines and `web/dashboard/dashboard.css` is 2,191 lines; 21 operator views in `VIEWS`; hash routing reads `#<view-id>` with fallback to `overview`. Evidence: `src/sabiroute/api/dashboard.py:29`, `:41-52`; `web/dashboard/index.html`; `web/dashboard/dashboard.js:145`, `:6106`. |
| Other existing static surfaces | SabiChat is separate at `web/index.html` (74 lines) / `web/app.js` (518 lines), mounted at `/app` (`src/sabiroute/main.py:565`); `web/dashboard/landing.html:13` labels itself `demo surface · not the live console`; `mount_dashboard` is called at `src/sabiroute/main.py:568`. |
| Customer webapp | **Absent.** `web/` contains only `web/app.js`, `web/index.html`, `web/styles.css`, and `web/dashboard/{landing,styles,dashboard.*}`; `web/compass/` does not exist; no `/portal` mount was found in `src/`, `tests/`, or `web/` (existing `/admin/portal` tests are operator/Lantern surfaces). |
| S0 account persistence (Glasshouse) | Accepted 2026-12-22, **Phase 58** (`docs/planning/S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md:4`; `docs/planning/APPROVALS.md:1326`); built uncommitted in working tree (`artifacts/operation-glasshouse-wp01-s0-2026-12-22/COMPLETED_LEDGER.md:6`); revisions `0010-s0-account-tenancy` and `0011-s0-api-key-ownership` (`src/sabiroute/security/store.py:496`, `:501`); `SqlTenancyStore` (`src/sabiroute/security/tenancy_store.py:313`), `open_tenancy_store` (`:671`); no route/UI/request-path import. |
| S1 auth/roles (Glasshouse) | Accepted (2026-12-22, owner) — Phase 58 (`docs/planning/S1_SESSIONS_AUTH_SCOPE_SPEC.md:4`; `docs/planning/APPROVALS.md:1344-1363`); S1 work is untouched by C-WP-01; C-WP-01 implements no live auth and consumes no backend route. |
| Flags default-off | `ConsoleSettings.writes_enabled=False` (`src/sabiroute/config/models.py:699`); `BillingSettings.enabled=False` (`:987-997`); `FreePoolSettings.enabled=False` (`:1000-1006`); `CloudAccountSettings.enabled=False` (`:1009-1018`); top-level defaults include `source_typing`, `cloud_account`, `billing`, `free_pool` (`:1154-1156`). C-WP-01 changes none of them. |
| Customer surface contract | Tenancy pages are new customer pages; the 21-page operator console stays operator-only and is not reused for customers; shared components are extracted so both surfaces look like one product (`docs/research/dashboard-synthesis-2026-12-21/SABIROUTE_PRODUCT_SYNTHESIS.md:52`). IA routes/nav: `07_SABIROUTE_DASHBOARD_INFORMATION_ARCHITECTURE.md:20-63`; page inventory `:69-86`; URL/filter contract `:88-95`; role visibility `:97-118`; empty/loading/error states `:121-132`; operator compatibility `:134-140`. |
| UX/component/a11y contract | Components and states `08_SABIROUTE_DASHBOARD_UX_SPEC.md:68-99`; WCAG 2.1 AA `:101-110`; microcopy `:112-118`; security UX `:121-128`; account-plane-disabled state `:132-134`; journeys J1–J8 `:20-66`. |
| API/boundary contract | Conventions `09_SABIROUTE_ACCOUNT_AND_GOVERNANCE_API_SPEC.md:9-28`; error taxonomy `:30-44`; auth/session endpoints `:46-59`; API routes are Glasshouse backend contracts, not Compass-owned; no admin key/OIDC operator credentials in customer UI. |
| Product scope/personas | Personas `04_SABIROUTE_ACCOUNT_AND_DASHBOARD_PRODUCT_SPEC.md:29-43`; scope `:44-64`; target entities/role model/tenancy `:97-136`; FR-A–FR-H `:138-191`; acceptance criteria `:231-240`. |
| Blueprint status/errata | C-WP-01 contract `OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md:197-205`; three-operation boundary `:91-127`; current state `:55-70`, `:299-329`; errata `:442-462` (old Compass/Glasshouse/Lantern conflation corrected). |
| Register answers | Consolidated register §0.1 records CR-OD-G1/G2, CR-OD-A1, AR-OD-A9 and all answered IDs; answers are not themselves accepted scope specs and create no phase. |

**Do not touch:** `web/dashboard/**`, `src/sabiroute/**`, `config/**`, `docs/planning/APPROVALS.md`, `docs/planning/PHASE_MAP.md`, accepted docs/specs, existing tests, or any pre-existing dirty file.

## 3. Scope

### 3.1 In scope

1. **Separate customer static bundle:** new `web/compass/` assets only; no framework, no bundler, no npm, no new runtime dependency.
2. **Customer shell:** skip link, banner/header, primary navigation, scope-chip placeholder, main landmark, route announcer/live region, footer, mobile nav disclosure, page title/h1 updates.
3. **Shared customer design system:** tokens (colour/typography/space/radius/focus ring/dark+light), focus-visible and reduced-motion support, and static component primitives for:
   - filter bar with URL-state contract;
   - metric card with source badge;
   - data table with caption/headers;
   - budget row with accessible `progressbar`;
   - key row and one-time reveal dialog pattern;
   - ledger table;
   - role-gated control;
   - scope chip;
   - empty, loading, 403, 404, error, and disabled states;
   - auth form shell controls;
   - confirmation dialog/focus-trap pattern.
   A non-customer `web/compass/design-system.html` preview page may demonstrate the primitives for static/a11y checks; it is not linked from customer navigation.
4. **Route/IA registry:** one declarative registry with all customer route families from `SABIROUTE_PRODUCT_SYNTHESIS.md:52` and doc 07, rendered through one hash router with exact state/role/slice metadata.
5. **Auth page shells:** static, non-submitting shells for `/sign-in`, `/sign-up`, `/invitations/accept` with labels, landmarks, disabled controls, and an honest "auth not available" note; **no live authentication and no network calls**.
6. **Honest foundation states:** every data route renders a disabled/unwired state (no fake zero, no fabricated metric, no empty table pretending to be live); `#/not-found` is neutral; loading/empty/403/404/error primitives exist for later slices.
7. **Tests and evidence:** new static-content, route-registry, ARIA/focus-contract, and live accessibility-tree tests; a new customer a11y script; evidence pack recorded under the proposed path.

### 3.2 Out of scope (explicit)

- Editing `web/dashboard/**` (Lantern operator console) or extracting shared components into it — that requires a separately accepted Lantern wave.
- Editing `src/sabiroute/**`, `config/**`, `APPROVALS.md`, `PHASE_MAP.md`, accepted docs/specs, or existing tests.
- Mounting/serving the bundle from FastAPI in this slice; actual app mount is deferred to a later owner-accepted integration slice (see P-CWP01-06). Static-host preview and test-local serving are in scope for tests only.
- Live authentication, sessions, passwords, invitations, roles enforcement, org/workspace APIs, login/logout/me, password reset, sign-up backend contract, or Free Pool allowance (`WP-11`).
- Live data/API calls: `/admin/*`, `/v1/*`, `/app`, fetch/XHR/WebSocket/EventSource/sendBeacon, cookies, `localStorage`, `sessionStorage`, or service workers.
- Operator pages, admin key/OIDC flows, operator tokens, or any reuse of `web/dashboard/`.
- Guardrails/Policy UI (S7 deferred), plans/quotas UI (S9 deferred), BYOK UI (CR-OD-P1 no v1), public legal/pricing copy (needs owner-approved text in later slices).
- Phase number assignment, acceptance recording, flag flips, code/config/spec changes, branch/commit/merge/rebase/push.

## 4. Exact files and modules

All paths are **new** unless marked unchanged.

| Path | Action | Purpose / contents |
|---|---|---|
| `web/compass/index.html` | new | Customer shell; `<html lang="en" data-cloud-account="disabled">`; skip link; landmarks; primary nav; mobile nav toggle; main with `tabindex="-1"`; route announcer; route-view container; embedded JSON route registry; loads `compass.css` and `compass.js` with `defer`. No inline event handlers, no external URLs, no fetch. |
| `web/compass/compass.css` | new | Customer design-system tokens; dark default plus light override; layout/shell/mobile nav; focus-visible; `prefers-reduced-motion`; typography; component and state classes; 1440/390 responsive rules; no external fonts/images. |
| `web/compass/compass.js` | new | Zero-build vanilla JS: parse route registry; hash normalization/query handling; render disabled/auth-shell/not-found views; update `document.title`, h1, `aria-current`, route announcer; mobile nav disclosure; dialog focus-trap helper; no network/storage/secrets; no `innerHTML` with data. |
| `web/compass/design-system.html` | new (`PROPOSED`) | Static non-live component/state preview for design-system and a11y contract checks; not linked in customer nav; no JS network behavior. |
| `scripts/compass_a11y_tree_verify.mjs` | new | Customer accessibility-tree verifier modeled on `scripts/phase15_a11y_tree_verify.mjs`; Node >= 22 + Chrome; no admin key; default URL `http://127.0.0.1:8099/portal/`; blocks/records network; `EXPECTED_CHECKS = 12`; JSON output; exit 0/1/2. |
| `tests/test_compass_webapp_static.py` | new | Static safety/asset tests (§7.1). |
| `tests/test_compass_route_registry.py` | new | Registry/route/hash/state/role-metadata tests (§7.2). |
| `tests/test_compass_a11y_contract.py` | new | Static DOM/ARIA/focus/reduced-motion/a11y-census tests (§7.3). |
| `tests/test_compass_a11y_tree.py` | new | Live Chrome a11y-tree test using a test-local `StaticFiles` preview mount at `/portal/`; runs `scripts/compass_a11y_tree_verify.mjs` (§7.4). |
| `artifacts/operation-compass-cwp01-2026-12-22/` | new (`PROPOSED`) | Evidence pack only (§7.5); not runtime code. |
| `web/dashboard/**`, `web/index.html`, `web/app.js`, `web/styles.css` | **unchanged** | Lantern/operator and SabiChat surfaces must stay byte-identical; record hashes before/after. |
| `src/sabiroute/**`, `config/**` | **unchanged** | No backend mount/config/flag/route change in C-WP-01. |
| `docs/planning/APPROVALS.md`, `PHASE_MAP.md`, accepted docs/specs | **unchanged** | Owner-only acceptance/phase recording; builder never edits. |

**Dependency note:** no new Python/JS/npm dependency. Chrome/Node are test-only tools already used by the existing Phase 15 a11y test (`tests/test_phase15_a11y_tree_census.py`). The customer app must not load external fonts, scripts, images, or analytics.

## 5. DOM, ARIA, focus, route/hash and shared-component contract

### 5.1 Required DOM shell and ARIA/focus behavior

| Element | Required contract |
|---|---|
| Document | `<html lang="en" data-cloud-account="disabled">`; `<meta charset="utf-8">`; viewport meta; `<title>` updated per route; no external resource URLs. |
| Skip link | First focusable element: `<a class="skip-link" href="#main-content">Skip to main content</a>`; hidden until `:focus-visible`; target `#main-content` exists. |
| Banner | `<header role="banner">` (or `<header>` inside body with banner mapping) with brand text and a non-interactive disabled state indicator/scope-chip placeholder; no admin-key input. |
| Primary navigation | `<nav id="primary-nav" aria-label="Customer navigation">`; links are hash routes; active link has `aria-current="page"`; every link has an accessible name; no dead/undefined hash; no operator routes. |
| Mobile nav disclosure | `<button id="nav-toggle" type="button" aria-expanded="false" aria-controls="primary-nav">Menu</button>`; toggles a `hidden`/visible nav at narrow width; Escape closes; focus returns to toggle; no focusable content inside an `aria-hidden`/`hidden` subtree. |
| Main | `<main id="main-content" tabindex="-1">`; contains the route view; after a route change, focus moves to `#main-content` (or the route h1) without scrolling unexpectedly; `#main-content` is the skip-link target. |
| Route heading | One visible `<h1 id="page-title">` per route with the route's accessible name; no skipped heading levels in the shell. |
| Route announcer | `<div id="route-announcer" role="status" aria-live="polite" aria-atomic="true">`; updates with the route/state name after hash changes; not visually disruptive; no secret/internal path echoed. |
| Route view | `<div id="route-view">`; renders the route's heading/body/state; no fake numerical data; no untrusted HTML injection. |
| Footer | `<footer role="contentinfo">` with non-secret static note (e.g. product name + "Static foundation"); no links to operator console or admin API. |
| Auth shells | Sign-in/sign-up/invitation-accept views use `<main>` inside the shell, labelled form controls, `autocomplete` attributes as appropriate, and **disabled** submit buttons; no `<form action>` to a server, no submit handler, no fetch; copy states auth is not available in this foundation slice. |
| Dialog primitive | `role="dialog" aria-modal="true" aria-labelledby="..."`; focus moves inside; Tab/Shift+Tab trapped; Escape closes; focus returns to trigger; preview placeholder only; no secret. |
| Disabled/role-gated controls | Native `disabled` where possible; explanatory text via `aria-describedby`; tooltip/text names required role; controls are not hidden solely for lack of permission unless the whole page is irrelevant. |
| Focus styling | Global `:focus-visible` outline using `--focus-ring` with visible offset; no outline removal; keyboard reachable order follows DOM; skip link visible on focus. |
| Motion/a11y | `prefers-reduced-motion: reduce` disables non-essential transitions/animations; colour is never the only signal; contrast targets WCAG 2.1 AA (4.5:1 text); tables use `<caption>` and `<th scope="col">`; charts/preview have text summaries. |
| No hidden focusables | No `aria-hidden="true"` ancestor containing focusable controls; all `aria-labelledby`/`aria-describedby`/`aria-controls` IDREFs resolve; no duplicate IDs. |

### 5.2 Route/hash contract

**Namespace (owner-accepted 2026-12-22 via P-CWP01-01 amendment):** assets live at `web/compass/`; the accepted customer route prefix is `/portal/` with hash routing (`/portal/#/...`). This avoids `/app` (SabiChat, `src/sabiroute/main.py:565`), `/admin/dashboard` (operator console, `src/sabiroute/main.py:568`, `src/sabiroute/api/dashboard.py:29`), and `/admin/console` (operator/Lantern surface); no `/portal` route collision was found in the current tree. The actual FastAPI mount is deferred (P-CWP01-06) and is not implemented here.

**Hash parsing rules:**
- Read `location.hash`; empty/`#` or `#/` defaults to `overview`; leading `#` stripped; path matched against the registry; unknown path renders the neutral `not-found` route with no redirect loop.
- Query string allowed keys (doc 07 §4): `from`, `to`, `tz`, `model`, `provider`, `key`, `member`, `status`, `group`, `metric`, `rollup`, `tab`; `tab` on Activity is `overview|trends|explore`; missing/invalid/`guardrails` tab falls back to `overview`; unknown params are ignored, never an error; switching Activity tabs preserves other params.
- Defaults: range last 24h, timezone member timezone or UTC (metadata only in C-WP-01; no data).
- **No token/secret in route or query:** invitation acceptance route is `#/invitations/accept` only; any token exchange is a later C-WP-02 body field, never URL state. No `key_hash`, key secret, admin key, or session token in hash.
- Hash changes update `document.title`, `#page-title`, `aria-current`, `#route-announcer`, and `#route-view`; no network request is made.
- Deep links are safe static routes; role filtering is server-enforced later and never inferred client-side.

**Registry entries (exact 23; `state` in C-WP-01: `disabled` for data routes, `auth-shell` for auth pages, `not-found` for fallback; roles are provisional metadata, non-enforcing):**

| ID | Hash | Slice owner | C-WP-01 state | Provisional roles (CR-OD-R1 slugs; doc 07 §5) |
|---|---|---|---|---|
| `overview` | `#/overview` (default) | C-WP-03 | disabled | all six, scoped |
| `activity` | `#/activity?tab=overview|trends|explore` | C-WP-03 | disabled | all six, scoped |
| `keys` | `#/keys` | C-WP-04 | disabled | all six (own/workspace/all by role) |
| `key-detail` | `#/keys/{key_id}` | C-WP-04 | disabled | all six (own/workspace/all by role) |
| `budgets` | `#/budgets` | C-WP-05 | disabled | all six view; owner/admin edit metadata |
| `wallet` | `#/wallet` | C-WP-06 | disabled | org_owner, org_admin, org_viewer |
| `wallet-top-up` | `#/wallet/top-up` | C-WP-06 | disabled | org_owner, org_admin (delegated) |
| `wallet-invoices` | `#/wallet/invoices` | C-WP-06 | disabled | org_owner, org_admin, org_viewer |
| `members` | `#/members` | C-WP-07 | disabled | org_owner, org_admin, workspace_admin |
| `notifications` | `#/notifications` | C-WP-08 | disabled | org_owner, org_admin |
| `privacy` | `#/privacy` | C-WP-09 | disabled | org_owner, org_admin, org_viewer, workspace_admin |
| `audit` | `#/audit` | C-WP-10 | disabled | org_owner, org_admin, org_viewer |
| `settings` | `#/settings` | C-WP-07 | disabled | all six (hub; tabs gated later) |
| `settings-members` | `#/settings/members` | C-WP-07 | disabled | org_owner, org_admin, workspace_admin |
| `settings-workspaces` | `#/settings/workspaces` | C-WP-07 | disabled | org_owner, org_admin |
| `settings-billing` | `#/settings/billing` | C-WP-06 | disabled | org_owner, org_admin, org_viewer |
| `settings-management-keys` | `#/settings/management-keys` | C-WP-10 | disabled | org_owner, org_admin |
| `settings-security` | `#/settings/security` | C-WP-10 | disabled | org_owner, org_admin |
| `settings-account` | `#/settings/account` | C-WP-07 | disabled | all six (self) |
| `sign-in` | `#/sign-in` | C-WP-02 | auth-shell | public |
| `sign-up` | `#/sign-up` | C-WP-02 | auth-shell | public |
| `invitation-accept` | `#/invitations/accept` | C-WP-02 | auth-shell | public |
| `not-found` | `#/not-found` | C-WP-01 | not-found | public |

The six role slugs are `org_owner`, `org_admin`, `org_viewer`, `workspace_admin`, `workspace_member`, `workspace_viewer` (CR-OD-R1). The registry is metadata for later slices and tests; it is not authorization. Operator routes (`/admin/dashboard` hashes) are absent from the customer registry.

### 5.3 Shared design-system component contract

- **Tokens:** CSS custom properties for background/surface/text/muted/border/accent/focus-ring/danger/warning/ok/radius/spacing/font stacks; dark default with light override; no external font.
- **Required component/state classes (names fixed for static/a11y tests):** `.skip-link`, `.app-shell`, `.app-header`, `.primary-nav`, `.nav-link`, `.scope-chip`, `.filter-bar`, `.metric-card`, `.source-badge`, `.data-table`, `.budget-row`, `.progressbar`, `.key-row`, `.reveal-dialog`, `.ledger-table`, `.role-gated`, `.state-disabled`, `.state-empty`, `.state-loading`, `.state-forbidden`, `.state-not-found`, `.state-error`, `.dialog`, `.button`, `.field`.
- **Static preview `design-system.html`:** demonstrates each primitive with neutral placeholder labels (e.g. "Value", "No data yet", "Source: —"), never fabricated live numbers or "0" as missing data; no network/storage.
- **Journey coverage:** C-WP-01 fixes the component vocabulary for J1–J8 (`08_...UX_SPEC.md:20-66`) but does **not** claim those journeys are complete; live journey tests belong to later slices once backend dependencies exist.
- **Extraction rule:** mirror patterns from `web/dashboard/` conceptually without importing, copying, or editing `web/dashboard/**`; operator-console adoption is a later Lantern wave.

### 5.4 States and microcopy

| State | Contract |
|---|---|
| Disabled (default in C-WP-01) | Persistent `role="status"`/visible panel with heading `Customer console is not enabled` and body `This is the static foundation for the SabiRoute customer console. Sign-in and account data are not available yet.` No fake values, no hidden failure. Note: doc 08 §7 says account pages are not shown when `cloud_account.enabled=false`; this foundation proposal renders a visible disabled shell for the unwired static bundle and leaves hide/404 as the owner alternative in P-CWP01-03. |
| Auth shell | Heading per route (`Sign in`, `Create your account`, `Accept invitation`); controls disabled; note `Authentication is not available in this foundation slice.`; no active submit; no password/token processing; no URL token. |
| Empty | Explanation + next action; never a fake zero chart/table. |
| Loading | Skeleton/`aria-busy` for content areas; no layout jump; no fabricated count. |
| 403 | Explains required role and who can grant it; not a blank page. |
| 404 | Neutral `not-found` heading and link to Overview; no existence leak. |
| Error | Request id + retry action; no stack trace; no secret/internal path. |
| Partial/estimated | Source badge (`provider-reported` / `estimated`) and links/summaries; no green where evidence is missing. |

Microcopy follows doc 08 §5: consistent terms `organisation`, `workspace`, `key`, `budget`, `wallet`; dates in user timezone with UTC tooltip where relevant; never echo secrets, tokens, or internal paths; role explanations plain-language.

## 6. Roles and permissions

- **No live authentication or authorization is implemented in C-WP-01.** There is no session, login, role check, tenant lookup, or data access. The route registry's `roles` array is provisional metadata from doc 07 §5 and CR-OD-R1, used only for future UI gating and static tests.
- **Roles reserved (CR-OD-R1):** `org_owner`, `org_admin`, `org_viewer`, `workspace_admin`, `workspace_member`, `workspace_viewer`; operator roles (`AdminRole`: viewer/operator/admin) are separate and never appear in customer nav/registry.
- **Role visibility summary (doc 07 §5; target, not enforced here):** Overview/Activity/Budget view/Keys-scoped visible to all roles with server-side scope; Activity export and Audit visible to org roles only; Wallet visible to org roles only, top-up Owner/delegated OAdmin; Notifications config Owner/OAdmin view, Owner write; workspace settings edit WAdmin+; org settings Owner/OAdmin, OViewer view; operator pages operator-only.
- **Auth boundary (CR-OD-R2/R5):** local password sessions + optional OIDC, and Owner/Admin invite/workspace creation, are not built here. C-WP-01 ships non-submitting auth shells only; live auth is C-WP-02 after Glasshouse S1 is accepted/built. Sign-up/reset backend contract is not in doc 09 §3 and is deferred to C-WP-02/S1; Free Pool (`WP-11`) is not shown, promised, or wired in C-WP-01.
- **Security:** no `SABIROUTE_ADMIN_KEY`, `sr_live_`, client secret, or key material in assets; no `localStorage`/`sessionStorage`/`document.cookie`; no `/admin` or `/v1` calls; no operator console iframe/link; no role simulation or dev bypass; no secrets in URL.

## 7. Tests and acceptance evidence

### 7.1 New `tests/test_compass_webapp_static.py`

- `test_compass_assets_exist`: `index.html`, `compass.css`, `compass.js`, `design-system.html` exist under `web/compass/`; no file under `web/dashboard/` referenced.
- `test_no_network_or_storage_apis`: bundle contains no `fetch(`, `XMLHttpRequest`, `WebSocket`, `EventSource`, `sendBeacon`, `localStorage`, `sessionStorage`, `document.cookie`, `serviceWorker`; no `http://`/`https://` external resource URLs.
- `test_no_admin_key_or_secret_markers`: no `SABIROUTE_ADMIN_KEY`, `sr_live_`, `sk-`, `api_key`, `LITELLM_MASTER_KEY`, `Begin PRIVATE KEY`, or `password` value; no `/admin/` path and no `/v1/` path.
- `test_no_operator_console_reuse`: no `web/dashboard`, `dashboard.js`, `dashboard.css`, `landing.html`, or operator hash/view IDs in customer assets.
- `test_shell_has_no_live_forms_or_handlers`: auth shell submits are disabled/no `action`; no inline `onclick`/`onsubmit`/`onchange`; no `type="password"` value submission; no external script tags.
- `test_no_html_injection_patterns`: customer JS uses `textContent`/DOM APIs; no `innerHTML`, `outerHTML`, `insertAdjacentHTML`, or `document.write` with data.
- `test_compass_js_syntax`: runs `node --check web/compass/compass.js` and asserts exit 0 (node required, or fail/skip policy matching existing JS tests — `PROPOSED`, confirm).
- `test_existing_operator_assets_and_tests_untouched_by_manifest`: compares pre/post SHA-256 manifest for `web/dashboard/**`, `web/index.html`, `web/app.js`, `web/styles.css`, `src/sabiroute/**`, `config/**`; no changes allowed.

### 7.2 New `tests/test_compass_route_registry.py`

- Parse the embedded `application/json` registry (`version`, `base`, `default`, `routes`); assert `version == 1`, `base == "/portal/"`, `default == "overview"`.
- Assert exact 23 route IDs/hashes from §5.2; unique IDs and hashes; all five page families from synthesis `:52` represented; no `/app`, `/admin/dashboard`, operator route, unknown slice owner, or token query key.
- Assert C-WP-01 states: 19 data routes `disabled`, 3 auth routes `auth-shell`, 1 `not-found`; no route claims live data; `slice` values only `C-WP-01`–`C-WP-10`.
- Assert roles use only the six CR-OD-R1 slugs (or `[]` for public/auth/not-found); no operator roles; metadata is non-enforcing.
- Assert Activity query allowlist exactly `from,to,tz,model,provider,key,member,status,group,metric,rollup,tab`; `tab` accepts `overview|trends|explore` and rejects/falls back `guardrails`/unknown; unknown params ignored; tab switch preserves remaining query; no redirect loops for unknown paths.
- `test_route_normalization_cases`: table-driven cases for empty hash, `#/`, unknown hash, key detail ID, trailing slash, encoded spaces, duplicate params; expected route ID and state.
- `test_no_route_makes_network_requests_or_mutates_storage`: route renderer/JS contains no network/storage API; no route body contains fabricated data.

### 7.3 New `tests/test_compass_a11y_contract.py`

- `test_required_landmarks_and_ids`: `banner`, `navigation` (accessible name), `main` with `id="main-content"`/`tabindex="-1"`, `contentinfo`, one `h1` per route, `route-announcer` with `role="status"` and `aria-live="polite"`.
- `test_skip_link_target_resolves`: skip link text/name, href `#main-content`, target exists, CSS makes it visible on focus.
- `test_nav_current_and_mobile_disclosure`: nav links named; active route uses `aria-current="page"`; toggle has `aria-expanded`/`aria-controls`; no focusable inside hidden/aria-hidden nav; Escape/focus return helper present.
- `test_auth_shells_are_named_and_non_submitting`: labels for each control, disabled submit, no action, no fetch; disabled note present.
- `test_dialog_focus_trap_contract`: dialog primitive has `role="dialog"`, `aria-modal="true"`, `aria-labelledby`, focus trap/Escape/return-focus helpers; no secret placeholder.
- `test_focus_visible_and_reduced_motion_css`: `:focus-visible` outline using `--focus-ring`; `prefers-reduced-motion` block; no `outline: none` without replacement.
- `test_states_and_microcopy`: disabled/empty/403/404/error/loading states present; disabled copy matches §5.4; no fake zero; no outbound/admin URLs.
- `test_a11y_script_census`: `scripts/compass_a11y_tree_verify.mjs` exists, contains literal `EXPECTED_CHECKS = 12`, default URL `/portal/`, no admin key, and blocks/records network.

### 7.4 New `tests/test_compass_a11y_tree.py` (live browser)

- Serve `web/compass/` at `/portal/` using a **test-local** `FastAPI` + `StaticFiles` preview app on an ephemeral port (no `src/sabiroute` change), with no admin key and no backend routes.
- Run `node scripts/compass_a11y_tree_verify.mjs --url http://127.0.0.1:<port>/portal/ --out artifacts/.../a11y-tree.json`; require exit 0. Require Node >= 22 and Chrome; fail rather than silently skip, with `SABIROUTE_ALLOW_NO_CHROME=1` as explicit opt-out like `tests/test_phase15_a11y_tree_census.py`.
- The script's 12 checks: (1) document title/lang; (2) banner/navigation/main/contentinfo landmarks; (3) skip link name/target; (4) nav active `aria-current`; (5) one h1 + route announcer live region; (6) all 23 registry routes resolve to a heading/state (hash walk); (7) disabled state visible/announced with no fabricated numeric value; (8) auth shell controls disabled/named and no active submit; (9) all interactive controls have accessible names; (10) no broken IDREFs or focusable hidden content; (11) mobile 390px toggle has valid `aria-expanded`/`aria-controls` and nav behavior; (12) no `/admin/*` or external network requests during the walk. Record the result as automated tree inspection only — not a human screen-reader pass.

### 7.5 Commands and evidence pack

```bash
./.venv/bin/python -m pytest -q tests/test_compass_webapp_static.py tests/test_compass_route_registry.py tests/test_compass_a11y_contract.py
./.venv/bin/python -m pytest -q tests/test_compass_a11y_tree.py
node --check web/compass/compass.js
./.venv/bin/ruff check .
./.venv/bin/mypy src
./.venv/bin/python -m pytest -q -p no:cacheprovider --ignore=tests/test_harness_conformance_r2b.py
```

Evidence pack (accepted, P-CWP01-05): `artifacts/operation-compass-cwp01-2026-12-22/` containing `COMPLETED_LEDGER.md`, `static_tests.log`, `route_registry_tests.log`, `a11y_contract.log`, `a11y-tree.json`, `full_suite_excl_pindrift.log`, `ruff.txt`, `mypy.txt`, `shots/` (shell disabled state, auth shell, design-system preview; dark/light at 1440 px and 390 px), `pre_post_hashes.json` (proves `web/dashboard/**`, `src/sabiroute/**`, `config/**` unchanged), `no_secret_scan.txt`, `rollback.txt`, and `not_proven.md` (explicitly: no live auth/data; actual FastAPI mount not wired; automated a11y is not a human screen-reader pass; operator console/Lantern untouched).

**Must stay green (unchanged):** `tests/test_phase15_dashboard_static.py`, `tests/test_phase15_dashboard_serving.py`, `tests/test_dashboard_contract.py`, `tests/test_phase15_a11y_tree_census.py`, `tests/test_s0_account_persistence.py`, `tests/test_c0_source_typing.py`, and full suite excluding the known pin-drift `tests/test_harness_conformance_r2b.py` (S0 gate baseline: 5,076 passed, 11 skipped; re-run at implementation).

## 8. Out of scope (restated)

No live auth/sessions/roles/invitations; no sign-up/reset/Free Pool; no API or data calls; no backend routes, schema, migrations, config, flags; no serving mount in `src/sabiroute/`; no `web/dashboard/` edits or operator-console extraction; no Glasshouse or Lantern slice work; no guardrails/plans/BYOK UI; no legal/pricing publication; no phase/APPROVALS/PHASE_MAP edits; no branch/commit/merge/rebase/push; no implementation before acceptance.

## 9. Rollback

Additive only: new files under `web/compass/`, one new test script, and new tests/evidence. Production rollback = delete `web/compass/` and the new script/tests or revert the C-WP-01 commit (once one exists under owner instruction). No database, migration, flag, route, config, `web/dashboard/`, or `src/sabiroute/` change exists to roll back. Existing tests and operator/SabiChat surfaces remain untouched throughout.

## 10. Open `[BE-check]` items (implementation-time verification)

| Ref | Item | Status / proposed resolution |
|---|---|---|
| P-CWP01-01 | Customer route namespace/asset path | **Accepted (owner, 2026-12-22):** `web/compass/` assets + `/portal/` mount with hash routes; `/admin/console` and `/admin/dashboard` remain operator/Lantern surfaces; no `/portal` collision found. |
| P-CWP01-02 | Shared-component extraction scope | **Accepted as written (owner, 2026-12-22):** customer-only library; no `web/dashboard/` edits/imports; operator adoption only via later Lantern wave. |
| P-CWP01-03 | `cloud_account.enabled=false` behaviour | **Accepted as written (owner, 2026-12-22):** default `data-cloud-account="disabled"`; visible shell + honest disabled state on all data routes; no client-side flag inference/fake data; server-side integration deferred. |
| P-CWP01-04 | Auth shells vs live auth; sign-up/reset/Free Pool | **Accepted as written (owner, 2026-12-22):** static non-submitting auth shells only; no live auth; sign-up/reset contract deferred to C-WP-02/S1; no Free Pool in C-WP-01; CR-OD-R1/R2/R5 referenced, not enforced. |
| P-CWP01-05 | Evidence path + customer a11y command/count | **Accepted as written (owner, 2026-12-22):** `artifacts/operation-compass-cwp01-2026-12-22/`; `scripts/compass_a11y_tree_verify.mjs`; `EXPECTED_CHECKS = 12`; command in §7.5; no admin key. |
| P-CWP01-06 | Serving integration in `src/sabiroute/` | **Accepted as written (owner, 2026-12-22):** C-WP-01 does not wire a FastAPI mount; actual `/portal/` mount (`src/sabiroute/api/dashboard.py` + `main.py` or equivalent) must be authorized in a later Compass integration slice (e.g., C-WP-02 or C-WP-01b). Until then static-host/test-local preview only. |
| P-CWP01-07 | Phase number | **Accepted (owner, 2026-12-22):** Phase 78 (assigned under AR-OD-A9; next free after SCIE 64–77, `PHASE_MAP.md:156`). |
| BE-01 | Exact line numbers for new file insertion/mount and test imports; no conflict with existing `/portal` static path | `[BE-check]` at implementation start; current tree has no `/portal` route/asset. |
| BE-02 | Node/Chrome test availability and fail-vs-skip policy | `[BE-check]` at implementation; follow existing `test_phase15_a11y_tree_census.py` fail-not-skip policy (`SABIROUTE_ALLOW_NO_CHROME=1` opt-out). |
| BE-03 | Git dirty-state proof | `[BE-check]` at implementation: pre/post SHA-256 manifest confirms existing dirty files (C0/S0/S1, Lantern Waves 1–2, `.impeccable/config.json`, etc.) are untouched; no `git diff` cleanliness assumed. |

## 11. Owner gate (checkboxes)

- [x] Owner accepts `docs/planning/C_WP01_CUSTOMER_WEBAPP_FOUNDATION_SCOPE_SPEC.md` in `docs/planning/APPROVALS.md` and assigns the phase number at acceptance (AR-OD-A9): **Phase 78**.
- [x] Owner confirms **P-CWP01-01**: customer asset path `web/compass/` and customer route prefix `/portal/` with hash routes; `/admin/console` and `/admin/dashboard` remain operator/Lantern surfaces; avoids `/app`.
- [x] Owner confirms **P-CWP01-02**: customer-only shared component library; no extraction/edits in `web/dashboard/` in C-WP-01 (operator adoption later via Lantern wave).
- [x] Owner confirms **P-CWP01-03**: `cloud_account.enabled=false` recommendation — visible shell with honest disabled state on all data routes and nav controls; default `data-cloud-account="disabled"`; no fake data/no client flag inference.
- [x] Owner confirms **P-CWP01-04**: static non-submitting auth page shells only; no live auth/sessions/roles in C-WP-01; sign-up/reset contract deferred to C-WP-02/S1; no Free Pool/`WP-11` promise; CR-OD-R1/R2/R5 remain later-slice decisions.
- [x] Owner confirms **P-CWP01-05**: evidence path `artifacts/operation-compass-cwp01-2026-12-22/` and customer a11y command `node scripts/compass_a11y_tree_verify.mjs --url http://127.0.0.1:<port>/portal/ --out ...` with `EXPECTED_CHECKS = 12`.
- [x] Owner confirms **P-CWP01-06**: serving integration deferred out of C-WP-01 — no `src/sabiroute/` edit; actual FastAPI mount `/portal/` requires a later accepted integration slice; test-local preview mount is acceptable for C-WP-01 tests.
- [x] Owner confirms **P-CWP01-07**: Phase 78 assigned at acceptance (2026-12-22, AR-OD-A9).
- [x] Owner confirms C-WP-01 is frontend-only and independent: no Glasshouse backend slice is required or changed; S0 remains accepted Phase 58; S1 accepted Phase 58 and untouched; C0 `e3c0730` unchanged; Lantern Wave 1/Wave 2 and `.impeccable/config.json` untouched.
- [x] Owner confirms no edits to `APPROVALS.md` (except this acceptance), `PHASE_MAP.md`, accepted docs/specs (except the C-WP-01 spec amendment), code, config, existing tests, or `web/dashboard/` by the builder; no branch, commit, merge, rebase, or push.
- [x] Owner confirms scope fence: no live data/auth, no admin key, no operator pages, no guardrails/plans/BYOK UI, no legal/pricing publication, no network/storage APIs in the customer foundation.

## 12. Traceability

CR-OD-G1 · CR-OD-G2 · CR-OD-A1 (Compass planning track; per-slice accepted spec) · AR-OD-A9 (phase at acceptance) · CR-OD-R1 (six role slugs in provisional registry metadata) · CR-OD-R2 (auth method not implemented here; C-WP-02/S1) · CR-OD-R5 (Owner/Admin invite/workspace authority not enforced here) · consolidated register §0.1 (all 48 answers; 6 conditional text/subprocessor items not touched) · `OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md:9`, `:55-70`, `:91-127`, `:131-205`, `:442-462` · `SABIROUTE_PRODUCT_SYNTHESIS.md:52` · research `07` §2–§7 (`:20-63`, `:69-86`, `:88-95`, `:97-118`, `:121-132`), `08` §3–§6 (`:68-134`), `09` §1–§3 (`:9-59`), `04` §2–§6 (`:29-191`) · existing operator boundary `src/sabiroute/api/dashboard.py:29`, `:41-52`; `src/sabiroute/main.py:565`, `:568`; `web/dashboard/dashboard.js:145`, `:6106`; `web/dashboard/landing.html:13` · S0 state `S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md:4`; `APPROVALS.md:1326`; `artifacts/operation-glasshouse-wp01-s0-2026-12-22/COMPLETED_LEDGER.md:6`; `store.py:496`, `:501`; `tenancy_store.py:313`, `:671` · S1 accepted Phase 58 `S1_SESSIONS_AUTH_SCOPE_SPEC.md:4` (untouched) · flags `src/sabiroute/config/models.py:699`, `:987-997`, `:1000-1006`, `:1009-1018`, `:1154-1156` · phase context `PHASE_MAP.md:156` · existing test patterns `tests/test_phase15_dashboard_static.py`, `tests/test_phase15_a11y_tree_census.py`, `scripts/phase15_a11y_tree_verify.mjs:1367`.
