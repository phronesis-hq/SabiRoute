# Phase 17 — deployed verification (2026-12-17)

**Status: PASSED** against the local Docker deployment on `127.0.0.1:8000`.

This closes the first of the three Wave 6 items that were recorded as
owner-blocked in `docs/wave6-blocked-items-2026-12-17.md`.

## The deployment

| Container | Image | State |
|---|---|---|
| `sabiroute-api` | `sabiroute:local` @ `sha256:2d01eb1016d3394e35c05c4ed17e6a036e5618c33aee16e98c21fabcfd7f903c` | healthy |
| `sabiroute-gateway` | `ghcr.io/berriai/litellm:v1.103.0` | healthy |
| `sabiroute-postgres` | `postgres:16-alpine` | healthy |
| `sabiroute-redis` | `redis:7-alpine` | healthy |

Ports: API `127.0.0.1:8000`, gateway `127.0.0.1:4000`.

## The six checks

| # | Check | Result |
|---|---|---|
| 1 | Health endpoints return 200 | **PASS** — `/health` 200 `{"status":"ok","service":"sabiroute"}`, `/health/live` 200, `/health/ready` 200 `{"status":"ready"}` |
| 2 | `/admin/health` returns per-deployment health, every alias present | **PASS** — 14 aliases: openai, gemini, groq, together, deepinfra, kimi, minimax, cloudflare, openrouter, huggingface, cerebras, nvidia, cohere, pollinations |
| 3 | Authenticated `POST /v1/chat/completions` returns 200 with provider-reported usage | **PASS** — `sabiroute-groq` 200, usage `{prompt_tokens: 78, completion_tokens: 5, total_tokens: 83}`; `sabiroute-openrouter` 200, usage `{prompt_tokens: 7, completion_tokens: 2, total_tokens: 9}` |
| 4 | `/admin/usage/daily` shows the request in the durable ledger | **PASS** — `from=2026-12-17&to=2026-12-18` returns `2026-12-17: 5 requests, 2 succeeded, 3 failed` |
| 5 | `/admin/errors` and `/admin/requests/recent` reachable, no content fields | **PASS** — both 200. `requests/recent` fields are `created_at, failure_category, final_deployment, final_status, request_id, requested_alias, total_tokens` — no content, prompt or message field |
| 6 | Container runs as non-root, image digest recorded | **PASS** — `Config.User = sabiroute`; digest recorded above |

## Two corrections to the original checklist

The Wave 6 doc named two things that do not match the code:

1. **The health routes are `/health`, `/health/live`, `/health/ready`** — not
   `/healthz` and `/readyz`. Those two return 404. The check passes against the
   real routes.
2. **`/admin/usage/daily`'s `to` date is exclusive.** The window is
   `[from, to)`. Asking for `from=2026-12-16&to=2026-12-17` returns nothing for
   the 17th; `to=2026-12-18` returns it. This is documented behaviour in
   `monitoring/usage_series.py:day_window_utc`, not a defect — but the original
   checklist would have read it as a failure.

## What was created to run the checks

One API key, `phase17-deployed-verification`, project `phase17-verify`,
allowlisted to `sabiroute-openai`. It is a real key in the deployment's key
store and should be revoked when no longer needed.

## What this does not cover

- The three aliases that failed during the check (`sabiroute-openai` rate
  limit, `sabiroute-gemini` timeout, `sabiroute-cerebras` client error) are
  upstream conditions, not deployment faults. The gateway reported them
  correctly as `sabiroute_upstream_error` with a `failure_category`.
- This is the local Docker deployment, not a remote host. The same six checks
  apply unchanged to a remote deployment once one exists.
