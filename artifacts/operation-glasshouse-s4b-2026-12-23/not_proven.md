# S4b — not proven / open

1. **Owner-approved text does not exist.** No record in `docs/legal/`; all five paths answer 404
   and the footer emits no legal link. The 200 path, copy rules and CSP on served pages were
   proven only with clearly labelled FIXTURE records in a temp dir (`tests/test_s4b_legal_pages.py`,
   `served_paths.log`). Publication stays pending owner text (R-03).
2. **Checkout link leg.** Blueprint test name `…_are_linked_from_checkout`: the checkout surfaces
   are Compass `C-WP-06` (not built; `#/wallet/top-up` disabled). S4b provides footer/published
   links plus the `receipt` record contract for C-WP-06; no Compass markup was added.
3. **Email subprocessor** stays "reserved, unnamed" — WP-08/S6 is not built; no vendor named.
4. **No sandbox Paystack run** — S4b makes no payment call at all.
5. **Stylesheet path.** The accepted spec named `legal.css?v=1` as the same-origin stylesheet but
   gave it no path; it is served at `/legal/assets/legal.css` (template asset, not a page; the
   `?v=1` cache-buster is dropped). Under the strict CSP inline style is forbidden and the static
   mounts are all-or-nothing, so a small GET route was the smallest compliant option.
6. **Template digit rule is scoped to visible text.** `page.html` markup necessarily contains
   digits (`utf-8`, `h1`); the copy test strips tags/comments and asserts no `[0-9$%]` in visible
   template text and no claim phrases anywhere in the template markup.
7. **Copy rules are enforced only on the five pages when published.** `receipt` is a record-only
   page and is not run through the copied page-fact table beyond its own test.
8. **Container deployments**: the router registers inside the `web_dir is not None` block; a
   container without `SABIROUTE_WEB_DIR`/`/srv/sabiroute/web` has no legal routes (same as the
   sibling UIs). Content records are read from `SABIROUTE_LEGAL_DIR` or `<repo>/docs/legal`; a
   wheel install without `docs/legal` serves 404 until `SABIROUTE_LEGAL_DIR` is set.
9. **Full suite**: one pre-existing failure in `tests/test_compass_webapp_static.py`
   (`/admin/workspaces` in working-tree `compass.js` from concurrent C-WP-05 work), outside S4b
   and left untouched; see `full.log` / `compass_wip.log`.
10. PostgreSQL: n/a (no schema change).
