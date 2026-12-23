# SABIROUTE PHASE 15 — DASHBOARD GAP ANALYSIS

- **Date:** 2026-12-21 · Basis: `SABIROUTE_PHASE15_CURRENT_DASHBOARD_AUDIT.md` + `SABIROUTE_PHASE15_COMPETITOR_COMPARISON.md`

## 1. Classification of every feature examined

Legend: **1** existing & satisfactory · **2** existing, needs improvement · **3** existing, incomplete · **4** missing & recommended · **5** missing & not recommended · **6** competitor-specific · **7** unverified · **8** future opportunity · **9** owner decision required

### A. Home / overview

| Feature | Class | Note |
|---|---|---|
| Verdict sentence + topology hero | 1 | Best-in-survey honesty model; keep as the home core |
| Exact "need attention" count | 2 | Blanked while any poll fails; must distinguish operational trouble from an unmounted 404 route |
| Recent requests (10) | 3 | Exists; row cannot be opened |
| Requests-per-day strip | 3 | Exists on home; window not adjustable |
| Quick start panel | 1 | Keep |
| Alerts/incidents | 5 | No notification channel in a local console; failure chip is enough |

### B. Providers

| Feature | Class | Note |
|---|---|---|
| Provider grouping with price and state | 1 | `providers` view: keep |
| Credential status (variable name + set/empty) | 4 | Missing; secret-safe (names only, per CLAUDE.md §9) |
| Provider-level health rollup | 3 | Present only per deployment; roll up in one header row |
| Provider testing | 9 | Would be a metered write; owner decision |
| Provider enable/disable from UI | 5 | Config-declared; keep out of the UI |
| Credential editing | 5 | Rejected by design; never expose |
| Config validation result per provider | 4 | Read-only; startup validation already computes it |

### C. Models & deployments

| Feature | Class | Note |
|---|---|---|
| Models view (logical model → deployments → provider → price) | 4 | **Largest single gap**; data exists in radar/pricing/tool-catalog/endpoints |
| Deployment table | 2 | Exists (routing); overlaps radar/cooldowns; needs consolidation |
| Capability catalogue | 2 | Exists (`tools`); wire names need human labels; keep unknown |
| Context window display | 7 | Not observed in radar/pricing payloads; verify payload before promising |
| Pricing table | 1 | `spend`; window must match usage |
| Model configuration editing | 5 | Reject (config file is source) |

### D. Routing & fallback

| Feature | Class | Note |
|---|---|---|
| Combo cascade view | 1 | Keep; add link to matching traces |
| Request outcome ("served / fallback N / failed / excluded") | 4 | Data present (`attempts`, `candidates`); missing as a row-level verdict |
| Request detail drawer with candidates → exclusions → winner | 4 | **Signature opportunity**; data exists (see audit §4); no new backend data |
| Cooldown visibility | 1 | Keep as a tab of the Routes workspace |
| Pre-send candidate check ("what would be eligible") | 8 | Needs a read-only backend endpoint (the ruling is deterministic) |
| Routing simulation / call firing | 9 | Compare view currently prints curl; UI firing is a metered write |
| Editable routing policies | 5 | Config-declared; reject |

### E. Logs & observability

| Feature | Class | Note |
|---|---|---|
| Traces list with level/since/find/pause/cursor | 1 | Strong; preserve |
| Request detail | 4 | Missing (drawer) |
| Copyable request id + deep link | 4 | Missing; cheap |
| CSV export of traces | 4 | Missing; reuse tokens CSV pattern |
| URL-persisted filters | 8 | Nice-to-have; hash-query compatible |
| Retention/capacity visibility | 4 | Payload has `capacity: 500`; show it |
| Content privacy statement on drawer | 1 | "content: None" — display prominently (strength) |
| Streaming information | 7 | Payload support not verified |
| Trace tree / span hierarchy | 6 | Portkey/Langfuse concept; SabiRoute's unit is a single request with attempts, not distributed spans |
| Live streaming logs | 8 | Polling is acceptable locally; possible later |

### F. Health & reliability

| Feature | Class | Note |
|---|---|---|
| Deployment state (up/held/down/unobserved) | 1 | Keep; add a one-line legend |
| Failure counts per deployment | 1 | Present |
| Failure-rate/trend over time | 8 | Needs time-bucket aggregation; backend extension |
| Cooldown state | 1 | Present |
| Recovery history | 7 | Not verified whether recorded |
| Active health checker config | 5 | Phase 06 closed; do not revisit |
| Incident list | 5 | Out of scope for local console |

### G. Usage & analytics

| Feature | Class | Note |
|---|---|---|
| Tokens daily chart + table + window + CSV | 1 | The template to copy |
| Global time window on usage-family views | 2 | Extend `tokens` window to `spend`, `latency`, `errors` |
| Cost by deployment | 2 | Exists (`spend`); align window |
| Latency percentiles / trend | 4 | Missing; `latency` is avg only |
| Group-by model / provider | 4 | Missing; table already lists deployments |
| Success/failure rate over time | 4 | Missing as a chart |
| AI cost estimation | 1 | Present as cost tracking |
| Saved named views | 8 | Later |
| Billing / checkout / invoices | 5 | Cloud (Phases 59) — never in self-hosted |

### H. Keys & access

| Feature | Class | Note |
|---|---|---|
| Key inventory with allowlists | 1 | Keep |
| Per-key usage / budget / rate-limit **display** | 4 | Read endpoints exist; read-only UI only |
| Key create / rotate / revoke | 9 | Backend exists behind `console.writes_enabled` (TBR-14 default-off); no scope change proposed |
| Last-used column | 7 | Verify field presence |
| Audit log view | 8 | `/admin/audit` exists; later |

### I. Budgets & limits

| Feature | Class | Note |
|---|---|---|
| Per-key budget display | 4 | Read-only |
| Threshold warnings | 8 | Later |
| Workspace/account-level budget | 6 | Cloud/Phase 60; out of scope |
| Budget write controls | 9 | TBR-14 scope; unchanged |

### J. Playground

| Feature | Class | Note |
|---|---|---|
| One metered test call (TBR-17) | 1 | Present, default-off; preserve |
| Model picker / streaming UI / copy-curl | 3 | Improve only inside TBR-17 scope if/when enabled |
| Model compare in UI | 9 | Compare view prints curl; running it is a write |
| Re-run from trace ("Add to Playground") | 9 | Metered write; owner decision |

### K. Settings

| Feature | Class | Note |
|---|---|---|
| Feature-flag register | 1 | Preserve (read-only by design) |
| Config summary read (non-secret, env-var names only) | 4 | Missing; read-only; respects CLAUDE.md §9 |
| Theme toggle (persisted) | 8 | Later; OS-follow works today |
| Auth / logging / retention settings | 5 | Env-managed; reject UI |
| Dangerous settings | 5 | Reject |

### L. Design quality

| Feature | Class | Note |
|---|---|---|
| Identity (dark instrument panel, evidence semantics) | 1 | Signature; keep |
| Navigation grouped by operator concept | 2 | "Tier A" is a build label; 16-item group; consolidate |
| Mobile/narrow layout | 2 | Rail stacks above content at ≤900 px; needs a menu toggle |
| Page header pattern | 2 | Title+sub only; add a consistent action/freshness slot |
| Table interaction (sort, keyboard rows, sticky header) | 2 | Improve once, reuse everywhere |
| Empty / unknown / unreachable state vocabulary | 1 | Already honest; document as a legend |
| Contrast | 2 | `--text-3` 4.72:1 on dark — lift slightly |
| Accessibility | 1 | 18/18 automated; extend checks to drawer & new views |
| Reduced motion | 1 | Honoured |
| Build simplicity (no deps) | 1 | Keep vanilla; no chart library |

## 2. Ranked gap list (what matters most)

| Rank | Gap | User impact | Evidence today | Effort |
|---|---|---|---|---|
| 1 | `plugins` 404 poll defect | Default console reads as "Poll failing" / "need attention" blanked | live, every view | S |
| 2 | Request detail / "why this route" | The product's core promise is not visible per request | data present, UI absent | M |
| 3 | No Models view | Operator cannot answer "what models do I have, on which provider, at what price, with what capability" in one place | data present across 4 reads | M |
| 4 | Navigation by build phase | 21 entries; routing spread over 5 views | live nav | M |
| 5 | Mobile layout | Unusable below 900 px | live 390 px capture | S–M |
| 6 | Analytics window/export parity | Only `tokens` has window + export | live | S–M |
| 7 | Keys/budgets read-only depth | Inventory exists; numbers behind it not shown | endpoints exist | S |
| 8 | Provider credential/config status | "Is this provider configured?" not answered | needs payload check | S–M |
| 9 | Latency percentiles / trends | Avg only | backend may need p95 | M |
| 10 | Playground/compare depth | Off by default; compare copies curl | TBR-17 scope | owner |

## 3. Quick wins (all P0–P1, none implemented in this mission)

1. Gate the `plugins` view exactly as `seats` is gated (`seat_dashboard_enabled`), stop polling `/dashboard/plugins` when off; pin with a static test. **~10 lines.**
2. Rename nav groups to operator words and fold the five route views under one "Routes" entry with tabs; keep all hash routes working. **UI-only.**
3. Lift `--text-3` on dark to reach ≥ 5.0:1.
4. Show request-log `capacity` on Traces ("last 500 kept") — one line from a payload field already returned.
5. Add the `before`-cursor and filters' state to the hash (`#traces?level=error`) — no backend change.
6. Show per-key budget/rate-limit reads on the Keys table — endpoints already exist.

## 4. Explicitly rejected / out of scope for the self-hosted console

- Credential management (provider keys, OAuth accounts) — secrets live in env, never in UI.
- Editable routing/provider config from the browser — `config/config.yaml` stays the source.
- Workspace/account budgets, billing, checkout, invoices — Cloud Phases 58–61.
- SSO/SCIM/RBAC/orgs/audit governance — managed-enterprise features (Portkey/Langfuse territory).
- Active health checker or health-check configuration — Phase 06 closed by ADR.
- Generic uptime charts — no benchmark product has one; state + last observation is better.
- Trace trees/spans — SabiRoute's record is one request with attempts, not distributed tracing.
- Any new write route or enabling `console.writes_enabled` / `cloud_account.enabled` — approval-gated.
