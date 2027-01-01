# Virtual models and routing policies

SabiRoute accepts either a deployment alias (for example, `sabiroute-gemini`)
or a virtual route name (`fast`, `cheap`, `coding`, `reasoning`, `research`, or
`ultimate`) in the `model` field.

The route files in `config/routes/` are loaded at startup. Each file defines an
ordered `deployments` list, a `priority` or `measured` strategy, and a bounded
`max_attempts` value. SabiRoute validates every deployment against
`config/config.yaml` when it starts. Unknown aliases, unsupported strategies,
empty candidate lists, and invalid retry counts fail startup instead of silently
falling back to every configured provider.

Example:

```yaml
name: fast
deployments:
  - sabiroute-gemini
  - sabiroute-openai
strategy: measured
max_attempts: 2
```

The list order is the deterministic tie-break and cold-start preference. Once
fresh, sufficiently sampled telemetry exists, a measured route ranks the
eligible deployments using the configured reliability and latency weights.
Health-aware routing skips deployments during cooldown, and fallback tries the
next remaining eligible deployment after retryable provider failure.
`max_attempts` caps those tries. Capability declaration and Phase 11 filtering
are documented in [capabilities.md](capabilities.md); scoring behavior is in
[routing-scoring.md](routing-scoring.md).

`config/config.yaml` is the canonical runtime deployment catalog for both
SabiRoute and the LiteLLM proxy. Set `SABIROUTE_ROUTES_PATH` only when running
with a separate route directory that matches the selected deployment catalog.

The `research` route currently requires verified chat support and contains the
runtime-verified OpenRouter and Groq deployments. It uses the same configured
measured scoring and fallback behavior as other measured routes; the label does
not imply a verified reasoning or answer-quality capability.

## Tenant project ownership

For tenant-issued API keys, the canonical project scope is the verified
workspace ID:

- key issuance accepts `project_id` only when it equals the resolved workspace ID;
- the persisted key stores `project_id = workspace_id`;
- authentication derives cache, memory, conversation, outcome, tool, job and
  idempotency scope from that verified workspace scope;
- organisation and workspace ownership is checked against the tenant store;
- archived or missing organisations/workspaces fail authentication;
- tenant ownership-store faults fail closed;
- mismatched or incomplete tenant ownership records are refused.

Legacy operator keys remain project-scoped by their explicit project ID.
No tenant key should be issued with a caller-chosen project ID that has not
been matched to a workspace owned by the authenticated organisation.

## Per-protocol aliases (FS-007)

A name means the same thing on every protocol unless `protocol_aliases` says
otherwise for one of them:

```yaml
protocol_aliases:
  messages:
    sonnet: sabiroute-kimi
  responses:
    sonnet: sabiroute-openai
```

Resolution order on a protocol that declares aliases: its own entry first, then
the shared namespace (deployment alias, then combo, then policy) exactly as
before. An alias shadows a shared name **only on its own protocol** — adding
`messages.sonnet` does not change what `sonnet` means on `/v1/chat/completions`.
Resolution is one hop: an alias target is read through the shared namespace and
is never treated as a second alias.

A target may be a deployment, a combo, or a policy. Startup refuses, naming the
config file and the entry, when a protocol key is one SabiRoute does not speak,
an alias or target is empty, a target resolves to nothing, or an alias appears
twice within one protocol (the YAML loader refuses the duplicate before
last-wins can hide it). Aliases for a disabled protocol are accepted and
reported as inert, so flipping the flag never requires a config edit.

`GET /v1/models` keeps advertising the shared namespace in v1. The read surface
for aliases is `GET /admin/api-endpoints`, which lists every config alias with
its target, what it resolves to, whether its protocol is enabled, and the shared
names it may shadow.

## Prompt-cache markers on the protocol routes (FS-001 M5a)

Clients such as Claude Code attach `cache_control` markers to the prompt prefix
they want the provider to cache. SabiRoute carries the marker on the exact bytes
the client marked and never invents one:

- **Forwarded** when the marker still covers the same prefix. In practice that
  is the marker on the **final system block**: the joined system prompt is sent
  as the system message, bytes unchanged. `/v1/messages` and `/v1/responses`
  send it as a `{"type": "text", "text": …, "cache_control": {"type": …}}`
  content part on that message.
- **Dropped** when translation moves the bytes, because the internal form joins
  blocks with `\n\n`. A marker on one text block, a tool result or a tool call
  would point at a prefix the provider never sees, so it is dropped rather than
  re-pointed at different text.

A request that carried markers gets `X-Sabiroute-Cache-Markers:
forwarded=<n>,dropped=<n>` on its response. The header is absent when the
client sent none, so its presence alone means the request asked for caching.
`POST /admin/translate` reports the same three counts (`cache_markers`,
`cache_markers_forwarded`, `cache_markers_dropped`) next to the upstream body.

## Appendix: provider-health architecture decision (2026-10-11)

**Status:** decided and implemented — passive `HealthRegistry` is the single
health source of truth; the unused active `ProviderHealthChecker` was removed.

**Evidence:** `providers/healthcheck.py` (active smoke tests via direct
`litellm.completion`) had zero importers, zero tests, and zero references
outside its own file, while `routing/health.py` (`HealthRegistry`: passive
success/failure counting, three-consecutive-failure cooldown, half-open
recovery) is wired into candidate eligibility, deterministic scoring, and
gateway telemetry, with coverage in `tests/test_health.py`,
`tests/test_router.py`, and `tests/test_completions.py`.

**Options considered:** (A) integrate the active checker — rejected without
owner approval: it is synchronous (blocks the async path), bypasses
`LiteLLMClient`/telemetry/budgets, spends real provider budget per probe, and
needs a scheduler, persistence, and registry-bridge design; (B) remove the
dead abstraction — adopted, mirroring the earlier `FallbackEngine` removal;
(C) keep both — rejected: distinct responsibilities (active probing vs passive
eligibility) do not justify carrying unwired code with its own failure
semantics (`unknown_error` catch-all) and 500-char provider-error capture.

**Consequences:** one fewer health definition; no behavior change (the checker
never ran). Re-adding active probing later requires: async design, probe
spend/budget policy, registry integration, persistence decision, tests, and
explicit owner approval. Health thresholds (`failure_threshold`,
`cooldown_seconds`) are unchanged.

### Amendment 2026-11-23 — owner accepted passive-only; re-opening conditions

The owner reviewed the decision above and accepted it: passive `HealthRegistry`
cooldown stays the single health source of truth, and Phase 06 is recorded as
Complete rather than pending. The earlier phase wording ("active checker
unwired") read as unfinished work and invited a re-add; it has been corrected.

The cost this decision accepts, stated plainly: **passive health cannot detect a
dead deployment before it serves a request.** The first three requests to a
newly-broken provider fail before cooldown trips. That is bounded and it is
smaller than the alternative, but it is real, and it is the price of the choice.

Re-open active probing only when **all three** of these hold. Any one alone is
not sufficient:

1. **A route with a single candidate.** With no fallback, a dead deployment is a
   hard outage and pre-flight probing earns its keep. Every route currently has
   fallback, so this does not apply today.
2. **A provider that fails silently.** Passive health only observes failures
   that surface as errors. A provider returning HTTP 200 with unusable content
   looks healthy to `HealthRegistry`. This is the one gap passive health cannot
   close. It is not hypothetical: on 2026-11-23 both `sabiroute-groq` and
   `sabiroute-openrouter` returned 200 with empty assistant text.
3. **Probe cost near zero.** A free-tier `/models` endpoint or a cheap
   token-count call would make probing nearly free and change the arithmetic.
   With ten of fourteen aliases already failing on account balance, a feature
   whose purpose is to spend credits on a schedule is the wrong direction.

None of the three holds as of 2026-11-23.

**Cheaper alternative, if the goal is only to stop serving failed requests.**
Lowering `failure_threshold` for routes with few candidates — or tripping
cooldown on the first failure of a single-candidate route — captures most of the
benefit for a fraction of the cost. That is a config change with a test, not a
subsystem. It is still a behaviour change to health and needs the same explicit
owner approval.
