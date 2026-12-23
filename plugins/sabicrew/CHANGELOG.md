# SabiCrew Changelog

Per-plugin history for `sabicrew`. Release notes live in
[`releases/`](releases/); this file is the short index.

## Unreleased

- Fix: the standalone `sabicrew` console script refused every host verb
  (`sabicrew: sabicrew host not configured ...`) because nothing called
  `sabiroute.seat_host.configure_standalone` at CLI startup. It now lazily
  asks an installed `sabiroute` gateway to wire the host shim before
  dispatching to the seat CLI; a distribution-only install still refuses
  closed with exit 2.
- Fix: in-tree `sabicrew --version` now prints `sabicrew <version>` instead
  of the seat usage text.
- Fix: `sabicrew connect --exec` now reads the supervisor daemon's real
  approvals file (`state/supervisor/supervisor.json`), so an `allow-once` /
  `allow-session` answered with `sabicrew approve answer` opens the gate.
- README: literal clean-venv install/verify/quick-use commands, permissions,
  troubleshooting and source-file links.

## 0.1.0

- Initial in-tree plugin release (backfilled 2026-12-12, Tier 2 / SC-T2-02).
- Registered via entry point `sabiroute.harness_plugins`, API version 1.
- Seat connect (dry-run + `--exec`), headless `--message`, supervisor verbs,
  seat dashboard APIs. See [releases/v0.1.0.md](releases/v0.1.0.md).
