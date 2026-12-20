# SCIE-10 — Conversation context management (phase 73, Wave D)

Spec: §9 SCIE-10, §6.9. Plan: `SCIE/plans/WAVE_D_BUILD_PLAN.md` §2 Phase 73.
Package: `src/sabiroute/context_intelligence/conversation/`. Tests:
`tests/test_scie_10_conversation_management.py` (29 tests).

## What it does

Manages a multi-turn conversation so it fits a token budget without losing
instructions or facts, and keeps the complete original retrievable.

| Module | Role |
| --- | --- |
| `dedup.py` | Exact duplicate-turn detection after the cache prefix (`compression.deduplicator._canonical` identity). The later copy is replaced by `[DUPLICATE of turn tN — identical content elided; lossless reference]` only when that stub is smaller; lossless because the content is still present at the retained turn. Duplicates whose retained turn is inside the protected prefix are left untouched. |
| `preservation.py` | Protected turns (`system`/`developer`, any `cache_control`, at or before the last `cache_control`) are never rewritten. `extract_preserved_facts` quotes the full matching line verbatim — never truncated and never split at abbreviations such as "e.g.", so a path, identifier, error or a task continuation at the end of a long line survives — matching unresolved tasks (`TODO`, `unresolved`, `pending decision`, …), decisions, constraints (`must`, `never`, `only use`, `no new dependenc*`, …), errors (`*Error`, `*Exception`, `Traceback`), file paths and code identifiers. |
| `budget.py` | `model_context_window(provider, model, overrides)` (anthropic 200k, openai 128k, google 1M, bedrock/vertex 200k; overrides keyed `provider/model`, `model` or `provider`), `effective_budget` = min(request, window − reserve), `plan_compaction` gives the initial oldest-first eligible turn plan (after the prefix, not protected, outside the `keep_recent_turns` tail); the service then re-measures the candidate output including the summary's own tokens and keeps extending the plan until the delivered conversation fits the effective budget or no eligible turn remains. If it still does not fit, the outcome is applied with the loss bounded as far as policy allows and `audit.over_budget=True`, `audit.over_budget_tokens` state the remainder explicitly. `over_budget` / `over_budget_tokens` are always derived from the conversation actually returned: nothing eligible to compact and still over budget yields `applied=False`, `reason="over_budget_no_eligible_turns"`; when compaction is refused (no store, below minimum savings, expanded output) the returned conversation is audited as over budget (or not) and the would-be output is reported separately as `preview_over_budget` / `preview_over_budget_tokens`. |
| `summary.py` | Deterministic extractive summary message: `[SESSION SUMMARY — generated, not a substitute for the original messages`, `provenance=deterministic-extractive; recovery_ref=…`, one line per compacted turn `- [tN role=…] …`, then `PRESERVED [kind] (tN): <verbatim fact>`. Clearly distinguishable from source turns. When the recovery reference is added, the generated summary is replaced at its known compacted output slot (the first planned turn's index) — never by text matching, so a protected or source turn that merely starts with the label is kept intact. |
| `service.py` | `ConversationContextManager.manage(...)` → `ConversationOutcome`; `original(recovery_ref, tenant)`; `savings_by_bucket()`; bounded `audit_log`; `status()`. |
| `api.py` | Admin routes `/internal/context/conversation`: `GET /status`, `POST /manage`, `POST /original` behind `require_admin_key`. A process-level manager is cached on app state and resolved from the gateway's `context_intelligence.conversation_context` settings, `BudgetsConfig` (propagated to the optimizer's time/byte limits) and the shared recovery store via `recovery.api._resolve_store` (honours `recovery.enabled` and backend dispatch), so applied summaries are recoverable through the same store as the other routes. |

## Acceptance behaviour

1. **System/developer instructions never summarised away.** Protected roles are excluded
   from the compaction plan and stay byte-identical in the output (`protected_turn_ids`).
2. **Unresolved tasks, decisions and constraints preserved.** Every matching line from a
   compacted turn is quoted verbatim under `PRESERVED [kind] (tN): …` in the summary and
   listed in `audit.preserved_facts`.
3. **Code identifiers, paths and errors preserved.** Same verbatim rules
   (`identifier`, `path`, `error` kinds).
4. **Model- and provider-specific budgeting applied.** The effective budget is the smaller of
   the request budget and the model's context window minus the reserve; `audit.context_window`
   and `audit.budget_tokens` record it; overrides are configurable.
5. **Policy-configurable, user-visible behaviour.** `ConversationContextSettings`
   (`enabled=False`, `keep_recent_turns=4`, `summary_max_chars=160`, `reserve_tokens=0`,
   `context_window_overrides={}`, `model_assisted_summary=False`, `ttl_seconds=None`) plus
   `BudgetsConfig.minimum_expected_token_savings` (compaction below it is skipped as
   `below_minimum_savings`). Every outcome carries `audit` with what was compacted
   (`compacted_turn_ids`), what was preserved, `tokens_before`/`tokens_after`/`tokens_saved`,
   `recovery_ref`, `summary_provenance`, `over_budget`/`over_budget_tokens`, and placement of
   the summary (`summary_turn_id`). `tokens_after`/`tokens_saved` always describe what is
   actually returned; when compaction is refused (no store, below minimum savings, expanded
   output) the preview estimate is reported separately as `preview_tokens_after` /
   `would_save_tokens` and `evidence_preview` holds the would-be conversation.
6. **Summary format and provenance.** Summaries are labelled generated content, never
   presented as a source turn; `model_assisted_summary=True` is an explicit opt-in that is
   never used on the hot path — the summary stays deterministic, `model_assisted_used=False`,
   `provider_calls=False`, provenance `deterministic-extractive`.
7. **Original-turn retrieval per retention.** The complete original conversation is stored
   through SCIE-05 `run_with_recovery` (optimizer `conversation_context`,
   `reversible_lossy`, `ttl_seconds` honoured); `original(recovery_ref, tenant)` and
   `POST /original` return the exact original turns; tenant mismatch and missing objects
   raise / return 404.
8. **Every lossy operation has a recovery object.** A summary is applied only when
   `run_with_recovery` stored the original and returned a `recovery_ref`; the summary text
   then embeds that reference. Duplicate elision is lossless and carries none. Lossless refs
   `applied_dedup_lossless` / `within_budget` apply without recovery.
9. **Cache-breakpoint safety.** Turns at or before the last `cache_control` breakpoint are
   in the protected set: never stubbed and never compacted.
10. **Compaction audit metadata and savings.** Each applied compaction/summary records one
    ledger entry per bucket in `manager.ledger` (and an optional `savings_sink`):
    `{"bucket": "dedup"|"compression", "request_id", "provider", "model", "tokens_before",
    "tokens_after", "tokens_saved", "recovery_ref"}`; `savings_by_bucket()` sums them.
11. **Disabled config byte-identical.** `enabled=False` returns the supplied messages
    unchanged (`json.dumps(..., sort_keys=True)` identical), `applied=False`,
    `reason="disabled"`, `recovery_ref=None`. Mode stays `OBSERVE`.
12. **No provider calls / no network.** No route or manager path opens a connection
    (tested with socket monkeypatching).

## Evidence for this phase

* `uv run --offline pytest -q tests/test_scie_10_conversation_management.py` → 29 passed.
* `uv run --offline ruff check src tests` → All checks passed.
* `uv run --offline mypy src` → clean (344 source files).
* `pyproject.toml` / `uv.lock` unchanged (stdlib only; reuses SCIE-04 dedup canonical identity,
  SCIE-05 recovery, SCIE-03 cache prefix helper, BudgetsConfig).
