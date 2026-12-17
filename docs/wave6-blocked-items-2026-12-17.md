# Wave 6 items that need the operator

Three of the four Wave 6 items cannot be completed from this seat. Each is
recorded here with what is missing and the exact steps that would close it.
None of them is claimed as done.

## Phase 17 — deployed verification: BLOCKED

**Missing:** a reachable deployment. No environment is configured for this
seat: there is no `SABIROUTE_BASE_URL` for a deployed instance, no deployed
host in the operator's inventory, and no credential for one. Every check below
needs a live instance, so running them against a local process would verify
the local build and not the deployment.

**What the verification consists of, once a deployment exists:**

1. `GET /healthz` and `GET /readyz` return 200 from the deployed host.
2. `GET /admin/health` with the admin key returns per-deployment health, and
   every configured alias is present.
3. One authenticated `POST /v1/chat/completions` per live alias returns 200
   with a provider-reported usage block.
4. `GET /admin/usage/daily` shows the request from step 3 in the durable
   ledger, proving the deployed instance writes accounting.
5. `GET /admin/errors` and `GET /admin/requests/recent` are reachable and
   carry no content fields.
6. The container runs as a non-root user and the image digest matches the one
   recorded for the release.

**To unblock:** provide the deployed base URL and an admin key, or run the six
steps above and attach the output.

## Credential rotation: BLOCKED

**Missing:** the operator's live provider credentials. Rotation replaces
secrets this seat does not hold and must not hold.

**Procedure the operator runs:**

1. Issue a new key at each provider console, scoped to the same permissions as
   the current one.
2. Update the secret store or environment that supplies the deployment, one
   provider at a time.
3. Restart or reload the deployment so the new value is read.
4. Confirm with one request per rotated provider that the alias still answers.
5. Revoke the old key at the provider console only after step 4 passes.
6. Record the rotation date per provider. The registry entry's `verified_at`
   is the field that carries it.

**To unblock:** the operator performs the steps and records the dates.

## Pentest: BLOCKED

**Missing:** an external engagement. This is a commercial and scheduling
decision, not an engineering task.

**Scope to hand the assessor:**

- The gateway HTTP surface: `/v1/*`, `/admin/*`, `/v1/chat/*`.
- Authentication and authorisation: API-key issuance, admin-key separation,
  per-key model allowlists, quota and budget enforcement.
- The SSRF surface closed in Wave 3 (SEC-04): provider `api_base` validation.
- The registry integrity surface closed in Wave 3 (SEC-01): https pin, size
  cap, out-of-band digest.
- Secret handling: digest-only key storage, redaction in admin responses and
  in the export path.
- Out of scope unless the operator says otherwise: the provider accounts
  themselves, and the host operating system.

**To unblock:** the operator engages an assessor and attaches the report.

## What was delivered

The Phase 61 load drill and backup/restore drill ran for real and are recorded
in `docs/phase61-production-drills-2026-12-17.md`.
