# P-2: Semantic caching for agent traffic

- **Status:** Accepted (2026-12-11, owner) — see `docs/planning/APPROVALS.md`
- **Date:** 2026-12-11
- **Phase:** 51 (parking lot P-2; catalog score 50)
- **Depends on:** phase 07 (observability), phase 10 (budgets), FS-001 (canonical request)
- **Why:** agent traffic repeats near-identical prompts. A cache can cut cost and latency, but a wrong hit is a correctness failure. Build exact-match first, semantic second, both off by default.
- **Non-goals:** no cross-tenant cache; no cache of tool-call results; no cache when `temperature > 0`; no cache without an explicit flag; no opaque cache (must be inspectable and clearable).

## 1. Cache key

Content-addressed over the canonical request: model, system prompt, messages, tools, `temperature`, `top_p`, `max_tokens`, and the tenant scope. Any field that changes the answer is in the key.

## 2. Two layers

| Layer | Match | Default | Risk |
|---|---|---|---|
| Exact | sha256 of the canonical request | off | low |
| Semantic | embedding similarity above a threshold | off | high |

The semantic layer is a separate flag and never enabled by the exact layer.

## 3. Storage

- Bounded, keyed, inspectable: TTL, max entries, per-tenant scope.
- `GET /admin/cache` lists entries (key digest, hits, age); `DELETE /admin/cache` clears.
- No prompt or completion text in the index; the stored response is the only payload.

## 4. Acceptance

- Exact hit returns the stored response with `cache: hit` and the original request id.
- Semantic layer off by default; a hit above threshold is labelled `cache: semantic` with the similarity score.
- No cross-tenant hit; a test proves it.
- `temperature > 0` and tool-bearing requests are never cached.
- Cache is inspectable and clearable.

## 5. Owner decisions

- [ ] D-P2-A: exact-match first; semantic layer second and separate.
- [ ] D-P2-B: both layers off by default.
- [ ] D-P2-C: never cache `temperature > 0` or tool-bearing requests.
- [ ] D-P2-D: per-tenant scope; no cross-tenant hit.

## 6. Build slices

1. Exact-match cache, key, storage, admin surface.
2. Semantic layer behind its own flag.
3. Metrics: hit rate, saved tokens, saved cost.
