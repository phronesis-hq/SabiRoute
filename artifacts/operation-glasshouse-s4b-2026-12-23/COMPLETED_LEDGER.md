# Operation Glasshouse WP-06/S4b — COMPLETED ledger (Phase 85)

Status: **DONE — built, publication pending owner text.** Every page answers 404 and is unlinked until an owner-approved content record exists in `docs/legal/` (R-03 not yet given).
Date: 2026-12-23. Branch `feat/operation-compass-c0-source-typing` + uncommitted working tree. No commit/branch/merge/rebase/push.
Spec: `docs/planning/S4B_LEGAL_PRICING_DISCLOSURE_SCOPE_SPEC.md` (Accepted 2026-12-22, owner — Phase 85; copy in `spec_accepted_copy.md`). APPROVALS entry appended verbatim at end of `docs/planning/APPROVALS.md`; spec Status set Accepted; §9 owner gate ticked (text approval and enablement boxes left open by the owner's instruction).

## Built
- `src/sabiroute/legal/__init__.py` (new) — package docstring only.
- `src/sabiroute/legal/content.py` (new) — content-record parser (`parse_record`), the publication predicate `is_published` (status `approved`, `approved_by == owner`, ISO `approved_on`, non-empty `approvals_ref`, `version`, `body`, `page` matches), `content_dir()` (`SABIROUTE_LEGAL_DIR` → `<repo>/docs/legal` → `/srv/sabiroute/docs/legal`), `published_pages`/`published_links`, `footer_nav_html` (empty string when nothing published), `body_to_paragraphs` (html.escape), `render_page`, `stylesheet`, `page_response`. Edits only; no database, no flag.
- `src/sabiroute/legal/templates/page.html` (new) — claim-free layout template (`{{title}}`, `{{heading}}`, `{{body}}`, `{{approved_on}}`, `{{links}}`); visible text has no digits, currency or claim; same-origin CSS only, no script/style/inline handler, no `http(s)://`. `templates/legal.css` (new) — same-origin stylesheet, no `url()`/`@import`.
- `src/sabiroute/api/legal.py` (new) — standalone GET-only `legal_router`: `GET /legal/{slug}` (terms|refunds|privacy|subprocessors only; anything else 404 `not_found` S1 envelope), `GET /pricing`, `GET /legal/assets/legal.css` (template asset, not a page, not in OpenAPI). `Cache-Control: no-store`. No auth, no session, no account data, no flag.
- `src/sabiroute/main.py` — `from .api.legal import legal_router`; `app.include_router(legal_router)` inside the `web_dir is not None` block beside `mount_dashboard`/`mount_portal`, outside the `cloud_account`/`billing` branches.
- `web/dashboard/landing.html` — footer comment only; **no `<nav>` and no legal link emitted** because no page is published (P-S4B-01/P-S4B-05). `footer_nav_html` generates the nav for the published set only.
- `docs/legal/README.md` (new) — record format, publication predicate, history rule and directory lookup. **No approved record; no page text.**
- `tests/test_s4b_legal_pages.py` (new, 20 tests) — blueprint names + gate + boundary + content tests, using FIXTURE records in a tmp `SABIROUTE_LEGAL_DIR`.
- `tests/test_phase17_security_headers.py` — added `test_legal_paths_carry_the_same_policy` (extends the path list; nothing narrowed).
- Evidence: `drafts_for_owner_review/` — candidate wording (labelled DRAFT — NOT APPROVED — NOT SERVED) for the owner to edit/approve under P-S4B-19; passes the copy contract; stays out of `docs/legal/`.

## Gates
- Focused (`focused.log`): S4b 20, phase17 headers 10, phase15 dashboard static/serving, dashboard contract, compass portal mount, S4a 33, S3 golden, p59, p58, S1 auth contract, TBR-11, sabichat web — **195 passed**.
- Copy/template tests (`copy_test.log`): **3 passed**. Served-path status log: `served_paths.log` (repo dir: all five pages 404, asset 200; FIXTURE dir: all five 200 with `no-store` + CSP; POST 405).
- Full pytest excluding `tests/test_harness_conformance_r2b.py` and `tests/test_compass_webapp_static.py` (`full.log`): **5359 passed, 11 skipped, 1 failed**. The failure was `tests/test_compass_route_registry.py::test_no_route_makes_unapproved_network_requests_or_mutates_storage` (`/admin/workspaces` in working-tree `web/compass/compass.js`, concurrent Compass C-WP-05 work outside S4b; left untouched). Re-run of that file on its own: **8 passed** (`compass_route_registry_wip.log`); `tests/test_compass_webapp_static.py` on its own: **10 passed** (`compass_wip.log`) — the failure was transient against the concurrently edited Compass working tree, not caused by S4b.
- `ruff check src tests`: clean (`ruff.log`). `mypy src`: clean, 371 source files (`mypy.log`; was 368 — +3 new modules).
- PostgreSQL: n/a — no schema change (P-S4B-16); no new PG suite.
- Flag-off proof: `BillingSettings().enabled` False, `CloudAccountSettings().enabled` False; `config/config.yaml` has no `billing:`/`cloud_account:` key; legal routes register with flags off; route-table diff against an app with an empty `legal_router` is exactly `{/legal/{slug}, /pricing, /legal/assets/legal.css}` (`served_paths.log`, `test_flags_off_pages_still_public_and_other_routes_identical`).

## Notes / deviations
- Stylesheet path: served at `/legal/assets/legal.css` (spec named `legal.css?v=1` with no path; `?v=1` dropped). It is a template asset route; `/legal/assets`, `/legal/pricing`, `/legal/receipt` and unknown slugs all 404.
- Template no-digit rule checked on visible text (`utf-8`/`h1` markup tokens excluded).
- Footer: omission only (no empty `<nav>`); the generated nav is unit-tested for the published set.
- No owner text approved → pages built and publication pending owner text; `docs/legal/README.md` + `drafts_for_owner_review/` are inputs for the owner's dated approval.

## Publication hold (owner, 2026-12-23)
Owner instruction: publication is HELD. No page text or receipt wording is approved; all five pages stay 404/unlinked and no approved content record may be created. The `/legal/assets/legal.css` path and the visible-text digit rule are accepted as implementation details. `drafts_for_owner_review/` is awaiting owner review; governing-law/contact wording and the Starter credit amount stay `[OWNER INPUT REQUIRED]` and must not be invented. On a dated owner text approval (plus those owner-supplied values): install the records in `docs/legal/`, add the footer nav for the published pages, rerun the S4b gates.

## Not proven
See `not_proven.md`. Rollback: `rollback.txt`.
