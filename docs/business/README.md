# Business strategy documents — index

Owner-authored strategy and decision record, 2026-12-05 to 2026-12-06. **Read order below.**

These documents are **not build specifications** and do not authorise slices by themselves. Per
`docs/planning/README.md`, implementation is governed by accepted ADR/FS documents in `docs/planning/`,
and only the owner may change status lines or `APPROVALS.md`.

| Order | Document | Role | Status |
|---|---|---|---|
| 1 | [D03 competitive assessment](D03-competitive-assessment.md) | OpenRouter vs BrewKeg and the real competitor set | Complete |
| 2 | [D04 production technology decision](D04-production-technology-decision.md) | Language decision, seven questions answered | Complete |
| 3 | [D01 business assessment](D01-business-assessment.md) | Current position, gaps, risks, 90-day conditions | Complete |
| 4 | [D02 two-product strategy](D02-two-product-strategy.md) | Open-core line, upstream modes, $5 plan | Complete — owner decisions accepted 2026-12-06 |
| 5 | [D06 org blueprint](D06-org-blueprint-provisional.md) | Leadership + review seats only | **Provisional — do not build from it** |
| 6 | [D05 CMO Advisor spec](D05-cmo-advisor-spec.md) | Future strategic marketing seat | Spec only — skill not created |
| 7 | [D08 QA/QC framework](D08-qa-qc-review-framework.md) | Gates, evidence rules, review verdicts | Active |
| 8 | [D09 SEO/AEO strategy](D09-seo-aeo-strategy.md) | Discovery strategy, gated on docs site | Strategy only |
| 9 | [D10 roadmap and inventory](D10-implementation-roadmap-and-inventory.md) | Honest status of all ten deliverables | Complete |
| 10 | [D13 plugin/skill blueprint + phase register](D13-plugin-skill-blueprint-and-phase-register.md) | Plugins PL-1..PL-8, phases 49–55 proposed, launch slice, dashboard verdict protocol | **Proposed — owner decisions required** |
| — | D07 agent and skill inventory — **not written** | Requires the D6 trigger | Deliberate |

Supporting artefacts:

| Document | Role |
|---|---|
| [D04a load-test spec](D04a-load-test-harness-spec.md) | Triggers A–D and harness contract |
| [D04b build-order note](D04b-build-order-note.md) | Resolves collision with the existing planning queue |
| [D04c load-test runbook](D04c-loadtest-runbook.md) | Mock → LiteLLM → SabiRoute topology and commands |
| [D12 launch aggregator](D12-launch-aggregator.md) | OpenRouter chosen for launch; kill criteria |
| [Quickstart prompt](QUICKSTART-PROMPT.md) | Ready-to-paste handoff for the next implementation agent |
| `config/litellm-mock.yaml`, `config/sabiroute-mock.yaml`, `config/mock-routes/mock.yaml` | Local-only D04c configs — keep uncommitted |

Related files elsewhere:

| Path | Role |
|---|---|
| `docs/planning/ADR-002_performance_language_and_engine_boundary.md` | Production language, triggers, plane↔engine contract — **Proposed** |
| `docs/planning/AMENDMENT-2026-12-05_D01_cloud_second_product.md` | Amends D-01 only; adds D-09 — **Proposed** |
| `tests/test_engine_boundary_imports.py` | Guard for ADR-002.3 — 3 tests pass |
| `scripts/mock_provider.py`, `scripts/loadtest_stream.py` | Synthetic load-test harness (no live spend) |

All files are **untracked and uncommitted**. Nothing in protected paths was edited.
