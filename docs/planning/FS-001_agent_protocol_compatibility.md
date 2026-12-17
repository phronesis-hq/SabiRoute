> **QUARANTINED (D3, 2026-12-17).** Historical planning record from the Copilot-assisted period.
> Retained for provenance; the Copilot mention is a competitor integration, not a SabiRoute one.

# FS-001: Agent-protocol compatibility kit

- **Status:** Accepted (2026-12-02, owner) with condition: re-estimate after discovery
- **Date / owner:** 22 November 2026 / SabiRoute owner
- **Existing phases:** 01 (gateway request path), 09 (authentication), 10 (budgets), 11 (capability derivation), 14 (benchmarks), 18 (regression tests); setup CLI overlaps feature 9 (config-as-code and setup CLI)
- **Base commit:** `2072dbf` (head of `main` at the 2026-12-03 discovery; the original `9f162de` is stale)
- **Scope source:** `SCOPE_v1.md`, additions A1 (protocol compatibility), A2 (prompt-cache passthrough), A3 (OpenTelemetry export)
- **Effort:** re-estimated after the 2026-12-03 discovery (`docs/planning/discovery/FS-001-discovery.md` §E), still an estimate, not a measurement: milestones M0 to M3 about 14 to 22 ideal days; M5 about 3 to 5, best split M5a cache passthrough (~1) and M5b OpenTelemetry (~2 to 4); M4 is counted inside feature 9 (8 days).

## User and task

A developer or small team (D-01) points a coding agent at SabiRoute by setting a base URL and key, then works normally: Claude Code (Anthropic Messages protocol), Codex-style clients (OpenAI Responses protocol), and chat-completions clients such as editors. SabiRoute should apply the same authentication, budgets, capability checks, routing and telemetry whichever protocol the client speaks.

## Problem and verified evidence

**[Verified, repository clone, 2026-11-22]**
- Model traffic enters through `POST /v1/chat/completions` only. No `/v1/messages` or `/v1/responses` route exists, and a search found no `/v1/models` route.
- Clients authenticate with `Authorization: Bearer`, and `src/sabiroute/api/completions.py` rejects credentials supplied in the request body.
- Streaming is implemented (`LiteLLMStream`, stream options handling). Tool and tool-choice usage is detected for capability eligibility (`capabilities.py`, `request_transform/capability.py`).
- A `request_transform/` package exists with `canonical.py`, `pipeline.py`, `guard.py`, `compression.py`. **Read at the 2026-12-03 discovery:** `canonical.py` is a 68-line byte-canonicaliser over the `messages` list only. It models no request fields, and its callers pass `messages` and nothing else, so system prompts, tool definitions, `tool_choice`, `stream` and `max_tokens` have no representation there. The package also ships dark (`OptimizationPolicy.enabled` defaults `False`), making it a no-op on the request path. [Verified by inspection, `docs/planning/discovery/FS-001-discovery.md` §A]
- Request body-size and deadline middleware exist (`api/body_limit.py`, `api/deadline.py`).
- LiteLLM is pinned at 1.110.2 in `uv.lock`.

**[Per the planning files, not re-verified]** OmniRoute documents agent setup for Claude Code, Codex, Cursor, OpenCode, Cline and Copilot. This is the main place it is ahead for the coding-agent audience.

**[Inference]** Without Anthropic-style and Responses-style endpoints, Claude Code and Codex users cannot use SabiRoute directly, so every agent-facing differentiator (including memory) is unreachable for them. This is table stakes to reach parity, not a differentiator on its own.

## Goals and non-goals

**Goals**
1. Anthropic Messages API route that works with Claude Code for text, system prompts, multi-turn, streaming and tool use.
2. OpenAI Responses API route that works with Codex-style clients for text, streaming and function tools.
3. `GET /v1/models` that lists the virtual models a key may use.
4. All new routes feed the existing pipeline. No bypass, no second policy path.
5. Prompt-cache passthrough and optional OpenTelemetry export.
6. A setup CLI that prints (and optionally writes) client configuration.
7. A published compatibility matrix by client and version.

**Non-goals (first release)**
- Claiming compatibility with every client or every protocol feature (batches, files API, computer-use tools, audio, embeddings).
- Image or document content blocks unless the capability layer can verify the selected provider supports them. Unsupported content must be rejected with a protocol-native 400, never silently dropped.
- **Forwarding to LiteLLM's own protocol routes, or calling its SDK in-process.** Three shapes exist and only the first is in scope. (1) Translate to chat completions and call `providers/litellm_client.py` as today: one policy path. (2) Forward to the proxy's `[beta] POST /v1/messages`: the proxy re-routes, retries and falls back on its own, duplicating and possibly overriding SabiRoute's decision. (3) Call `litellm.anthropic.messages.acreate` in-process: this bypasses the proxy's routing, cooldowns and fallbacks entirely, and adds an import-time dependency the request path does not have today. Shapes 2 and 3 are rejected. [Discovery report §D]
- Any novelty claim. This feature is parity work.

## Design

**Edge adapters.** Each protocol gets a request adapter (protocol request to the internal request form), a response adapter (provider result to protocol response) and a stream adapter (provider chunks to protocol events). The internal request form is built as part of M1 rather than assumed to already exist: `src/sabiroute/protocols/internal.py` defines it (system prompt, messages, content blocks, tools, tool choice, stream flag, cache markers), `protocols/anthropic_messages.py` parses into it and `protocols/projection.py` emits an OpenAI chat-completions body that re-enters the existing pipeline. The pipeline in the middle is unchanged: authentication, rate and budget admission, explicit classification, capability eligibility, passive health, deterministic selection, one LiteLLM attempt with bounded fallback, settlement and telemetry.

**Capability derivation.** Tools, tool choice, streaming and any vision or document content are translated into the same capability requirements the chat path already derives, so unsupported combinations are excluded from candidates with an explainable reason.

**Authentication.** Accept the credential styles these clients send (bearer token and an API-key header style) and map both to the same key verification and scoping path. Verify each client's current behavior before certifying it. Keys in the body remain rejected.

**Tool-call fidelity.** Preserve tool call ids, parallel calls, streamed argument fragments and tool results across translation. A tool result or tool call that cannot be represented is an error, not a silent drop.

**Errors.** Map pipeline errors (401, 403, 429 budget or rate, 400 validation, 5xx and upstream failures) into each protocol's native error shape and event, including errors that happen after streaming has started.

**Mid-stream behavior.** Match the existing `/v1/chat/completions` semantics (inspect `completions.py`): no silent provider switch after the first byte unless current policy already does that. Emit a protocol-native terminal error event.

**Prompt-cache passthrough (A2).** Preserve cache-control markers on content blocks when the selected provider supports them; otherwise strip them and record that in the route-decision record. Record cache read and cache creation token counts as separate nullable fields. Keep any SabiRoute-added content (for example memory, per ADR-001) after the cacheable prefix. Do not claim savings until measured. Verify LiteLLM 1.110.2 behavior first.

**OpenTelemetry (A3).** Off by default. One span per pipeline stage with request id, route-decision id, deployment, status and token counts. No prompts, completions, memory text or keys in any attribute.

**Setup CLI (M4).** `sabiroute setup <client>` prints configuration by default (dry run). `--write` writes only to a path the user confirms, makes a backup first, and writes an environment-variable reference, never the key itself. Each template records the client version and date it was last verified against. Starting points to verify against current client docs, not facts: Claude Code reads a base-URL and an auth-token environment variable (the repository's own `claude.yml` already sets `ANTHROPIC_BASE_URL`); Codex uses a custom model-provider entry in its TOML config. Confirm whether the pinned Codex version requires the Responses protocol for custom providers.

## Data model, API and configuration

- **Tables:** none in the first release.
- **Telemetry fields (nullable):** `client_protocol` (`openai_chat`, `anthropic_messages`, `openai_responses`), `cache_read_tokens`, `cache_creation_tokens`, `cache_control_dropped`.
- **Routes:** `POST /v1/messages`, `POST /v1/responses`, `GET /v1/models`. Each behind its own flag, default off until its conformance suite passes. A disabled route returns 404.
- **Configuration keys (proposed):** `protocols.anthropic_messages.enabled`, `protocols.openai_responses.enabled`, `models_endpoint.enabled`, `prompt_cache.passthrough`, `otel.enabled`.

## Security, privacy and license

- Same authentication, scoping, rate limits, budgets, body limits and deadlines on every protocol. Uniform error bodies that leak no internal detail.
- Never log keys or prompt content. Telemetry and spans carry ids and counts only.
- Implement from public protocol documentation. If any OmniRoute code or tests are reused, keep the MIT notice; do not import LiteLLM's `enterprise/` directory. This is engineering guidance, not legal advice.

## Milestones

| ID | Milestone | Ideal days (estimate) | Status | Done when |
|---|---|---|---|---|
| M0 | `GET /v1/models` | 2-3 | Complete (under FS-003) | Lists only the virtual models the key may use; no provider secrets or hidden deployments. **Settled 2026-12-05:** shipped under FS-003 as `api/model_discovery.py` (FS-003 Q4: "`/v1/models` ships here, not in FS-001 M0"); the key allowlist it reads is FS-003's own field. |
| M1 | Anthropic Messages, non-streaming, text and system prompts | 3-5 | Complete | A stub-upstream conformance suite passes; the **policy decision** is identical to the chat path (refuse, no provider attempt, no settlement) while the **error surface is protocol-appropriate** — pinned: 503 `api_error` on Messages, 400 `invalid_request_error` on Responses |
| M2 | Anthropic streaming and tool use | 4-6 | Complete | Event ordering, tool ids and argument fragments correct; mid-stream error event |
| M3 | OpenAI Responses (text, streaming, function tools) | 5-8 | Complete | Conformance suite passes against a stub upstream |
| M4 | Setup CLI | 2-4 (inside feature 9) | Complete | Dry run prints valid config; write mode backs up and never writes secrets. **Narrowed 2026-12-05 (owner D5):** `docs/planning/FS-005_setup_cli.md` covers only this milestone; the rest of feature 9 stays unaccepted. Implemented in `setup_cli.py`; templates are unverified against real client binaries. |
| M5 | Prompt-cache passthrough and OpenTelemetry export | 3-5 | Complete | Cache fields populated; no sensitive attribute in any span |
| M5a | Prompt-cache passthrough | ~1 | Complete | A surviving marker reaches the provider on the same bytes; a moved marker is dropped and counted in `X-Sabiroute-Cache-Markers` |
| M5b | OpenTelemetry export | 2-4 | Complete | Off by default; no prompt content in any span |

**Evidence for the completed rows (verified by runtime, 2026-12-04):**

| Milestone | Where | Tests | Commit |
|---|---|---|---|
| M1 | `protocols/anthropic_messages.py`, `protocols/projection.py`, `protocols/messages.py` | `tests/test_fs001_messages_route.py` | `7065805`, `4635220`, `7a0063f` (corrected in phase 26; the earlier branch citation did not describe this line) |
| M2 | `protocols/streaming.py` (Anthropic event re-framing) | `tests/test_fs001_messages_route.py` (streaming section) | `69c9d8b` (tools), `3446084` (streaming) |
| M3 | `protocols/openai_responses.py`, `protocols/responses.py`, `protocols/responses_streaming.py` | `tests/test_fs001_responses_route.py` (28 tests) | `06fbba8` (text), `623f7af` (tools + streaming) |
| M5a | `protocols/projection.py` (`_carry_markers`), `protocols/messages.py`, `protocols/responses.py` (`X-Sabiroute-Cache-Markers`) | `tests/test_fs001_cache_passthrough.py` (13 tests) | PR #59 (merged) |
| M5b | `monitoring/otel.py`, `gateway.py` (`GatewayState.otel`), `api/completions.py` (terminal point) | `tests/test_fs001_otel_export.py` (16 tests) | M5b branch |

**Two caveats on M5a/M5b, stated rather than implied:** neither has been run
against a real provider or a real OTLP collector. M5a's surviving marker is
proven against a recording stub, and M5b's spans are proven against an
in-memory span exporter; the collector endpoint (`OTEL_EXPORTER_OTLP_ENDPOINT`)
is read by the OTel SDK and is not exercised here.

Full suite at `623f7af`: 1760 passed, 15 skipped (all environment-gated on
`SABIROUTE_TEST_REDIS_URL` / `SABIROUTE_TEST_PG_URL`); `ruff check src tests scripts config`
and `mypy src` (76 files) clean. Both routes are flag-gated and remain off by default, so
this is implemented-and-tested, not live-verified against a real client: the client
contract tests in "Acceptance tests" below have not been run.

## Acceptance tests

- **Translation unit tests:** system prompt, multi-turn, tool use and tool results, parallel tool calls, unsupported content rejected.
- **Streaming tests:** event order and termination, large streams, client disconnect, upstream failure before and after the first byte.
- **Policy parity:** the same invalid key, exhausted budget, rate limit and capability mismatch produce equivalent decisions on every protocol.
- **Regression:** golden tests prove `/v1/chat/completions` behavior is unchanged.
- **Security:** keys in the body rejected, both credential styles scoped correctly, no secrets in logs or spans.
- **Client contract tests (opt-in marker):** run real client binaries against a stub upstream. Report results as tested or untested by client name and version.

## Benchmarks (published with fixtures)

Translation overhead p50 and p95 against the chat path; time to first token overhead for streaming; prompt-cache read ratio on a fixed synthetic workload using a real provider only under the owner's spend cap (D-06); compatibility matrix by client and version.

## Failure modes and rollback

If a route misbehaves, disable its flag. No schema changes mean rollback needs no migration. The chat path never depends on the new adapters.

## Dependencies and sequencing

Requires the Phase 01 path, Phase 09 keys, Phase 10 budgets and Phase 11 capability logic. First inspect LiteLLM 1.110.2 to see which protocol routes it already implements, and whether SabiRoute should wrap them behind its own pipeline instead of reimplementing translation. This feature belongs to the compatibility kit, before Slice B memory.

## Open questions (owner, safe default)

| ID | Question | Safe default |
|---|---|---|
| Q1 | Which clients to certify first | Claude Code, then Codex |
| Q2 | Are tool calls included in the first Anthropic milestone | No: M1 text only, tools in M2 |
| Q3 | Does the pinned Codex version require the Responses protocol for custom providers | **Settled 2026-12-04: yes.** Codex's `WireApi` enum has one variant, `Responses`; `wire_api = "chat"` has been a hard parse error since early February 2026 (codex discussion #7782). `/v1/responses` is therefore mandatory for Codex, not optional, which is why M3 is planned alongside M1/M2 rather than deferred. |
| Q4 | Image or document blocks | Reject with a protocol-native 400 until capability evidence exists |

## Approval

Approved by: SabiRoute owner  Date: 2026-12-02  Conditions: re-estimate after discovery
