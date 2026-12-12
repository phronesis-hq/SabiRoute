# FS-016: `sabicrew terminal open` — see/watch seats in windows (Tier 1 / SC-T1-01)

- **Status:** Accepted (2026-12-12, owner) — built and merged in PRs #153 (S1), #155 (S2), #158 (S3); `harness/terminal.py` + `tests/test_fs016_terminal.py`. Acceptance recorded in `docs/planning/APPROVALS.md` (FS-016 entry). Originally drafted 2026-12-12 as DRAFT for owner review.
- **Register item:** SC-T1-01 (`SABICREW_TIER_REGISTER.md` §4, Tier 1)
- **Owner request (verbatim):** "i realy want to see the UI here, i want to see how many seats we got on it ! open rig window command is : `rig terminal open "rig name" --window` what is that of sabicrew ? to access the UI dashboard of sabicrew"
- **Precedent (reference-only):** OpenRig `packages/cli/src/commands/terminal.ts` — `rig terminal open <name> [--window] [--split] [--view]` opens desktop/tmux windows tiled with a rig's seats. We borrow the *idea*, not the code.
- **Depends on:** FS-008 (supervisor + relay + attach, shipped), FS-014 (dashboard honesty rules, shipped), ADR-006 (local-only seats)

## Why this exists

Tier 1 shipped *counting* (`sabicrew ps` totals, dashboard Seats count). It did not ship *watching*: an operator still cannot open a window onto a running seat the way `rig terminal open --window` allows. `sabicrew attach <seat>` exists but attaches one seat, foreground, in the current terminal.

## What already exists (do not rebuild)

| Piece | Where | Reuse |
|---|---|---|
| PTY relay per seat (0600 unix socket, one client) | `harness/supervisor.py::_ensure_relay`, `_relay_path` | Terminal providers point panes at this socket |
| Attach command (tmux session named after seat, else degraded foreground) | `supervisor.py::attach`, `_attach` CLI | `terminal open` composes it N times |
| Seat roster + honest states | `supervisor.py::ps`, `ps_summary` (SC-T1-03) | Target resolution + absent-seat disclosure |
| Team spec (`sabicrew.yaml`) | `harness/team.py` | Open a whole team by name |

## Goals

1. `sabicrew terminal open <seat-or-team> [--window|--split]` opens one terminal window/pane per *running* seat, each connected to that seat's relay.
2. **Honest partial success:** seats that are stopped/failed/absent are named with their state (never silently skipped, never zero-filled); exit code distinguishes all-ok / partial / none.
3. Local-only (ADR-006): providers are tmux (Linux/macOS) first; desktop providers (cmux/herdr/Terminal.app/iTerm) are optional adapters behind the same interface, probed, never assumed.
4. No new daemon, no network surface: reuses the supervisor relay sockets; dashboard stays read-only.

## Non-goals

- Remote seats / multi-machine windows (ADR-006: seats run on this machine only).
- Replacing `attach` for a single seat (that verb stays).
- A TUI (SC-T1-04 remains an owner decision; this spec does not overturn FS-014).
- Controlling seats from the window (watch/input only, exactly what the relay already allows).

## 1. Command surface (proposed, owner to confirm)

```
sabicrew terminal open <seat-name> [--window|--split] [--json]
sabicrew terminal open <team-name> [--window|--split] [--json]   # team from sabicrew.yaml or roster
sabicrew terminal views [--json]                                  # list provider layouts (like rig terminal views)
```

- Default layout: tmux window with one pane per seat (matches today's `attach` provider).
- `--window`: new tmux window (or desktop window via optional provider) so the team has its own window.
- Positional name resolves in order: live seat → team in `sabicrew.yaml` → refused with candidates listed. Ambiguity is refused, never guessed.

## 2. Provider abstraction

```text
TerminalProvider (protocol)
  name: str                      # "tmux" | "cmux" | "herdr" | "terminal-app" | "none"
  available() -> bool            # probed: binary present / app running
  open(seats: list[SeatTerminal], *, layout) -> OpenResult
SeatTerminal = (seat_name, relay_path, cwd, state)
OpenResult   = opened: [names], refused: [(name, state_or_reason)], provider, layout
```

Selection: `--provider` if given (refused if unavailable, naming the probe result), else first available of tmux → desktop adapters → degraded foreground (one seat at a time, exactly today's `attach` fallback, labelled degraded).

## 3. Exit codes & output

| Code | Meaning |
|---|---|
| 0 | Every resolved seat opened |
| 3 | Partial: some opened, some refused (each refusal named with state) |
| 2 | Refused: unknown name / no provider / plane disabled / ambiguous name |
| 64 | Usage (bad flags) |

Text output mirrors `ps`: one line per seat (`opened <name> via tmux window` / `skipped <name>: stopped`), ending `terminal: opened=N refused=M provider=tmux`. `--json` emits the `OpenResult` object.

## 4. Build slices (each its own PR, proof-gated)

| Slice | Scope | Proof gate (Register SC-T1-01) |
|---|---|---|
| S1 | Provider protocol + tmux provider + single-seat open | Open one running stub seat; pane shows relay output; absent seat disclosed, exit 2 |
| S2 | Team resolution + `--window` layout + partial-success exit 3 | Demo team (SC-T3-01 fixture) opens N panes; one stopped seat → named refusal, exit 3 |
| S3 | `terminal views` + `--json` + optional desktop adapter probe | Views list matches probed providers; unavailable `--provider` refused by name |

## 5. Decisions for owner

1. tmux-first acceptable? (OpenRig defaults desktop; our local-only/relay design favours provider-agnostic tmux.)
2. `--split` (vs current terminal splits) in scope for S1, or defer to views (S3)?
3. Team name = `sabicrew.yaml` `name:` field — confirm.

---

# SC-T3-01 brief: team factory hardening (companion, for sequencing)

- **Register item:** SC-T3-01 (Tier 3). **Status:** brief only.
- **Already shipped (do not rebuild):** `sabicrew.yaml` format 1 parse/validate/plan/run (`harness/team.py`, 508 lines), supervisor `up/down/exec-team/export/import`, OpenRig import subset (`harness/openrig.py`).
- **Gap to close:** end-to-end demo proof — a 3-seat team (lead/impl/qa, mirroring OpenRig's `demo/rig.yaml` shape) that `up`s as a unit with partial-failure disclosure, then `down`s cleanly, exercised against the stub harness in tests.
- **Slices:** (a) demo fixture + lifecycle test; (b) partial-failure reporting polish (which seats up/down/failed, exit codes); (c) shared-context/prompts wiring if the fixture shows the seam.
- **Sequencing advise:** FS-016 S2 needs this demo team as its fixture — land the fixture first, then terminal-open.
