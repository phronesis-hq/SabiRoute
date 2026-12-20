# D11 — The architecture and the workflow, explained plainly

**Date:** 2026-12-06 · **Audience:** CHEF_P · **Status:** Explanatory, not a decision document

---

## 1. What "independent of LiteLLM" means, in plain words

Think of a phone charger. Your phone charges through a USB-C port. The port is yours; the charger brand is
interchangeable. Right now SabiRoute is the phone and LiteLLM is the charger that came in the box.

| Piece | What it is today | What it should be |
|---|---|---|
| **SabiRoute plane** | Auth, policy, routing, budgets, telemetry | Unchanged — this is the product you sell |
| **Engine contract** | Not formally defined; `gateway.py` imports the LiteLLM client directly | A **SabiRoute-owned interface**: "give me a request, I give you a response or a stream or a classified error" |
| **Engine** | LiteLLM | LiteLLM today; something else tomorrow, chosen by config |
| **Cloud** | Doesn't exist | The same plane, hosted by you, with the same contract underneath |

"SabiRoute doesn't depend on LiteLLM" does **not** mean "delete LiteLLM". It means: if you unplug LiteLLM and plug
in another engine, nothing in auth, routing, policy, or telemetry has to change. That is all.

### Why you want this

If you sell a managed service and your whole product is a thin wrapper over one open-source component, your
customer can replace you with that component. The contract makes the component a detail and the control plane the
product. It also means if LiteLLM ever becomes a competitor or a bottleneck, you swap a part instead of rewriting
the company.

### What you do **not** do

You do not write your own provider adapters for 14 providers now. That is a rewrite of the engine, it costs months,
and it is not justified by any measurement you have. You do not fork the repo into "SabiRoute Cloud". You do not
change language.

### The exact work, one sentence

Define one interface in `providers/base.py`; make `LiteLLMClient` implement it; make `gateway.py` use the interface;
delete the `gateway.py` exemption in the boundary test. That's it. No new features, no new dependencies.

---

## 2. What each file is, and who uses it

| File / folder | What it is | Give to a coding agent? |
|---|---|---|
| `docs/business/D01` | Business assessment — where you stand | Read only, for context |
| `docs/business/D02` | Two-product strategy + open-core line | Read only, for context. **Needs your 4 decisions first** |
| `docs/business/D03` | Competitor research | Read only, for context |
| `docs/business/D04` + `D04a–c` | Language decision, load-test spec/runbook | Read only; D04c is **for you to execute** |
| `docs/business/D05` | CMO Advisor skill spec | **No.** Not a build file; the skill is not created yet |
| `docs/business/D06` | Provisional org skeleton | **No.** Four seats only; explicitly not buildable |
| `docs/business/D08` | QA/QC and review rules | Read only; agents must obey its gates |
| `docs/business/D09` | SEO/AEO strategy | **No.** Gated on a docs site existing |
| `docs/business/D10` | Honest inventory + 13-slice roadmap | Read only, for context |
| `docs/business/README.md` | Index and correct read order | Read first |
| `docs/planning/ADR-002…` | The language/engine decision | Read only until **you** change it to Accepted |
| `docs/planning/AMENDMENT-2026-12-05…` | D-01 amended, D-09 added | Read only until **you** accept it |
| `tests/test_engine_boundary_imports.py` | Real code — guard against engine coupling | Yes, run it |
| `scripts/mock_provider.py`, `scripts/loadtest_stream.py` | Real code — local load test | Yes, run per D04c |

**Answer in one line:** almost nothing in `docs/business/` is a build file. Only the tests and scripts are executable.
The docs tell agents what *not* to do and why; `docs/planning/` accepted specs tell them what to do.

---

## 3. What you actually hand your coding agent

| Priority | Prompt | Source |
|---|---|---|
| 1 | The quickstart prompt (no Postgres/Redis/Docker, auto key, duplicate-key warning) | My message before D2 |
| 2 | The Engine-protocol prompt | My previous message |
| 3 | Nothing else | — |

Neither should start until you have changed ADR-002's status line from `Proposed` to `Accepted (2026-12-06, owner)`
and registered it in `APPROVALS.md`. That is your step; your protocol forbids an agent doing it.

---

## 4. Do the marketing/strategy files become skills or plugins?

**No.** Nothing written so far authorises creating a single skill, agent, or plugin.

| What exists | What it is | What it is not |
|---|---|---|
| D05 CMO Advisor spec | A written definition of a future seat | An installed skill |
| D6 skeleton | Four leadership/review seats on paper | Agents you create |
| D9 SEO/AEO strategy | A plan with a gate | SEO plugins or an agency |
| D10 inventory | Today's real count: 0 agents, 0 skills, 0 new MCPs, 0 plugins | Permission to create them |

The chain is: **user evidence → D6 completed → D7 inventory → then** create agents/skills/integrations.
The trigger is roughly 10 self-host users and 3 buyer conversations. Until then, creating them is building an
organisation for nobody — the exact mistake we agreed to avoid.

---

## 5. The $5 plan, explained slowly

Imagine a power company. You do not generate electricity; you own the **meter and the wiring**. A customer can
plug in their own generator (their OpenAI key), plug into one big grid (an aggregator key), or buy power from you
at **exactly what you paid for it**. In every case they get the same smart meter, the same wall socket, and the
same safety controls. That is SabiRoute.

| Question | Answer |
|---|---|
| What does the $5/month buy? | The meter: multiple keys, budgets, rate limits, routing, telemetry, one project |
| What does the customer point Claude Code / Codex at? | One SabiRoute base URL, with a `sr_live_…` key |
| Do they need accounts with Anthropic, OpenAI, GLM? | **No** — one aggregator upstream is enough to start |
| Do we profit from their tokens? | **No.** Tokens are passed through at exact upstream cost; we earn from the $5 and Team plans |
| What if they spend more than $5 of tokens? | Prepaid top-up, at cost, never expires. Hard budget caps stop overspend |
| Why not just give unlimited tokens for $5? | That loses money on every heavy user. Caps are a feature, not a penalty |

The aggregator does not have to be OpenRouter. It is any upstream that gives broad model access through one key
with published prices and acceptable data terms. It is a *deployment choice*, swappable like any other.

## 6. The five things that actually matter now

1. Run the load test (`D04c`). One measured number.
2. Accept ADR-002 and the amendment yourself — status lines and `APPROVALS.md`.
3. Answer D2 §8's four decisions, especially the open-core line.
4. Hand the quickstart prompt to your agent.
5. Find one stranger who will route one request through SabiRoute.

Everything else is written down and can wait. Nothing else produces evidence.
