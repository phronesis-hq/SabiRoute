# SabiCrew Tier Register — the Tier Factory

- **Status:** DRAFT for owner review (2026-12-12) — nothing here is built by this document
- **Source investigated:** `openrig-main.zip` — OpenRig 0.7.31 (6,416 files, ~84 MB unzipped, TypeScript monorepo)
- **Rule carried over:** OpenRig is *reference-only*. No OpenRig code is embedded in SabiRoute/SabiCrew; we learn the *shape* and re-implement in our stack (Python/FastAPI) behind our own specs (FS-007…FS-015, ADR-002…006).
- **Purpose:** one register to **design → plan → advise → build → review → quantify** every SabiCrew capability as a numbered Tier item, so "COMPLETE" always means a specific, provable slice — never a vibe.

---

## 0. Direct answers (owner questions, 2026-12-12)

### 0.1 "I want to see the UI — how many seats have we got?"

OpenRig's equivalent is `rig terminal open "<rig name>" --window` (opens a desktop/tmux window tiled with that rig's seats; `packages/cli/src/commands/terminal.ts`).

**SabiCrew does not have that command yet.** Today the seats UI is the gateway web dashboard, already built (FS-014, phase 46):

| Step | Command / URL |
|---|---|
| 1. Enable (both flags, in your config e.g. `sabicrew.local.yaml`) | `harness_plane.enabled: true` **and** `seat_dashboard.enabled: true` |
| 2. Start the gateway | `sabiroute` (server entry point) |
| 3. Open the dashboard | `http://127.0.0.1:8000/admin/dashboard` → **Seats** view (paste admin key; stored in tab `sessionStorage` only) |
| 4. Count seats from CLI instead | `sabicrew ps` (supervisor verb; reads the same state) |

How seats are counted: the dashboard is **read-only** (FS-014/D-08 carry-over — it observes, the CLI acts). It renders one row per seat from the supervisor state file + journals + telemetry ledger under `~/.local/state/sabiroute/harness/` (`seats.json`, `journals/<seat-id>.jsonl`), with state vocabulary `running | starting | stopped | failed | quarantined | unknown`. `unknown` renders as `unknown`, never as stopped/zero. API: `GET /dashboard/seats[/{name}[/journal|/budget]]` (`src/sabiroute/api/seat_dashboard.py`), gated in `src/sabiroute/main.py::_seat_dashboard_enabled` (both flags must be on; flag-off = routes absent).

> **Gap → Tier 1:** no `sabicrew terminal open … --window` equivalent, no live tail, no seat count badge anywhere a non-operator sees. Registered as SC-T1-01…03 below.

### 0.2 "Are we not going to have a plugin folder with a README per plugin and its own releases?"

Not yet physically. Today registration is **metadata-only**:

- `pyproject.toml:75` — entry point `sabicrew = sabiroute.harness.plugin:sabicrew_plugin`, group `sabiroute.harness_plugins`, `PLUGIN_API_VERSION = 1`.
- Built-in harness manifests (the closest thing to "plugins" today): `src/sabiroute/harness/manifests/` — `claude-code.harness.yaml`, `codex.harness.yaml`, `opencode.harness.yaml`.
- Package version is still `0.1.0`; there is **no `docs/releases/` folder and no per-plugin release notes** in SabiRoute as of `74daedc`.

OpenRig's shape (screenshot: *Releases 81, OpenRig 0.7.31 Latest*): one GitHub Release per version, backed by `docs/releases/vX.Y.Z.md` (40 files in the zip, from a `_template.md`), a `plugins/<name>/` folder carrying `README.md` + `.claude-plugin/plugin.json` (name, version, description, homepage, license), a top-level `.claude-plugin/marketplace.json` listing plugins, and a publish workflow (`.github/workflows/publish-npm.yml`) with integrity/hash gates.

> **Gap → Tier 2 + Tier 7:** a real `plugins/` folder (one folder per plugin, README + manifest + version + changelog + releases subfolder) and a release factory that cuts a versioned release per plugin on every feature/fix. Registered as SC-T2-01…05 and SC-T7-01…04.

---

## 1. What OpenRig actually is (investigation summary)

OpenRig 0.7.31 is a multi-agent **control plane**: persistent teams ("rigs") of coding-agent seats with roles, shared context, queues and owned work, runnable from Claude Code / Codex / Pi / OMP and others.

| Package | Files | Role (per `ARCHITECTURE.md`) |
|---|---:|---|
| `packages/daemon` | 3,729 | Hono HTTP daemon (port 7433): routes → domain services → SQLite + tmux + runtime adapters (claude-code, codex, pi, omp, terminal, stub) |
| `packages/cli` | 765 | `rig` CLI (~100 command files) + MCP server over stdio |
| `packages/ui` | 555 | React web UI (Vite/Tailwind): Dashboard, Feed ("For You"), Specs Library, Skills/Plugins index + detail pages, Files workspace, Settings/Policies/Log/Status, topology scope pages |
| `packages/tui` | 235 | Terminal UI (`openrig-tui` bin): navigator, attention, health, cost, crash-cart |
| `packages/acp` | 6 | Agent Client Protocol registry package |
| `packages/test-system` | 109 | Scenario library, CI harness, live-model evals (not shipped) |

Notable systems around the packages:

- **CLI surface** (`packages/cli/src/commands/`): `rig up/down/ps/status/doctor/health`, `seat` fleet ops, `send/ask/broadcast`, `queue` + import/export/transfer, `bundle`/`package`/`plugin`/`skill` install+inspect, `terminal open/attach/views`, `workflow`, `snapshot/restore`, `gateway` (Slack etc.), `telemetry/usage`, `release`, `tui`, `ui`.
- **Specs as contracts:** `docs/reference/` (~80 docs) — rig-spec, agent-spec, harness-runner-contract (80 KB), execution-platform-contract, seat-pools/scaling, queue-*, bundle-formats; machine schemas under `docs/reference/schemas/`.
- **Bundles & skills:** rig bundles (portable team definitions, `demo/rig.yaml` + 6 agent yamls), shipped skills (`skills/rigs/SKILL.md` + references; canonical packs under `skills/_canonical/{core,pm,pods,process}`), context packs generated + checked in CI.
- **Plugin distribution:** `plugins/claude-directory/` (plugin.json + README + skills), `.claude-plugin/marketplace.json` + `.cursor-plugin/marketplace.json`, npm publish workflow with sha512 integrity + staged releases.
- **Release discipline:** `CHANGELOG.md` (957 KB), `docs/releases/_template.md` (Summary / Included / User-Facing / Operator Notes / Known Limitations / Verification / Commits), `docs/reference/project-release-profile.yaml` (release-boundary lifecycle), 81 GitHub releases.
- **Testing culture:** vitest per package, behavioural scenarios (`packages/test-system/scenarios`), conformance fixtures (`docs/reference/runner-conformance`), docs guards + skill-mirror checks in CI (`test:repo`).

## 2. What SabiCrew already is (baseline, `74daedc`)

| Capability | Where | State |
|---|---|---|
| Plugin registration + fail-closed discovery | `pyproject.toml`, `harness/plugin.py::discover_plugins` | ✅ shipped (PR #124) |
| Plugin-owned host contract (frozen types, no gateway imports) | `harness/host.py` | ✅ shipped (PR #128) |
| Gateway adapters isolated in `seat_host.py`; CLI only wires | `seat_host.py`, `seat_cli.py` | ✅ shipped (PR #130) |
| Seat connect (dry-run default), ephemeral key, budgets | `seat_cli.py connect` | ✅ shipped (PR #135) |
| Headless exec `--message` (+ `launch.prompt_argv` in manifests/schema) | `seat_cli.py`, manifests | ✅ shipped (PR #135) |
| Supervisor verbs: `up down restart ps logs attach exec exec-team export import registry undo prune-journal unquarantine send inbox supervisor` | `seat_supervisor_cli.py` | ✅ shipped; lazy daemon launcher wired (FS-008 §1: first `up`/`exec` spawns `seat supervisor`, control socket + idle exit; `seat up --allow-unverified` forwards to the capability gate) — live-verified: real `opencode` seat up under the daemon, `doctor: all checks ok` |
| Team spec format 1 (`sabicrew.yaml`) + OpenRig import/export subset | `harness/team.py`, `harness/openrig.py` | ✅ shipped (subset) |
| Seat dashboard API + Seats panel (read-only, gated) | `api/seat_dashboard.py`, `web/dashboard/` | ✅ shipped, **off by default** |
| Manifest schema + validator + conformance badges scaffold | `harness/schema.py`, `validator.py`, `badges.py`, `conformance.py` | 🟡 partial |
| MCP/skills registry | FS-015 spec only | ⬜ spec'd, not built |
| Sandboxed execution | ADR-005 (declare-and-refuse) | 🟡 declared, platforms pending |
| Separate plugin distribution (own package) | `SABICREW_PLUGIN_BOUNDARY.md` | ⬜ deferred by design |

**Honest baseline:** Tier 0 core is genuinely complete *as an in-tree plugin*. Everything below is about becoming a *globally accepted product*: visible, installable, versioned, community-extensible.

## 3. Tier definitions

A **Tier** is a product layer that must be provably done before the next is claimed. Items are `SC-T<tier>-<nn>`. Effort: **S** ≤1 slice, **M** 2–3 slices, **L** 4+ slices / new subsystem. Every item's proof gate is the *only* way it moves to Done (evidence: tests + command output, per repo rules).

| Tier | Name | One-line promise | OpenRig precedent |
|---|---|---|---|
| **T0** | Core plugin (shipped) | Registered, discovered, isolated, executable headlessly | harness-runner-contract |
| **T1** | See your seats | Any user can open the UI and count/see every seat, live | `rig terminal open --window`, TUI, UI Dashboard/SeatOverviewTable |
| **T2** | Plugins folder + per-plugin releases | Every plugin lives in `plugins/<name>/` with README, version, changelog, release notes | `plugins/claude-directory/`, `docs/releases/v*.md`, GitHub Releases |
| **T3** | Team factory | Define a whole team once (`sabicrew.yaml`/rig-spec), bring it up/down as a unit; import/export bundles | rig-spec, bundles, demo rig |
| **T4** | Control plane & messaging | Seats ask, answer, queue, wake and hand off work without polling | queue-*, ask/wake, gateway-relay, seat-delivery |
| **T5** | Skills, MCP & context | Shipped skills/context packs per harness; MCP surface for seats | skills/, context-packs, mcp-requests |
| **T6** | Trust: health, conformance, sandbox | `doctor`-style diagnosis, conformance badges earned in CI, isolation actually enforced | health-diagnosis, runner-conformance, doctor |
| **T7** | Distribution & community registry | Installable packages, marketplace index, community harness submissions (FS-009) | publish-npm.yml, marketplace.json, community-harness-examples |
| **T8** | Beyond OpenRig (SabiRoute edge) | Gateway-native advantages OpenRig doesn't have: model routing/cache/credits per seat, distillation, cost provenance | — (our differentiators; SabiRoute P-1…P-8 feeds) |

## 4. Tier items

### Tier 0 — Core plugin ✅ (complete, locked)

| ID | Item | Proof (already green) |
|---|---|---|
| SC-T0-01  ✅ | Entry-point registration + fail-closed discovery, API v1 | `discover_plugins()` returns `sabicrew`; broken EP refuses |
| SC-T0-02  ✅ | Plugin-owned frozen host contract; zero gateway modules on plugin import | import-isolation test |
| SC-T0-03  ✅ | `seat_host.py` gateway adapters; `seat_cli.py` wiring only | wiring tests |
| SC-T0-04  ✅ | `connect` dry-run + `--exec` ephemeral key + budgets | 312 harness tests @ PR #135 |
| SC-T0-05  ✅ | Headless `--message` via `launch.prompt_argv` (claude `-p`, codex `exec`, opencode `run`) | live stub-exec proof, key revoked on exit |

### Tier 1 — See your seats (the UI the owner asked for)

| ID | Item | From OpenRig | Slice | Effort | Proof gate |
|---|---|---|---|---|---|
| SC-T1-01 | `sabicrew terminal open <team\|seat> [--window]` — opens terminal(s) attached to live seats (tmux/herdr/cmux-style providers abstracted; local-only per ADR-006) | `rig terminal open --window` | spec (FS-016) → build | **L** | ✅ S1+S2+S3 shipped: single-seat and team `terminal open` via tmux provider (`--window`/`--split`), `terminal views` with probed providers (tmux/cmux/herdr/foreground), `--json` OpenResult, probe-named provider refusals, honest per-seat refusals, exit 3 partial (FS-016, flag-off covered); absent seat disclosed, exit codes per spec |
| SC-T1-02 ✅ | Dashboard Seats panel v2: seat count header, per-seat drill-down (journal/undo), budget vs cap, stale/unknown honesty (extends FS-014) | UI `SeatOverviewTable`, Dashboard | build | M | ✅ DONE: `count{total,by_state}` header == CLI ps_summary; journal entries carry `undoable` (supervisor pending semantics); budget panel `budget_vs_cap` (unknown spend never fake $0/over-cap); stale/unknown honesty via FS-014 freshness; empty state never blank |
| SC-T1-03 | `sabicrew ps` UX parity: `--json`, counts by state, uptime; same source as dashboard | `rig ps` | build | S | ✅ DONE (T1 slice): `seats: total=N (by_state)` text + `summary` JSON; read-only bootstrap needs no DATABASE_URL |
| SC-T1-04 ✅ | Optional TUI (`sabicrew tui`) for SSH-only use — owner overturned FS-014 D-1 (2026-12-12) for the SSH case only; web dashboard stays primary | `harness/tui.py` | build | M | ✅ DONE: read-only curses view over FS-014 file sources (dashboard row/journal helpers reused, no socket, no mutating verbs), unknown/Stale faithful, same flag gate (`seat_dashboard_disabled`), quit-on-q seam test + no-tty refusal; 8 tests in `test_sc_t1_04_tui.py`, dashboard/regression suites green |

### Tier 2 — Plugins folder + per-plugin releases (the owner's folder)

| ID | Item | From OpenRig | Slice | Effort | Proof gate |
|---|---|---|---|---|---|
| SC-T2-01 ✅ | `plugins/` folder convention: `plugins/<name>/{README.md, plugin manifest, CHANGELOG.md, releases/}`; SabiCrew itself becomes `plugins/sabicrew/` (metadata move, no code move yet) | `plugins/claude-directory/` | design+docs | S | folder exists; README explains install/use/versioning; links resolve |
| SC-T2-02 ✅ | Per-plugin versioning: each plugin folder carries its own `version`; repo release notes per plugin under `plugins/<name>/releases/vX.Y.Z.md` from a `_template.md` (Summary/Included/User-Facing/Operator Notes/Known Limitations/Verification/Commits) | `docs/releases/_template.md` | design+docs | S | template + first release note for sabicrew (0.1.0 backfill) |
| SC-T2-03 ✅ | Release factory: `sabiroute plugins release <name> [--dry-run\|--write]` drafts `releases/v<version>.md` from template + merged-PR subjects since last note; `--write` creates, never overwrites; tags/GitHub release deferred to SC-T7-04 | `release.ts`, publish workflow | build | M | ✅ DONE (T2 slice): dry-run verified live; overwrite refused in test |
| SC-T2-04 ✅ | `sabiroute plugins` catalogue output: list discovered plugins **from the folder + entry points**, with version/README link/status (extends existing `plugins` command) | UI PluginsIndexPage/PluginDetailPage | build | M | output lists sabicrew + any folder-only (not-yet-installed) plugins distinctly |
| SC-T2-05 ✅ | Dashboard **Plugins page**: cards per plugin (icon, version, description, README, "seats using this harness" count) — read-only like Seats | UI specs pages | build | M | ✅ DONE: `GET /dashboard/plugins` == `sabiroute plugins --json` catalogue + per-plugin seat counts from state rows; flag-gated like FS-014 (404 when off), admin-auth, freshness panel |

### Tier 3 — Team factory

| ID | Item | From OpenRig | Slice | Effort | Proof gate |
|---|---|---|---|---|---|
| SC-T3-01 ✅ | Team spec v1 hardening: roles, prompts, shared context, per-seat budgets in `sabicrew.yaml`; `up/down` as a unit with partial-failure disclosure | rig-spec, `demo/rig.yaml` | build | M | 🟡 slices (a)+(b) DONE: demo team plan→up→ps→down; `team_summary` disclosure on exec-team success/failure (failed seat named, rolled-back seats listed, never 'team up') + `down --all` summary line/JSON (`tests/test_sc_t3_demo_team.py`); slices (a)(b)(c) DONE — (c): per-seat `guidance:` text written into each seat home `guidance.md` managed block at up (journaled, undoable), no file when undeclared |
| SC-T3-02 ✅ | Rig bundle import/export (portable team archive + integrity check) — single JSON bundle {format,kind,payload,digest}: export validates via parse_team_spec then seals sha256 over canonical payload; import verifies format/kind → digest (tamper ⇒ `bundle_digest_mismatch`) → re-runs all §9 rules (invalid team ⇒ `bundle_invalid_team`, secrets included); beyond the prior subset the bundle is self-describing + integrity-checked, and re-import proves plan parity | rig_bundle.py | build | L | export→fresh-state import→`ps` parity test (render_plan identical; 5 tests: parity, digest stability/binding, tamper, shape/malformed, invalid-team at both ends) |
| SC-T3-03 ✅ | OpenRig interop both ways, conformance-tested — team→rig-spec subset export (`rig_spec_from_team`: name/harness/model only) + team→presets (`presets_from_team`, bare-argv per seat); rig→TeamSpec import (`team_spec_from_rig`) routes read_rig_spec→render_sabicrew→parse_team_spec so §9 rules apply identically; subset round-trip lossless, team-only fields (budget/permissions/cwd/guidance/status/untested/restart_policy) disclosed via `rig_spec_dropped_fields`, never smuggled; OpenRig refusals keep their codes | `harness/openrig.py` bridge fns | build | M | round-trip fixtures green (7 tests: subset shape, lossless round trip, disclosed-loss round trip, presets bare-argv+render round-trip, local-status provenance, dual refusal codes, read_rig_spec agreement) + existing FS-008 openrig suite |

### Tier 4 — Control plane & messaging

| ID | Item | From OpenRig | Slice | Effort | Proof gate |
|---|---|---|---|---|---|
| SC-T4-01 ✅ | `ask`/`answer`/`pending` verbs over file transport (kind=question/answer, correlation join, sent copies for the asker scan; no long-held blocking wait — `pending` is the poll surface) | ask-service, ask-wake | build | M | ask→answer round-trip between two stub seats |
| SC-T4-02 ✅ | `ask` / wake semantics: a seat can ask another seat a question and block/wake on answer — `ask_question` sends a KIND_QUESTION envelope and bounded-polls the asker's inbox (no wake daemon, no infinite wait) joined on correlation id; timeout refuses `ask_timeout` with the correlation id and the question stays durable/reconcilable via `pending_questions` (sent-inbox scan minus answered) + `wake_on_answer`; self-ask and empty-body refusals fire before any send | messaging.py | build | M | ask→answer round-trip between two stub seats (4 tests: threaded round-trip over real FileTransport, timeout→pending→wake, wake timeout, pre-send refusals) |
| SC-T4-03 ✅ | Attention surface: `ps` rows carry evidence-derived `attention` (blocked/failed/restarting with reason); `ps_summary.needs_you` + CLI `! attention` lines; dashboard `_seat_count.needs_you` parity | attention-surface | build | M | blocked seat surfaces in `ps --json` + dashboard with reason |
| SC-T4-04 ✅ | Roster view (`sabicrew roster`): team spec ∩ live state — declared seats in team order joined to ps rows (name/state/harness/model/attention), absent seats named; no team file = live seats. Degraded-safe, flag-gated | rosters.md | build | S | roster == team spec ∩ live state |

### Tier 5 — Skills, MCP & context (FS-015)

| ID | Item | From OpenRig | Slice | Effort | Proof gate |
|---|---|---|---|---|---|
| SC-T5-01 ✅ | Shipped skill packs per harness: 3 builtin packs (review-discipline, evidence-first, safe-change) declared in the FS-015 builtin catalog and projected into seat homes at the harness-native skills dir (claude/codex/opencode), journaled like render writes; user skills disclosed, never silently dropped; no catalog = prior behaviour | skill_packs.py, catalogs/*.catalog.yaml | build | M | seat home contains projected skills per harness (parametrized claude/codex/opencode); journal undo removes them; 12 tests in test_sc_t5_01_skill_packs.py |
| SC-T5-02 ✅ | MCP server surface for seats: `sabicrew mcp serve --as <seat>` (stdio JSON-RPC tools/list+tools/call, TBR-08 shape) exposing seat.send/seat.inbox/seat.ps/seat.journal behind the ADR-003 firewall (decide->audit->forward, deny-wins, empty-allow-denies-all, fail-closed); from_seat stamped from identity never arguments; ps is own-row only; denied calls audited content-free | seat_mcp.py, seat_supervisor_cli `_mcp` | build | L | MCP client lists tools; denied call audited (11 tests); send->inbox round-trip between two real seats; spoofed from_seat refused |
| SC-T5-03 ✅ | Context packs per role: `sabicrew context-pack` generates per-seat packs from the team spec (role/harness/model/budget/permission/files/guidance block, no key material); default/`--check` fails exit 3 naming stale/missing seats, `--write` regenerates | context-packs-src | build | M | `--check` fails on drift, passes on regen |

### Tier 6 — Trust: health, conformance, sandbox

| ID | Item | From OpenRig | Slice | Effort | Proof gate |
|---|---|---|---|---|---|
| SC-T6-01 ✅ | `sabicrew doctor`: read-only env health checks (plane flag, harness binaries on PATH, supervisor socket, state dir, isolation level, gateway /health) each with evidence; exit 3 on any warn/fail; degraded-safe | doctor | build | M | stub + clean-env runs name every failing check |
| SC-T6-02 ✅ | Conformance badges earned by runs (FS-009 write half): evidence->record writer + badge derivation end-to-end (record_from_evidence/write_record/earn_badge_for_evidence in badges.py; conformance_records.run_and_record); stub-harness fixture completes a real loopback run earning verified; real pinned binary path likewise; incomplete/mismatched runs write nothing and raise; shipped conformance-records/ stays empty (no unearned claims) | conformance_records.py, badges.py, tests/fixtures/stub_conformance_harness.py | build | M | stub + real harness runs produce badge records (9 tests); 58 passed incl. FS-009/H4/catalog-slice3 |
| SC-T6-03 ✅ | Sandbox backends per ADR-005 Option C (delegate: seatbelt/landlock/containers) behind declared isolation — new `sandbox` level (process < sandbox < container); Seatbelt profile probed live (leaf-op denies, canonical paths), bubblewrap argv builder + Landlock-wrapper slot on Linux; `plan_wrap` refuses with SandboxRefused when no backend exists (never a silent downgrade); supervisor gate refuses `sandbox_unavailable` pre-spawn and records `isolation_backend` at spawn, rendered in `seat ps` | isolation.py, supervisor.py | build | L | seat escapes fail in test; declared==enforced (12 tests incl. live Seatbelt write-outside + ~/.ssh read escapes) |

### Tier 7 — Distribution & community (globally accepted product)

| ID | Item | From OpenRig | Slice | Effort | Proof gate |
|---|---|---|---|---|---|
| SC-T7-01 ✅ | Physical packaging: standalone `sabicrew` distribution under `plugins/sabicrew/` (pyproject, console script, `sabiroute.harness_plugins` entry point) with exactly two severed seams — dispatch (`sabicrew.plugin:sabicrew_main`, lazy) and host shim (`sabicrew.host_shim` protocols implemented gateway-side by `seat_host.configure_standalone`); zero `sabiroute` imports at import time; host verbs refuse closed until configured | plugins/sabicrew/, src/sabiroute/seat_host.py | build | M | fresh-venv `pip install ./plugins/sabicrew`: `--version` ok, descriptor + entry point resolve, zero host modules loaded, in-tree off sys.path; host verb exits 2 `host_not_configured` (6 tests) |
| SC-T7-02 ✅ | Marketplace index: generated `plugins/index.json` (format 1) listing every folder plugin + version + api + cli_command + readme + registration + plugin.json sha256, with a top-level `index_sha256` over entries (content-addressed integrity, FS-009/FS-015 pattern); `sabiroute plugins index [--write|--check|--json]` regenerates/checks; `--check` fails on any drift or tamper | plugin_index.py, plugins/index.json | build | M | index validates against schema; checked-in index checks clean; plugin.json edit + digest tamper both detected (7 tests) |
| SC-T7-03 ✅ | Registry submission doc + package metadata: distribution README submission checklist (name/version/description/entry points/shim seams), plugin.json carries api_version, marketplace index reachable from README — submission-ready package (proof: fresh-venv install #171 + validated index #172) | plugins/sabicrew/README.md, plugin.json | build | M | metadata complete enough for a marketplace listing without code changes |
| SC-T7-04 ✅ | Publish workflow: per-plugin GitHub Releases with hashes/integrity, staged (never overwrite a published version) — deterministic plan (tag, note sha256, per-file manifest, plan digest) via `plugin_publish.build_publish_plan`; `publish` stages note+plan refusing re-publish and digest mismatch; `verify_published` recomputes post-publish; workflow_dispatch dry-run default, expected_plan_sha256 gate, no-clobber `gh release create` | .github/workflows/plugin-publish.yml, plugin_publish.py | build | M | workflow dry-run on a test plugin; release cannot mutate after publish (7 tests) |

### Tier 8 — Beyond OpenRig (SabiRoute edge — build on our gateway)

| ID | Item | Advantage | Slice | Effort | Proof gate |
|---|---|---|---|---|---|
| SC-T8-01 ✅ | Per-seat model routing through SabiRoute (virtual model → route, cache layers P-2) with per-seat cost/token budgets enforced gateway-side — manifest `routing:` block (preferred/fallbacks/budget_usd/budget_tokens) parsed by pure `seat_routing`: pins resolve in order with virtual-model fallback (unpinned = pre-T8 behaviour); budgets checked against the seat telemetry ledger with unknown-cost usage priced at the worst tier ($0.05/1k), never free; admitted spend attributed as a SPEND row in the P-8 credit ledger under tenant `seat:<id>` (SC-T8-02 reads the same rows) | seat_routing.py, model/schema/validator + regenerated schema artifact | design(+build seam) | M | seat key spend attributed per seat in ledger (9 tests: pins, budget refusal incl. unknown-cost, ledger row + balance) |
| SC-T8-02 ✅ | Credits/margin provenance per seat (P-8 ledger) shown in dashboard budget panel — `GET /dashboard/seats/{name}/budget` gains `credit_ledger` (per-seat `seat:<id>` tenant rows from T8-01 attribution: entries newest-first capped, SPEND count, balance-derived spend) + `provenance` cross-check (telemetry estimate vs ledger sum: consistent within a cent, else mismatch — reported, never silently reconciled); ledger injected as `app.state.seat_credit_ledger`, absent/unreadable ⇒ honest unknown, empty ⇒ known zero | seat_dashboard.py | build | M | dashboard budget == ledger sum (5 tests: rows+sum, unknown, known-zero, consistent/mismatch provenance, grants≠spend) |
| SC-T8-03 ✅ | Opt-in distillation capture per seat (P-4) feeding team memory (ADR-001 shared project memory) — plugin-owned `seat_distillation`: per-seat consent stamp (`distillation_consent` seat metadata) checked *before* the injected P-4 gateway planner runs (content never reaches the planner without consent ⇒ `no_consent`); gateway opt-in (enabled + tenant:route) still decides via `plan_capture` at the seat_cli seam (no gateway import in harness — facade-safe); memory-feed rows and the export document carry digests/references only (`carries_content: false`), refusals counted by reason | seat_distillation.py | build | L | redacted export only; consent flag required (8 tests: consent-before-planner spy, gateway gates, redaction+digests, failed/empty, content-free rows/export) |
| SC-T8-04 ✅ | Queue/scheduler integration (P-7 jobs) for team `up` ordering and seat pools — ADR-007 (decision slice, advise): seat launches do NOT become P-7 jobs (wrong shape: FS-013 is replay-oriented, seat lifecycle is PTY/process supervision); the supervisor keeps lifecycle, gains declarative `depends_on` ordering (team planner) + spawn-time admission predicate (team cap/per-seat budget/host cap, refusals named, T8-01 check_budget pattern); P-7 stays the bounded request scheduler; the two meet only at shared budget truth (per-seat ledger). Build sequenced in the ADR, not started here | ADR-007_queue_scheduler_integration.md | advise | L | decision doc; pools respect budgets (admission predicate is the sequenced follow-up) |

## 5. Quantification (planning numbers, re-estimate at each slice gate)

| Tier | Items | S | M | L | Reading |
|---|---:|---:|---:|---:|---|
| T0 Core | 5 | — | — | — | ✅ done |
| T1 See seats | 4 | 1 | 2 | 1 | Owner-visible win first |
| T2 Plugins folder/releases | 5 | 2 | 3 | 0 | Cheap, high trust payoff |
| T3 Team factory | 3 | 0 | 2 | 1 | |
| T4 Control plane | 4 | 1 | 2 | 1 | |
| T5 Skills/MCP/context | 3 | 0 | 2 | 1 | FS-015 already spec'd |
| T6 Trust | 3 | 0 | 2 | 1 | |
| T7 Distribution/community | 4 | 0 | 2 | 2 | "Globally accepted" tier |
| T8 Beyond OpenRig | 4 | 0 | 2 | 2 | Differentiators |
| **Total** | **35** | **4** | **15** | **9** (+7 shipped in T0*) | *T0 counted separately |

Suggested factory order (owner to confirm): **T1-02/T1-03 → T2-01/T2-02 → T1-01 spec → T3-01 → T2-03/T2-04 → T4 → T5 → T6 → T7-01 (packaging) → T8.**

## 6. The Factory process (per item, no exceptions)

1. **Design** — spec in `docs/planning/harness-plane/` (FS-###/ADR-###), owner-reviewed.
2. **Plan** — slices ≤ PR size; acceptance tests written first where behaviour changes.
3. **Advise** — red-team pass: what breaks, what's the rollback, which flag gates it (default-off discipline).
4. **Build** — PR-based only; no direct main edits; ruff/mypy/`git diff --check` clean.
5. **Review** — proof gate evidence attached (test output, command transcripts); CI green.
6. **Quantify** — update this register: item → Done with commit/PR + date; release note cut (T2-03) and version bumped. *An item is not done until the register and the release notes say so.*

## 7. Owner decisions needed

1. Tier order above — approve, or re-prioritise?
2. T1-04: overturn FS-014 ("no TUI") or stay web-only + terminal-open (T1-01)?
3. Plugins folder home: repo-root `plugins/` (as registered here) — confirm.
4. Release cadence: per-merge (working-tree habit, OpenRig-style, many small releases) vs batched?
5. T7-01 packaging timing: now, or after T1+T2 so the packaged plugin ships with the folder/releases shape from day one? *(Recommendation: after T2.)*
## 8. Proposed additions from the capability-expansion build spec (PROPOSED — registered 2026-12-12)

### 8.0 Status and freeze note

- **Source:** `docs/planning/harness-plane/SABICREW_CAPABILITY_EXPANSION_BUILD_SPEC.md` (Proposed,
  not approved for implementation) — §3–§4 capability specs and the §4A pitch merger under owner
  Scheme A (2026-12-12). IDs below use the §4A.1 final ID map exactly.
- **Freeze rule (2026-12-12):** every item in this section is registered as **PROPOSED / future
  state**. Nothing here is built, partial, or verified on the strength of existing code; existing
  in-progress SabiCrew work is ignored for this registration. The ✅/🟡 markers elsewhere in this
  register are inherited draft text and are not re-verified here. Implementation readiness is the
  owner's call, in a later phase under separate explicit authorization.
- **Retired IDs:** the §4A.1 alias table retires four chat-derived pitch IDs; they are never reused
  and never appear as live items in this register. The alias table itself stays in build spec
  §4A.1 until the owner closes it out.
- **No new items were created for merged pitches:** the four merged pitches are recorded as slices
  of the items below, per the §4A.1 overlap verdicts.

### 8.1 Baseline items from the build spec (§3–§4) — PROPOSED

| ID | Item | Purpose | Size (build spec) | Merged slices / relationships (§4A scheme A) | Status |
|---|---|---|---|---|---|
| SC-T1-05 | Live Activity Feed | Show what seats are doing, waiting for and escalating | n/e | Includes the "For You" attention digest as a filtered view slice: one read-only roll-up of blocked seats, pending permission/approval rows, failed/quarantined seats, completed-awaiting-verification; dismissal is a recorded action, "all clear" is an explicit empty state | PROPOSED |
| SC-T3-04 ✅ | Mission and Task Factory | Turn broad objectives into accountable, verifiable work | Medium/Large | Consumes completion receipts from SC-T6-08; lifecycle transitions are ledger events, not mutable fields | Feeds SC-T4-11 (tasks claim work slices) and SC-T8-07 (verified completions already feed feedback) | ✅ DONE: plugin-owned `harness/missions.py` — missions/tasks in the supervisor state payload via a new locked `SupervisorStore.transaction()` (no new tables); legal lifecycle only (pending→assigned→running→completed/failed; failed→assigned retry; cancel off early states); every transition appends a mission ledger event; completion REQUIRES a verified SC-T6-08 receipt (receipt_required typed refusal otherwise); `seat mission create/list/add-task/assign/start/fail/cancel/complete/show/close` + `seat receipt <seat> --run <id>` (issue+store; complete re-verifies against CURRENT journal+telemetry before recording); neither verb degraded-safe (both mutate); 8 tests incl. real-journal receipt completion + reopen persistence + flag-off enumeration |
| SC-T3-05 | Agent Recovery and Continuity | Recover interrupted seat execution without losing ownership, context or safety | Large | depends_on: durable task/assignment state, execution checkpoints, lease ownership (SC-T4-05), idempotent operation records | PROPOSED |
| SC-T4-05 ✅ | Lease-Based Task Ownership | Prevent multiple seats executing the same assignment unintentionally | n/e | Supports SC-T3-05 recovery; fencing tokens govern SC-T4-11 refocus | ✅ DONE: plugin-owned `harness/leases.py` — time-boxed claims over the mission store transaction (leases beside missions/events, no new tables); acquire refuses a live lease naming holder+expiry (`lease_held`), renew extends only the holder's (`lease_not_holder`/`lease_expired`), release by holder frees early, expired lease reclaimable by anyone (old lease released + `lease.reclaimed` event naming from/to); every transition appends a mission ledger event; injected clock evaluated at operation time (no background race); `seat lease acquire/renew/release/list` (mutating, not degraded-safe); 9 tests incl. conflict-naming, expiry reclaim, expired-hidden-from-live; unblocks SC-T4-11 fencing handoff |
| SC-T4-06 | Pause, Resume and Cancellation | Allow safe interruption of missions and assignments | n/e | Complementary to SC-T4-09 (assignment-level vs seat/session-level) | PROPOSED |
| SC-T5-04 | Memory Governance | Separate personal, project, team and seat memories with provenance, permissions and retention | n/e | Includes context recap / compaction packet as a producer sub-item: recap packets are written into `seat`/`mission` scopes under its provenance/retention/redaction policy — no parallel memory store | PROPOSED |
| SC-T5-05 | Knowledge Handoff | Transfer verified findings between teams without sharing conversation histories | n/e | Policy checks reused by SC-T8-10 task-content sharing | PROPOSED |
| SC-T6-04 | Human Approval and Intervention Centre | One policy-controlled place for the owner to review sensitive agent actions | Medium/Large | Includes the permission-request queue as the seat-protocol slice: typed queue rows, owner answers on the row (`allow-once`/`allow-session`/`deny`), fail-closed TTL, every request/answer a ledger event. This slice gates any live `connect --exec` beyond stub seats. depends_on: policy enforcement and durable audit events | PROPOSED |
| SC-T6-05 ✅ | Project Isolation and Workspace Management | Prevent unintended access between projects, teams, seats and environments | Large | Prerequisite for SC-T3-07 (worktree-per-seat checks its grants); prerequisite for safely scaling multi-project execution and community plugins | ✅ DONE (gate slice): plugin-owned `harness/project_isolation.py` (orthogonal to SC-T6-03 sandbox `isolation.py`, which is untouched) — the single project boundary: `rows_for_project`/`find_scoped`/`require_same_project` (cross-project row access refuses `cross_project_access` naming both projects); `resolve_scoped_recipients` wired into send/ask/answer/MCP (foreign names refuse cross-project, unknown names enumerate only this project's seats); daemon `progress()` refuses foreign rows + reads the scoped mailbox; refocus receiver resolves scoped (foreign refuses pre-move); `seat undo` requires the target inside the project workspace or a scoped seat home (`path_outside_workspace`, resolve-based containment — `..`/symlink/prefix-sibling escapes refused); durable mailboxes moved to `state/<project>/mailbox` so shared-state projects never share mail (daemon progress reads the same root); unscoped `list_rows()` in team-plan/export scoped; `workspace_grants()` hands SC-T3-07 the per-seat grant (project workspace root bounded); 12 tests incl. foreign-row send/progress/refocus refusals, disjoint mailboxes across projects, escape containment; pre-existing mailbox-path tests updated to the scoped root |
| SC-T6-06 | Agent Performance and Evaluation Engine | Evaluate seats, harnesses and model configurations on measured task outcomes | Large | Metrics reconcile with source task records; small samples labelled insufficient | PROPOSED |
| SC-T7-05 | Plugin Trust and Revocation | Publisher identity, artifact integrity, compatibility and revocation | n/e | Gates ACP registry entries: SC-T7-06 discovery sequences first, trust gating second | PROPOSED |
| SC-T8-05 | Intelligent Harness/Model Matching | Match work requirements to capabilities while preserving SabiRoute's routing ownership | n/e | depends_on: a stable SabiRoute capability/catalog interface; never duplicates provider routing | PROPOSED |
| SC-T8-06 | Task-Level Cost Envelopes | Estimate, reserve, monitor and enforce budget per mission and assignment | n/e | Includes the gateway budget circuit-breaker as the enforcement half: hard-stop + auto-park (via SC-T4-09) on gateway-reported usage at the hard threshold. One item, two halves — the breaker never lands without the accounting it reads | PROPOSED |
| SC-T8-07 ✅ | Evidence-Driven Routing Feedback | Provide verified task outcomes to SabiRoute so routing policies can be evaluated | n/e | Verified receipts feed outcomes; unverified/divergent runs excluded with reasons | Consumes SC-T6-08 receipts + SC-T8-11 divergence (both shipped); producer half of the T8-11 exclusion contract | ✅ DONE: plugin-owned `harness/feedback.py` — `feedback_from_receipt` gates in order (verified receipt → non-divergent matching model → outcome-plane validation) then writes ONE outcome row through the existing `outcomes.record()` path (closed schema never widened; receipt_id returned on the result for evidence→outcome join); refusals typed (not_verified/divergent_model/divergence_unknown + OutcomeError kinds); idempotent per (logical_request_id, source); 6 tests against a real outcomes engine (record, idempotency, unverified, divergent, unknown, missing decision) |
| SC-T8-08 ✅ | Cross-Seat Collaboration | Different seats and harnesses exchange verified work products | n/e | Its artifact/handoff contracts are reused by SC-T8-10 (A2A is team↔external, this is seat↔seat) | ✅ DONE (core slice): plugin-owned `harness/handoff.py` pure core — `HandoffEnvelope` binds from/to seat, mission/task, artifact SHA-256, producer proof receipt (SC-T6-08), and evidence summary under one checksum; `plan_handoff` refuses missing parties/artifact/receipt (`usage`), self-handoff, and unknown roster seats; `verify_envelope` names every mismatch (`checksum_tampered`/`artifact_drift`/`receipt_mismatch`) and the receiver never auto-accepts an unverified envelope — plus `seat handoff deliver|accept|list` in `seat_supervisor_cli.py`: deliver defaults the receipt to the task's stored verified receipt (unproven work refuses), seals and stores the envelope in the mission store payload (no new tables) with a `handoff.delivered` ledger event; accept re-verifies against current artifact bytes + task receipt before recording `accepted` (drift ledgered `handoff.refused`, exit refused; re-accept refused `already_accepted`); flag-off enumeration updated for the new verb; 7 tests (seal/verify round-trip, typed refusals, mismatch naming, CLI deliver→accept, drift refusal, unproven/unknown refusal, list) |

### 8.2 Standalone items from the §4A pitch merger — final IDs — PROPOSED

Effort is the §4A/§4A.1 S/M/L proxy (S ≤1 slice, M 2–3 slices, L 4+ slices, per §3 of this register).

| ID | Item | Purpose | Effort | Proof gate | depends_on / feeds / blocks | Status |
|---|---|---|---|---|---|---|
| SC-T1-07 ✅ | Adopt / Preflight for Existing Sessions | Discover and adopt tmux/harness sessions that already exist; preflight reports what adoption would entail before anything is touched | S | Fixture session discovered and adoptable in test; foreign/ambiguous sessions refused with named reasons; discover sends no input to any session | — | ✅ DONE: `seat preflight` read-only per-row verdicts (adoptable/dead/pty_missing/not_live with reasons); `seat discover` tmux list-sessions only (ours/foreign classification, verdicts map, no input ever sent — asserted on runner argv); `seat adopt <name>` wraps adopt_orphans for one owned row, foreign→adopt_foreign, multiple→adopt_ambiguous, non-adoptable→adopt_not_adoptable, all naming the seat; preflight+discover degraded-safe, adopt not; 8 tests + flag-off enumeration |
| SC-T1-08 ✅ | Per-Seat Progress and Work Slices | Show progress *within* a task, not just seat state | M | Dashboard progress matches real evidence (journal writes, events, mailbox); no invented percentages for empty seats | Feeds SC-T4-11 work-slice leases (each slice is inspectable/undoable work) | ✅ DONE: plugin-owned `harness/progress.py` — work slices = live journal writes grouped per file (undo removes its write), phase derived from evidence only (working/idle-in-task/starting/parked/down…, no percentage anywhere), last event + inbox_pending + evidence flags; `daemon.progress(name)` reads journal+events+mailbox (seat_not_found typed); `seat progress` verb degraded-safe; dashboard detail carries `progress` (journal-derived; events empty there — state-file rows only, honest); 9 tests incl. real render_manifest journal + mailbox count |
| SC-T1-09 ✅ | Mission Control (Cross-Team Owner Page) | One read-only page across all teams: attention, cost, health | M | Page aggregates two fixture teams; every count reconciles with `sabicrew ps`; budget totals equal ledger sums | Related: SC-T1-05 digest count; SC-T8-02 cost parity | ✅ DONE (core slice): plugin-owned `harness/mission_control.py` pure aggregation core — `team_rollups` buckets `_row_view` seats by project with per-team `_seat_count` (total/by_state/needs_you) plus whole-host mission/lease totals; `roster_parity` compares dashboard roster names+states against `ps` rows through the same `_STATUS_TO_STATE` vocabulary, naming every drifted/missing/extra seat; `aggregate` joins P-8 credit totals only when a ledger is injected (else honest `unknown`, never zero) — plus `GET /dashboard/mission-control` in `api/seat_dashboard.py` (admin-gated, read-only, freshness discipline with `as_of`/stale; unreadable state → honest `unknown` panel) and two `_row_view` fixes the aggregate exposed: views now carry `project` (team bucketing) and `attention` (the previously-dead `needs_you` signal is now live for failed/quarantined states); 8 tests (two fixture teams aggregate, parity clean + drift named, mission/lease totals, ledger join, empty-state honesty, read-only 405, flag-off 404) |
| SC-T3-06 ✅ | Team Snapshot / Restore-Point | A point-in-time undo of a whole team on this host, distinct from bundle export (portable archives) | M | Snapshot → mutate → restore returns `ps` output identical to pre-mutation; restore-check on drifted state exits non-zero naming drift | Distinct from SC-T3-02 | ✅ DONE (core slice): plugin-owned `harness/snapshot.py` pure core — `capture` seals the project's rows + missions + leases + canonical `ps` view under sha256; `verify` refuses tampered files (`snapshot_digest_mismatch`); `canonical_ps` drops volatile live-evidence fields (`uptime_s`/`last_activity`/`state`/`attention`/probe); `diff_against` names every drifted seat field, added/missing seat, mission and lease difference; `restore_into` replaces only the project's rows (other projects untouched) and reverts missions/leases — plus `seat team snapshot take|restore|check|list` in `seat_supervisor_cli.py` (restore ledgers `team.snapshot.restored`; check exits 3 on drift like context-pack; live processes never touched); distinct from SC-T3-02 portable bundle export (snapshots never leave this host); 8 tests (snapshot→mutate→restore canonical ps identical to pre-mutation, drifted check exits 3 naming seat/mission/lease drift, removed-seat reinstatement, tamper + unknown refusals) |
| SC-T3-07 ✅ | Worktree-Per-Seat Execution | Heavy parallel stub-backed seats without file collisions | M/L | Preferred for large multi-seat work | ✅ DONE (core slice): plugin-owned `harness/worktrees.py` — per-seat Git worktree on branch `sabiroute/<project>/<seat>` under `.sabiroute/worktrees/<seat>` inside the SC-T6-05 workspace grant (resolve-based containment refuses escapes incl. `../evil` seat names); two seats edit concurrently with zero collisions (proved on a real tmp repo: same-name edits in both trees, main checkout untouched); merge-back refuses conflicts naming every conflicted file and aborts cleanly (`merge_conflict`), dirty merge refuses naming uncommitted files; teardown refuses dirty (`worktree_dirty`, each file named) and unmerged (`worktree_unmerged`, branch named) — work never silently discarded; git via injected runner (missing binary → `git_unavailable`, non-repo → `not_a_repo`, never a silent shared-checkout fallback); `seat worktree create/merge/teardown/list` (mutating, not degraded-safe) ledgering `worktree.created/merged/removed` events with merge sha; 8 tests on a real repo + refusal paths + flag-off enumeration row |
| SC-T3-08 ✅ | Elastic Team: Fork / Grow / Shrink | Change team size at runtime instead of editing spec and restarting everything | M | Grown seat appears in roster and completes a queued task; shrunk seat drains then exits cleanly; spec diff matches live roster | Related: SC-T3-07, SC-T8-04 | ✅ DONE (core slice): plugin-owned `harness/elastic.py` pure decision core — `plan_grow` (next planned seats not live, plan order, plan budget/guidance), `plan_fork` (clone a live row's manifest/model/profile/budget; duplicate→`seat_exists`, stopped source→`source_not_live`), `busy_blockers`/`require_idle` (live lease held or running task assigned ⇒ `seat_busy` naming every blocker; released/expired never block), `spec_roster_diff` (spec vs live names, every divergence named) — plus `seat team grow|fork|shrink|diff` in `seat_supervisor_cli.py` (mutating, not degraded-safe; grow resolves the manifest permission default, fork accepts `--model`; shrink calls `daemon.down` only when idle) ledgering `team.grown`/`team.forked`/`team.shrunk` events beside seat events; no spec file is ever edited; 10 tests (grown seat claims + completes a queued mission task with verified receipt, busy shrink refuses naming lease+task then drains to `down`, diff matches roster before/after, fork roster join + duplicate refusal, nothing-to-grow refusal) |
| SC-T4-07 ✅ | `wait` — block until an answer arrives, poll inbox (built on shipped T4-02 `wake_on_answer`/`ask_question`; reuse, not a new primitive) | messaging | asyncio | S | ✅ DONE: `seat wait <asker> --from <seat> --correlation-id <id> [--timeout-s N]` delegates to `wake_on_answer` verbatim (ask_timeout identity shared); 5 tests (round-trip via answer_question, timeout, seat_not_found, usage) + regression flag-off enumeration; §8 unfrozen by owner sequencing note, S-slice first |
| SC-T4-09 ✅ | Park / Unpark Idle Seat | Freeze an idle seat and its session — cheaper than stop, cleaner than burning budget | S | Parked stub seat resumes with context intact; unsupported provider refuses park by name; parked seat claims no queue work | Consumed by the SC-T8-06 enforcement half (auto-park, reason `budget_exhausted`); related: SC-T4-05, SC-T4-06 | ✅ DONE: `seat park/unpark <name> [--reason R]` SIGSTOP/SIGCONT the seat process group (`signal_group` on Pty+Fake handles); status `parked` outside LIVE_STATUSES (claims no work, excluded from restart via NO_RESTART_REASONS + seat_exit preservation); same pid/handle/journal/key intact on resume; `park_unsupported` typed refusal names the seat for non-up/no-handle providers; `down` still stops a parked seat; dashboard vocab parked→stopped; 7 tests + flag-off enumeration; NOT degraded-safe (needs live daemon) |
| SC-T4-10 | Declarative Workflow Specs | Multi-seat pipelines declared once — stages, handoffs, verification gates | L | A 3-seat workflow runs on stub seats; a failed verification gate halts in `needs_owner`; replaying the ledger reconstructs run state | Deferred until the queue/ask items land (SC-T4-01, SC-T4-02) | PROPOSED |
| SC-T4-11 ✅ | Steering / Refocus | Redirect a *running* seat mid-task and hand its baton to another seat | M | Refocused seat continues the same assignment from the packet; double-execution after refocus is impossible (fencing token advanced) | depends_on: SC-T4-01 (delivery), SC-T4-05 (lease fencing), SC-T1-08 (progress in the handoff packet) | ✅ DONE: plugin-owned `harness/refocus.py` — one locked transaction over the mission store: old holder's lease released (`lease.released`), task fencing generation advanced, fresh lease to the receiver (`lease.acquired` + `task.refocused` ledger events); `assert_fencing_current` refuses stale generations (`fenced_out`) so the previous holder cannot write after refocus — double execution impossible by construction; refusals named: `task_not_running` (non-running), `lease_required` (no live lease), `lease_expired`, `already_holder`; `seat refocus <mission> <task> --to <seat> [--as holder] [--ttl s]` (mutating, not degraded-safe): transport availability checked before commit, handoff packet (objective, task, previous holder's SC-T1-08 evidence-derived progress — phase/slices, never percentages — generation) delivered to the receiver's durable mailbox keyed by seat id while lease holders stay seat names; post-commit send failure refuses naming generation+lease for manual redelivery; 10 tests (atomicity, fencing, double-refocus to generation 2, CLI packet receipt, unknown-receiver no-move) + flag-off enumeration |
| SC-T6-07 ✅ | Watchdog + Heartbeat Supervisor | No silent seat death: the liveness loop that notices missed beats | M | Killed stub seat revived exactly once with reason recorded; second kill quarantines with reason visible in `ps`; owner-stopped seats are never revived | Related: digest rows on SC-T1-05; the SC-T8-06 budget breaker applies independently | ✅ DONE (core slice): plugin-owned `harness/watchdog.py` pure judgement core — `plan_watchdog` returns one verdict per seat (`ok|missed|revive|quarantine|skip`): heartbeat older than the stale threshold ⇒ `missed` (flag only, never kills); down seat with revivals left ⇒ `revive` (cap 1 via the row's new `watchdog_revivals` counter); revivals exhausted ⇒ `quarantine` (`needs_manual_intervention`, reason visible in `ps`); owner-stopped/parked and policy `none`/`manual` seats always `skip`; absent heartbeat evidence is honest `skip`/`ok`, never revived on absence — plus `seat watchdog check|tick|heartbeat` in `seat_supervisor_cli.py` (tick revives via `daemon.restart`, which now preserves `restart_policy` + `watchdog_revivals` across the re-up; ledgered `seat.watchdog_revived`/`seat.watchdog_quarantined`/`seat.heartbeat`; new row fields `watchdog_revivals` + `last_heartbeat_at` round-trip through `to_dict`/`from_dict`); 7 tests + flag-off enumeration row (killed seat revived exactly once with ledgered reason, second kill quarantines, owner-stopped never revived, heartbeat stamp refreshes verdicts) |
| SC-T6-08 ✅ | Proof Receipts per Run | Every completed task carries a verifiable receipt — conformance badges become evidence, not assertion | M | Receipt verifies against journal + gateway ledger; any tampered field fails verification; unverified outcomes cannot feed routing feedback | Shared primitive: consumed by SC-T3-04 completion receipts and SC-T8-07 feedback — build once, consumers reference receipt IDs | ✅ DONE: plugin-owned `harness/receipts.py` — `issue_receipt` binds journal evidence (seq/path/sha256/ts only, no free-form content) + gateway ledger evidence (`build_ledger` projection) under sha256 canonical digest = receipt_id; `verify_receipt` recomputes from current evidence (digest_tampered/journal_drift/ledger_drift named); `verified_for_feedback` gate refuses unverified receipts for SC-T8-07; round-trip via dict; 8 tests (verify, tamper x3, append-growth, content exclusion) |
| SC-T6-09 ✅ | Behavioural Scenario Library | Named scenarios (lifecycle, long sessions, diagnostics, handoff, keys) run against stub harnesses — the conformance floor must stay green | M | Every scenario passes; results named; stub harness remains a test double | Conformance floor: harness-facing changes keep scenarios green; new verbs add scenarios | ✅ DONE: plugin-owned `harness/scenarios.py` — 8 named scenarios over 5 families (lifecycle up/down/restart/park, messaging ask-answer + wait-timeout identity, diagnostics preflight/discover read-only, handshake handoff correlation, keys key_id-on-up) run by `run_scenario`/`run_all` over a fresh injected `fs008_support` harness each (isolation by construction, no network/db/wall-clock); per-step named pass/fail reported, never raised through; unknown id refuses naming the known set; 7 tests (registry families, all-pass, named steps, isolation counting, unknown refusal, sabotage reporting) |
| SC-T6-10 | Agent Images (Containerized Seats) | Reproducible, portable seat environments: a versioned image carrying harness + tools + skills | L | Fresh-host simulation: pull-by-digest → seat boots → smoke task passes; missing container tool refuses cleanly; mutable tags refused | depends_on: SC-T6-03 (sandbox backends), SC-T5-01 (skill packs) | PROPOSED |
| SC-T7-06 ✅ | ACP Registry Package | Discover ACP-compatible harnesses by the standard shape, for ecosystem interoperability | S | Fixture ACP harness listed in the catalogue; malformed descriptors refused with named reasons; existing entry-point discovery unchanged | depends_on: SC-T2-01 (plugin folder convention); SC-T7-05 trust gating sequences after this | ✅ DONE: new plugin-owned `harness/acp.py` — `acp.json` (or `plugin.json#acp`) descriptors validated by standard shape (id/name/version/protocol=acp/capabilities/command), malformed refused with named reasons (missing fields, wrong protocol, empty capabilities/command, unreadable, duplicate id), never breaking discovery; `folder_plugins`/`plugin_catalogue` carry `acp`/`acp_error` so fixture ACP harnesses list in the catalogue with `trust: ungated` (SC-T7-05 sequences later, no trust claim made); entry-point discovery (`discover_plugins`) untouched and asserted unchanged; 7 tests |
| SC-T8-10 ✅ | A2A Handoff / Fronting | Seats become callable by outside agents, and can delegate to them | M | Stub A2A peer receives a task and returns an artifact; result recorded with provenance and *not* auto-accepted; non-allowlisted peer refused | depends_on: SC-T8-08 artifact/handoff contracts (trust boundary differs: external/untrusted vs internal) | ✅ DONE (core slice): plugin-owned `harness/a2a_handoff.py` pure core — `plan_delegation` puts the SC-T8-08 envelope behind an allowlist gate: `peer_not_allowlisted` refused by name before anything is recorded; missing peer/artifact bytes/receipt refuse `usage` (unproven work never sealed); the allowlisted peer's returned artifact is digested and sealed into a T8-08 envelope with a `PeerResult`/`DelegationRecord` provenance record (peer, digest, receipt, timestamps) stored `unaccepted` — delegation never auto-accepts, acceptance stays `seat handoff accept` — plus `seat a2a delegate|list` (receipt defaults to the task's stored verified receipt; `a2a.delegated` ledgered with `state=unaccepted`; unwired deps fail closed) and `A2ASettings.peers` allowlist config with `validate_a2a_peers` refusing public/non-http peers at startup (ACP D-15-E/F posture: name from caller, URL from config only); flag-off enumeration updated; 7 tests (config posture, seal round-trip, gate refusal, unproven refusals, CLI delegate→list provenance, non-allowlisted records nothing, unproven task refused) |
| SC-T8-11 ✅ | Model-Divergence Detection | A seat *claims* model X; gateway logs prove what actually ran | S | Deliberate mismatch flagged in `ps` + dashboard with both values; matching seats silent; divergent runs excluded from routing feedback | feeds: SC-T8-07 (divergent runs excluded — producer, not consumer) | ✅ DONE: plugin-owned `model_divergence()` + `observed_models_for_seat()` in `seat_dashboard_view` (claim=row virtual_model; actual=requested_model/deployment joined from injected request log to telemetry samples by request_id; either side missing = honest unknown, never matching); every row carries model_divergence (list unknown, detail computes when evidence injected); 9 tests (matching/divergent/multi-model/unknown, join, dashboard detail+list) |

### 8.3 Counts and delivery-sequence notes (proposed, owner to approve)

- **Baseline items (§8.1):** 15, all APPROVED.
- **Standalone items (§8.2):** 17 — S: 5 (SC-T1-07, SC-T4-07, SC-T4-09, SC-T7-06, SC-T8-11);
  M: 10 (SC-T1-08, SC-T1-09, SC-T3-06, SC-T3-07, SC-T3-08, SC-T4-11, SC-T6-07, SC-T6-08, SC-T6-09,
  SC-T8-10); L: 2 (SC-T4-10, SC-T6-10). 5 + 10 + 2 = 17.
- **Merged pitches:** 4, recorded as slices of SC-T1-05, SC-T5-04, SC-T6-04 and SC-T8-06 — no new
  items, no duplicates, per the §4A.1 overlap verdicts.
- **Delivery-sequence notes (build spec §4A.1, owner to approve in build spec §8):** SC-T4-07
  `wait` and SC-T8-11 divergence detection are cheap early wins after T2; the SC-T6-04
  permission-queue slice gates any live `connect --exec` beyond stub seats; SC-T3-07
  worktree-per-seat lands before more than one seat edits one checkout; the SC-T8-06
  circuit-breaker half lands together with Cost Envelope accounting.
- **Status of this whole section:** PROPOSED. Nothing here is authorised for design, planning,
  build, review, or testing until the owner says SabiCrew is ready and explicitly authorizes a
  later implementation phase.
