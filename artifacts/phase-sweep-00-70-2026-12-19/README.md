# Phase 15 live dashboard test — evidence (2026-12-19)

Real `sabiroute.main:app` (origin/main @ `75abf3a`, clean snapshot) on `127.0.0.1:8765`, admin key
generated fresh for the run (`SABIROUTE_ADMIN_KEY` from the process environment; never read from
`.env`, never stored in these files). Real Google Chrome (headless) driven by `live_test.mjs`
through Playwright.

Result: **19/19 checks pass** — key prompt present; wrong key → 401 on all 42 admin reads with
zero deployment rows; correct key → 200 on `/admin/health`, `/admin/metrics`, `/admin/latency`,
`/admin/errors`, `/admin/usage` with all panels populated.

| File | What it is |
|---|---|
| `live_test.mjs` | the Playwright script (inputs `P15_BASE`, `P15_ADMIN_KEY`, optional `P15_CHROME`) |
| `live-test-log.json` | per-check PASS/FAIL, all responses, console errors, view sizes, rail items |
| `server.log` | uvicorn access log for the run (401/200/503/422 lines) |
| `01-key-prompt.png`, `02-wrong-key-401.png`, `03-correct-key-200.png` | Chrome screenshots of the three states |

Findings recorded, not failures: one console CSP violation (the inline theme-before-first-paint
`<script>` in `web/dashboard/index.html` is blocked by `script-src 'self'`; the page still
renders); four admin endpoints (`/admin/api-keys`, `/admin/costs`, `/admin/requests/recent`,
`/admin/usage/daily`) return 503 on this bare snapshot because the optional key store / daily
ledger is not configured.

Full report: `../phase-sweep-00-70-2026-12-19.md` (§ "Phase 15 — live test in a real browser").
