# C-WP-03 — what is NOT proven

1. **No live activity data/export is exercised.** Glasshouse S5/WP-07 is not accepted or built; the four `/admin/activity/*` paths return 404 in the seeded S1 app. C19 proves the honest `unavailable` state, and the Node VM contract tests prove the ready/empty/forbidden/error rendering against a mocked transport only. A 200 render over a real S5 backend, a real CSV download, and the export audit row are NOT proven here; they belong to the S5 build and a C-WP-03 follow-up evidence run.
2. **Trace drill-down data source is unresolved.** Doc 09 §10 names no trace-detail path; the subview renders from the explore row's own fields and says "More trace detail is not available yet." The opaque reference format and cross-tenant 404 are S5 decisions (BE-CWP03-03).
3. **Scope parameter (`workspace=<id>`) is client-side only.** S5 must accept it and apply its default for workspace-only members (BE-CWP03-02).
4. **Model/provider filter controls are disabled inputs.** Facet lists are not in the contract or registry (`groups`/`subgroups`/`rollups` empty); no picker is proven.
5. **Export role gating is proven in unit/VM tests and in the live unavailable state only.** The live harness signs in as an org owner and sees the unavailable-state disabled control; a workspace-role live disabled control, a 403 from `/admin/activity/export`, and the server audit row are not exercised live.
6. **Automated accessibility is not a human screen-reader pass.** No visual-regression diff beyond the saved screenshots (dark/light × 1440/390, 36 images incl. 12 activity).
7. **No PostgreSQL-specific behaviour** is claimed by C-WP-03; no tenant-isolation test is claimed on the client side (server-owned, S5).
8. **Concurrent work in the tree.** The full-suite log was captured while other owner work (Glasshouse S3/WP-04 etc.) was being edited in the same working tree; any failure outside the Compass files is listed with its file and is not part of C-WP-03.
