# Security Operations Note

Build agents must run the `chef-p-security-toolkit` SCAN mode (`security review this repo`)
before declaring any phase complete and before making any production-readiness claim.

Run HUNT mode before the Phase 20 gate.

When asked "my provider key may be exposed", the documented response is to use the toolkit's
INCIDENT mode.

Skipped scanners must be reported as **SKIPPED**, never as clean. A passing gate must list which
tools ran.
