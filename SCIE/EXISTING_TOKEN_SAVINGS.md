# Existing token-saving mechanisms — verified state

**Verified:** 2026-12-17 against `main` @ `5a1784c` by direct source inspection.
**Rule:** every row below was checked in the code, not taken from a document.

This file exists because the four mechanisms below are routinely described as
"implemented" in planning documents. Two of those descriptions are wrong. The
table states what the code actually does.

## The four mechanisms

| Mechanism | Claimed state | **Actual state** | Evidence |
|---|---|---|---|
| Request-transform compression (`request_transform/`) | Built, ships dark | **TRUE** — 13 modules, 1,017 lines, `OptimizationPolicy.enabled = False` by default, `compress()` returns the input untouched when `max_ratio is None` | `src/sabiroute/request_transform/`; `config/validation.py:216` |
| Prompt-cache passthrough (Phase 28) | Implemented | **TRUE, but passthrough only** — `cache_control` is carried across protocols and never rewritten. There is no alignment, no breakpoint placement, no drift detection | `protocols/anthropic_messages.py`, `protocols/translator.py`, `protocols/projection.py`, `protocols/internal.py` |
| Idempotency-Key dedupe (`idempotency.py`) | Implemented | **FALSE** — there is no `idempotency.py`. `Idempotency-Key` exists only in the **queue** subsystem (`queue/enqueue.py`, `queue/store.py`) for queue replay, and in `api/jobs_admin.py` for job submission. There is **no request-level dedupe on the completions path** | `find src -iname '*idempot*'` → no results; `grep -rn 'Idempotency-Key' src/sabiroute/api/` → no results |
| SabiChat 20-message history cap | Implemented | **TRUE** — a fixed window, not compaction. No summarisation, no aging policy beyond the 30-day session purge | `api/chat.py:77` `HISTORY_WINDOW = 20`; used at `api/chat.py:734` |

## What is actually built vs what the spec describes

The SCIE spec §6 defines **ten** compression strategies. **None of them are
built.** The one compression mechanism that exists — R6.4 whole-message
removal — is not one of the ten; it is a separate, earlier mechanism.

| Spec section | Strategy | Built? |
|---|---|---|
| §6.1 | Deterministic structured JSON compaction | **No** |
| §6.2 | Log and stack-trace compaction | **No** |
| §6.3 | Terminal and developer-command output | **No** |
| §6.4 | Diff compaction | **No** |
| §6.5 | Compress-Cache-Retrieve (CCR) | **No** |
| §6.6 | MCP schema and response optimization | **No** — `mcp/server.py` is a capability surface, not an optimizer |
| §6.7 | Query-aware extraction | **No** |
| §6.8 | AST and repository context | **No** |
| §6.9 | Conversation history and session compaction | **No** — the 20-message window is a cap, not compaction |
| §6.10 | Semantic compression (LLMLingua-2) | **No** |
| — | R6.4 whole-message removal (not in §6) | **Yes** — 70 tests, ships dark |

## The one misleading sentence

The 2026-12-16 merged spec said:

> "the compression engine is already built and safely dark. The gap is not
> compression — it is **measurement** and **cache discipline**."

That is **half true and half misleading**. What is built is *one* mechanism
(whole-message removal). The ten strategies in §6 are unbuilt. The sentence
reads as though the compression work is done; it is not. The accurate
statement is:

> One compression mechanism (R6.4 whole-message removal) is built and ships
> dark. The ten strategies in §6 are unbuilt. Measurement and cache discipline
> are also missing, and they come first because they are what make any
> compression provable.

## What this means for Operation PRAXIS

- **Nothing in §6 needs to be "rebuilt"** — it was never built.
- **R6.4 must not be counted as delivered compression** in any progress report.
- **SCIE-02 (TE-1) and SCIE-03 (TE-2) come first** because without cache
  accounting and alignment there is no way to prove any later saving.
- **The Idempotency-Key claim must be struck** from any document that repeats
  it, or the mechanism must actually be built. It is currently a false claim.
