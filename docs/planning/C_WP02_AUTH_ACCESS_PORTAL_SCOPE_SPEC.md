# C-WP-02 — Authentication, invitations, session and scope switcher scope spec (draft for owner acceptance)

**Name disambiguation:** this is **Operation Compass `C-WP-02`**, a customer-webapp slice. It is not Operation Glasshouse `WP-02/S1` (the backend sessions/auth/roles slice whose accepted routes this draft consumes), not Operation Lantern `L-WP-*`, not a Glasshouse backend slice, and not a TBR-19 wave. Compass owns `C-WP-01`–`C-WP-10`; Glasshouse owns backend `G-WP-*`; Lantern owns the operator console `L-WP-*` (`docs/planning/OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md:9`, `:73-87`, `:93-103`, `:193-237`).

**Status:** Accepted (2026-12-22, owner) — Phase 79. Recorded verbatim in `docs/planning/APPROVALS.md` under "Operation Compass C-WP-02". Owner confirmations at acceptance: P-CWP02-02 option A (`/portal/` always served as a secret-free shell, honest disabled state when `cloud_account.enabled` is false); P-CWP02-03 `state:"auth-shell"` plus `liveAuth:true`; P-CWP02-04 sign-up stays an honest unavailable page and is deferred; P-CWP02-05 in-memory scope selection with the S1 role-scoped workspace lookup; P-CWP02-06 `EXPECTED_CHECKS = 16` with the stated harness command and evidence path; P-CWP02-07 evidence path `artifacts/operation-compass-cwp02-2026-12-22/`; S1 COMPLETE; `cloud_account.enabled` remains default-off. Phase 79 is assigned under AR-OD-A9; `PHASE_MAP.md` is an owner record and was not edited by the builder.

**Date:** 2026-12-22 · **Owner:** SabiRoute owner
**Base:** `main @ d69e799`; current branch `feat/operation-compass-c0-source-typing` @ `e3c0730`, with uncommitted C0/S0/S1, C-WP-01, and other work preserved. No branch, commit, merge, rebase, or push by this draft. `main @ d69e799` is the only base (CR-OD-G2).
**Proposed phase (owner assignment at acceptance, AR-OD-A9):** **Phase 79 `PROPOSED — owner confirmation needed`**. SCIE phases 64–77 are recorded in `PHASE_MAP.md:156-173`; Phase 78 is recorded in `APPROVALS.md:1367-1391` and is not yet in `PHASE_MAP.md`. Phase 79 was not found in either file at inspection. The phase is not self-assigned here.
**Depends on:** accepted C-WP-01 (Phase 78, `APPROVALS.md:1367-1391`) and accepted and built Glasshouse WP-02/S1 (Phase 58, `APPROVALS.md:1344-1363`; evidence `artifacts/operation-glasshouse-wp02-s1-2026-12-22/COMPLETED_LEDGER.md:12`, `:56-67`). S1's ledger says Gate PASS, Status BUILT — acceptance owed to the owner (`COMPLETED_LEDGER.md:6`).
**Decisions applied:** CR-OD-G1 (accepted repo docs govern), CR-OD-G2 (base rule), CR-OD-A1 (per-slice scope spec), AR-OD-A9 (phase assigned at acceptance), CR-OD-R1 (six role slugs), CR-OD-R2/R5 (auth and invite authority as accepted in S1), CR-OD-R3/R4 (no SSO/SCIM; MFA placeholder), and `SABIROUTE_PRODUCT_SYNTHESIS.md:52` (customer tenancy pages are separate from the operator-only console).
**Effort — estimate, not a measurement:** 3–5 ideal days, including the new tests and live-browser work.

---

## 1. Goal

Make the customer auth and access surface that already exists as static shells under `web/compass/` **live only against the accepted S1 tenant API**, and finish the serving integration that C-WP-01 deferred: a minimal FastAPI `/portal/` static mount and a server-side `cloud_account.enabled` gate. The customer shell must then let a member sign in, restore a session, accept an invitation, sign out, inspect or revoke their own sessions, and see/switch their organisation and workspace scope, using only the accepted 24 S1 routes. `cloud_account.enabled` stays default-off.

Done means: `web/compass/` authenticates through the accepted S1 `/admin/auth` and read-only org/workspace routes; the only backend change is a minimal `/portal/` mount and the existing flag gate (no new S1 route); sign-in, restore, invitation, sign-out, scope switcher, OIDC/MFA unavailability, and sign-up deferral render exactly as §5 specifies; the route registry still has no secret in any hash or query; the static, route-registry, a11y-contract, live-a11y, backend-mount, and flag-off checks in §7 pass; `cloud_account.enabled` and the other flags remain default-off; and no operator-console/Glasshouse route or UI is changed.

**No new S1 route is added.** The 24-route set in `S1_SESSIONS_AUTH_SCOPE_SPEC.md:94-122` is a ceiling. Sign-up, password reset, OIDC HTTP routes, and MFA enrolment are **not** S1 routes; §5 says so honestly and does not fake them.

---

## 2. Verified starting point (current tree)

Labels used throughout: **VERIFIED BY INSPECTION** means read directly at the cited path; **STATIC-ANALYSIS** means derived from the cited code/spec without running it; **RUNTIME** means an observed command result; **INFERRED** is an assumption that needs confirmation; **UNVERIFIED** is not checked.

| Fact | Evidence and label |
|---|---|
| Git state | Branch `feat/operation-compass-c0-source-typing`, HEAD `e3c0730`, base `main @ d69e799`; dirty tree has C0/S0/S1, C-WP-01 assets/tests, and other owner work. VERIFIED BY INSPECTION (`git status`, `git log` as inspected during drafting). |
| Compass assets present | `web/compass/index.html`, `compass.js`, `compass.css`, `design-system.html`. VERIFIED BY INSPECTION. |
| 23-route registry | Embedded `compass-route-registry` v1, `base: "/portal/"`, 23 routes; auth shells `sign-in`, `sign-up`, `invitation-accept` at `web/compass/index.html:78-80`; auth hashes are `#/sign-in`, `#/sign-up`, `#/invitations/accept`. VERIFIED BY INSPECTION. |
| C-WP-01 auth shells | Static, non-submitting shells for the three auth routes; disabled controls, no active submit, no token/secret in route or query; `C_WP01_CUSTOMER_WEBAPP_FOUNDATION_SCOPE_SPEC.md:123-163`, `:178`, `:224`; `web/compass/index.html:78-80`. VERIFIED BY INSPECTION. |
| C-WP-01 disabled state | Accepted P-CWP01-03: visible honest disabled shell on all data routes with `data-cloud-account="disabled"`; no fake data and no client-side flag inference (`C_WP01_CUSTOMER_WEBAPP_FOUNDATION_SCOPE_SPEC.md:177`, `:265`, `:279`). VERIFIED BY INSPECTION. |
| C-WP-01 serving deferred | P-CWP01-06: no `src/sabiroute/` edit and no FastAPI `/portal/` mount in C-WP-01; test-local preview only. Accepted `APPROVALS.md:1375`, spec `:65`, `:67`, `:280`. VERIFIED BY INSPECTION. |
| Customer app has no live auth yet | Current `web/compass/compass.js` has no fetch/XHR/WebSocket/storage/cookie use; route-registry test asserts those markers absent (`tests/test_compass_route_registry.py:106-113`). VERIFIED BY INSPECTION. |
| S1 routes exist in working tree | `src/sabiroute/api/tenant_admin.py` defines `tenant_auth_router` (`/admin/auth`) and `tenant_org_router` (`/admin`), 24 routes, error envelope `{"error": {"type", "message"}}` (`:60-79`). `main.py:560-566` includes both only when `cloud_account.enabled` is true. VERIFIED BY INSPECTION. |
| S1 auth response shapes | Login: 200 `{member}` + `sabi_session` cookie; logout: 204 + cookie cleared; `me`: 200 `{member, roles:[{scope_type, scope_id, role}], organisation, mfa:"not_available"}`; list own sessions: 200; delete own session: 204; invitation lookup: 200 masked email/org name/org_role/expires_at; accept: 201 + cookie; org/workspace list and detail shapes per `S1_SESSIONS_AUTH_SCOPE_SPEC.md:98-121` and `src/sabiroute/api/tenant_admin.py:249-340`. VERIFIED BY INSPECTION. |
| S1 cookie/CSRF/error contract | Cookie `sabi_session` (`COOKIE_NAME`), `HttpOnly; Secure; SameSite=Lax; Path=/`; CSRF header `X-Sabi-Tenant-Request: 1` on state-changing authenticated routes; request-id header `X-SabiRoute-Request-Id`; error body `{detail: {error: {type, message}}}`. `tenant_admin.py:60-79`, `:249-263`; `S1_SESSIONS_AUTH_SCOPE_SPEC.md:204-218`. VERIFIED BY INSPECTION. |
| S1 flag-off | Flag-off app registers no tenant routes; `/admin/auth/*`, `/admin/org`, `/admin/workspaces/*` return 404; request-time gate returns 403 `cloud_account_disabled` if a handler is reached. `tests/test_s1_auth_contract.py:95-114`; `tests/test_s1_sessions_and_roles.py:604-605`; S1 ledger `:62`. VERIFIED BY INSPECTION. |
| S1 OIDC/MFA/sign-up reality | OIDC: `TenantOidcSettings` + verifier only, no OIDC HTTP routes (`S1_SESSIONS_AUTH_SCOPE_SPEC.md:234-236`; S1 ledger `:80`). MFA: placeholder `"not_available"` only (`:236`). Sign-up and password reset: **not** S1 routes; reset is disable + re-invite (`S1_SESSIONS_AUTH_SCOPE_SPEC.md:23`, `:96-122`). VERIFIED BY INSPECTION. |
| Current flags default-off | `CloudAccountSettings.enabled = False` (`src/sabiroute/config/models.py:1010-1019`); `ConsoleSettings.writes_enabled = False` (`:692-700`); `SourceTypingSettings.enabled = False` (`:681-689`); `BillingSettings.enabled = False` (`:988-996`); `FreePoolSettings.enabled = False` (`:1001-1004`); top-level defaults include `source_typing`, `cloud_account`, `billing`, `free_pool` (`:1155-1160`). VERIFIED BY INSPECTION. |
| Current dashboard mount pattern | `src/sabiroute/api/dashboard.py:29-55` mounts `/admin/dashboard` with `StaticFiles(html=True)`; `main.py:576` calls `mount_dashboard`. `main.py:568-576` mounts `/app` and dashboard after routers. VERIFIED BY INSPECTION. |
| Current Compass a11y harness | `scripts/compass_a11y_tree_verify.mjs` exists, default URL `http://127.0.0.1:8099/portal/`, `EXPECTED_CHECKS = 12` at `:444`, JSON summary, exit 0/1/2 (`:18`, `:479-496`); it explicitly says it does not prove live auth/data or a FastAPI `/portal/` mount (`:10-12`). VERIFIED BY INSPECTION. |
| Existing C-WP-01 tests | Static, route-registry, a11y-contract, live-a11y tests exist (`tests/test_compass_webapp_static.py`, `tests/test_compass_route_registry.py`, `tests/test_compass_a11y_contract.py`, `tests/test_compass_a11y_tree.py`). VERIFIED BY INSPECTION. |
| S1 evidence state | `artifacts/operation-glasshouse-wp02-s1-2026-12-22/COMPLETED_LEDGER.md`: Gate PASS; focused 243 passed; full 5,183 passed / 11 skipped excluding known pin-drift; ruff/mypy clean; PG not run (`SABIROUTE_TEST_PG_URL` unset). Status “BUILT — acceptance owed to the owner” (`:6`, `:12`). VERIFIED BY INSPECTION. |
| Phase numbering | `PHASE_MAP.md` runs through SCIE Phase 77 (`:156-173`). Phase 78 is recorded for C-WP-01 in `APPROVALS.md:1367-1391`; no Phase 79 found in either file during drafting. VERIFIED BY INSPECTION. |

---

## 3. Scope

### 3.1 In scope

1. **Customer auth UI under `web/compass/`** wired to the accepted S1 tenant API:
   - sign-in form (`#/sign-in`);
   - session restore on boot through `GET /admin/auth/me`;
   - sign-out (`POST /admin/auth/logout`) and current-session revocation;
   - invitation lookup/acceptance (`#/invitations/accept`);
   - org/workspace scope switcher in the customer shell;
   - OIDC and MFA entry states exactly as S1 defines them (honest unavailable/placeholder states, no fake flow).
2. **Minimal serving integration deferred from C-WP-01:** mount `web/compass/` at `/portal/` using FastAPI `StaticFiles(html=True)` mirroring `mount_dashboard`, plus a **server-side `cloud_account.enabled` gate**. The flag stays default-off. The mount exposes no secret and adds no API path.
3. **State and error contract** for the customer auth UI: loading, signed-out, signed-in, restored, scope-selected, invitation lookup (masked), invitation accepted, invitation errors (404/409/410/422), login errors (401/422/429), disabled (`cloud_account.enabled=false`), forbidden (403), not found, request-id error state. No fake values, no fake zeros, no fabricated endpoints.
4. **Route-registry/auth wiring updates** that preserve the accepted `/portal/` hash namespace and the no-token-in-URL rule.
5. **Tests and evidence** named in §7: static, route-registry, a11y-contract, live a11y via the existing harness, backend mount, flag-off, and evidence pack under the proposed path.

### 3.2 Out of scope (explicit)

- **No new S1 routes.** The 24 accepted routes in `S1_SESSIONS_AUTH_SCOPE_SPEC.md:94-122` are the ceiling. Do not add `/admin/auth/signup`, `/admin/auth/oidc/*`, password-reset, MFA, or org/workspace routes beyond that list.
- **No backend route behavior changes** to existing S1 handlers, role matrix, session logic, cookie, CSRF, error taxonomy, audit rows, or schema/migration `0012`.
- **No operator-console or Glasshouse changes** beyond the minimal `/portal/` mount and server-side flag gate approved for this slice. No `web/dashboard/**`, no `api/admin.py`, no operator auth/OIDC paths, no TBR-14 changes, no `/admin/console` or `/admin/dashboard` customer links.
- **No fake data, fake endpoints, fake success, or fake zero.** If S1 has no route, the UI says so honestly and does not simulate it.
- **No sign-up implementation** unless an accepted S1 route exists; none exists in S1, so sign-up is deferred and renders an honest unavailable state (see §5.7 and open item P-CWP02-04).
- **No OIDC login flow and no MFA enrolment:** S1 has no OIDC HTTP route and only the `"not_available"` MFA placeholder. UI shows the honest unavailable/placeholder state.
- **No member administration, invitations issued, roles editing, workspace create/archive/edit, wallet, billing, keys, budgets, audit UI, notifications, privacy, or other C-WP-03–C-WP-10 pages.** Scope switcher is read/select only; `#/members`, `#/settings/*`, etc. remain disabled shells.
- **No admin key, operator OIDC credentials, operator tokens, or operator session reuse** in customer browser storage, URL, or DOM.
- **No secret/token in hash or query.** Invitation token is a form body field only (C-WP-01 accepted rule; `C_WP01_CUSTOMER_WEBAPP_FOUNDATION_SCOPE_SPEC.md:123-163`).
- **No flag flips.** `cloud_account.enabled`, `billing.enabled`, `console.writes_enabled`, `source_typing.enabled` remain default-off; no config default change.
- **No edits to `APPROVALS.md`, `PHASE_MAP.md`, accepted specs, existing tests beyond additive test files, or code outside the file list in §4.** No branch/commit/merge/rebase/push; no secrets.

---

## 4. Exact files and modules

All paths are new/modified only if the owner accepts this spec. Existing paths not listed must remain byte-unchanged.

| Path | Change | Purpose / constraint |
|---|---|---|
| `web/compass/index.html` | modify | Keep shell, landmarks, 23-route registry, `/portal/` base. Add minimal signed-in scope switcher/session controls and live auth markup hooks using existing component classes and accessible names. Keep `data-cloud-account="disabled"` as the document default before any server/config state is known. Do not add network URLs or secrets. |
| `web/compass/compass.js` | modify | Add the customer auth client. Replace the static auth-shell renderers on the three auth routes with live forms using `fetch` to the **relative same-origin** S1 paths only; keep all other 19 data routes disabled; keep route registry normalization; add session-restore (`GET /admin/auth/me`), login/logout, invitation lookup/accept, own-session revoke, org/workspace scope switcher. No `innerHTML`; use DOM creation/`textContent`. No `document.cookie` reads/writes; the HttpOnly cookie is browser-managed. Send `X-Sabi-Tenant-Request: 1` on state-changing authenticated endpoints. Never put tokens/secrets in hash, query, DOM attributes, `localStorage`, or `sessionStorage`. `credentials: "same-origin"`. |
| `web/compass/compass.css` | modify | Add styles only for auth forms, scope switcher, session panel, and the honest disabled/OIDC/MFA states, reusing C-WP-01 tokens/classes and preserving focus-visible, reduced-motion, dark/light, 1440/390. |
| `web/compass/design-system.html` | modify (optional, only if new primitives need preview) | Static primitive preview; no live data/network. |
| `scripts/compass_a11y_tree_verify.mjs` | modify | Keep existing 12-check harness shape and default `/portal/` URL. Extend it to verify the C-WP-02 auth states and scope switcher, with `EXPECTED_CHECKS` increased from 12 to the count recorded in §7.4 (**PROPOSED — owner confirmation needed**, P-CWP02-06). Preserve exit 0/1/2 and JSON output. |
| `src/sabiroute/api/portal.py` (new) | **PROPOSED — owner confirmation needed** | The minimal `/portal/` static mount. Semantics mirror `dashboard.py:29-55`: `PORTAL_MOUNT_PATH = "/portal"`, `portal_dir(web_dir)` returning `web_dir / "compass"` only when present, `mount_portal(app, web_dir) -> bool` using `StaticFiles(html=True)`. The mount is unauthenticated and secret-free, like `/admin/dashboard`; the auth boundary remains the S1 API and `cloud_account.enabled`. |
| `src/sabiroute/main.py` | modify (minimal) | Import/call `mount_portal` after the existing `/app` and dashboard mounts (`main.py:568-576`), only when `web_dir` is present. Apply the server-side `cloud_account.enabled` gate shape chosen by the owner (see P-CWP02-02). No changes to existing router includes, middleware order, or the S1 flag block (`main.py:560-566`). |
| `src/sabiroute/config/models.py` | no behavior change | `cloud_account.enabled` stays `False` (`:1010-1019`). Only touch if an owner-approved new config field is required; default proposal adds none. |
| `tests/test_compass_webapp_static.py` | modify | Update static assertions for auth forms (allowed network only to relative S1 paths; still no operator/admin-key/secret markers; no `document.cookie`). |
| `tests/test_compass_route_registry.py` | modify | Assert registry still has 23 routes, `/portal/` base, no token/secret query keys; auth routes state may change to a live-auth state while the three auth route hashes remain exact. |
| `tests/test_compass_a11y_contract.py` | modify | Update auth-shell contract from “non-submitting shell” to the live auth contract: labelled controls, error live regions, focus management, honest disabled/OIDC/MFA/sign-up states. |
| `tests/test_compass_a11y_tree.py` | modify | Keep the live a11y test; point it at the new real FastAPI mount or a preview, per §7.4; require the new `EXPECTED_CHECKS`. |
| `tests/test_compass_auth_contract.py` | new | Contract tests for the auth UI state machine, request shapes, error copy, no-secret-in-URL, CSRF header presence on state-changing calls, scope switcher data derivation, and OIDC/MFA/sign-up honest states (static/unit; §7.2). |
| `tests/test_compass_portal_mount.py` | new | Backend mount and flag-off tests: `/portal/` serves the shell; no `/admin` route is added or changed; no tenant route is registered when `cloud_account.enabled=False`; S1 route count remains 24; operator 37 admin routes unchanged; portal mount behavior under flag on/off per P-CWP02-02. |
| `artifacts/operation-compass-cwp02-2026-12-22/` | new evidence directory | **PROPOSED — owner confirmation needed** (P-CWP02-07). Contains `COMPLETED_LEDGER.md`, test logs, `a11y-tree.json`, screenshots, `pre_post_hashes.json`, `no_secret_scan.txt`, `rollback.txt`, `not_proven.md`. |

**Unchanged (must be proven byte-identical outside §4):** `web/dashboard/**`, `src/sabiroute/api/admin.py`, operator auth/OIDC modules, S1 handlers/schema, `config/config.yaml`, `APPROVALS.md`, `PHASE_MAP.md`, `C_WP01_*`, `S1_*`, existing tests other than the additive/modified Compass test files listed, all lockfiles. S1 evidence confirms its own files and route ceiling (`COMPLETED_LEDGER.md:69-86`).

---

## 5. DOM/ARIA, focus, route/hash and state contract

### 5.1 Landing/session model

On boot the customer shell calls `GET /admin/auth/me` with `credentials: "same-origin"` to restore a session. The call is allowed only while the shell is at its `/portal/` static page; it must use a **relative** path (`fetch("/admin/auth/me", { credentials: "same-origin" })`) and must not include an `Authorization` header or admin key.

State machine (client display states; server remains authoritative):

| State | Trigger | Customer view |
|---|---|---|
| `booting` | initial load before `/admin/auth/me` resolves | Skeleton/`aria-busy` on the shell; no fake scope or member name; no flash of a fake signed-in state. |
| `disabled` | Server-side flag gate identifies `cloud_account.enabled=false` (per P-CWP02-02: either `/portal/` is not served/404, or the shell receives the flag-off signal and renders the C-WP-01 disabled shell). `PROPOSED — owner confirmation needed` | Honest C-WP-01 disabled panel: heading `Customer console is not enabled`, body `This is the static foundation for the SabiRoute customer console. Sign-in and account data are not available yet.` No fake sign-in. On every auth/data route. `C_WP01_CUSTOMER_WEBAPP_FOUNDATION_SCOPE_SPEC.md:177`. |
| `signed_out` | `/admin/auth/me` returns 401 `unauthenticated` | On `#/sign-in`: sign-in form. On data routes: redirect to `#/sign-in` with a safe return hash inside `#/…` only (no external URL, no secret); or render an explanatory signed-out state with a sign-in link if redirect is not implemented. Never show a fake signed-in shell. |
| `signing_in` | login submit in flight | Disable submit; `aria-busy`; announce via status; do not clear the form. |
| `signed_in` | `/admin/auth/me` 200 | Shell shows member name/email from S1 `member` (no secrets), organisation name, role summary derived from `roles`, scope switcher, sign-out, and session panel. Data routes remain C-WP-01 disabled shells except auth-outcome pages; no other Compass pages are wired. |
| `invitation_lookup` | `#/invitations/accept` opened | Token input is displayed (or prefilled in the form field from a non-URL source if the user pasted it there). No token in hash/query. |
| `invitation_found` | `GET /admin/auth/invitations/{token}` 200 | Show masked email, organisation name, org role, expires_at from the S1 response. Show password field and `Accept invitation`. |
| `invitation_error` | lookup/accept 404/409/410/422/403 | Neutral typed copy; no existence leak beyond S1’s own responses; request-id if supplied. |
| `signed_out_by_action` | `POST /admin/auth/logout` 204, or own-session DELETE 204 for the current session | Clear client display state, return to `#/sign-in`; cookie is cleared server-side (`tenant_admin.py:261-263`). |
| `error` | Any request ≥5xx or network failure | Typed error copy with request id if present, retry button, no stack trace; no token/secret. |

### 5.2 Sign-in form (`#/sign-in`)

- **Fields:** `Email` (`type="email"`, `autocomplete="email"`, required), `Password` (`type="password"`, `autocomplete="current-password"`, required, minlength hint shown as 8 characters but policy is server-enforced), optional `Organisation slug` field (shown by default or under a `Sign in to another organisation` disclosure; communicates P-S1-08 disambiguation only, never a tenant assertion).
- **Submit:** button `Sign in`. On submit call `POST /admin/auth/login` relative, `Content-Type: application/json`, body `{email, password}` plus `organisation_slug` only when non-empty. No `X-Sabi-Tenant-Request` required on this public route (`S1_SESSIONS_AUTH_SCOPE_SPEC.md:28`, `:96`, `:100`).
- **Success:** 200 `{member}` + `Set-Cookie: sabi_session`; then re-call `GET /admin/auth/me` and render `signed_in`.
- **Errors:** the S1 error body is `{detail: {error: {type, message}}}` (`tenant_admin.py:74-79`; S1 spec `:204-218`). Messages: 401 `unauthenticated` → identical copy for wrong password and unknown email (for example “Email or password is incorrect.”; do not reveal which); 422 `validation_error` with message `ambiguous_login` → show organisation-slug field and explain that this email belongs to more than one organisation and a slug is needed (`tests/test_s1_sessions_and_roles.py:710`); 429 `rate_limited` → “Too many attempts. Try again later.”; 403 `cloud_account_disabled` → disabled state; transport error → error state.
- **ARIA/focus:** `<main>` h1 `Sign in`; labels associated with inputs; error summary in `role="alert"` with `aria-live="assertive"`, focused on first invalid submission; field errors with `aria-describedby`; submit disabled while in flight; Enter submits; no autofocus trap; visible focus ring.
- **No secret in URL:** credentials are never put in hash or query. Form method is not an HTML GET; submission is JS `fetch` with JSON.

### 5.3 Session restore (`GET /admin/auth/me`)

- On any `/portal/` page load, in `signed_out`, `signed_in`, or data routes, call `GET /admin/auth/me` relative with `credentials: "same-origin"` and no CSRF header required for GET.
- **200** body per S1: `{member, roles:[{scope_type, scope_id, role}], organisation, mfa:"not_available"}` (`S1_SESSIONS_AUTH_SCOPE_SPEC.md:102`). The shell displays `organisation.name`, `member.status`, role labels for `roles`, and `mfa: not available` in the session/account summary. `roles` is the only source of scope choices (see §5.6).
- **401 `unauthenticated`** → `signed_out`; if the hash is a protected data route, render signed-out prompt/redirect to `#/sign-in` with safe `#/…` return target only, never an open redirect.
- **403 `cloud_account_disabled`** → `disabled`.
- **403 `forbidden`** → signed-in shell with forbidden notice; do not drop the session unless the server says so.
- **No fake identity:** until `/admin/auth/me` returns 200, the shell never shows a member name, organisation, or workspace.

### 5.4 Sign-out and own-session controls

- **Header control:** a `Sign out` button in the signed-in shell. On click call `POST /admin/auth/logout` relative with `X-Sabi-Tenant-Request: 1` and `credentials: "same-origin"`; 204 clears cookie (`tenant_admin.py:249-263`); render `signed_out` and go to `#/sign-in`.
- **Session panel:** signed-in shell has a disclosure or settings area that calls `GET /admin/auth/sessions` (own only) and lists `id`, `created_at`, `last_seen_at`, `ip_hash` (masked token; `S1_SESSIONS_AUTH_SCOPE_SPEC.md:103`). Each row has `Revoke session` calling `DELETE /admin/auth/sessions/{id}` with `X-Sabi-Tenant-Request: 1`; 204 removes row; 404 shows a neutral “That session was not found.” (`S1_SESSIONS_AUTH_SCOPE_SPEC.md:104`). Revoking the current session signs the member out; confirm before revoking the current session.
- **No “sign out everywhere” route:** S1 has only per-session DELETE; do not invent a bulk endpoint (doc 08 §6 future note is not S1).

### 5.5 Invitation acceptance (`#/invitations/accept`)

- **No token in URL.** The route remains exactly `#/invitations/accept` (`web/compass/index.html:80`); any token is a **form body field**, never a hash, query, path segment, or `localStorage` value. This follows the accepted C-WP-01 rule (`C_WP01_CUSTOMER_WEBAPP_FOUNDATION_SCOPE_SPEC.md:123-163`).
- **Form:** `Invitation token` (password-style text field, `autocomplete="off"`, required), `Find invitation` button calls `GET /admin/auth/invitations/{token}` relative. The token appears in the request **path** of the S1 endpoint by accepted design (`S1_SESSIONS_AUTH_SCOPE_SPEC.md:105`); the client must not log it, must not render it into the page source/history, and must not include it in a retry URL or error message. Browser history stores only `#/invitations/accept`.
  - **200:** show masked `email`, `organisation_name`, `org_role`, `expires_at`; reveal `Password` + `Confirm password` and `Accept invitation` button.
  - **404:** neutral “Invitation not found.” (S1 returns 404 for unknown/used/expired/revoked lookup; `S1_SESSIONS_AUTH_SCOPE_SPEC.md:106`, `:228`).
- **Accept:** `POST /admin/auth/invitations/accept` relative JSON `{token, password}`. No CSRF header required (public route). **201** `{member}` + cookie auto-login (`S1_SESSIONS_AUTH_SCOPE_SPEC.md:105`, `:229-231`); then call `/admin/auth/me` and render `signed_in`.
  - **404:** unknown invitation.
  - **409:** used/already accepted, or active member exists (“This invitation has already been used.”).
  - **410:** expired or revoked (“This invitation has expired or was revoked.”; P-S1-03).
  - **422:** password policy (“Use 8–256 characters.”).
  - **403:** organisation archived or cloud account disabled; show the specific honest message.
- **No lookup/accept token echo:** error copy never repeats the token.
- **OIDC/MFA:** no OIDC invitation route exists; do not show an OIDC accept button as active.

### 5.6 Org/workspace scope switcher

- **Purpose:** the user always knows the active scope (`07_SABIROUTE_DASHBOARD_INFORMATION_ARCHITECTURE.md:13`; `08_SABIROUTE_DASHBOARD_UX_SPEC.md:16`). The switcher is a header/listbox/button pattern with the current scope chip and an accessible menu.
- **Data source only:**
  1. `GET /admin/auth/me` returns `organisation` and `roles:[{scope_type, scope_id, role}]`.
  2. For org-scoped roles (`org_owner`, `org_admin`, `org_viewer`) `GET /admin/org/workspaces` is allowed (`org:read`; `S1_SESSIONS_AUTH_SCOPE_SPEC.md:115`, `:179`), and gives workspace names/ids. Use `limit` and `next_cursor` pagination; do not hard-code a single page.
  3. For workspace-only roles, `/admin/org/workspaces` returns 403 by the S1 matrix (`S1_SESSIONS_AUTH_SCOPE_SPEC.md:179`). Do **not** add a route. Derive the list of workspace ids from `me.roles`; try `GET /admin/org/workspaces/{ws_id}` per workspace id (allowed for the named workspace under S1 §5.4 note, `:186`, `:194`) to show names; if it is forbidden, display the workspace id honestly as `Workspace <id>` rather than inventing a name. **PROPOSED — owner confirmation needed** (P-CWP02-05) because this fallback trades calls for labels.
- **Scope choices:** `Organisation: <name>` (only if the member has an org-scoped role, because data authority is server-enforced), plus each authorised workspace. Default selection: organisation scope when the member has an org role; otherwise the first authorised workspace from `roles` (stable order as returned by the server). The switcher never implies access to an unlisted scope and never calls a route for an unauthorised scope as a probe beyond the permitted `GET /admin/org/workspaces/{ws_id}` fallback above.
- **Effect:** the selected scope is shown in the chip, in the shell header, and used as context/announcement for later Compass pages. In C-WP-02 no data pages are live, so the switcher only changes the displayed scope and the in-memory selection; it does not fetch data pages.
- **Persistence `PROPOSED — owner confirmation needed` (P-CWP02-05):** default is in-memory only (lost on reload); no `localStorage`/`sessionStorage` because C-WP-01 static test forbids storage APIs and a URL query key for workspace is not in the accepted query allowlist (`web/compass/index.html:56`; `tests/test_compass_route_registry.py:48-52`). The owner may approve a URL hash parameter extension or storage key; that is a spec amendment, not assumed.
- **ARIA:** `aria-haspopup="listbox"` or a labelled menu button with `aria-expanded`, `aria-controls`, listbox options with `aria-selected`, Escape closes and returns focus, type-ahead if practical; current scope is announced through the route/live region. Role labels are plain-language (for example `Org owner`, `Workspace admin`), while the raw S1 slugs are data only.
- **States:** no org role but workspace roles → workspace-only switcher; no roles returned (edge) → show “No scope available” honestly; 403/404 from workspace lookup → do not fail the whole shell, fall back to id display; loading skeleton in the switcher; no fake workspace names.

### 5.7 OIDC, MFA and sign-up entry states

- **OIDC:** S1 exposes `TenantOidcSettings` and a verifier only; **no OIDC HTTP route exists** (`S1_SESSIONS_AUTH_SCOPE_SPEC.md:234-236`; S1 ledger `:80`). The sign-in page shows no active “Sign in with SSO/OIDC” button. If an entry point is displayed at all, it is a disabled/hidden-by-flag disclosure with copy: “Single sign-on is not available in this release. Use email and password.” Do not link to a guessed `/admin/auth/oidc/...` URL.
- **MFA:** `me.mfa` value is displayed as “MFA: not available” in the account/session summary; no toggle, enrolment, code field, or fake MFA prompt (`S1_SESSIONS_AUTH_SCOPE_SPEC.md:236`).
- **Step-up/re-auth:** doc 08 §6 describes step-up for sensitive actions (`08_SABIROUTE_DASHBOARD_UX_SPEC.md:121-126`); S1 has no step-up endpoint. C-WP-02 does not implement step-up; note this as deferred/not proven.
- **Sign-up:** S1 has no sign-up route (`S1_SESSIONS_AUTH_SCOPE_SPEC.md:94-122`, `:23`). `#/sign-up` stays an honest unavailable page: heading `Create your account`; copy “Sign-up is not available yet. Ask an organisation owner or admin for an invitation.” No form submit, no fake POST, no endpoint. **PROPOSED — owner confirmation needed (P-CWP02-04):** either keep this unavailable page (recommended) or owner adds a sign-up contract in a future Glasshouse slice.

### 5.8 Route/hash contract changes and unchanged rules

- **Registry:** keep version 1, `base: "/portal/"`, 23 routes, the 12 allowed query keys, and the exact auth hashes `#/sign-in`, `#/sign-up`, `#/invitations/accept` (`web/compass/index.html:51-83`). The three C-WP-02 routes change from `state:"auth-shell"` to the live state names in §5.9, or retain `auth-shell` and get a `liveAuth: true` marker; **PROPOSED — owner confirmation needed (P-CWP02-03)**. Tests and a11y harness must use the chosen metadata.
- **No token in hash/query/path (client URL):** invitation route has no `?token=`; sign-in has no credentials in URL; no `key_hash`, admin key, session token in any hash. Session cookie is HttpOnly, Secure, SameSite=Lax, Path=`/` (`tenant_admin.py:249-260`).
- **Return hash after sign-in:** only an internal `#/…` hash that is a known registry route or `#/not-found`; reject `http://`, `//`, `javascript:` and unknown paths.
- **Disabled pages:** the other 19 data routes keep the C-WP-01 disabled shell and C-WP-01 copy until their own slices. The signed-in shell must not imply those pages are live.
- **`not-found` and unknown paths:** unchanged neutral `not-found` route with link to `#/overview`. A `#/invitations/accept/<token>` path is a 404-like not-found, never a token echo.
- **Focus/title/announcer:** hash changes continue to update `document.title`, `#page-title`, `aria-current`, `#route-announcer`, and `#route-view` (`C_WP01_CUSTOMER_WEBAPP_FOUNDATION_SCOPE_SPEC.md:123-163`).
- **Network policy:** the only network targets the Compass app may request are the accepted S1 relative paths listed in §7.2, same-origin, with `credentials: "same-origin"`. No `/admin/dashboard`, `/admin/console`, `/admin/api-keys`, `/v1/*`, `/app`, operator OIDC, or external origins. No `localStorage`, `sessionStorage`, `document.cookie`, WebSocket, EventSource, sendBeacon, or service workers.

### 5.9 Error and state microcopy (proposed exact strings)

| State | Heading / copy | Source |
|---|---|---|
| Disabled | `Customer console is not enabled` / `This is the static foundation for the SabiRoute customer console. Sign-in and account data are not available yet.` | C-WP-01 accepted (`C_WP01_CUSTOMER_WEBAPP_FOUNDATION_SCOPE_SPEC.md:177`) |
| Sign in | `Sign in`; labels `Email`, `Password`, `Organisation slug (optional)`; submit `Sign in` | This spec |
| Login 401 | `Email or password is incorrect.` (same copy for both S1 401 cases) | S1 `:100`, `:211` |
| Login 422 ambiguous | `This email belongs to more than one organisation. Enter an organisation slug.` | S1 `:100`, `:217`; test `:710` |
| Login 429 | `Too many sign-in attempts. Try again later.` | S1 `:100`, `:218` |
| Sign out | Button `Sign out`; on success return to `#/sign-in` | This spec |
| Sessions | `Your sessions`; columns `Started`, `Last seen`, `Session`; action `Revoke session`; empty `No active sessions.` (only after a successful 200 list; never a fake zero) | S1 `:103-104` |
| Invitation lookup | `Accept invitation`; label `Invitation token`; button `Find invitation`; 404 `Invitation not found.` | S1 `:105-106`, `:228` |
| Invitation accept | labels `Password`, `Confirm password`; button `Accept invitation`; 409 `This invitation has already been used.`; 410 `This invitation has expired or was revoked.`; 422 `Use 8–256 characters.`; 403 `That action is not available for this invitation.` | S1 `:105`, `:229` |
| Sign-up | `Create your account`; `Sign-up is not available yet. Ask an organisation owner or admin for an invitation.` | This spec, P-CWP02-04 |
| OIDC | `Single sign-on is not available in this release. Use email and password.` | S1 `:235` |
| MFA | `MFA: not available` (placeholder value from `me.mfa`) | S1 `:236` |
| Scope switcher | `Scope`; option labels `Organisation: <name>`, `Workspace: <name or id>`; fallback `Workspace <id>`; no scope `No scope available` | This spec, P-CWP02-05 |
| Error | `Something went wrong. Retry.` plus `Request ID: <id>` when the `X-SabiRoute-Request-Id` response header is present | S1 `:62`, `:204-218`; doc 07 `:130` |
| Forbidden | `You do not have permission for that action.` with plain-language role needed when S1 supplies it | doc 07 `:126`; S1 `:212` |
| Signed out on data route | `Sign in to view this page.` + `Sign in` link to `#/sign-in` with internal return hash only | This spec |

All copy avoids secrets/tokens/internal paths, uses `organisation`, `workspace`, `key`, `budget`, `wallet` consistently, and dates in RFC 3339 UTC with a local-time/UTC note where a date is shown (`08_SABIROUTE_DASHBOARD_UX_SPEC.md:112-118`; S1 `:204-218`).

---

## 6. Roles and permissions

The server enforces every permission. C-WP-02 client logic may **only** use the accepted S1 six-role matrix (`S1_SESSIONS_AUTH_SCOPE_SPEC.md:173-202`) and must never be the authority.

| Capability in this slice | Allowed by S1 | C-WP-02 UI behaviour |
|---|---|---|
| Login `POST /admin/auth/login` | public (rate-limited) | Sign-in form; 401/422/429 handling; no role check client-side. |
| Logout `POST /admin/auth/logout` | any signed-in session (`self:session`) | Signed-in only; hidden/signed-out prompt otherwise. |
| `GET /admin/auth/me` | any signed-in session | Session restore; role summary; scope derivation. |
| `GET /admin/auth/sessions` | own only | Session panel list. |
| `DELETE /admin/auth/sessions/{id}` | own session only | Revoke row; 404 neutral. |
| Invitation lookup/accept | public with token | Token form only; no URL token. |
| `GET /admin/org/workspaces` | `org:read`: `org_owner`, `org_admin`, `org_viewer` | Workspace names for org-role members; otherwise do not rely on it. |
| `GET /admin/org/workspaces/{ws_id}` | `workspace:read`: org roles (`org_owner`, `org_admin`, `org_viewer`) and the named workspace's `workspace_admin`, `workspace_member`, `workspace_viewer` (S1 note, `:194`) | Workspace-only fallback labels; 403/404 fall back to id. |
| `GET /admin/org/workspaces` for workspace-only roles | **403** by matrix | Do not call as a probe from a workspace-only session, or handle 403 silently without showing a failure. |

- **No client-side role editing, invite issuing, workspace creation/archive, member removal, or audit UI** in C-WP-02; these are C-WP-07/C-WP-10/C-WP-05 later and are not implemented here.
- **No privilege inference from URL/scope:** the selected scope in the switcher is a UI context only; the server derives tenant from the session (`S1_SESSIONS_AUTH_SCOPE_SPEC.md:96`, `:199-201`). The client never sends an organisation or workspace id as authority.
- **CSRF:** every state-changing authenticated request (`logout`, `DELETE /admin/auth/sessions/{id}`) sends `X-Sabi-Tenant-Request: 1`; GETs do not require it; public login/invitation routes are exempt from that header by S1 P-S1-12 (`S1_SESSIONS_AUTH_SCOPE_SPEC.md:28`, `:96`, `:204-218`).
- **No admin key/OIDC operator path:** the customer app never asks for or stores `SABIROUTE_ADMIN_KEY`, operator OIDC credentials, or operator tokens; operator routes are never fetched (`SABIROUTE_PRODUCT_SYNTHESIS.md:52`).
- **Operator console unchanged:** `/admin/dashboard` and `/admin/console` remain operator/Lantern surfaces; no customer navigation, link, or fetch reaches them.

---

## 7. Tests and acceptance evidence

### 7.1 Static tests (`tests/test_compass_webapp_static.py`)

- Customer assets still exist; only relative same-origin S1 paths are present in `compass.js`; no hard-coded admin key, bearer token, operator OIDC URL, `/admin/dashboard`, `/admin/console`, `/admin/api-keys`, `/v1/`, `/app`, or external origin.
- No `localStorage`, `sessionStorage`, `document.cookie`, `innerHTML`; DOM construction uses safe primitives.
- No token in hash/query construction for sign-in or invitation; `#/invitations/accept` is the only invitation hash.
- Auth forms exist with labelled email/password/token fields; no HTML GET form; submit is a JS handler; no `onclick=""` inline handlers.
- Operator assets (`web/dashboard/**`) are unchanged (hash/byte comparison in evidence).
- No secrets scan over `web/compass/**` and the new tests/scripts.

### 7.2 Route-registry and auth-contract tests (`tests/test_compass_route_registry.py`, new `tests/test_compass_auth_contract.py`)

- Registry still has 23 routes, base `/portal/`, exact auth hashes, no token/secret query keys, and role arrays as before (or the approved live-auth metadata from P-CWP02-03).
- The client target allowlist is exactly the accepted S1 routes used by this slice: `POST /admin/auth/login`, `POST /admin/auth/logout`, `GET /admin/auth/me`, `GET /admin/auth/sessions`, `DELETE /admin/auth/sessions/{id}`, `GET /admin/auth/invitations/{token}`, `POST /admin/auth/invitations/accept`, `GET /admin/org/workspaces`, `GET /admin/org/workspaces/{ws_id}` as relative same-origin requests. No other `/admin` path appears in a fetch call.
- Request shapes: login JSON has `email`, `password`, optional `organisation_slug`; accept JSON has `token`, `password`; logout and session DELETE include `X-Sabi-Tenant-Request: 1`; GETs do not.
- State machine tests (Node VM or jsdom-free simulation like `tests/test_compass_route_registry.py:117-135`): booting → 401 → signed_out; 200 → signed_in; login 200 → signed_in; login 401 (same copy for unknown email and wrong password); 422 ambiguous shows slug field; 429 shows rate-limit copy; disabled 403 renders disabled; logout 204 → signed_out; session list/revoke states; invitation lookup 200 shows only masked email; accept 404/409/410/422 copy; no token echoed in error text; safe return hash only.
- Scope switcher derivation tests: org-role member uses `me.roles` plus `/admin/org/workspaces`; workspace-only member does not call the org list and falls back to workspace ids on 403; no fake names; no scope available state.

### 7.3 Accessibility-contract tests (`tests/test_compass_a11y_contract.py`)

- Auth forms have accessible names/labels, error live regions (`role="alert"`), focus order, submit disabled-while-busy, Escape/focus-return for any disclosure, and no trap.
- Scope switcher has `aria-expanded`/`aria-controls`, keyboard operation, current-scope announcement, and no focusable hidden content.
- Sign-up/OIDC/MFA unavailable states are named text, not active controls; disabled state copy matches §5.9.
- Focus-visible and reduced-motion CSS still present; dialog semantics unchanged.
- `test_a11y_script_census`: harness exists, default URL `/portal/`, **`EXPECTED_CHECKS` equals the approved count from §7.4**, no admin key, blocks/records network.

### 7.4 Live accessibility-tree test (`tests/test_compass_a11y_tree.py`, `scripts/compass_a11y_tree_verify.mjs`)

- **Reuse the existing harness pattern.** Command (same as the accepted C-WP-01 command, extended target):
  ```bash
  node scripts/compass_a11y_tree_verify.mjs --url http://127.0.0.1:<port>/portal/ --out artifacts/operation-compass-cwp02-2026-12-22/a11y-tree.json --shots-dir artifacts/operation-compass-cwp02-2026-12-22/shots
  ```
  The test serves the real FastAPI app (or the approved `/portal/` mount) on an ephemeral port and runs that command; require exit 0 and the approved `EXPECTED_CHECKS`.
- **`EXPECTED_CHECKS = 12` is the current C-WP-01 count (`scripts/compass_a11y_tree_verify.mjs:444`).** For C-WP-02, **`EXPECTED_CHECKS = 16` `PROPOSED — owner confirmation needed` (P-CWP02-06)**: keep the 12 existing checks and add 4 checks for (13) signed-out sign-in form names/labels/error alert; (14) invitation form has no token in URL and shows masked-email state; (15) scope switcher names/expanded/selected and keyboard/Escape; (16) honest disabled/OIDC/MFA/sign-up states with no active fake controls. If the owner prefers keeping 12, fold these into the existing checks and record that choice; the count used by the test and script must be identical.
- Record the result as automated tree inspection only, not a human screen-reader pass (same caveat as C-WP-01, `scripts/compass_a11y_tree_verify.mjs:10-12`).
- Screenshots: dark/light at 1440 px and 390 px for signed-out sign-in, invitation lookup/found, scope switcher open, disabled state, and sign-up/OIDC/MFA unavailable states.

### 7.5 Backend mount tests (new `tests/test_compass_portal_mount.py`)

- With `cloud_account.enabled=True`: app serves `/portal/` (`GET /portal/` 200, HTML shell; `/portal/compass.js` 200); `/portal/` is a static `StaticFiles(html=True)` mount named as approved; `/admin/dashboard` still serves as before; app route set differs from baseline only by the portal mount (+66).
- With `cloud_account.enabled=False` (default): no tenant routes are registered (S1 contract tests `tests/test_s1_auth_contract.py:95-114`; repeat/guard here); `/admin/auth/login` and `/admin/auth/me` return 404; `/portal/` behavior matches the owner-approved P-CWP02-02 choice (always-served shell with honest disabled state, or absent when flag off); no flag value is changed by the mount; no new `/admin` route.
- The portal mount does not add `Authorization`, admin-key, or operator-OIDC dependencies; the S1 API remains cookie-auth only.
- OpenAPI route count is unchanged (24 tenant routes when enabled; 0 when disabled; operator 37 unchanged); full route diff proves no new S1 route.
- `portal_dir(web_dir)` returns `None` when `web/compass` is absent, and the mount is skipped without error (mirrors `dashboard.py:33-50`).
- `main.py` wiring order: portal mount after routers and after the existing `/app` + dashboard mounts; no router inclusion order change; middleware unchanged.

### 7.6 Flag-off and secret checks

- Default `cloud_account.enabled=False`, `console.writes_enabled=False`, `billing.enabled=False`, `free_pool.enabled=False`, `source_typing.enabled=False` in `config/models.py` remain unchanged; test them.
- `SABIROUTE_ADMIN_KEY` absent from `web/compass/**`, tests, evidence; no cookie token, session token, password, invitation token, or hash in logs/evidence/screenshots; no token in URL.
- No `Authorization` header or admin key in customer JS; no `localStorage`/`sessionStorage`/`document.cookie`.
- `git diff` protected paths outside §4 remain unchanged; `web/dashboard/**` byte-identical; `APPROVALS.md`/`PHASE_MAP.md` unchanged by the build.

### 7.7 Commands and evidence pack

From repo root, after acceptance only:

```bash
./.venv/bin/python -m pytest -q tests/test_compass_webapp_static.py tests/test_compass_route_registry.py tests/test_compass_a11y_contract.py tests/test_compass_auth_contract.py
./.venv/bin/python -m pytest -q tests/test_compass_a11y_tree.py
./.venv/bin/python -m pytest -q tests/test_compass_portal_mount.py
./.venv/bin/python -m pytest -q tests/test_s1_auth_contract.py tests/test_s1_sessions_and_roles.py
node --check web/compass/compass.js
node --check scripts/compass_a11y_tree_verify.mjs
./.venv/bin/ruff check .
./.venv/bin/mypy src
./.venv/bin/python -m pytest -q -p no:cacheprovider --ignore=tests/test_harness_conformance_r2b.py
```

Evidence path **`PROPOSED — owner confirmation needed` (P-CWP02-07)**: `artifacts/operation-compass-cwp02-2026-12-22/` containing `COMPLETED_LEDGER.md`, `static_tests.log`, `route_registry_tests.log`, `a11y_contract.log`, `auth_contract.log`, `a11y_tree_test.log`, `a11y-tree.json`, `portal_mount.log`, `flag_off.log`, `full_suite_excl_pindrift.log`, `ruff.txt`, `mypy.txt`, `node-check.txt`, `shots/`, `pre_post_hashes.json` (protected paths and `web/dashboard/**` unchanged), `no_secret_scan.txt`, `rollback.txt`, `not_proven.md`. Must stay green unchanged: all existing C-WP-01 tests (adjusted only per §4), S1 suites, `test_phase15_dashboard_static.py`, `tests/test_phase15_dashboard_serving.py`, `tests/test_dashboard_contract.py`, `tests/test_phase15_a11y_tree_census.py`, and full suite excluding the known pin-drift `tests/test_harness_conformance_r2b.py`.

**Not proven by these tests (goes in `not_proven.md`):** automated a11y is not a human screen-reader pass; no PG-specific test is claimed by C-WP-02; no real OIDC/MFA/sign-up flow exists; no password-reset flow exists; no later Compass data page is live.

---

## 8. Out of scope (restated)

- Any S1 route addition or backend behavior change; any change to role matrix, session lifetime (idle 12 h/absolute 7 d/touch ≤60 s), cookie flags, CSRF, error taxonomy, audit, or schema `0012`.
- Operator console/Glasshouse work beyond the minimal `/portal/` mount + `cloud_account.enabled` gate approved in §4; no `web/dashboard/**`, `api/admin.py`, or TBR-14 changes.
- Sign-up implementation, password reset, OIDC login flow, MFA enrolment/verification, step-up re-auth, SSO/SCIM, Free Pool `WP-11`.
- Member administration, invite issuing/revocation UI, role editing, workspace management, keys, budgets, wallet/billing, audit, notifications, privacy, activity — all later slices.
- Fake data/endpoints/success; any network call other than the allowed same-origin S1 paths; admin key/operator tokens in browser storage, URL, DOM, logs, or evidence.
- Flag flips; edits to `APPROVALS.md`, `PHASE_MAP.md`, accepted specs, or existing tests beyond the listed Compass test changes; branch/commit/merge/rebase/push; secrets.

---

## 9. Rollback

- Customer UI and tests: revert only the C-WP-02 edits in §4; C-WP-01 foundation remains as accepted.
- Serving integration: remove the `/portal/` mount call from `main.py` and the `portal.py` helper; `/app`, `/admin/dashboard`, and S1 routers are untouched. No schema or migration rollback is needed (C-WP-02 adds none).
- Flags: none were flipped; restoring the mount leaves `cloud_account.enabled=False` as the default; the S1 ledger's flag-off proof still holds.
- Evidence: keep `artifacts/operation-compass-cwp02-2026-12-22/` with `rollback.txt`; owner records status in `APPROVALS.md` and `PHASE_MAP.md` (owner act, not this draft).
- Data: no customer auth data is created by this slice; test data uses test-local S1 fixtures and is not persisted.

---

## 10. Open `[BE-check]` items (implementation-time verification) and owner decisions

### 10.1 Open `[BE-check]` items

| Id | Item | Resolution / required check |
|---|---|---|
| BE-CWP02-01 | Does S1 return CSRF 403 `csrf_header_required` for state-changing auth calls without the header, and is the header name exactly `X-Sabi-Tenant-Request` with value `1`? | VERIFIED BY INSPECTION: constants `CSRF_HEADER = "X-Sabi-Tenant-Request"` (`tenant_admin.py:61`); request check compares header to `"1"` (`tenant_admin.py` `_resolve_caller`); S1 `:28`, `:96`; test `tests/test_s1_sessions_and_roles.py:742` expects `csrf_header_required`. Re-verify at implementation with a mounted app. |
| BE-CWP02-02 | Exact flag-off gate shape at the shell. Options: (A) `/portal/` is always mounted as a secret-free shell; the `/admin/auth/me` 404 (tenant routers unregistered when flag off) drives the honest disabled state; (B) `/portal/` is mounted only when `cloud_account.enabled` is true (flag-off `/portal/` 404), consistent with doc 08 §7 “not shown” (`08_SABIROUTE_DASHBOARD_UX_SPEC.md:134`). | **OPEN — owner confirmation needed (P-CWP02-02)**. Recommendation: A, because accepted P-CWP01-03 requires the visible honest disabled shell and the shell is secret-free like `/admin/dashboard`; document how the client distinguishes “flag off” from “not signed in” when `me` returns 404 (flag-off S1 routers absent → 404; signed-out → 401). |
| BE-CWP02-03 | Route registry state metadata for the three live auth routes: keep `state:"auth-shell"` and add `liveAuth:true`, or rename to a live state. | **OPEN — owner confirmation needed (P-CWP02-03)**. Static route test must match the chosen value. |
| BE-CWP02-04 | Sign-up: no accepted S1 route exists. | **OPEN — owner confirmation needed (P-CWP02-04)**. Recommendation: keep `#/sign-up` as an honest unavailable page; defer any sign-up contract to a named future Glasshouse slice (`OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md:188`, `:212`). If the owner requires sign-up, stop and obtain an accepted S1 route amendment first. |
| BE-CWP02-05 | Scope switcher labels/persistence for workspace-only members. | **OPEN — owner confirmation needed (P-CWP02-05)**. Recommendation: labels from `/admin/org/workspaces` for org roles and per-workspace `GET /admin/org/workspaces/{ws_id}` fallback (workspace id label when 403/404) for workspace-only roles; in-memory selection only, no URL/storage key in C-WP-02. |
| BE-CWP02-06 | `EXPECTED_CHECKS` for the extended a11y harness. | **OPEN — owner confirmation needed (P-CWP02-06)**. Recommendation: 16 checks (the 12 C-WP-01 checks + 4 C-WP-02 checks in §7.4). |
| BE-CWP02-07 | Evidence path and ledger destination. | **OPEN — owner confirmation needed (P-CWP02-07)**. Recommendation: `artifacts/operation-compass-cwp02-2026-12-22/`; `APPROVALS.md`/`PHASE_MAP.md` updated only by owner at acceptance. |
| BE-CWP02-08 | Does `/admin/auth/me` return 404 (not 403 `cloud_account_disabled`) when the app was built with the flag off, and 403 only if a handler is reached with flag off at request time? | VERIFIED BY INSPECTION: `main.py:560-566` includes routers only when enabled; flag-off app has no route → 404 (`tests/test_s1_auth_contract.py:95-114`); `_gate` returns `cloud_account_disabled` when handler is reached (`tenant_admin.py:162-166`; test `tests/test_s1_sessions_and_roles.py:604-605`). Client must handle both. Re-verify via `tests/test_compass_portal_mount.py`. |
| BE-CWP02-09 | Are `GET /admin/auth/sessions` and `DELETE` shapes/headers exactly as displayed? | VERIFIED BY INSPECTION: S1 `:103-104`; `tenant_admin.py:60-62`; tests `:308-316`; re-check response fields at implementation. |
| BE-CWP02-10 | Does `web/compass/` mount path work with the repo's `_web_dir()` in all deployments (container `SABIROUTE_WEB_DIR`, repo layout, wheel absent)? | VERIFIED BY INSPECTION for current `_web_dir` (`main.py:125-142`); mount helper must return False when `web/compass` is absent. Add a unit test for missing directory. |
| BE-CWP02-11 | Owner has not yet recorded S1 as COMPLETED in `APPROVALS.md`; C-WP-02 starts only after acceptance. | **OPEN — owner confirmation needed**. Record S1 status/acceptance (owner act) and accept this spec before any implementation. |

### 10.2 Owner decisions still required (summary)

All `PROPOSED — owner confirmation needed` items: (1) phase number — recommended 79; (2) P-CWP02-02 flag-off gate shape; (3) P-CWP02-03 registry state metadata; (4) P-CWP02-04 sign-up deferral; (5) P-CWP02-05 scope-switcher labels and persistence; (6) P-CWP02-06 a11y `EXPECTED_CHECKS`; (7) P-CWP02-07 evidence path; (8) S1 COMPLETED status before build; and confirm no changes beyond the minimal `/portal/` mount + flag gate.

---

## 11. Owner gate (checkboxes)

- [x] Owner accepts `docs/planning/C_WP02_AUTH_ACCESS_PORTAL_SCOPE_SPEC.md` in `docs/planning/APPROVALS.md` and assigns the phase number at acceptance (AR-OD-A9): **Phase 79** (2026-12-22).
- [x] Owner confirms **P-CWP02-01**: scope fence — customer auth UI wired only to accepted S1 routes; minimal FastAPI `/portal/` mount and server-side `cloud_account.enabled` gate only; no new S1 route; no operator-console/Glasshouse changes beyond that; no fake data/endpoints.
- [x] Owner confirms **P-CWP02-02**: option A — `/portal/` is always served as a secret-free shell and renders the C-WP-01 honest disabled state when `cloud_account.enabled` is false.
- [x] Owner confirms **P-CWP02-03**: keep `state:"auth-shell"` and add `liveAuth:true` on the three auth routes.
- [x] Owner confirms **P-CWP02-04**: sign-up remains an honest unavailable page and is deferred.
- [x] Owner confirms **P-CWP02-05**: in-memory scope selection with the S1 role-scoped workspace lookup.
- [x] Owner confirms **P-CWP02-06**: a11y harness `EXPECTED_CHECKS = 16` and the stated command/evidence path.
- [x] Owner confirms **P-CWP02-07**: evidence path `artifacts/operation-compass-cwp02-2026-12-22/`.
- [x] Owner records S1 status COMPLETE (owner act) and confirms `cloud_account.enabled` remains default-off.
- [x] Builder confirms: no edits to `APPROVALS.md`/`PHASE_MAP.md`/accepted specs/existing tests outside §4; no branch/commit/merge/rebase/push; no secrets; all unflagged protections remain. (Confirmed at completion — see COMPLETED ledger.)

---

## 12. Traceability

- `docs/planning/OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md:15-54` (snapshot, flags), `:73-87` (locked invariants), `:93-128` (three-operation boundaries), `:176-190` (§4.3 shared UX/a11y, §4.4 auth/backend boundary), `:207-215` (C-WP-02 objective/pages/dependencies/gate), `:380-464` (§8 verification/ledger, §9 errata incl. row 14 `cloud_account.enabled`, row 15 operator-only console).
- `docs/research/dashboard-synthesis-2026-12-21/SABIROUTE_PRODUCT_SYNTHESIS.md:52` (tenancy pages separate from operator console; shared components not reused pages).
- Compass research `04_SABIROUTE_ACCOUNT_AND_DASHBOARD_PRODUCT_SPEC.md:29-64`, `:138-148`, `:231-240` (personas, FR-A, acceptance); `07_SABIROUTE_DASHBOARD_INFORMATION_ARCHITECTURE.md:9-17`, `:88-135` (principles, URL state, visibility, states, operator compatibility); `08_SABIROUTE_DASHBOARD_UX_SPEC.md:9-17`, `:50-60`, `:90-138` (J6 invite, security UX, accessibility, disabled states); `09_SABIROUTE_ACCOUNT_AND_GOVERNANCE_API_SPEC.md:9-84`, `:171-194` (conventions, auth/session endpoints, org/workspaces, matrix, operator routes).
- `docs/planning/OPERATION_GLASSHOUSE_ENGINEERING_BLUEPRINT.md:316-327` (§4.3 WP-02/S1 auth/roles/schema/routes); `S1_SESSIONS_AUTH_SCOPE_SPEC.md:1-30`, `:94-126`, `:155-246`, `:261-322`; S1 ledger `artifacts/operation-glasshouse-wp02-s1-2026-12-22/COMPLETED_LEDGER.md:1-86`; `tests/test_s1_auth_contract.py`; `tests/test_s1_sessions_and_roles.py`.
- `docs/planning/C_WP01_CUSTOMER_WEBAPP_FOUNDATION_SCOPE_SPEC.md:1-21`, `:43-78`, `:123-196`, `:196-290`; `docs/planning/APPROVALS.md:1344-1363` (S1), `:1367-1391` (C-WP-01 Phase 78); `docs/planning/PHASE_MAP.md:156-173`.
- Current tree: `web/compass/index.html:51-83`; `web/compass/compass.js`; `web/compass/compass.css`; `scripts/compass_a11y_tree_verify.mjs:10-18`, `:444-496`; `tests/test_compass_*.py`; `src/sabiroute/api/tenant_admin.py:60-79`, `:249-340`; `src/sabiroute/main.py:125-142`, `:560-576`; `src/sabiroute/api/dashboard.py:29-55`; `src/sabiroute/config/models.py:681-700`, `:988-1019`, `:1150-1160`.
