# C-WP-04 — not proven by these tests (Phase 83)

- No human screen-reader pass; the live evidence is the automated Chrome accessibility-tree audit (24/24) and its diagnostics only.
- No visual-regression diff beyond the dark/light 1440/390 screenshots in `shots/` (`portal-keys-empty`, `portal-key-reveal`, `portal-key-detail`, `portal-key-revoked`).
- No PostgreSQL-specific behaviour: the live harness runs against the test-local SQLite app; the browser never contacts Postgres.
- No prefix/last-4 masking exists to prove: S2 responses carry only `key_id` (no `prefix`, no last-4, no masked secret); the UI shows `key_id` as the sole identifier (BE-CWP04-02).
- No post-create allowlist/expiry editing exists to prove (`PATCH` is HELD; the detail page states this).
- No `/v1` refusal for a revoked or allowlisted key is exercised from the browser; S2 backend tests cover that path (`tests/test_s2_tenant_scoped_keys.py`).
- Clipboard copy success depends on browser permission; the fallback (selectable secret in `#reveal-secret`, `user-select: all`) is the proven path when `navigator.clipboard` is unavailable. The harness does not assert clipboard contents.
- Workspace-role live UI states (workspace_admin, workspace_member, workspace_viewer) are covered by the Node VM contract tests (`tests/test_compass_keys_contract.py`), not by a live browser sign-in as a non-owner role. The live harness signs in as the seeded org owner only.
- The live harness's C24 rotate dialog is opened and closed with Escape (no rotate request is sent); the rotate 201 -> one-time reveal path is covered by the VM contract test, not by a live POST.
- Budget edit/clear is covered by the VM contract test (live `PUT`/`DELETE /budget`); the live harness exercises rate-limit field labelling and the remove-confirm cancel path, not a live budget write.
- Cross-tenant 404 is proven with an unknown key id in the browser (C24: `missing_key_cwp04` -> 404, neutral "Key not found.") and by S2 tests for foreign tenants; the UI copy is identical for both by design.
- `429` and `403 cloud_account_disabled` key-route responses are mapped in code and in the VM tests' error-mapping branches, but the live harness does not simulate them against the real server.
- The full pytest run excludes `tests/test_harness_conformance_r2b.py` (known pin-drift file, per spec §7.8). Results may include failures from concurrent non-Compass work present in the shared tree; those are listed in `full_suite_excl_pindrift.log` and are unrelated to C-WP-04 when they do not touch the C-WP-04 files.
- No commit, branch, merge, rebase or push was made; changes are uncommitted in the shared working tree.
