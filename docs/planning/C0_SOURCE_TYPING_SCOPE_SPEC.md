# C0 — Source typing scope spec (for owner acceptance)

**Status:** DRAFT — NOT ACCEPTED. For owner acceptance in `docs/planning/APPROVALS.md`. No implementation may start until the owner accepts this spec and assigns a phase number at acceptance (AR-OD-A9).
**Date:** 2026-12-22 · **Owner:** SabiRoute owner
**Base:** `main` @ `d69e799` (only base branch, CR-OD-G2). `feat/sabiroute-routing-foundation` is stale; not used.
**Planning track:** accepted planning slice track C0 → WP-01 → WP-02 → WP-03 → WP-04 (CR-OD-A1, AR-OD-A8).
**Decisions applied:** AR-OD-A3 (source_type schema), AR-OD-A5 (aggregator credentials), AR-OD-A8 (C0 first), AR-OD-A9 (phase number at acceptance), CR-OD-G1/G2.
**Effort:** estimate, not a measurement: 2–3 ideal days.

## 1. Goal

Make every deployment's origin explicit and machine-readable — first-party provider, upstream aggregator, local model, or tenant BYOK — so that later slices (WP-03 `allowed_providers`, WP-05 cost provenance) can filter and price on declared identity. This slice is **config metadata + validation + an off-by-default routing filter**. It adds no product feature, no route, no money path and no credential.

## 2. Verified starting point (at `d69e799`)

| Fact | Evidence |
|---|---|
| `DeploymentConfig` is a frozen pydantic model with `extra="allow"`; fields include `kind`, `cost_basis`, `price_version`, `currency`, costs, capabilities | `src/sabiroute/config/models.py:184-246` |
| `LiteLLMParams.api_key` accepts either a literal or `os.environ/NAME`; `api_base` is SSRF-validated | `src/sabiroute/config/models.py:157-181` |
| The OpenRouter deployment exists as `sabiroute-openrouter` with `model: openrouter/google/gemini-3.8-flash`, `api_key: os.environ/OPENROUTER_API_KEY`, declared prices 0.825 / 4.125, comment naming `openrouter.ai/api/v1/models` as the price source | `config/config.yaml:196-215`; `config/litellm-proxy.example.yaml:47` |
| It is a candidate in the `research` route (`sabiroute-openrouter`, `sabiroute-groq`) | `config/routes/research.yaml:1-7` |
| `registry_from_config` builds immutable `ProviderDeployment` objects from `DeploymentConfig`, reading `kind`/`cost_basis` defensively via `getattr` | `src/sabiroute/providers/registry.py:119-205`; `src/sabiroute/providers/base.py:32-62` |
| No source-type, aggregator, credential-owner or price-source field exists anywhere | grep over `src`, `config` |
| `Router` is constructed in `gateway.py:448` and `gateway.py:710` with registry, health, policies, scoring, latency, evidence | `src/sabiroute/routing/router.py:79-100`; `src/sabiroute/gateway.py:448-468` |

## 3. Scope

### 3.1 Config schema (additive, on `DeploymentConfig`)

| Field | Type | Default | Rule |
|---|---|---|---|
| `source_type` | `Literal["first_party","upstream_aggregator","local","byok"]` or null | `None` | Null/absent means legacy `first_party` (AR-OD-A3). Unknown string refused at load. |
| `aggregator` | `str` or null | `None` | Required when `source_type == "upstream_aggregator"`; refused when `source_type != "upstream_aggregator"`; lowercase identifier, e.g. `openrouter`. |
| `credential_owner` | `Literal["sabiroute","upstream","tenant"]` or null | `None` | Required when `source_type` is `upstream_aggregator` or `byok`. For `byok` the only admitted value is `tenant`; for `upstream_aggregator` `sabiroute` or `upstream`. |
| `price_source` | `Literal["litellm_map","config_declared","provider_reported","none"]` or null | `None` | Optional. `none` for local. Absent stays absent (unknown), never guessed. |

Cross-field validation (model validator on `DeploymentConfig`):
1. `source_type == "upstream_aggregator"` and `credential_owner == "sabiroute"` ⇒ `litellm_params.api_key` **must be an environment reference** (`os.environ/NAME`). A literal key is refused at load with a message that never echoes the value (AR-OD-A5). Missing `api_key` is refused for this combination.
2. `source_type == "local"` ⇒ `credential_owner` other than `tenant`/null is refused; `price_source` must be `none` or null.
3. Absent source block on every existing deployment behaves exactly as `first_party` with null aggregator/credential_owner.
4. Fields are frozen like the rest of `DeploymentConfig`.

### 3.2 The `sabiroute-openrouter` deployment

Add to `config/config.yaml` at the `sabiroute-openrouter` entry (and mirror the same block in `config/litellm-proxy.example.yaml`):

```yaml
    source_type: upstream_aggregator
    aggregator: openrouter
    credential_owner: sabiroute
    price_source: config_declared
```

- The credential stays exactly where it is: `api_key: os.environ/OPENROUTER_API_KEY` — SabiRoute-held environment secret, never written to config files (AR-OD-A5). No secret value is added, moved, printed or logged.
- The evidence comment (`price source: openrouter.ai/api/v1/models`) stays; `price_source: config_declared` says the numbers in config are the declared price, not a live feed.
- No other deployment is relabelled in this slice. Local deployments keep `kind`/`cost_basis: local`; whether they also carry `source_type: local` is allowed but not required.

### 3.3 Off-by-default routing filter

- New settings section on `SabiRouteConfig`: `source_typing: SourceTypingSettings` with `enabled: bool = False` (`extra="forbid"`, frozen), following the pattern of `cloud_account`/`billing` settings.
- Route files (`config/routes/*.yaml`) gain an optional `allowed_source_types: list[literal]`. Absent = no restriction.
- Router gains an optional injected `source_filter` (enabled flag + resolver). When `source_typing.enabled` is false (default) the Router does not consult source at all and every existing decision is byte-identical. When true, a candidate whose **declared** `source_type` is not in the route's `allowed_source_types` is excluded with reason `source:<value>` alongside the existing capability exclusions.
- The filter reads the deployment's declared source identity only. It never inspects the real upstream provider behind an aggregator; unknown stays unknown (CR-OD-W7).
- No request parameter can turn the filter on; no API to edit source types.

## 4. Exact files and modules

| File | Change |
|---|---|
| `src/sabiroute/config/models.py` | Add the four fields + validators to `DeploymentConfig`; add `SourceTypingSettings`; add `source_typing` field to `SabiRouteConfig` (default factory, disabled) |
| `src/sabiroute/providers/base.py` | Add immutable fields `source_type`, `aggregator`, `credential_owner`, `price_source` to `ProviderDeployment` (defaults preserving current construction) |
| `src/sabiroute/providers/registry.py` | `registry_from_config`: copy the four fields defensively with `getattr` (same pattern as `kind`) |
| `src/sabiroute/routing/router.py` | Accept optional `source_filter`; apply only when enabled; add exclusion reason |
| `src/sabiroute/gateway.py` | Pass source filter settings into both `Router(...)` constructions |
| `src/sabiroute/routing/policies.py` | Parse and validate the optional route-level `allowed_source_types` in the route loader (`_parse`/`RoutingPolicy`, around lines 81–137) |
| `config/config.yaml` | Add the four-line source block to `sabiroute-openrouter` only |
| `config/litellm-proxy.example.yaml` | Mirror the block on its `sabiroute-openrouter` entry |
| `config/routes/research.yaml` | No change required; `allowed_source_types` optionally added only if the owner wants the research route restricted (not proposed here) |
| `tests/test_c0_source_typing.py` (new) | Validation, registry, filter and OpenRouter label tests |
| `tests/test_config_validation_rules.py`, `tests/test_config_credential_policy.py`, `tests/test_phase18_router_selection.py`, `tests/test_providers_deployment_params.py` | Existing regression suites; run unchanged |

No new dependency. No change to `EngineClient`, `LiteLLMClient`, `/v1/*`, `/admin/*`, console (`web/dashboard/`), `security/store.py`, `cloud/`, `billing/`, `credits.py`.

## 5. Data model

None in the database. Data model change is config-only: four optional fields on `DeploymentConfig` and `ProviderDeployment`. No table, no migration, no column.

## 6. API

None. No endpoint added, removed or altered; no request/response schema changes. Config is operator-controlled (env/file), not an HTTP surface.

## 7. Permissions

Unchanged. Operator routes remain admin-key/OIDC gated; no tenant role exists yet. `cloud_account.enabled`, `billing.enabled`, `console.writes_enabled` stay false; `source_typing.enabled` ships false in `config/config.yaml`. No flag is turned on by this slice.

## 8. Tests and acceptance evidence

| Test | Proves |
|---|---|
| Valid `source_type` for each of the four values loads | AR-OD-A3 schema accepted |
| Unknown `source_type`/`aggregator`/`credential_owner`/`price_source` refused at load | validated at load |
| Absent block ⇒ `first_party` default and existing configs unchanged | backward compatibility |
| `upstream_aggregator` + `credential_owner: sabiroute` + literal API key refused; error message contains no key material | AR-OD-A5 |
| `upstream_aggregator` with `os.environ/…` accepted; `sabiroute-openrouter` carries the declared label | OpenRouter deployment labelled |
| `byok` with non-tenant owner refused; `local` rules | validation matrix |
| Registry copies the four fields to `ProviderDeployment` | threading |
| Filter off (default): Router produces identical decisions/explanations with and without source blocks (golden comparison) | default-off |
| Filter on: excluded deployment reported with `source:<value>`; no upstream identity lookup | off-by-default filter |
| `tests/test_p57_engine_contract.py`, full suite, `ruff`, `mypy` clean | boundary preserved |

Owner evidence pack: diff summary; test output; config diff for `config/config.yaml`; explicit list of unverified items (for example: `price_source` is declared, not provider-reported); confirmation that no secret appears in diff, logs or tests.

## 9. Out of scope

BYOK credential storage (AR-OD-A7 = No, out of v1); tenant key scoping and `allowed_providers` (WP-03, uses C0's declared identities); billing, wallets, ledger, checkout (WP-05, after WP-04); provider switching or new aggregators; live price fetching (`provider_reported` stays unwritten); console or API changes; route policy edits; relabelling non-OpenRouter deployments.

## 10. Rollback

Config-only plus additive defaults. Rollback = revert the commit and remove the four-line block from `config/config.yaml`. Absent block = `first_party`; the flag default is already false; no database change to undo; no data migration. No destructive down-migration exists or is needed.

## 11. Owner gate

1. Owner accepts this spec in `docs/planning/APPROVALS.md` (authoring that entry is an owner act; an agent does not edit `APPROVALS.md` or `PHASE_MAP.md`).
2. At acceptance the owner assigns the phase number (AR-OD-A9).
3. Implementation starts only after both. Flags stay false: `cloud_account.enabled`, `billing.enabled`, `console.writes_enabled`, `source_typing.enabled`.
4. Order respected: C0 before WP-01 (AR-OD-A8). Phase 20 → 58 → 59 gate order untouched.

## 12. Traceability

AR-OD-A3 · AR-OD-A5 · AR-OD-A8 · AR-OD-A9 · CR-OD-A1 · CR-OD-G1 · CR-OD-G2 · CR-OD-W7 (consumer of C0 identities) · consolidated register §0.1 · architecture blueprint slice C0 · audit F-2.
