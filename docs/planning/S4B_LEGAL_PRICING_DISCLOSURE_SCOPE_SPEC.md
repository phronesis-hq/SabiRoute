# S4b — Legal, pricing and disclosure pages scope spec (DRAFT for owner acceptance)

**Name disambiguation:** this is the S4b slice (Operation Glasshouse WP-06; readiness matrix WP-06; AR-OD-A8 order — legal must be COMPLETE before WP-05/S4a enablement). It is not S4a/WP-05 (wallet ledger, checkout, entitlement — accepted Phase 84, `APPROVALS.md:1575`), not S5 analytics, not S8 privacy settings/enforcement, not S6 notifications, not Compass C-WP-06 (customer Wallet & Billing UI) or C-WP-09 (privacy settings), not Operation Lantern, not C0/WP-01–WP-04. It builds on the blueprint §4.7 fence (`OPERATION_GLASSHOUSE_ENGINEERING_BLUEPRINT.md:400–414`), the D02 pricing decision (`docs/business/D02-two-product-strategy.md`, `:110–122`), the register rows `CR-OD-L1/L2/L3`, `CR-OD-W5`, `CR-OD-X3`, `CR-OD-N3` (`CONSOLIDATED_OWNER_DECISION_REGISTER.md:127,142–145`, all `ANSWERED — CONDITIONAL` at `:33`, residual R-03 at `:55`) and `CR-OD-X2` (`:147`).

**Status:** Accepted (2026-12-22, owner) — Phase 85. Accepted as drafted under AR-OD-A9 with all P-S4B-01…P-S4B-20 confirmed as proposed (`APPROVALS.md` — "Operation Glasshouse WP-06/S4b — legal, pricing and disclosure pages"). Acceptance is not text approval: the page texts and the receipt wording remain unapproved until a separate dated owner record exists, so every page stays unserved (404) until then (P-S4B-01, R-03).
**Date:** 2026-12-23 · **Owner:** SabiRoute owner
**Phase (assigned under AR-OD-A9 at acceptance):** **Phase 85** — checked 2026-12-23 in `APPROVALS.md` (1616 lines): the highest phase recorded is 84 (WP-05/S4a, `:1575`); the only later entry is the C-WP-04 COMPLETED closure (`:1601`), which carries no new phase. 78–84 are taken (`:1369`, `:1426`, `:1398`, `:1499`, `:1523`, `:1549`, `:1575`). The next unused number is 85; none was claimed at draft.
**Base:** `main` @ `d69e799` (only base branch, CR-OD-G2); working branch `feat/operation-compass-c0-source-typing` @ `e3c0730` with the checkpoint `69ddbe5` plus uncommitted S1–S4a, Lantern and Compass work in the working tree. Line numbers below are at that working tree (2026-12-23) and must be re-read before editing.
**Hard gate before enablement (not waived by acceptance):** `billing.enabled` and `cloud_account.enabled` stay `false` until the owner separately enables them (`config/models.py:996`, `:1019`); each page publishes only after its text is **owner-approved** (P-S4B-01, R-03) — acceptance of this spec is not approval of the text. S4a is built (Phase 84) but not enabled; enabling it still requires WP-06 COMPLETE (`APPROVALS.md:1582`; blueprint `:231`, `:374`).

---

## 0. Open choices — all `PROPOSED — owner confirmation needed`

| Id | Open choice | Proposed default | Section |
|---|---|---|---|
| P-S4B-01 | **Publication gate: text approval per page (R-03)** | Each page is rendered from an owner-approved content record. Until the owner approves a page's text (name, date, approval reference recorded in `APPROVALS.md`), that page is **not served as its draft** — it is absent (`404`) and every link to it is omitted, so no unapproved legal copy is ever published (blueprint `:253`, `:404`; `REGISTER:33`). Acceptance of this spec does not count as text approval; the owner's approval is a separate dated record (sign-off question 2). The builder supplies draft text for owner review in the evidence pack, never on a served page. | §3.2 |
| P-S4B-02 | **P-06: page URL paths** | `/legal/terms`, `/legal/refunds`, `/legal/privacy`, `/legal/subprocessors` and `/pricing` — the blueprint's example paths (`:404`), Compass blueprint `:148` for `/pricing`, and one extra `/legal/subprocessors` for the subprocessor list (blueprint `:402` requires a list but names no path; the Compass public set `:148` has no separate subprocessor URL). Unknown slug under `/legal/` → 404. | §4.1 |
| P-S4B-03 | **How the pages are served (BE-08)** | A new small router `src/sabiroute/api/legal.py` (`APIRouter`, `GET` only) registered in `create_app` **beside** `mount_dashboard`/`mount_portal` in the `_web_dir()` block (`main.py:582–595`), not inside any `cloud_account`/`billing` branch. It reads the per-page approval record and returns the approved page, else 404. No token, no session, no account data. Reason: static mounts are all-or-nothing (`main.py:587` `/app`; `dashboard.py:51` `/admin/dashboard`; `portal.py:41` `/portal`), so a bare file in `web/dashboard/` would publish unapproved drafts and would also sit inside the operator console's directory. **No new flag.** | §3.3 |
| P-S4B-04 | **Where the owned content lives; templates separate from text** | Templates (HTML layout only, no claims) in `src/sabiroute/legal/templates/`; owner-approved content records in `docs/legal/` (one file per page, plain text with a header block: `page`, `version`, `approved_by`, `approved_on`, `approvals_ref`, `body`). Templates never carry a number, a fee statement or a subprocessor name; the copy test enforces that a numeric token or a claim phrase in a template fails. | §3.4 |
| P-S4B-05 | **Footer links and the checkout link** | `web/dashboard/landing.html` `<footer>` (`:63–68`) gains a `<nav>` of links to the approved pages only (omitted when not approved); `web/dashboard/landing.js` is untouched unless a footer behaviour is needed (none proposed). The "checkout link" is the top-up surfaces the Compass wallet pages will own (`C-WP-06`, not built) and the wallet invoices read (`GET /admin/org/wallet/invoices`, `tenant_wallet.py:133`): S4b adds **no checkout page**. Proposed: no `/legal/links` route is built; the footer links are static and the `legal.py` router answers 404 for unapproved pages so a dead link reads as "not yet published". | §4.3 |
| P-S4B-06 | **Exact page set and minimal facts each must state** | Five pages: Terms, Refunds (explicit policy, CR-OD-L2/W5), Privacy (disclosure only — workspace privacy settings are S8), Subprocessors (named only after owner approval, CR-OD-N3), Pricing (D02 only). Minimum facts are listed in §5.1; no claim outside §5.1 may appear (copy test). | §5.1 |
| P-S4B-07 | **Receipt / invoice text (CR-OD-X3)** | Invoice/receipt **copy** (fields, wording) is owner-approved text owned by S4b but rendered by `C-WP-06` later; S4b builds no invoice renderer and changes no S4a route. S4b's content set carries one `receipt` record (owner-approved wording string) for `C-WP-06` to consume; `GET /admin/org/wallet/invoices` (`tenant_wallet.py:133`) stays as S4a accepted it. Receipt fields per CR-OD-X3 (`:148`): viewable in console per top-up, email to Org Owners (email is WP-08/S6, not here), no card data, processor fee separate. | §5.3 |
| P-S4B-08 | **Subprocessor list: named or pending** | The list names **only** subprocessors the owner has approved. Today: owner approval owed (R-03). Proposed default content: one row for the payment processor **Paystack** (CR-OD-W8, CR-OD-X2 default region only — copy fact, no regional infra) marked `owner confirmation needed`, and the email subprocessor row **reserved and not named** until the owner approves the name for WP-08 (CR-OD-N3); until both are approved the Subprocessors page is not published (P-S4B-01). | §5.4 |
| P-S4B-09 | **Pricing page scope vs deferred WP-13/S9** | Pricing states D02 only: Free/self-host $0 (MIT), Starter **$5/month** flat, top-ups never expire, no expiring credits (D02 `:211–215`), inference at cost with zero token markup, no percentage-of-inference fee, processor fees separate (`:216`). The `$5 plan, concretely` table is the source for the Starter row; its "small prepaid credit" amount is unset (residual R-02) and is not quoted as a number. Team/Enterprise rows from D02 §4.2 (`:94–95`) are **not** published (no price exists; unverified claim). Plans/quota UI stays deferred (WP-13 default defer, Compass blueprint `:120`). | §5.2 |
| P-S4B-10 | **No percentage fee, no expiring-credit, no unverified claim** | The copy test (`tests/test_s4b_legal_pages.py`) fails on: `%` in a fee context, "expiring", "expires in", "monthly credit", "markup"/"margin", any currency other than USD in Pricing (§5.2), any number in a template, any subprocessor name not in the approved list. Wording list is `PROPOSED`. | §6 |
| P-S4B-11 | **Auth, roles and isolation** | Public read-only `GET`; **no auth, no session, no capability, no tenant scope** (matrix WP-06 "Permissions: public"; blueprint `:406`). No account data, no API call, no storage. `HEAD` on a published path answers 200 (Starlette default). No cross-tenant surface exists because nothing is per-tenant. | §4.2 |
| P-S4B-12 | **Error taxonomy** | Published page → 200 `text/html; charset=utf-8`; unapproved or unknown page → **404 `not_found`** (same S1 envelope `{"detail":{"error":{"type","message"}}}` as `tenant_wallet.py:6`); non-GET method → 405 (router has GET only); no 401/402/403/409/422/503. | §4.4 |
| P-S4B-13 | **Flags** | No new flag, no existing flag read by `legal.py`; routes exist with every flag off (pages are public content, independent of `cloud_account`/`billing`). An unapproved page is absent (404) even when `billing.enabled=true`. No `enabled=True` default added. | §3.5 |
| P-S4B-14 | **Audit / schema / migration** | None. No tenant table, no migration (`SCHEMA_MIGRATIONS` head stays `0016-wp05-checkout-payments`), no audit row, no RLS question. | §6 |
| P-S4B-15 | **Security headers and CSP** | Pages are served through the existing `SecurityHeadersMiddleware` (`main.py:100–124`), so the strict CSP applies (`main.py:63–76`): no inline script/style, same-origin CSS only. Pages use a same-origin stylesheet (`legal.css`, `PROPOSED`); no analytics, no external font, no `http(s)://` asset. Add the published pages to the served-UI header test's path list (`tests/test_phase17_security_headers.py:79–95`) and assert the same policy. | §4.5 |
| P-S4B-16 | **PostgreSQL proof** | Not applicable — no schema. Gate records "PG: n/a (no schema change)" with the last known PG run cited from the S4a ledger; no new PG suite. | §7 |
| P-S4B-17 | **Test and evidence paths** | New `tests/test_s4b_legal_pages.py` with the four blueprint names (`:409`) plus approval-gate, footer and template-boundary tests (§6). Evidence `artifacts/operation-glasshouse-s4b-<build-date>/` with `COMPLETED_LEDGER.md` (blueprint §6.3), focused/full/ruff/mypy logs, copy-test output, approval record copy, served-path log, flag-off proof, rollback note, `not_proven.md`. | §6 |
| P-S4B-18 | **Rollback** | Delete `api/legal.py`, `legal/` package, `docs/legal/`, the footer `<nav>`, the new test and the header-test path additions; revert. No data, no schema, no flag. | §8 |
| P-S4B-19 | **Draft texts for owner review** | The builder may draft candidate wording for Terms/Refunds/Privacy/Subprocessors/Pricing/receipt in the evidence pack for the owner to edit and approve; a drafted text that is not approved is never served. The approval record (page, version, date, owner approval reference) is the only thing that publishes a page. | §3.2 |
| P-S4B-20 | **Governing-law and contact wording in Terms** | Not found in any accepted source. Proposed: the Terms record states only D02 facts and an explicit `owner text required` slot for governing law and contact; the page is not published until the owner fills it (P-S4B-01). No legal claim is invented by the builder. | §5.1 |

---

## 1. Goal

Publish the public legal, pricing and disclosure pages whose absence is the known blocker before any live money (I-15; CR-OD-L1/L2/L3, W5, X3, N3 — all conditional on owner-approved text, register `:33`, residual R-03 `:55`), using only facts closed by D02 and the register, and serving a page only when its text carries an owner approval record. Done means: the five paths answer 200 with approved content and 404 while unapproved; the footer links only published pages; the copy test proves the D02 facts are stated and no prohibited claim, number-in-template or unapproved subprocessor appears; no route is added to the TBR-14 or tenant planes; every existing dashboard/console/Compass test stays green; flag-off behaviour of every other route is byte-identical.

## 2. Verified starting point (working tree, 2026-12-23)

| Fact | Evidence |
|---|---|
| No legal, pricing, refunds, privacy or subprocessor page exists: `web/dashboard/` holds `index.html`, `dashboard.js`, `dashboard.css`, `landing.html`, `landing.css`, `landing.js`, `styles.css` only; `CR-OD-L3` notes "no pricing page exists in `web/dashboard/landing.html`" | `ls web/dashboard`; register `:145`; blueprint `:139`, `:403` |
| `landing.html` is a 72-line demo surface ("demo surface · not the live console"), links only `landing.css?v=1` (`:7`) and `landing.js?v=1` (`:70`); its `<footer>` (`:63–68`) has one paragraph and no links | `web/dashboard/landing.html:1–72` |
| `landing.html` is **not served by any route found**: no `main.py`/router reference to `landing`; the `/app` mount serves `web/index.html`; `mount_dashboard` serves `web/dashboard/` at `/admin/dashboard` (`dashboard.py:29`, `:51–56`) so `landing.html` would be at `/admin/dashboard/landing.html` — blueprint BE-08 (`:161`) "static-file mount used to serve landing.html" does not resolve to a dedicated mount | grep `landing` in `src/sabiroute`; `main.py:587`, `:590`, `:594`; `api/dashboard.py:29,51`; `api/portal.py:18,41` |
| `_web_dir()` resolves `SABIROUTE_WEB_DIR` else `<repo>/web` else `/srv/sabiroute/web` (`main.py:126–143`); the `_web_dir()` block mounts `/app`, calls `mount_dashboard(app, web_dir)` and `mount_portal(app, web_dir)` (`main.py:582–595`) | `main.py:126–143`, `:582–595` |
| Strict CSP on every response (`main.py:63–76`, middleware `:100–124`): `default-src 'self'`; `script-src 'self'`; `style-src 'self'`; no inline; `frame-ancestors 'none'`; test asserts served UIs carry it (`tests/test_phase17_security_headers.py:79–95`) and static UI assets are same-origin CSP-safe (`:98–132`) | `main.py`; that test file |
| Flags off: `BillingSettings.enabled = False` (`models.py:996`), `CloudAccountSettings.enabled = False` (`:1019`), `ConsoleSettings.writes_enabled = False` (`:700`), `SourceTypingSettings.enabled = False` (`:689`); `config/config.yaml` has no `billing:`/`cloud_account:` key | `config/models.py`; grep `config/config.yaml` |
| S4a routes (tenant plane, `cloud_account.enabled` + `billing.enabled`, `main.py:564–579`): `tenant_wallet.py` `router` prefix `/admin` (`:45`) and `webhook_router` prefix `/admin/billing` (`:46`); routes `GET /admin/org/wallet` `:91`, `…/wallet/ledger` `:108`, `…/wallet/invoices` `:133`, `POST …/wallet/checkout-intents` `:149`, `GET …/checkout-intents/{reference}` `:238`, `POST …/{reference}/verify` `:254`, `POST …/wallet/adjustments` `:305`, `POST /admin/billing/paystack/webhook` `:361`; error envelope `{"detail":{"error":{"type","message"}}}` (`:6`) | `api/tenant_wallet.py` |
| Compass customer console (`web/compass/`, mounted at `/portal`, `portal.py:18`, `:41`): `#/wallet`, `#/wallet/top-up`, `#/wallet/invoices` are registered `disabled`, slice `C-WP-06` (`compass/index.html:109–111`, `:119`); `#/privacy` is `C-WP-09` (`:38`, `:114`); no legal/pricing pages exist in Compass | `web/compass/index.html`; C-WP-01 spec `:144–154`, `:203` (`test_no_operator_console_reuse` forbids `web/dashboard`, `landing.html`, `dashboard.js` in Compass assets) |
| Existing tests that constrain `web/dashboard/`: `test_phase15_dashboard_static.py` (64 functions; reads `index.html`, `dashboard.js`, `dashboard.css` by name), `test_phase15_dashboard_serving.py` (mount, redirect, admin auth unchanged), `test_dashboard_contract.py` (7), `test_compass_webapp_static.py::test_no_operator_console_reuse` (`:116–126`, asserts `web/compass` text does not name `landing.html` etc.), `test_phase17_security_headers.py` | grep/wc |
| D02 closed pricing terms (CL-01, register `:174`; D02 `:110–122`, `:160–170`): USD list price, one table; Paystack at checkout (Nigeria, converting at checkout); **$5/month** Starter plan flat; never-expiring top-ups; no expiring credits; inference at **exact cost**, zero token markup; **no percentage-of-inference fee**; processor fees passed through separately and disclosed; "Do not publish a margin figure"; Team/Enterprise shapes exist in D02 §4.2 (`:94–95`) without prices; D02 status is "Draft for owner review" (`:3`) but its money terms are closed by CL-01 | `docs/business/D02-two-product-strategy.md`; register `:174` |
| Register legal rows: `CR-OD-L1` publish before any billing launch; `CR-OD-L2` refund policy explicit, not silent; `CR-OD-L3` pricing copy D02 only, no fee tiers or multipliers; `CR-OD-W5` explicit published refund/chargeback policy, manual audited adjustments only; `CR-OD-X3` receipt viewable in console per top-up, email to Org Owners, no card data, processor fee separate; `CR-OD-N3` one email provider behind injected transport, disclose as subprocessor before enabling; `CR-OD-X2` default region only, copy fact, no regional infra | register `:127`, `:142–148`, `:55` |
| No email transport or subprocessor name exists in code (grep `sendly|resend|smtp|subprocessor` in `src/sabiroute` → 0 hits); WP-08/S6 is not built | grep |
| Blueprint §4.7 fence, files, schema "none", routes "none new API; static GET paths only", frontend, permissions, invariants, test names, evidence, rollback, DoD; §3.2 WP-06 row (`:232`); §5.3 P-06 (`:573`); §6.2 gate (`:620–633`) | blueprint `:232`, `:400–414`, `:573`, `:620–633` |
| Gate state at draft: C0 accepted (`APPROVALS.md:1308`); S0 Phase 58 (`:1326`); S1 Phase 58 (`:1344`); S2 Phase 80 (`:1398`); S3 Phase 82 (`:1523`); S4a Phase 84 (`:1575`) built, limits recorded in `artifacts/operation-glasshouse-s4a-2026-12-23/COMPLETED_LEDGER.md`; no S4b entry exists | `APPROVALS.md` |

### 2.1 `[BE-check]` items touched by this slice (blueprint §1.6)

| Blueprint id | Claim to verify at build | Result at draft (2026-12-23) |
|---|---|---|
| BE-08 | "`main.py` static-file mount used to serve `web/dashboard/landing.html`" | **Does not resolve as stated:** no dedicated route serves `landing.html`; the dashboard mount serves the directory at `/admin/dashboard` (`dashboard.py:29`, `:51`). New mount decision in P-S4B-03. Re-verify at build. |
| BE-01 / BE-11 | Full-suite pass/skip counts, known pin-drift failures | Re-run at build (S4a ledger last: 5346 passed, 11 skipped, 0 failed excluding `test_harness_conformance_r2b.py`). |
| BE-12 | `mypy src` file count baseline | Re-run at build (last recorded 368 files, C-WP-04 closure `APPROVALS.md:1601`). |
| §4.7 test anchors | `test_dashboard_contract.py` (7), `test_phase15_dashboard_static.py` (64) stay green | Counts confirmed by `grep -c 'def test_'`; run at build. |

## 3. Architecture and boundaries

### 3.1 No backend logic (blueprint `:402`)
S4b is static public content and the smallest GET router that decides whether a page's text is approved. No database, no session, no API call, no provider call, no new dependency (I-17, I-19). SabiRoute decides, LiteLLM executes — neither is touched.

### 3.2 Approval record is the publication switch (P-S4B-01, P-S4B-19)
- A content record in `docs/legal/` carries a header: `page` (`terms|refunds|privacy|subprocessors|pricing|receipt`), `version`, `approved_by` (must be `owner`), `approved_on` (ISO date), `approvals_ref` (heading/line in `APPROVALS.md`), `body` (the approved text), plus `status` = `approved` only when the owner has recorded it.
- The router serves a page only when its record is present, `page` matches, `approved_by == "owner"`, `approved_on` is a valid ISO date and `approvals_ref` is non-empty; otherwise 404. A `draft`/`pending` record is never served.
- A footer link is emitted only for published pages (same predicate), so the footer never links a 404.
- The builder writes no `approved` record. The owner's acceptance message for S4b may approve the text (sign-off question 2) and the builder then fills the record verbatim from that message; if the message approves only the spec, all pages stay 404 until the owner approves text.
- Changing an approved text is a new record version with a new approval; the previous text is not overwritten silently — the old version stays in `docs/legal/history/` and the served page carries the new version's "Last approved: <date>" line.

### 3.3 Router placement and mount decision (P-S4B-03)
- New `src/sabiroute/api/legal.py`: `legal_router = APIRouter(tags=["legal"])`, GET only, registered in `create_app` inside the `web_dir is not None` block beside `mount_dashboard` / `mount_portal` (`main.py:582–595`) so it follows the same "no static dir, no pages" rule as the sibling UIs. It is registered **outside** the `cloud_account.enabled` branch (`main.py:564–579`).
- The router is a thin adapter over `src/sabiroute/legal/content.py` (load records, approve predicate, render with the template) and `src/sabiroute/legal/templates/` (layout only).
- `web/dashboard/landing.html` is not moved, renamed or re-served by this slice; its footer gains links only.

### 3.4 Template / content separation (P-S4B-04)
- Templates: `<head>` (charset, viewport, title, same-origin stylesheet `legal.css?v=1`), a `<main>` shell with `<h1>`, the approved body rendered as escaped text blocks, "Last approved" line, footer back-links to the published pages. No `<style>`, no `style=`, no inline handler, no `http(s)://` — same rules as `test_phase17_security_headers.py:98–132`.
- A template contains **no number, no currency, no fee statement, no subprocessor name, no percentage**; the copy test reads every template and fails on `[0-9]`, `$`, `%`, and the prohibited phrase list (§6).
- Body text is escaped on render (`html.escape`); no Markdown-to-HTML library is added (new dependency forbidden, I-19); the body is plain text paragraphs separated by blank lines, rendered as `<p>` elements.

### 3.5 Flags (P-S4B-13)
No flag is read or added. With the default config and with every flag off, published pages answer 200 and unapproved pages 404; every existing route behaves byte-identically (flag-off proof test compares a recorded response set before/after). The `_flags_enabled` helper of `tenant_wallet.py:55` is not imported.

## 4. Routes and HTTP contract

### 4.1 Route table (P-S4B-02; `PROPOSED — owner confirmation needed`)

| Method | Path | Serves | Notes |
|---|---|---|---|
| GET | `/legal/terms` | Terms of service (approved record) | 200 when approved, 404 otherwise |
| GET | `/legal/refunds` | Refund and chargeback policy (CR-OD-L2/W5) | " |
| GET | `/legal/privacy` | Privacy disclosure (not workspace privacy settings — S8) | " |
| GET | `/legal/subprocessors` | Subprocessor list (CR-OD-N3) | " |
| GET | `/pricing` | Pricing (D02 only, CR-OD-L3) | " |
| GET | `/legal/{slug}` other | — | 404 `not_found` (no directory listing, no index page) |

No `POST`, `PUT`, `PATCH`, `DELETE`; no `/legal/links` route; no tenant or operator route changes.

### 4.2 Auth and roles (P-S4B-11)
Public read-only. No `sabi_session`, no `X-Sabi-Tenant-Request`, no admin key, no capability check, no tenant scope. Nothing per-tenant is read or returned. `Cache-Control: no-store` on served pages (proposed) so an approval change is seen at once.

### 4.3 Footer links (P-S4B-05)
`landing.html` `<footer>` (`:63–68`) gains, after the existing paragraph, a `<nav aria-label="Legal">` listing the five published pages with root-relative hrefs `/legal/terms`, `/legal/refunds`, `/legal/privacy`, `/legal/subprocessors`, `/pricing` (proposed) so they are correct from any served location (the page is served from the `/admin/dashboard/` mount, `dashboard.py:29`). Links to unapproved pages are omitted. The checkout link surface is Compass `C-WP-06` (not built, disabled `compass/index.html:110`); S4b adds no Compass markup.

### 4.4 Error taxonomy (P-S4B-12)
| Status | Type | When |
|---|---|---|
| 200 | — (`text/html; charset=utf-8`) | record approved |
| 404 | `not_found` (`{"detail":{"error":{"type":"not_found","message":…}}}`) | unknown slug, or the page's record is missing/draft/invalid |
| 405 | — (framework) | any method other than GET/HEAD |

### 4.5 Headers (P-S4B-15)
Served through `SecurityHeadersMiddleware` (`main.py:100–124`): `content-security-policy` equal to `CONTENT_SECURITY_POLICY` (`main.py:63–76`), `x-content-type-options: nosniff`, `strict-transport-security`. `tests/test_phase17_security_headers.py` path list (`:79–95`) gains the published paths and asserts `content-security-policy == CONTENT_SECURITY_POLICY`. Served CSS is same-origin only.

## 5. Content contract

### 5.1 Minimum facts per page (P-S4B-06; copy test asserts each phrase class is present)
| Page | Must state | Must not state |
|---|---|---|
| Terms | Service description (routing/governance gateway, USD list price, Paystack at checkout); prices in USD; the D02 facts of §5.2; governing law and contact — **owner text required** (P-S4B-20) | any fee tier, multiplier, margin, SLA |
| Refunds | Explicit policy: refunds/chargebacks are manual audited adjustments only (CR-OD-W5); how a request is made; what happens to ledger rows (superseding adjustment, no row edit) — wording owner-approved | "no refunds" silence; "instant refund" |
| Privacy | Disclosure of what the service stores (account data, routing telemetry, cost provenance), that prompt content is not stored by default (D02 §4.1 "prompt content opt-in only"), data region: default region only (CR-OD-X2), link to subprocessors and to the Terms | any claim of certification, regional hosting, or a named vendor not approved |
| Subprocessors | Named rows only after owner approval (P-S4B-08): payment processor **Paystack** (CR-OD-W8); email provider **reserved, unnamed** until WP-08 owner approval (CR-OD-N3); purpose and data category per row (payments: billing contact and transaction reference, never card data) | any vendor name not in the approved list; "Sendly" or any competitor name |
| Pricing | D02 only (§5.2) | Team/Enterprise prices (none exist), included-credit amount (residual R-02 unset), margin figures (D02 §4.4 `:122` "Do not publish a margin figure") |

### 5.2 Pricing facts that must appear (D02, CL-01, CR-OD-L3)
USD list price, one table · Free / self-host: $0, MIT licence, unlimited (D02 §4.2 `:92`) · Starter: **$5/month** flat · top-ups: never expire · no expiring credits · inference passed through at cost with zero token markup · no percentage-of-inference fee · payment processor fees disclosed separately and passed through separately (CR-OD-W3) · Paystack at checkout (Nigeria, converting at checkout, D02 §4.3 `:108`). Amounts are the only numbers allowed in served body text ($0, $5).

### 5.3 Receipt copy (P-S4B-07, CR-OD-X3)
One `receipt` record (owner-approved wording) with the allowed fields: top-up reference, amount in USD, date, payment status, processor fee as a separate line; no card number, no expiry, no CVV, no email. S4b renders nothing; the record is for `C-WP-06` to consume.

### 5.4 Subprocessors (P-S4B-08, CR-OD-N3)
The list is content only. WP-08/S6 is not built and no email transport exists in code (grep 0 hits), so the email row stays unnamed and the page is unpublished until the owner approves at least the payment processor row and the email row policy (either a named provider or "none at launch"). The register's competitor note (`REGISTER:142`, BrewKeg disclosing Sendly) is not a source for SabiRoute's own vendor.

## 6. Tests, gates and evidence (P-S4B-17; `PROPOSED — owner confirmation needed`)

New `tests/test_s4b_legal_pages.py`:
- Blueprint names (`:409`): `test_terms_refunds_privacy_pricing_return_200_and_are_linked_from_checkout`, `test_copy_asserts_d02_facts_only`, `test_no_percentage_fee_or_expiring_credit_claim`, `test_subprocessor_list_present_and_owner_approved_marker`.
- Approval gate (P-S4B-01): `test_unapproved_page_returns_404_and_is_not_linked`, `test_approved_record_with_owner_ref_returns_200`, `test_draft_or_missing_approval_ref_not_served`, `test_approval_change_needs_new_version_and_keeps_history`.
- Boundary: `test_legal_templates_contain_no_numbers_currency_or_claims` (P-S4B-04), `test_unknown_legal_slug_404_and_no_directory_listing`, `test_legal_router_get_only_405_on_post`, `test_legal_pages_carry_strict_csp_and_nosniff` (P-S4B-15), `test_footer_links_only_published_pages` (P-S4B-05), `test_flags_off_pages_still_public_and_other_routes_identical` (P-S4B-13), `test_no_secret_or_account_data_in_served_pages`.
- Content: `test_pricing_states_d02_facts` (USD, $5/month, never-expiring, zero markup, no percentage fee, processor fee separate), `test_terms_do_not_name_unapproved_vendor_or_region`, `test_receipt_record_has_no_card_data_fields`.
- "Linked from checkout": Compass `C-WP-06` is not built (disabled, `compass/index.html:110–111`); this test's checkout leg is satisfied by the footer/published links plus the `receipt` record available to `C-WP-06`; recorded as a known limitation in the ledger, not faked with placeholder links.

Must stay green (unchanged): `tests/test_phase15_dashboard_static.py` (64), `tests/test_phase15_dashboard_serving.py`, `tests/test_dashboard_contract.py` (7), `tests/test_phase17_security_headers.py` (path list extended, not narrowed), `tests/test_compass_webapp_static.py` (no Compass change), `tests/test_s4a_*.py` (11+12+10), S3 suites, `tests/test_p59_billing.py` (4), `tests/test_p58_cloud_accounts.py` (4); full suite excluding the known pin-drift `tests/test_harness_conformance_r2b.py` (and Compass tests if C-WP-03 work-in-progress is still on disk, reported separately).

Gates before COMPLETED (blueprint §6.2 `:620–633`): accepted spec in `APPROVALS.md` + phase assigned (AR-OD-A9); text approval record present for every published page (R-03) or the page stays 404 and the ledger says "built, publication pending owner text"; focused suites green; full suite excluding pin-drift; `ruff check src tests`; `mypy src`; flag-off proof; no `enabled=True` default added and no flag flipped; no secret or account data in served pages, templates, tests, evidence; rollback note; no git action. PostgreSQL: n/a (P-S4B-16), cited from the S4a ledger. Evidence pack `artifacts/operation-glasshouse-s4b-<build-date>/` with `COMPLETED_LEDGER.md` (blueprint §6.3 row), focused/full/ruff/mypy logs, copy-test output, served-path status log (200/404 per page), footer output, flag-off proof, approval-record copies, `not_proven.md` (includes: no text approved yet at draft, checkout link surface owned by C-WP-06, email subprocessor unnamed, no sandbox Paystack run).

## 7. Out of scope (restated)

Compass `C-WP-06` Wallet & Billing UI and `C-WP-09` privacy settings; any `web/compass/**` change; Lantern/operator console (`web/dashboard/dashboard.*`, `dashboard.css`, `index.html`); S5 analytics; S6 email transport and notification settings (the email subprocessor is disclosed as a row, not built); S8 privacy enforcement/ZDR; S10; WP-13 plans; WP-14; WP-15 BYOK; S1–S4a rewrites; any migration or table; any new flag or flag flip; any new dependency (no Markdown library); live Paystack calls; `PHASE_MAP.md` or `APPROVALS.md` edits by the builder (the builder records an accepted entry only when the owner instructs, as in prior slices); `config/config.yaml` changes; TBR-14 or tenant route changes.

## 8. Rollback (P-S4B-18; `PROPOSED — owner confirmation needed`)

Revert the build: delete `src/sabiroute/api/legal.py`, `src/sabiroute/legal/`, `docs/legal/`, the `landing.html` footer `<nav>` lines, `tests/test_s4b_legal_pages.py` and the header-test path additions; drop the `include_router(legal_router)` line in `main.py`. No data, no schema, no flag; unregistering the router restores 404 on every path.

## 9. Owner gate (checkboxes) and sign-off choices

- [x] Owner accepts `docs/planning/S4B_LEGAL_PRICING_DISCLOSURE_SCOPE_SPEC.md` in `docs/planning/APPROVALS.md` and assigns the phase under AR-OD-A9 (**P-S4B-01**: next unused is 85; none claimed here). — Accepted 2026-12-22, owner: Phase 85 (`APPROVALS.md` — "Operation Glasshouse WP-06/S4b").
- [ ] **Text approval (R-03, separate from spec acceptance) — STILL OPEN at 2026-12-23 build:** the owner approves the Terms, Refunds, Privacy, Subprocessors and Pricing texts, names the email subprocessor (or "none at launch"), and gives the governing-law/contact wording for Terms (P-S4B-20) — or states that pages stay unpublished (404) until a later date. The owner's 2026-12-22 acceptance states this is **not** text approval, so all five pages are built and left 404/unlinked.
- [x] **P-S4B-01/19** approval record is the publication switch; unapproved text is never served.
- [x] **P-S4B-02** paths `/legal/terms`, `/legal/refunds`, `/legal/privacy`, `/legal/subprocessors`, `/pricing`.
- [x] **P-S4B-03** new GET-only `api/legal.py` router registered beside the dashboard/portal mounts; no new flag; static mounts untouched.
- [x] **P-S4B-04/15** templates carry no claims/numbers; strict CSP; path list extended in the header test.
- [x] **P-S4B-05/07** footer links only; no checkout page; receipt copy is a record for `C-WP-06`; `C-WP-06` / `C-WP-09` untouched.
- [x] **P-S4B-08/09/10** Paystack named only when approved; email subprocessor unnamed until WP-08 approval; Pricing D02 only (no Team/Enterprise); copy test phrases.
- [x] **P-S4B-11/12/13/14** public read-only; 200/404; no flag; no schema/migration/audit/PG.
- [x] **P-S4B-16/17/18** evidence path `artifacts/operation-glasshouse-s4b-<build-date>/`; rollback; builder does not edit `PHASE_MAP.md`, accepted specs, `web/compass/**`, `web/dashboard/dashboard.*`; no commit/branch/merge/rebase/push.
- [ ] Enabling `billing.enabled`/`cloud_account.enabled` is **not** part of acceptance; it remains a separate owner activation after S4b is COMPLETE.

**Exact sign-off choices for the owner:** (1) accept the spec and assign the phase (proposed 85); (2) approve the page texts (R-03) — Terms, Refunds, Privacy, Pricing, Subprocessors with the payment processor named, email subprocessor named or "none at launch", governing-law/contact wording — or leave pages unpublished; (3) P-06 paths; (4) the new `api/legal.py` router beside the dashboard/portal mounts; (5) receipt copy as a record for `C-WP-06` only; (6) no Team/Enterprise pricing rows until priced.

## 10. Traceability

AR-OD-A8 (order; WP-06 before WP-05 enablement) · AR-OD-A9 (phase at acceptance) · AR-OD-A4 (Phase 20 local/self-hosted only; public exposure declined — copy must not promise a public region) · AR-OD-A6 · CR-OD-L1 · CR-OD-L2 · CR-OD-L3 · CR-OD-W5 · CR-OD-X3 · CR-OD-N3 · CR-OD-X2 · CR-OD-W3 · CR-OD-W8 · CL-01 · residual R-02 (included credit unset — not claimed) · residual R-03 (owner text approval) · I-03 (flags off) · I-13 (no write route ahead of its gate) · I-15 (legal before live money) · I-16 (builder does not edit governance docs) · I-17 (no provider SDK) · I-18 (no migration) · I-19 (no new dependency) · I-22 (no git action) · I-23 (no edit to research/audit/register) · blueprint §3.2 WP-06 row (`:232`), §4.7 (`:400–414`), §5.3 P-06 (`:573`), §6.2 gate (`:620–633`) · matrix WP-06 (`SABIROUTE_IMPLEMENTATION_READINESS_MATRIX.md:97–106`) · register `:33`, `:55`, `:127`, `:142–148`, `:174` · D02 `:3`, `:92–108`, `:115–122`, `:164–170`, `:207–216` · Compass blueprint `:148`, `:249–255`, `:319` · `main.py:63–76`, `:100–124`, `:126–143`, `:564–579`, `:582–595` · `api/dashboard.py:29,51` · `api/portal.py:18,41` · `api/tenant_wallet.py:6,45,46,91–361` · `config/models.py:689,700,996,1019` · `web/dashboard/landing.html:1–72` · `web/compass/index.html:38,109–119` · `tests/test_phase17_security_headers.py:79–95,98–132` · `tests/test_compass_webapp_static.py:116–126` · accepted S0 (`APPROVALS.md:1326`), S1 (`:1344`), S2 (`:1398`), S3 (`:1523`), S4a (`:1575`), C-WP-04 closure (`:1601`).

## 11. `[BE-check]` register for S4b

| # | Claim to verify at build | How |
|---|---|---|
| S4B-a | `landing.html` is served only under `/admin/dashboard/` (no dedicated route); footer change visible there and nowhere else | grep `landing` in `src`; TestClient GET `/admin/dashboard/landing.html` |
| S4B-b | `legal_router` registered inside the `web_dir is not None` block and outside the `cloud_account.enabled` branch; routes absent when no web dir resolves | read `main.py:582–595`; test with `_web_dir` None |
| S4B-c | No existing test asserts an exact app route count that five GET routes would break | grep tests for `app.routes` lengths / openapi route counts |
| S4B-d | `test_phase15_dashboard_static.py` reads only `index.html`, `dashboard.js`, `dashboard.css` by name; adding a `<nav>` to `landing.html` does not trip any of its 64 functions | read the test's `read()` calls; run suite |
| S4B-e | `test_phase17_security_headers.py` `_client()` builds `create_app(config=make_config())` with `web_dir` resolved from the repo, so published legal paths are reachable in it | read `:27–34`; run |
| S4B-f | No test under `tests/` asserts the exact set of files in `web/dashboard/` | grep `web/dashboard` in tests (found: `test_compass_webapp_static.py:119,170,195`, `test_phase17_security_headers.py:101`) |
| S4B-g | Containers that set `SABIROUTE_WEB_DIR` still ship `web/` so the router activates there (it does not need `web/dashboard` files) | read `_web_dir`; document in evidence |
| S4B-h | A new `docs/legal/` directory does not collide with zero-byte placeholders to leave (`docs/architecture.md`, `docs/troubleshooting.md`) | `ls docs`; CLAUDE.md §12 |
