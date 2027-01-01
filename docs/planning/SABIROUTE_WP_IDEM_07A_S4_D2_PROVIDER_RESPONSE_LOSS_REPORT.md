# WP-IDEM-07A-S4-D2 — Provider Response-Loss Report

## 1. Executive verdict

**PARTIAL**

S4-D2 established controlled mock evidence that ambiguous provider outcomes cannot become ordinary retry permission. It did not prove real provider acceptance or real external response-loss behavior.

Verified:

- Provider accepted + response lost -> `ProviderOutcomeUnknown`.
- Timeout/reset/status-bearing 400/500 -> `ProviderOutcomeUnknown`.
- Complete exception/false -> `ProviderOutcomeUnknown`.
- Failure before invocation -> zero provider calls.
- Stale final authorization -> zero provider calls.
- Process exit after provider mock acceptance -> restart claim `in_progress`.
- PG terminal states typed: confirmed failure/cancelled/expired.
- Full with PG: 5580 passed, 11 skipped, 2 warnings.
- Full without PG: 5564 passed, 27 skipped, 2 warnings.

Not verified:

- Real provider accepted request then response loss.
- Real provider timeout/reset behavior.
- Real external exactly-once execution.
- Real provider acceptance evidence.
- Immutable evidence storage or owner reconciliation.

## 2. Final invocation boundary

`_replay_entry()` is the canonical provider boundary:

1. exact SQLite row reread;
2. body hash/fingerprint verification;
3. PG exact queue claim;
4. exact PG final invocation authorization;
5. exact SQLite row reread/comparison;
6. LiteLLM engine construction;
7. provider invocation.

Arbitrary executors cannot bypass canonical `_replay_entry()` through QueueStore.

## 3. Fault-injection scenarios

| Scenario | Mock evidence | PG/queue result | Remaining uncertainty |
|---|---|---|---|
| Failure before invocation | provider calls zero | final authorization false -> replay false | None for controlled mock |
| Accepted then response lost | invoked 1, accepted 1, delivered 0 | mark_unknown; POU | Real provider acceptance unproved |
| Timeout during invocation | invoked/accepted 1 | mark_unknown; POU | Real timeout semantics unproved |
| Connection reset after acceptance | invoked/accepted 1 | mark_unknown; POU | Real reset timing unproved |
| Status 400/500 | invoked/accepted 1 | mark_unknown; POU | Provider contract no-execution proof absent |
| Complete exception | provider response success | POU; no ordinary false | Actual PG outage probe exists separately |
| Complete false | provider response success | POU | PG rowcount false behavior separately tested |
| Process exit after acceptance | marker accepted true, response false | restart claim in_progress | Real provider acceptance unproved |
| Stale final authorization | provider calls zero | replay false | Current generation fencing source tested |

## 4. Status-bearing error classification

Queue replay now treats every status-bearing `EngineError` as ambiguous:

- status 400 -> `ProviderOutcomeUnknown`;
- status 500 -> `ProviderOutcomeUnknown`;
- status 401/403 -> `ProviderOutcomeUnknown`.

No replay-specific confirmed-failure transition is created from an HTTP status alone.

This is conservative and preserves no-automatic-replay safety. It can reduce retryability for provider auth/config failures.

## 5. Terminal claim classification

`claim_queue_authority()` now returns typed outcomes:

- CONFIRMED_FAILURE -> `confirmed_failure`
- CANCELLED -> `cancelled`
- EXPIRED -> `expired`
- COMPLETED -> `already_completed`
- UNKNOWN/RECONCILIATION_REQUIRED -> `unresolved`
- INVOCATION/PROVIDER_ACCEPTED/IN_PROGRESS -> `in_progress`

## 6. Admin provenance mutation gap

A synthetic ordinary row mutated to:

- execution_scope admin_unkeyed
- admission_origin admin_job_v1
- authority fields removed

reached the provider mock and invoked it.

Current admin jobs have no independent PG authority. A direct SQLite writer can therefore manufacture a valid-looking admin scope/origin pair and remove ordinary authority fields.

This remains an open S4-D3/S4-D4 evidence-storage/owner-decision boundary. It is not claimed fixed.

## 7. Real-provider limitations

Controlled mocks prove:

- invocation count;
- accepted flag;
- response dropped;
- exception classification;
- queue/PG state transitions.

Mocks do not prove:

- real provider accepted request;
- real provider response loss;
- real provider-side exactly-once behavior;
- real provider contract for 4xx/5xx.

## 8. Validation

- S4-D2 fault-injection suite: 8 passed.
- S4-D2 PG/process suite: 16 passed.
- Broader replay/idempotency: 176 passed.
- Full with PG: 5580 passed, 11 skipped, 2 warnings.
- Full without PG: 5564 passed, 27 skipped, 2 warnings.
- Ruff: passed.
- mypy: passed.
- `uv lock --check`: passed.
- `git diff --check`: passed.

## 9. Remaining owner decisions

- Immutable evidence storage/key custody.
- Owner reconciliation record tied to exact queue ID.
- Retention/disposal policy.
- Real provider response-loss evidence.
- Admin provenance authority for keyless admin jobs.

No exactly-once external provider guarantee is claimed.
