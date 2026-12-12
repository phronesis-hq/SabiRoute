# Harness Plane planning pack

**What this is.** A plan to let SabiRoute users run **any coding harness with any model** through one control plane (working name *SabiCrew*) — see [SABICREW_PLUGIN_BOUNDARY.md](SABICREW_PLUGIN_BOUNDARY.md) for the plugin registration, discovery and inside/outside boundary: a declarative harness manifest, per-seat ephemeral keys, wire-level telemetry, safe configuration isolation, and interop with OpenRig. It was written after a hands-on teardown of OpenRig (Apache-2.0, commit `be696ea`), and follows the same document pattern as the earlier planning pack.

**Where it goes.** Unzip at the SabiRoute repository root. It only adds the folder `docs/planning/harness-plane/` and overwrites nothing. Commit it on its own, by path.

## Precedence
`owner decisions > accepted ADR/FS (including ADR-002, FS-007) > HARNESS_PLANE_SCOPE.md > SCOPE_v1.md and the rest of docs/planning > reference/`.
Everything here is **Proposed** until you sign `APPROVALS_ADDENDUM.md`. If a document here disagrees with the code, the code wins and the document is corrected.

## Index
| File | Job |
|---|---|
| `HARNESS_PLANE_SCOPE.md` | What to build, decisions D-07 to D-12, queue items R-0 to R-6, sequencing, demo, proof gates |
| `ADR-002_harness_plane_architecture.md` | Architecture decision, rules, threat model |
| `HARNESS_MANIFEST_SPEC_v1.md` | Normative manifest format |
| `FS-007_harness_connect.md` | Buildable spec for R-1, R-2, R-2b |
| `FS-008_seat_supervisor_and_team_spec.md` | Outline for R-3 to R-5 (supervisor, team spec, OpenRig interop) |
| `FS-009_registry_and_conformance_badges.md` | Spec for R-6 (registry, conformance badges) — phase 39 |
| `ADR-003_tool_call_firewall.md` | Controlled MCP proxy — phase 40 |
| `ADR-004_seat_messaging_and_queues.md` | L-6: integrate OpenRig transport, build only the envelope — phase 45, **Proposed** |
| `FS-014_seat_dashboard.md` | L-7: extend the read-only web dashboard, no TUI — phase 46, **Proposed** |
| `ADR-005_sandboxed_execution_platforms.md` | L-8: declare isolation and refuse, do not build a sandbox — phase 47, **Proposed** |
| `ADR-006_remote_hosts_for_seats.md` | L-9: defer remote seats, record the preconditions — phase 48, **Proposed** |
| `ADR-007_queue_scheduler_integration.md` | SC-T8-04: supervisor owns seat lifecycle/ordering/admission; P-7 stays the request scheduler — **Accepted** (decision slice) |
| `reference/OPENRIG_TEARDOWN.md` | Evidence-based teardown of OpenRig |
| `reference/HARNESS_COMPAT_MATRIX.md` | How each harness connects to a gateway, with verification status |
| `manifests/examples/` | Three illustrative manifests (all `untested`) |
| `tools/` | Reference validator and its 19 tests, board merge tool, updated conductor command |
| `BOARD_ADDENDUM.md`, `APPROVALS_ADDENDUM.md` | Status rows and sign-off checklists |
| `prompts/20_planner_gpt_handoff.md` | Prompt for your planner GPT |
| `prompts/21_harness_discovery_for_claude_code.md` | Read-only R-0 task for Claude Code |
| `prompts/22_campaign_kickoff_v2.md` | Build Conductor kickoff covering both packs, with a note for your lead |
| `discovery/` | Output folder for R-0 |

## Next steps
1. Give `prompts/20_planner_gpt_handoff.md` to your planner GPT with the attachments it lists. Bring back its files; they should be audited before you build from them.
2. Run `prompts/21_harness_discovery_for_claude_code.md` in Claude Code (read-only) to produce `discovery/R0-discovery.md`.
3. Decide D-07 to D-12 and sign `APPROVALS_ADDENDUM.md`.
4. Merge the board rows: `python3 docs/planning/harness-plane/tools/merge_board.py` (dry run), then `--apply`.
5. Update the conductor: diff `tools/sabi-build.v3.md` against `.claude/commands/sabi-build.md` and replace if you agree.
6. Do not start R-1 until FS-001 K-1 (`GET /v1/models`) is done and R-0 has revised the estimates.

## Check the tooling yourself
```
python3 docs/planning/harness-plane/tools/test_validate_manifest.py     # 19 tests, needs PyYAML
python3 docs/planning/harness-plane/tools/validate_manifest.py docs/planning/harness-plane/manifests/examples/*.yaml
```

## Gateway boundary

The gateway does not own the agent fleet. See [TBR-11 fleet boundary confirmation](../TBR-11_fleet_boundary_confirmation.md) for the accepted boundary: setup templates and `/v1/*` are the supported interfaces; no fleet config, routes or DB tables live in the gateway.
