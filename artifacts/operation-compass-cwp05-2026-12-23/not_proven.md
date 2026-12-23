# C-WP-05 — what this evidence does not prove

- Not a human screen-reader pass: the live harness reads the Chrome accessibility tree and DOM
  (28/28), it is not assistive-technology testing by a person.
- No production Postgres run: the live checks and the contract tests use test-local SQLite and the
  Node VM mock. `PostgresApiKeyStore`'s S3 workspace-budget SQL was verified by S3 tests, not here.
- The four added `InMemoryApiKeyStore` methods in tests/conftest.py are a test double: spend is
  always reported as 0 because the harness issues no inference; no real reservation accounting is
  exercised by C-WP-05.
- Only org_owner was exercised live in C25–C28. The other five roles' disabled states and the
  "Requires Org Owner or Org Admin" reason are proven by rendered DOM in the Node VM contract test
  (`test_compass_budgets_contract.py::test_role_matrix_for_add_edit_remove`), not in a live browser,
  and server-side 403 enforcement is S3's own test (`tests/test_s3_workspace_budgets.py`).
- `exceeded: true` with non-zero spend is proven in the Node VM contract test (rendered chip,
  sentence, capped aria-valuenow, 100%+ percent) and not live, because the harness cannot spend.
- Playwright/Safari/Firefox were not used; the live run is headless Chrome via CDP.
- Screenshots are 16 budgets PNG (empty, configured, edit dialog, remove confirm × dark/light ×
  1440/390) plus the existing C-WP-01..C-WP-04 shots re-captured in the same run (68 total); they
  were spot-checked (configured dark 1440) and are not a visual-regression baseline.
- An archived-workspace 422 was not produced live (the seeded workspaces are not archived); the
  verbatim 422 message path is proven in the Node VM contract test.
- The full pytest run's failures/skips outside the Compass suites (if any) belong to concurrent work
  and are listed in the ledger, not fixed here.
