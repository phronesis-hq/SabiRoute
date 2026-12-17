# Security close-out, remediation wave 3 (SEC-01..05)

Status: implemented 2026-12-17 on `feat/rem-wave3-security` (commit `c904eb0`,
merged with `main` after the superseded `feat/rem-wave3-security-b` landed
first). This record describes the implementation that is on the branch; the
`-b` variant it replaced is superseded.

## SEC-01 (Medium) — plugin registry integrity

The defect: the only integrity check was `index_sha256`, a digest stored
inside the document it protects, and `signature` was forced to `null`. Anyone
who could rewrite the index could rewrite the digest with it, and
`fetch_index` accepted plain `http` and read the response body without a cap.

The fix has four parts:

- **Entry signing.** `sign_entry` produces an Ed25519 signature over the
  canonical entry minus `signature`; `verify_entry_signature` refuses an
  unsigned entry, a malformed signature, or one that does not cover the
  entry. `validate_signature` pins the shape to `{alg: "ed25519", key_id,
  sig}` with a 128-hex-character signature. The three committed entries are
  signed with `registry/keys/sabiroute-registry-2026.pub`; the private key is
  never in the repository.
- **https only.** `fetch_index` refuses a non-https URL with
  `reason="insecure"` before a socket opens.
- **Bounded read.** The body is capped at `MAX_INDEX_BYTES` (1 MiB), both by
  a declared `Content-Length` over the cap and by reading at most
  `limit + 1` bytes; either refusal is `reason="too_large"`.
- **Out-of-band digest.** `registry/index.json.sha256` is published beside
  the index and checked by `read_index(digest_source=...)` and
  `verify-index --digest`. A tamperer who rewrites `index_sha256` still fails
  this check, because the published digest is not in the document.

CLI: `registry sign`, `registry publish-digest`, and
`verify-index --digest --public-key`. CI runs all three against the committed
index.

## SEC-02 (Low) — exception text in client responses

`str(exc)` reached admin and completion clients at seven sites. Each now
returns a fixed message plus a typed `code`. The reconcile control tokens map
to distinct codes and statuses rather than one generic 409:
`key_not_found` 404, `lineage_missing` 409, `store_engine_unavailable` 503.

## SEC-03 (Low) — export guard not wired

`is_clean`/`violations` existed and were tested but nothing called them; only
`is_credential_shaped` ran. `otel._attributes` and
`decision_replay._safe_text` now call `export_guard.violations`, so a
forbidden field *name* is refused as well as a credential-shaped value.

## SEC-04 (Medium) — provider `base_url` validation

`api_base` is validated at config load (`LiteLLMParams`) and again in the
provider registry, which accepts mapping-compatible entries that bypass the
model. Rules: scheme must be `http` or `https`; a host is required;
link-local, unspecified and metadata hosts are refused (`169.254.0.0/16`,
`fe80::/10`, `100.100.100.200`, `fd00:ec2::254`, `0.0.0.0`, `::`,
`metadata.google.internal`); and cleartext is allowed only to this machine or
a private network (loopback, RFC1918, ULA, or a single-label service name), so
Compose and self-host topologies keep working while a public provider over
plain http is refused.

## SEC-05 (Low) — SabiChat rate limiting

The auth and chat windows were per-process counters, so N workers multiplied
the limit by N. When a Redis client is configured the service uses
`RedisFixedWindowLimiter`, whose counter lives in Redis and is therefore
shared by every worker; the window is bucketed on the Redis server clock so
app-server skew cannot split it. Without Redis the in-process window remains
and `SabiChatService.limiter_scope` reports `process`, so the weaker mode is
disclosed rather than silent. A Redis fault is a 503, never an admit.

## Tests

`tests/test_rem_wave3_security.py` covers the tampered index, the out-of-band
digest, http refusal, the body cap, signature verification, the
forced-exception response body, the export guard, the `base_url` matrix, and
the two-worker Redis counter.
