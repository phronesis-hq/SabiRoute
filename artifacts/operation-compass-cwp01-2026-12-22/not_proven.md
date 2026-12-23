# C-WP-01 — Not proven / open items

- No live authentication, session, role enforcement, invitations, sign-up/reset, or Free Pool behavior is implemented or proven.
- No live customer data or API call is made; all data routes show the honest disabled state (`data-cloud-account="disabled"`).
- No FastAPI `/portal/` mount exists in this slice; the live a11y test used a test-local `FastAPI` + `StaticFiles` preview at `/portal/`. Serving integration is deferred to a later accepted Compass integration slice (P-CWP01-06).
- The a11y harness is automated accessibility-tree/DOM inspection only, not a human screen-reader pass.
- `cloud_account.enabled=false` is represented by the static `data-cloud-account="disabled"` attribute; C-WP-01 makes no client-side flag inference and no server flag change.
- Concurrent Glasshouse S1 and Lantern work was active during this build; the pre/post hash delta is recorded separately in `protected_delta.json`. C-WP-01 itself wrote only the files listed in the completion ledger.
- Full-repo `ruff check .` includes pre-existing/untracked and concurrent-slice errors outside C-WP-01; the new C-WP-01 Python tests are clean under `ruff_new_tests.txt`.
