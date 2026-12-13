# SabiRoute plugin registry (PL-11, static index v1)

A checked-in, machine-readable index of SabiRoute plugins. It is the
distribution truth for names, versions, checksums, licenses, verification
dates and install commands. It is **not** a hosted service, a marketplace,
or a certificate system.

## What is here

| Path | Purpose |
|---|---|
| `schema/plugin-entry.schema.json` | JSON Schema for one entry (format 1) |
| `entries/*.json` | One file per plugin entry |
| `index.json` | Generated index: entries sorted by `id`, `index_sha256` over them |
| `fixtures/` | Synthetic artifacts used to prove verification end to end |

## Entry fields

`name`, `id`, `kind`, `version`, `artifact_uri`, `checksum_sha256`,
`license`, `install_command`, `verified_at`, `category`, `signature`.

- `id` is stable and unique across the index.
- `version` is semantic `MAJOR.MINOR.PATCH`.
- `checksum_sha256` is the SHA-256 of the artifact bytes.
- `verified_at` is an ISO 8601 date or timezone-aware timestamp.
- `signature` is reserved and must be `null`; signing is deferred.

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
