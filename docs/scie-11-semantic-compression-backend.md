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
the input unchanged.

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
measured wall-time × rate, via an injected `infra_cost` hook). Any unknown
component makes the net saving `None` (`net_unknown=True`), never zero.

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

## Non-goals

No semantic compression is applied on the production request path in this
phase; no live model is fetched or called; no new runtime dependencies; no
tenant/quota/org concepts (gate 6); no changes to the savings-ledger schema.
