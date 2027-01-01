# S4R-08 authenticated Redis gated runs — file-by-file handoff (2026-12-31, evidence only)

Authorized scope: re-run the Redis-gated suites against the local authenticated loopback Redis
endpoint so the recorded "authenticated Redis endpoint unavailable / not exercised" gap is closed
or honestly restated. Evidence only — no source/test/config/schema/migration/dependency/workflow/
secret changes, no live provider, no production resources, no activation.
Supersedes nothing; linked from nothing yet; sits with the other `docs/planning/` handoffs.

## Git state

| | Initial | Final |
|---|---|---|
| Branch | `main` | `main` |
| HEAD | `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` | `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` (unchanged) |
| Worktree | deliberately dirty | same, plus the files below |

No Git mutation of any kind was performed. All pre-existing changes and untracked files preserved.

## Baseline

- Redis-gated suites located by `rg -l SABIROUTE_TEST_REDIS_URL tests/`:
  `tests/test_rate_limit_redis.py`, `tests/test_phase12_persistence_redis.py`,
  `tests/test_r3_real_service_controls.py` (real-service controls opt in via the same env vars;
  its guard/redaction tests are offline policy checks). `tests/test_deployment.py` matched the
  grep only because it asserts the env-var *name* appears in documentation — no service needed.
- Prior gap note: master security register §5.9 — the 2026-12-31 Redis evidence "passed 36 tests
  against a newly spawned disposable local Redis 8.10.2 instance, database 15. The existing
  auth-protected Redis service was not exercised." Same restatement in the defect register.
- `/tmp/s4r08-test-env` present (mode 600); variables `SABIROUTE_TEST_PG_URL` and
  `SABIROUTE_TEST_REDIS_URL`; values never printed.

## Endpoint and auth evidence (redacted)

- Scheme `redis`, host `127.0.0.1`, port `6379`, database **`/15`** (from the URL path; only DB 15
  touched; no FLUSHDB, no other database).
- Password present in the configured URL; `PING` via that URL returns `True` with no `NOAUTH`.
- Control check: the same endpoint **without** credentials fails with
  `AuthenticationError` ("HELLO must be called with the client already authenticated") — proving
  the endpoint genuinely requires authentication.
- Redis version: **8.10.2**.

## Commands and results (all `./.venv/bin/python`; env sourced via
`set -a; . /tmp/s4r08-test-env; set +a` in the same shell)

| Command | Result | Exit |
|---|---|---|
| Auth check (inline python: ping, version, unauthenticated control) | ping True; version 8.10.2; unauth refused | 0 |
| `pytest tests/test_rate_limit_redis.py -q` | 4 passed | 0 |
| `pytest tests/test_phase12_persistence_redis.py -q` | 5 passed | 0 |
| `pytest tests/test_r3_real_service_controls.py -q` | 27 passed | 0 |
| combined selection of all three | **36 passed / 0 failed / 0 skipped** | 0 |

The 36-test selection matches the register's earlier "Redis-gated integration selection" count.

## What the passing tests assert (no extrapolation beyond them)

- `test_rate_limit_redis.py` (4): burst enforced then denied with Retry-After; concurrent
  admissions capped at burst; distinct keys have isolated buckets; bucket keys carry expiry.
- `test_phase12_persistence_redis.py` (5): observations survive a simulated restart; scorer
  engages after restart; TTL expiry drops stale signals; out-of-window observations are not
  loaded; gateway selects the Redis backend when configured.
- `test_r3_real_service_controls.py` (27): loopback guards for Redis/PG URLs (refusals and
  acceptances, incl. credential-bearing spellings), unreachable-configured-Redis fails rather
  than skips, credential redaction in reprs, real-Redis per-key isolation matches the fake model,
  real-PG two-tenant independence for the same request id.

## What this changes / does not change about what is proven

- Changes: rate limiting, scoring-signal persistence/TTL/hydration, and the guard/redaction
  controls are now evidenced over the **authenticated** service, not only a disposable
  unauthenticated instance. The "authenticated Redis service was not exercised" sentence in the
  registers is superseded by the new dated entries (both registers), with the earlier text left
  intact as history.
- Does not prove: queue replay authority (Redis is not in the PostgreSQL-authority replay path),
  provider cooldown behavior, tenant isolation beyond the asserted per-key/per-tenant tests,
  multi-instance failover, or production behavior. The run remains manual (not CI coverage).

## Files read

- Both registers (§5.9 Redis evidence and the gap notes).
- `tests/test_rate_limit_redis.py`, `tests/test_phase12_persistence_redis.py`,
  `tests/test_r3_real_service_controls.py` (gate mechanics; test names via `--collect-only`).
- `tests/test_deployment.py` (grep hit only; not run).

## Files changed (no code)

1. **`SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md`** —
   one dated additive entry in §5.9 after the stop/restart probe entry. Statuses unchanged.
2. **`SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`** —
   one dated additive entry after the stop/restart probe entry. S4R-08 row unchanged.
3. **`docs/planning/SABIROUTE_WP_IDEM_07A_S4R_08_AUTHENTICATED_REDIS_HANDOFF.md`** — this file.

## Residual risks / gaps

- One-off manual evidence: the suites are opt-in and not part of any CI workflow; the endpoint
  could disappear tomorrow with no signal.
- Only database 15 on one loopback endpoint was exercised; other Redis databases, TLS endpoints,
  Sentinel/cluster topologies, and the production instance remain unproven.
- The unauthenticated control check proves auth is required at connect time; it does not audit
  ACL granularity, key-space permissions, or password rotation.
- Queue replay authority, cooldown, failover, historical compatibility and production behavior
  remain unproven (unchanged by this run). Not exactly-once evidence.
- S4R-08 and S4-D2-05 remain OPEN; no status change, no activation, no production-readiness claim.

## Next step

None authorized beyond this. Any CI integration of the Redis-gated selection, ACL/key-space
auditing, and remaining S4R-08 gaps each require separate owner authorization.