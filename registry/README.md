# SabiRoute plugin registry (PL-11, static index v1)

A checked-in, machine-readable index of SabiRoute plugins. It is the
distribution truth for names, versions, checksums, licenses, verification
dates and install commands. It is **not** a hosted service, a marketplace,
or a certificate system.

Suite entry `chef-p-security-toolkit` (PL-9) is listed free of charge
under MIT from its own repository/marketplace; this registry charges
nothing and hosts nothing — it lists the entry only.

Entries carry `verified_at`; `plugin_registry.DEFAULT_STALE_AFTER_DAYS`
is 180. The registry CLI flags entries past that cadence as stale;
re-verifying an entry means refreshing `verified_at` (and the entry
checksum if its artifact changed), after which the regenerated
`index_sha256` is recomputed by the build tool. Removing an entry is
recorded in `revocations.json` (see below).

## What is here

| Path | Purpose |
|---|---|
| `schema/plugin-entry.schema.json` | JSON Schema for one entry (format 1) |
| `entries/*.json` | One file per plugin entry |
| `index.json` | Generated index: entries sorted by `id`, `index_sha256` over them |
| `index.json.sha256` | Out-of-band digest of the entry list (SEC-01) |
| `keys/` | Published Ed25519 public keys; private keys never live here |
| `fixtures/` | Synthetic artifacts used to prove verification end to end |

## Entry fields

`name`, `id`, `kind`, `version`, `artifact_uri`, `checksum_sha256`,
`license`, `install_command`, `verified_at`, `category`, `signature`.

- `id` is stable and unique across the index.
- `version` is semantic `MAJOR.MINOR.PATCH`.
- `checksum_sha256` is the SHA-256 of the artifact bytes.
- `verified_at` is an ISO 8601 date or timezone-aware timestamp.
- `signature` is `null` (unsigned, disclosed) or an Ed25519 signature
  `{alg: "ed25519", key_id, sig}` over the canonical entry minus
  `signature`. The committed entries are signed with
  `registry/keys/sabiroute-registry-2026.pub`; the private key is never
  in the repository.

## CLI

```text
sabiroute registry list [--json] [--index PATH] [--category C] [--name N]
sabiroute registry get <plugin-id> [--json] [--index PATH]
sabiroute registry verify <plugin-id> --artifact-path PATH [--json] [--index PATH]
```

`list` and `get` are read-only. `verify` recomputes the artifact's SHA-256
and refuses a mismatch; it never downloads or installs anything.

## Install is metadata only

`install_command` is documentation. SabiRoute never executes it, never
fetches `artifact_uri` during discovery, and never stores credentials in an
entry. Installing a plugin is an explicit operator action outside this
registry.

## Regenerating the index

```bash
./.venv/bin/python -c "from sabiroute.harness.plugin_registry import write_index; write_index('registry/entries', 'registry/index.json')"
```

The index is deterministic: entries are sorted by `id`, and `index_sha256`
is the SHA-256 of the canonical entry list. A hand edit that changes an
entry without regenerating the index is detected by `validate_registry_index`.

## Ecosystem integration (Tier 4)

| Path | Purpose |
|---|---|
| `listing.json` | PL-9 external listing: one pinned upstream tag + verified date |
| `revocations.json` | Explicit removal records (Tier 5) |

`listing.json` carries `format`, `upstream_tag`, `verified_at` and the
`entries` it covers.


## What is here

| Path | Purpose |
|---|---|
| `schema/plugin-entry.schema.json` | JSON Schema for one entry (format 1) |
| `entries/*.json` | One file per plugin entry |
| `index.json` | Generated index: entries sorted by `id`, `index_sha256` over them |
| `index.json.sha256` | Out-of-band digest of the entry list (SEC-01) |
| `keys/` | Published Ed25519 public keys; private keys never live here |
| `fixtures/` | Synthetic artifacts used to prove verification end to end |

## Entry fields

`name`, `id`, `kind`, `version`, `artifact_uri`, `checksum_sha256`,
`license`, `install_command`, `verified_at`, `category`, `signature`.

- `id` is stable and unique across the index.
- `version` is semantic `MAJOR.MINOR.PATCH`.
- `checksum_sha256` is the SHA-256 of the artifact bytes.
- `verified_at` is an ISO 8601 date or timezone-aware timestamp.
- `signature` is `null` (unsigned, disclosed) or an Ed25519 signature
  `{alg: "ed25519", key_id, sig}` over the canonical entry minus
  `signature`. The committed entries are signed with
  `registry/keys/sabiroute-registry-2026.pub`; the private key is never
  in the repository.

## CLI

```text
sabiroute registry list [--json] [--index PATH] [--category C] [--name N]
sabiroute registry get <plugin-id> [--json] [--index PATH]
sabiroute registry verify <plugin-id> --artifact-path PATH [--json] [--index PATH]
```

`list` and `get` are read-only. `verify` recomputes the artifact's SHA-256
and refuses a mismatch; it never downloads or installs anything.

## Install is metadata only

`install_command` is documentation. SabiRoute never executes it, never
fetches `artifact_uri` during discovery, and never stores credentials in an
entry. Installing a plugin is an explicit operator action outside this
registry.

## Regenerating the index

```bash
./.venv/bin/python -c "from sabiroute.harness.plugin_registry import write_index; write_index('registry/entries', 'registry/index.json')"
```

The index is deterministic: entries are sorted by `id`, and `index_sha256`
is the SHA-256 of the canonical entry list. A hand edit that changes an
entry without regenerating the index is detected by `validate_registry_index`.

## Ecosystem integration (Tier 4)

| Path | Purpose |
|---|---|
| `listing.json` | PL-9 external listing: one pinned upstream tag + verified date |
| `revocations.json` | Explicit removal records (Tier 5) |

`listing.json` carries `format`, `upstream_tag`, `verified_at` and the
`entries` it covers.

Per-entry tags: `entry_tags` optionally pins a distinct tag per entry
(e.g. `chef-p-security-toolkit` at `v3.1.0`); entries without one fall
back to the top-level `upstream_tag`. Floating tags are refused per
entry exactly as at top level. `sabiroute-demo-routes` joins the
listing once its pinned artifact exists on `main`. The tag must be pinned — `latest`, `main`, `master`,
`head`, `trunk`, `dev`, `nightly` and `stable` are refused because they
float. `sabiroute registry list --listing registry/listing.json` renders
each row as `<id> <version> upstream=<tag> verified=<date>`.

The PL-10 curated pack is imported with `curate_catalog(raw, allowlist=...)`:
only allowlisted ids are emitted, and each row is projected to exactly the
entry fields, so raw-catalog-only fields (notes, credentials, internal
URLs) are never published.

PL-2 route packs and PL-4 capability packs use the same entry schema with
`kind` set to `route-pack` or `capability-pack`; `validate_pack_entry`
applies the identical id, semver, checksum, verified-date, signature
and secret-scan rules.

## Offline cache and bounded refresh (Tier 5)

`sabiroute registry list --cache PATH [--max-age SECONDS]` fetches the
index and writes a cache. When the fetch fails it serves the cache only if
it is younger than `--max-age` (default one day); a stale cache is refused
with `reason="stale_cache"` rather than silently replacing a verified
index. `refresh_due(cache, min_interval_seconds=...)` bounds how often a
refresh may run.

## CI validation (Tier 5)

```text
sabiroute registry verify-index [--json] [--index PATH] [--digest PATH] [--public-key PATH]
sabiroute registry sign [--entries DIR] [--out PATH] [--key PATH] [--key-id ID]
sabiroute registry publish-digest [--index PATH] [--out PATH]
```

CI runs this against `registry/index.json`; an invalid or tampered index
exits 1 and blocks the merge.

SEC-01 hardening:

- The index is fetched over **https only**; an `http://` URL is refused
  before a socket opens, because a plaintext index can be rewritten in
  flight, digest included.
- The response body is capped at 1 MiB (`MAX_INDEX_BYTES`); a larger body
  or a larger declared `Content-Length` is refused.
- `--digest PATH` checks the index against the out-of-band
  `index.json.sha256`, which a tamperer who rewrites `index_sha256` cannot
  also rewrite.
- `--public-key PATH` requires every entry to carry a valid Ed25519
  signature; an unsigned or altered entry exits 1.
- `sign` signs every entry in `entries/` and rebuilds the index and its
  digest. The private key comes from `--key` or
  `SABIROUTE_REGISTRY_SIGNING_KEY` and is never written into the repo.

## Revocation and removal (Tier 5)

`revocations.json` holds explicit removal records:

```json
{"format": 1, "revocations": [{"id": "plugin-id", "reason": "why", "revoked_at": "2026-12-14"}]}
```

`apply_revocations(index, records)` removes the named ids and returns the
removed list; a record naming an id the index does not carry is a refusal,
so a typo cannot leave a plugin published. `sabiroute registry revocations`
lists the active records. Removal is tested once in
`tests/test_pl11_t5_hardening.py`.
