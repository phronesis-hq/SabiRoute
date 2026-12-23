# Polar sandbox eight-case proof — run attempt 2026-12-23 (BLOCKED)

New evidence file; supersedes the "inputs supplied" assumption by runtime check; linked from `README.md` and `polar-sandbox-credential-check.md`. Owner instruction: verify webhook secret loads without printing it, then run the eight-case proof using only `https://sandbox-api.polar.sh`. No secret was printed. Only the sandbox host was called.

**Result: BLOCKED — the proof was NOT run. Both supplied inputs are absent at runtime. §11.4 stays OPEN; flags default-off; zero-decimal checkout and automatic partial-refund processing stay disabled.**

## 1. Webhook secret — NOT loaded

Checked through the repo env loader (`sabiroute.config.loader._load_environment_file`, the same path `load_config` uses), names and set/unset only:

| Variable name | Set |
|---|---|
| `SABIROUTE_POLAR_ACCESS_TOKEN` | yes (sandbox token, verified 2026-12-23) |
| `SABIROUTE_POLAR_WEBHOOK_SECRET` | **no** (`len=0`) |
| Any other env name containing `POLAR` or `WEBHOOK` | none present |

`SABIROUTE_POLAR_WEBHOOK_SECRET` is not in the repository's gitignored env file or the process environment as loaded by the repo. The builder did not open the env file directly (deny-rule protected).

## 2. Sandbox product IDs — placeholder empty, sandbox org has zero products

- The prompt's product/price ID list was the literal placeholder `[PASTE IDS]` — no IDs supplied.
- Runtime check against the sandbox API (read-only and validation-only; nothing created):
  - `GET https://sandbox-api.polar.sh/v1/products/?limit=1` (Bearer OAT) → **200**, body `{"items":[],"pagination":{"total_count":0,"max_page":0}}` — the sandbox organization has **no products**.
  - `POST https://sandbox-api.polar.sh/v1/products/` body `{}` → 422 `RequestValidationError` (missing `name`, `prices`, …) — the token carries `products:write` (no 403). The builder did **not** create any product: doing so would mean inventing a product/price for the approved $5 plan in test currencies without an owner-supplied ID or amount.

## 3. Eight-case proof status (all NOT RUN)

| # | Case | Status | Blocked by |
|---|---|---|---|
| 1 | Two-decimal checkout | NOT RUN | product ID (#2) |
| 2 | Zero-decimal representation | NOT RUN | zero-decimal product ID; stays disabled |
| 3 | Full refund | NOT RUN | needs paid sandbox checkout |
| 4 | Partial refund | NOT RUN | needs paid sandbox checkout; automatic partial refunds stay disabled |
| 5 | Webhook replay | NOT RUN | webhook secret + endpoint (#1) |
| 6 | Delayed / out-of-order webhooks | NOT RUN | webhook secret + endpoint (#1) |
| 7 | Amount / currency mismatch rejection | NOT RUN | webhook secret + paid checkout |
| 8 | Locked-quote reconciliation | NOT RUN | checkout/order |

No provider request/response evidence exists beyond the probes in this file and `polar-sandbox-credential-check.md`; nothing is claimed passed.

## 4. Exact owner inputs still missing

1. **`SABIROUTE_POLAR_WEBHOOK_SECRET`** — not present after the repo env loader; add the sandbox endpoint signing secret to the gitignored env file under exactly that name (checked set/unset only; never printed).
2. **Two sandbox product IDs** for the approved $5 plan: one two-decimal currency (e.g. USD) and one zero-decimal currency (e.g. JPY). The sandbox organization currently has zero products; the supplier must create them (or explicitly authorize the builder to create sandbox-only test products with stated amounts) and paste the IDs.
3. **Ephemeral test config** — `polar_api_base_url: https://sandbox-api.polar.sh` for the run only (default remains production `https://api.polar.sh`; no production endpoint will be called).
