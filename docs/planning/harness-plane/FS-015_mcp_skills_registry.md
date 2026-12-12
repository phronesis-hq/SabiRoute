# FS-015: MCP / skills registry (bounded catalog)

- **Status:** Accepted (2026-12-10, owner). Build authorised in §9 slice order, one PR per slice, each off-by-default. Acceptance recorded in `docs/planning/APPROVALS.md`.
- **Date:** 2026-12-10
- **Phase:** 49 (P-3, unparked for specification only)
- **Depends on:** FS-007 (manifest format, shipped), FS-009 (registry + conformance badges, phase 39, shipped), ADR-003 (tool-call firewall + controlled MCP proxy, phase 40, shipped), TBR-08 (MCP server surface, shipped), phases 45–48 (seat messaging/isolation, shipped)
- **Precedent:** FS-009 (derived badges, content-addressed records), ADR-003 (fail-closed proxy, deny-wins, content-free audit), FS-014 (honest unknown/stale rendering)

## Why this exists

PHASE_MAP parked P-3 ("MCP / skills registry", catalog score 49) for one reason: *"No bounded workflow yet."* The workflow now exists in pieces:

- Harnesses are described by manifests loaded through a two-source registry (built-in + user `registry_paths`) in `src/sabiroute/harness/loader.py`, indexed with derived conformance badges by `src/sabiroute/harness/badges.py`, and listed by the read-only `seat registry` verb.
- A seat's MCP calls are supposed to pass through one controlled proxy per seat (`src/sabiroute/security/tool_firewall_proxy.py`, ADR-003): fail-closed, deny-wins, content-free audit.
- The gateway itself exposes exactly one MCP capability (`gateway.chat`, `src/sabiroute/mcp/server.py`, TBR-08).

What is missing — and what P-3 actually asks for — is a **catalog**: a single, reviewable declaration of *which* MCP servers and *which* skills a seat may use, so that (a) the proxy policy is generated from a declared list instead of hand-maintained per seat, and (b) an operator can answer "what can this seat call?" from one file, the same way `seat registry` answers "what harnesses exist?".

This spec bounds that catalog. It does not add hosting, distribution, ranking, or execution.

## Goals

1. A declarative **catalog file** naming MCP servers and skills, loaded through the same two-source discipline as harness manifests (built-in + user paths, invalid entries quarantined with reasons, never silently dropped).
2. The catalog is a **projection** of policy, never its source: it renders what a seat may call from declared entries, but the ADR-003 proxy policy is unchanged and **not derived from the catalog**. Deny-wins and empty-allow-denies-all are unchanged. *(Amended 2026-12-12 by the FS-015 Option A resolution; see `APPROVALS.md`.)*
3. **Badges, not trust**: a catalog entry may carry a conformance-style evidence record (derived, content-addressed by entry sha256, never hand-written, never rounds up) following FS-009's rule. A claim with no evidence renders `untested`.
4. One read-only operator surface: `seat registry` gains a catalog section (or a sibling verb — see D-49-B), rendered with honest `unknown`/`stale` states per FS-014.

## Non-goals

- Hosting, downloading, or distributing MCP servers or skill payloads. The catalog *points*; it does not ship (same non-goal as FS-009).
- Executing anything: no server launch, no skill installation, no code running. Rendering a seat's config keeps naming the proxy, never a real server (ADR-003 unchanged).
- Ranking, recommending, or auto-approving entries. A badge states what was evidenced, never that an entry is "good".
- A hosted registry service, accounts, or network fetch at load time. Files on disk only.
- Client-supplied tools through MCP (TBR-08 D-08-C stands: fixed gateway capabilities only).

## 1. Catalog entry shape

One YAML file per catalog source, suffix `.catalog.yaml`, mirroring the manifest loader contract:

```yaml
format: 1
id: example-fs            # stable, [a-z0-9][a-z0-9-]*, unique across sources
kind: mcp-server          # mcp-server | skill
name: Example filesystem server
maintainer: Example project
homepage: https://example.invalid/
server:                   # mcp-server only
  transport: stdio        # stdio | http  (declared, never launched by this feature)
  policy_ref: example-fs # names the ADR-003 proxy policy block this entry feeds
skill:                    # skill only
  path_ref: skills/example # seat-relative reference, resolved at render time by existing paths
  format: markdown        # declared payload format; content is never executed by SabiRoute
```

Structural rules (validator decides, schema describes — same split as FS-007):

- `additionalProperties: false` everywhere; unknown keys are a quarantine reason.
- `id` unique across all loaded sources; a duplicate is quarantined (first source wins, order: built-in, then user paths in config order) and reported, never silently overwritten.
- An entry naming a `policy_ref` that does not exist in config is quarantined, not defaulted to allow.
- A `skill` entry with an absolute path, `~`, or `..` segment is quarantined (same `seat_relative_path` discipline as the manifest schema).
- Every entry carries the sha256 of its source bytes; nothing downstream re-parses from a path and trusts it.

## 2. How the catalog feeds the proxy (the bounded workflow)

1. Operator declares catalog entries (built-in or under `harness_plane.registry_paths` siblings — exact config key is D-49-C).
2. At seat render time, the ADR-003 proxy policy for that seat is derived from catalog entries whose `policy_ref` matches: allow-list = catalogued servers/tools, deny-list unchanged, deny wins, empty allow denies everything.
3. A tool call to an uncatalogued server is refused by the proxy with the existing stable reason vocabulary (`server_unknown`), content-free audit row written.
4. Removing an entry from the catalog therefore *removes capability* at next render — the catalog is the capability ceiling, and the operation is deletion, never permission escalation by edit alone (policy blocks still live in config, unchanged).

This is the bounded workflow PHASE_MAP asked for: declare → catalog → derive policy → proxy enforces → audit shows it. No new egress path is created; the proxy remains the only path, exactly as ADR-003 requires.

## 3. Evidence badges (FS-009 discipline, reused)

- A conformance-style record per entry, content-addressed by the entry's sha256 (`verified | stale | untested | local`), derived by the existing badge machinery extended to catalog entries.
- A record whose digest does not match the current entry bytes yields `stale`, mismatch printed — an edited entry cannot inherit a badge.
- No record ⇒ `untested`. The badge never rounds up; a hand-edited `status: tested` in YAML earns nothing.

## 4. Operator surface

- `seat registry` (existing verb, read-only) gains a catalog section listing each entry: id, kind, source (`builtin`/`user`), badge, and the seat(s)/policy it feeds. `--json` output: stable key order, no secrets, no absolute host paths beyond what FS-009 already emits.
- Unknown/absent catalog renders as an honest empty section ("no catalog entries"), never as "all tools allowed".
- Flag-off (`harness_plane.enabled: false`) ⇒ verb refuses with the existing `harness_plane_disabled` behaviour, exit 2; no catalog is loaded.

## 5. Configuration

```yaml
harness_plane:
  enabled: false            # existing master switch, unchanged
  registry_paths: []        # existing manifest sources, unchanged
  catalog_paths: []         # NEW (D-49-C): extra catalog sources; default none
```

With `catalog_paths` empty and no built-in catalog, the catalog is empty and the proxy policy derivation is exactly today's hand-written policy — byte-identical behaviour.

## 6. Threat review

| # | Threat | Mitigation in this spec |
|---|---|---|
| T1 | Malicious catalog entry smuggles a dangerous server into every seat's allow-list | Catalog is operator-authored local files only; no fetch, no third-party auto-load. A new entry changes rendered proxy policy visibly in the seat's rendered config and in `seat registry` output. Built-in entries ship reviewed with the package, sha256-pinned. |
| T2 | Entry edited after review inherits its badge | Content-addressed by sha256 (FS-009 D-2); digest mismatch ⇒ `stale`, printed. |
| T3 | Duplicate `id` across sources shadows a reviewed entry | First-source-wins with the duplicate quarantined and reported by name + path; never silent. |
| T4 | Skill path escapes the seat home (`../`, absolute, `~`) | `seat_relative_path` pattern enforced by validator; violation quarantines the entry. |
| T5 | Catalog becomes a second, divergent policy source (drift from hand-written proxy policy) | The catalog *derives* the policy; there is one rendered policy per seat. Hand-written blocks remain for the gateway's own surface; catalog removal only narrows. |
| T6 | Uncatalogued server reached by a seat bypassing the proxy | Out of scope by ADR-003's own admission (a seat process we do not control can ignore rendered config). This spec does not claim to close that; it claims the *declared* path is auditable and fail-closed. `process` isolation is labelled cooperative, not enforced (ADR-005 D-47-E), and stays that way. |
| T7 | Secrets/path leakage via `seat registry --json` | Same output contract as FS-009 acceptance #7: stable keys, no secrets; catalog entries carry refs, never credentials or env values. |
| T8 | Typosquatted ids (`examp1e-fs`) | Operator-local files; ids are display + policy keys, not trust roots. Built-in ids are package-shipped and diff-visible. |

Residual risk accepted explicitly: T6. The catalog improves the *declared* boundary's auditability; it does not sandbox a hostile harness binary. That remains ADR-005's territory.

## 7. Rollback and flag-off behaviour

- `catalog_paths: []` + no built-in catalog ⇒ empty catalog ⇒ policy derivation identical to today.
- Removing the feature removes one loader, one validator, one catalog section in `seat registry`, and one config key. No data migration; the gateway stores nothing new.

## 8. Acceptance tests (required before "built" may be claimed)

1. Valid built-in + user entries load; `seat registry` lists both with correct `source`.
2. Malformed entry quarantined with every broken rule named; siblings still load.
3. Duplicate `id` across sources: first wins, second quarantined and reported.
4. Entry referencing a nonexistent `policy_ref` quarantined, never defaulted to allow.
5. Skill entry with `../`, absolute, or `~` path quarantined.
6. Proxy derivation: catalogued server callable (recorded), uncatalogued refused `server_unknown`; empty catalog ⇒ today's behaviour byte-identical.
7. Badge derivation: evidence record matching sha256 ⇒ `verified`; edited entry ⇒ `stale`; claim-only ⇒ `untested`; user-path entry ⇒ `local`.
8. Empty/absent catalog renders the honest empty section; flag-off refuses `harness_plane_disabled`, exit 2.
9. `--json`: stable key order, no secrets, no credential material.
10. Full suite green; ruff/mypy clean; no new egress path (proxy remains sole path, asserted by test like ADR-003).

## 9. Build slices (only if accepted)

1. Catalog loader + validator + quarantine (mirrors `harness/loader.py` contract).
2. Policy derivation into the ADR-003 proxy + `seat registry` catalog section.
3. Badge extension + acceptance table + tests.

One slice per PR; each slice off-by-default (`catalog_paths` empty = today's behaviour).

## 10. Decisions for the owner (D-49-*)

- **D-49-A:** Catalog is files-on-disk only; no hosting, distribution, fetch, or ranking. *(Recommended: yes — same non-goals as FS-009.)*
- **D-49-B:** Surface is a new section of the existing `seat registry` verb, not a new verb and not a dashboard panel. *(Recommended: yes — one registry surface.)*
- **D-49-C:** New config key `harness_plane.catalog_paths`, default `[]`, same non-empty-string validation as `registry_paths`. *(Recommended: yes.)*
- **D-49-D:** The catalog is **projection-only**: it never derives ADR-003 proxy policy and never launches servers or installs skills. ADR-003 stands unchanged; no proxy policy is derived from the catalog until a later tranche amends ADR-003 with its own spec. *(Amended 2026-12-12 by the FS-015 Option A resolution; originally "catalog derives policy".)*
- **D-49-E:** Badges reuse FS-009 derivation (`verified/stale/untested/local`), content-addressed, never round up. *(Recommended: yes.)*
- **Phase 49 (P-3) is authorised to build** — only when the owner checks this line in APPROVALS.md.

## Approval

**Accepted 2026-12-10 (owner).** Recorded in `docs/planning/APPROVALS.md` (FS-015 entry, D-49-A..E and Phase 49 authorisation checked).
