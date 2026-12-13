"""Phase 61 (D13 production-readiness gate): load drill + backup/restore drill.

A gate report is evidence, not a vibe: concurrent-load outcome counts
with latency percentiles, and a backup→restore round-trip on a real
SQLite file (queue store shape) proving bytes-on-disk survive. Nothing
here runs at gateway boot; operators/CI invoke it explicitly.
"""

from .gate import GateReport, backup_restore_drill, run_load_drill

__all__ = ["GateReport", "backup_restore_drill", "run_load_drill"]
