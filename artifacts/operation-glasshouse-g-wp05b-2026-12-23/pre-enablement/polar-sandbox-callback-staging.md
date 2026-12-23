# Polar sandbox callback staging on disposable PostgreSQL — 2026-12-23

Supersedes the earlier empty-state staging entry in this same file; linked from `README.md`. Owner instruction: rebuild the local harness on a disposable PostgreSQL store with migration 0017, sandbox base URL in ephemeral config only, restart tunnel, confirm public webhook still returns `401 invalid_signature`, report final URL and remaining setup; do not run the eight-case proof until the owner supplies `SABIROUTE_POLAR_WEBHOOK_SECRET` and sandbox product IDs.

**Public callback URL: `https://45b6edde004778.app.lhr.life/admin/billing/polar/webhook`**

## What is running

| Component | Detail |
|---|---|
| Disposable PostgreSQL | `initdb` at `/tmp/gw05b-polar-sandbox/pg/data`, cluster on `127.0.0.1:55432`, database `gw05b`, trust auth; stopped with `pg_ctl -D /tmp/gw05b-polar-sandbox/pg/data stop`. Completely separate from the repo/local DB on 5432 |
| Migration 0017 | `ensure_schema(engine, groups="full")` applied to `gw05b`; `applied_schema_revisions` includes `0017-wp05b-dual-gateway-fx` and `0005-schema-groups:full` |
| Ephemeral test config | `/tmp/gw05b-polar-sandbox/config.yaml` — copy of repo `config/config.yaml` plus appended `cloud_account.enabled: true`, `billing.enabled: true`, `billing.polar_api_base_url: "https://sandbox-api.polar.sh"`, empty allowlists/routes/packs. `/tmp` only; repository `config/config.yaml` untouched and default-off |
| Launcher | `/tmp/gw05b-polar-sandbox/launch.py` — `build_gateway_state(config=c)` against `DATABASE_URL=postgresql://postgres@127.0.0.1:55432/gw05b` (schema check passes), then `state.wallet_store = WalletLedgerStore(db)` (DB-backed ledger, 0017 columns present), sandbox Polar adapter derived from settings, `create_app(state)`, uvicorn on `127.0.0.1:8765` |
| Local harness | pid `/tmp/gw05b-polar-sandbox/harness.pid`; `GET /health` → 200; `POST /admin/billing/polar/webhook` → **401 `invalid_signature`** |
| Temporary tunnel | `ssh -R 80:localhost:8765 nokey@localhost.run`, pid `/tmp/gw05b-polar-sandbox/tunnel.pid`, log `/tmp/gw05b-polar-sandbox/tunnel.log` |
| Public probe | `POST https://45b6edde004778.app.lhr.life/admin/billing/polar/webhook` body `{}` → **401 `invalid_signature`** |
| Secrets | access token not printed; no provider API call made in this rebuild; `SABIROUTE_POLAR_WEBHOOK_SECRET` still unset in `.env`; repo flags default-off |

## Exact remaining setup before the eight-case proof

1. Owner supplies sandbox `SABIROUTE_POLAR_WEBHOOK_SECRET` in gitignored `.env` (Polar sandbox → organization settings → Webhooks → endpoint URL above → signing secret), subscribing to at least `checkout.updated`, `order.paid`, `order.refunded`, `refund.created`, `refund.updated`.
2. Owner supplies sandbox product IDs (two-decimal + zero-decimal) and approved pack/route settings; the harness's ephemeral `/tmp/gw05b-polar-sandbox/config.yaml` is then updated with those values (repo config stays untouched).
3. Restart harness with the secret present; confirm a Polar sandbox test delivery is accepted, then run the eight-case proof against disposable Postgres.
4. If the localhost.run free-tier hostname rotates before step 1, replace the URL above with the one in `/tmp/gw05b-polar-sandbox/tunnel.log` (strip ANSI). Stable alternatives: custom domain, `cloudflared`/`ngrok` (not installed), or `polar webhook listen`.

## Not done / limits

- Eight-case proof NOT RUN: awaits webhook secret and product IDs; no products created, no amounts invented.
- Harness and disposable Postgres are transient `/tmp` processes; they must still be alive when the owner configures the endpoint (check `harness.pid` / `tunnel.pid` and `pg_isready -h 127.0.0.1 -p 55432`).
- No repo config, source, or unrelated files changed; branch untouched; no commit/push/branch/rebase/merge.
- §11.4 remains OPEN.
