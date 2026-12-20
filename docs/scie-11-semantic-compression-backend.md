# SCIE-11 semantic compression backend (phase 74, Wave E)

Optional, disabled by default (`ContextIntelligenceSettings.semantic_backend.enabled=False`,
`backend="none"`). Package: `src/sabiroute/context_intelligence/semantic/`.

## What it does

A semantic backend compresses eligible plain text (LLMLingua-2 is the only
adapter, `LLMLingua2Adapter`, optional and lazily imported — the default
install, CI and tests never import `llmlingua`/`torch`; missing package means
`backend_unavailable` and the original is returned). Accepted output is
applied only through SCIE-05 `run_with_recovery` with the complete original as
the recovery object (`recovery_ref` mandatory). Every other outcome returns
the input unchanged. Protected-content detection is fail-closed: text with any
protected signal, and text that is not positively plain prose, is protected
and never sent to the backend.

## Gates, in order (`semantic/service.py`)

1. disabled → input byte-identical (`disabled`), no backend call, no ledger entry;
2. backend not configured / unavailable (`available()` false, `BackendUnavailable`) → original;
3. workload allowlist (`allowed_workloads`, default empty) → `workload_not_allowed`;
4. evaluated content types allowlist (`evaluated_content_types`, default empty) → `unevaluated_content_type`;
5. protected content classes (§6.10) → `protected_content`;
6. budgets: `max_input_tokens`, `max_output_tokens`, `timeout_ms` (measured and
   backend-reported wall time), `max_calls_per_request` → `budget_exceeded`;
7. backend call; any exception → `backend_failed`;
8. deterministic quality gate (`semantic/quality.py`) → `quality_gate_failed`;
9. recovery store required → `recovery_unavailable`;
10. applied; audit metadata + `compression`-bucket ledger entry recorded.

## Protected content classes (spec §6.10, fail-closed)

`source_code_or_patch`, `machine_contract`, `tool_schema`, `secrets_credentials`,
`instructions`, `legal_policy_text`, `safety_critical_instructions`,
`unevaluated_content_type`. Detection is deterministic regex/JSON heuristics in
`semantic/protected.py`; any detected class blocks the call, and content types
not on `evaluated_content_types` are protected by default. Negative tests cover
each of the eight classes.

## Quality gate (deterministic)

`check_quality(source, output, min_quality_score, min_token_reduction, max_output_tokens)`:

- empty output → `empty_output`;
- protected terms (identifiers, camelCase/snake_case, paths, quoted literals,
  numbers, `*Error`/`*Exception` names) must survive verbatim → `protected_term_lost`;
- output tokens > `max_output_tokens` → `max_output_tokens_exceeded`;
- quality score (output/source token ratio, 1.0 = all kept) ≥ `min_quality_score` → `low_quality_score`;
- token reduction (1 − ratio) ≥ `min_token_reduction` and > 0 → `low_token_reduction` / `no_reduction`.

## Net savings (gate 7, spec §12.4)

`semantic/cost.py`: net = gross value of text tokens saved (request model's
input price from the existing `PriceTable`) − model inference cost (provider
reported cost when present, else estimated from usage tokens × the semantic
model's prices) − infrastructure overhead (per call + per output token or
measured wall-time × rate, from `infrastructure_cost` settings or an injected
`infra_cost` hook; missing currency normalises to USD). Missing provider token
counts make model cost unknown (never zero). Gross and model cost must share one known currency from
the `PriceTable` entries; a missing or mixed currency makes the net saving
unknown. Any unknown component makes the net saving `None` (`net_unknown=True`),
never zero; malformed provider-reported costs are unknown, never an exception.

## Savings ledger (gate 9)

Semantic entries record one bucket only: the existing `compression` bucket,
with `provenance` (`estimate` or `provider_reported`) and estimate and
provider-reported values kept separate. Buckets are never summed into one
figure.

## Settings (`SemanticBackendSettings`, on `ContextIntelligenceSettings.semantic_backend`)

`enabled=False`, `backend="none"`, `model="llmlingua-2"`, `revision`, `tokenizer`,
`inference="local"|"remote"`, `model_path`, `device`, `endpoint`, `auth_env`
(env var name only; token never logged), `timeout_ms=3000`, `rate=0.5`,
`max_input_tokens=4000`, `max_output_tokens=4000`, `max_calls_per_request=1`,
`allowed_workloads=∅`, `evaluated_content_types=∅`, `min_quality_score=0.35`,
`min_token_reduction=0.2`, `ttl_seconds`.

## Admin route

`GET /internal/context/semantic/status` (`require_admin_key`): read-only
status/budgets/allowlists; never loads a model, imports optional packages or
calls a provider (`provider_calls: false`).

## Optional dependency licence status and enablement

The optional extra is not a declared dependency of this project (zero new
runtime dependencies; `pyproject.toml` and `uv.lock` are unchanged): no
package is vendored, bundled or redistributed. To run the local adapter the
operator installs, outside this project's dependency set, the `llmlingua`
package (MIT licence; its `llmlingua-2` model card is MIT-licensed) and its
`torch` runtime (BSD-3-Clause). Licence review status: informational only —
no licence obligations attach to the repository because nothing is shipped;
review is required before any release that bundles the package or model.

Enablement steps:

1. Local inference: install `llmlingua` (+ `torch`) in the deployment
   environment, place the LLMLingua-2 checkpoint on a local path, then set
   `context_intelligence.semantic_backend`: `enabled: true`, `backend:
   llmlingua2`, `inference: local`, `model_path: /path/to/llmlingua-2`,
   `model: llmlingua-2`, `revision: <pin>`, `tokenizer: <pin>`,
   `allowed_workloads: [conversation-compaction, span-retrieval]`,
   `evaluated_content_types: [text/plain, text/x-sabiroute-conversation-summary,
   text/x-sabiroute-retrieval-evidence]`.
2. Remote inference: set `inference: remote`, `endpoint: https://...`,
   `timeout_ms`, `model_path: null`, and put the bearer token in the
   environment variable named by `auth_env` (the variable name is config;
   the token is read at call time and never logged). The endpoint must be
   an explicitly approved service; no default endpoint exists.
3. Cost model: set `price_table` (model -> `input_per_million`,
   `output_per_million`, `currency`, same shape as
   `savings_ledger.PriceTable.from_mapping`) and `infrastructure_cost`
   (`per_call_micro`, `per_output_token_micro`, `per_second_micro`,
   `currency`). Without them net savings stay unknown (`None`).
4. Confirm `GET /internal/context/semantic/status` reports `available: true`
   and the configured allowlists before enabling the hooks.

## Optional hooks (deterministic defaults)

- `ConversationContextManager(..., semantic=service)`: after deterministic
  summary compaction builds the labelled summary, the summary text is passed
  to `SemanticCompressionService.compress(workload="conversation-compaction",
  content_type="text/x-sabiroute-conversation-summary")`. The hook content
  types (`text/x-sabiroute-conversation-summary` and
  `text/x-sabiroute-retrieval-evidence`) are evaluated content types that must
  be listed in `evaluated_content_types`; protected-class detection still runs
  on them, and the prose-only fallback applies to `text/plain` only. When `semantic` is `None` (default) or the
  outcome is not applied, the summary is byte-identical to the deterministic
  one. An applied result records a `compression` saving in the manager's
  ledger/savings sink and keeps the conversation `recovery_ref` separate from
  the semantic `recovery_ref` (`audit["semantic_recovery_ref"]`).
- `QueryRetrievalService(..., semantic=service, savings_sink=..., provider=...,
  model=...)`: applied retrieval content is passed to
  `compress(workload="span-retrieval",
  content_type="text/x-sabiroute-retrieval-evidence")` with the request's
  `provider`/`model`; when the request model is unknown the target price is
  unknown and the net saving is `None`. A semantic loss on the lossless
  retrieval branch is reported as `applied_extracted` with the semantic
  `recovery_ref` on the outcome. Absent service or non-applied outcome leaves
  the rendered content unchanged; an applied result records one
  `compression` bucket ledger entry.
- Both hooks use the same entry schema as the conversation ledger
  (`bucket`, `request_id`, `provider`, `model`, `tokens_before`,
  `tokens_after`, `tokens_saved`, `recovery_ref`), so an existing savings
  sink receives semantic savings in the existing `compression` bucket; the
  derived `/admin/usage/savings` report reads those bucket records through
  `monitoring/savings_ledger.py` and never adds buckets together.

## Non-goals

No semantic compression is applied on the production request path in this
phase; no live model is fetched or called; no new runtime dependencies; no
tenant/quota/org concepts (gate 6); no changes to the savings-ledger schema.
