# D8 — QA/QC and Independent Review Framework

**Date:** 2026-12-06 · **Status:** Active — this framework governs work today, even while D6 remains provisional.
**Predecessors:** CLAUDE.md §2 (evidence standard), §3 (report), §4 (error triage), §9A (Git), ADR-002, D6 §4.

---

## 1. The principle

**No agent approves its own work.** The producer and the verifier are different seats. A passing test is
produced by the Build Agent; an independent verdict about what that test proves is produced by the Reviewer.
Those are not the same act, and collapsing them is the single most likely failure mode in an agent organisation.

Three states that must never be conflated:

| State | Who establishes it | What it means |
|---|---|---|
| Produced | Build Agent | Artefact exists |
| Tested | Build Agent (with test runner) | Automated tests pass |
| Verified | Independent Reviewer | Claim checked against evidence by someone/something that did not produce it |

"Done" in your protocol requires implementation + tests + runtime evidence + documentation. A green test suite
is *tested*, not *verified*.

---

## 2. The four gates

Every meaningful action passes through these in order. Skipping a gate is a finding, not an efficiency.

| Gate | Owner | Question | Passing evidence |
|---|---|---|---|
| G1 Scope | Founder / accepted spec | "Is this work authorised?" | Accepted FS/ADR, or direct owner instruction |
| G2 Produce | Build Agent | "Does it work?" | Test output, command output, diff |
| G3 Verify | Independent Reviewer | "Does the claim match the evidence?" | Written verdict with evidence labels |
| G4 Authorise | Founder | "Is it allowed to land publicly?" | Owner decision for commit, push, claim |

For this session: G1 is your instruction, G2 is my tool work, G3 is structurally weak because I also produce —
which is why I have repeatedly labelled my own results and handed you the commands to reproduce them. **You are
the independent verifier until D6 completes.** That is not a workaround; it is the correct arrangement at one human.

---

## 3. Review matrix — who checks what

| Domain | Producer | Reviewer | Check |
|---|---|---|---|
| Code / tests | Build Agent | Independent Reviewer | Diff, test output, no protected-path changes, boundary tests green |
| Architecture | Strategy Advisor | Independent Reviewer + Founder | ADR decisions vs implementation; §1 boundary intact |
| Evidence claims | Any agent | Independent Reviewer | Every claim labelled; no upgrade without new evidence |
| Business strategy | Strategy Advisor | Founder | Assumptions named; falsifiers stated; no invented numbers |
| Commercial / pricing | Strategy Advisor | Founder | No revenue or margin claim without data |
| Marketing / SEO | Future specialist | Independent Reviewer | Dated sources; no vendor marketing stated as fact |
| Documentation | Build Agent | Independent Reviewer | Docs match actual runtime; no invented commands or routes |
| Git operations | Build Agent | Founder | Branch verified, explicit staging, diff inspected, no push without approval |

---

## 4. Evidence rules that the Reviewer enforces

1. **Label every conclusion** using CLAUDE.md §2: VERIFIED BY INSPECTION / VERIFIED BY RUNTIME /
   STATIC-ANALYSIS FINDING / INFERRED / UNVERIFIED.
2. **Never upgrade a label without new evidence.** "File created" is not "feature works".
3. **Configured ≠ installed ≠ reachable ≠ authenticated ≠ working ≠ tested ≠ production-ready.** State which one.
4. **Empty means empty.** Zero-byte placeholders stay empty; do not narrate them as implemented.
5. **Absence must be proven before being claimed.** `find_spec` assertions, not "I didn't see a file".
6. **No claim lifted from a tool result without a date and a source type.** Secondary press is not official docs.
7. **Failure must be classified** (CLAUDE.md §7): model unavailable vs route unavailable vs provider vs auth vs
   rate limit vs timeout vs network vs config vs LiteLLM vs SabiRoute. "Unknown error" is not terminal state.

---

## 5. Error triage protocol (before any edit)

From CLAUDE.md §4, enforced literally:

1. Error — exact message.
2. Likely cause — hypothesis, labelled.
3. Evidence — what was read or run.
4. Scope — which files/services affected.
5. Safest fix — smallest corrective action.

Then edit. No random patching, no unrelated changes to conceal the error. This was applied during the load-test
debugging: the 401 was traced to a key-format mismatch, the 404 to an invented health route, the admin 401 to a
duplicated `.env` value, and the double-length key to a shell concatenation. Each was diagnosed before editing.

---

## 6. Verification procedures in force today

| Procedure | Command / action | Status |
|---|---|---|
| Full test suite | `uv run pytest -q` | 663 pass, 9 skipped (env-gated) — recorded in CLAUDE.md |
| Lint / types | `uv run ruff check src tests scripts config`; `uv run mypy src` | Clean — recorded |
| Boundary guard | `uv run pytest tests/test_engine_boundary_imports.py -q` | **3 passed, verified by you 2026-12-05** |
| Diff check | `git diff --check` | Clean at baseline |
| Mock provider E2E | Local stdlib harness, streaming + buffered | VERIFIED BY RUNTIME in this session |
| Load test | `scripts/loadtest_stream.py` per D04c | **Not yet run — do not claim triggers measured** |
| Hosted CI | `.github/workflows/ci.yml` | Defined and locally executed; hosted run unverified |

---

## 7. Reviewer output contract

A review is not a vibe. It produces one of four verdicts:

| Verdict | Meaning |
|---|---|
| **ACCEPT** | Claim and evidence agree; no unresolved findings |
| **ACCEPT WITH CONDITIONS** | Land, with a named follow-up and owner |
| **REJECT** | Claim unsupported or defect found; specific remedy required |
| **CANNOT VERIFY** | Insufficient access, data, or runtime; says exactly what is missing |

It names the files/commands inspected, the evidence labels used, and the unresolved risks. It never says "Done".

---

## 8. Independent-review safeguards

| Risk | Safeguard |
|---|---|
| Producer overstates results | Reviewer re-runs or reads raw output, not producer's summary |
| Reviewer becomes a rubber stamp | Founder receives CANNOT VERIFY verdicts without penalty |
| Self-created scope | G1 checks acceptance before work begins |
| Hidden protected-path changes | Explicit staged diff review; §9A path list |
| Silent label upgrades | Evidence log comparison across sessions; memory records earlier state |
| Unsafe agent autonomy | No agent commits, pushes, spends, changes roadmap, or publishes claims |

---

## 9. What this framework cannot do yet

It cannot independently verify my own work in this session — I produced and reported most of it. It relies on you
to run the commands I hand you. That is deliberate: with one human, the founder **is** the independent reviewer.
D6's Reviewer seat should only be created when the volume of work exceeds your capacity to check it, and it must
never report to the producer.

---

## 10. Next artifact

D9 — SEO/AEO strategy. Per D2 §6, no SEO work begins until a documentation site exists; the strategy can be written
now with that gate explicit.
