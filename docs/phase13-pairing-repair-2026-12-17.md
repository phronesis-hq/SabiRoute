# Phase 13 pairing repair, 2026-12-17

Remediation Wave 7, QA-02. The Phase 13 aggregate integrity check reported one
feature/outcome mismatch and one outcome with no snapshot. Both were being
carried as quarantined rows with no way to tell a repairable pair from a
genuinely unpaired one.

## The defect

`diagnostic_export_rows` pairs a feature snapshot with an outcome by list
position. Position is not identity. A row whose outcome belongs to a different
logical request, or to a different attempt of the same request, is placed
beside the wrong snapshot and only the quarantine reason records the
disagreement. Nothing refuses the pair, so a consumer that ignores the reason
field reads a mismatched pair as a valid one.

## The guard

`sabiroute.intelligence.dataset.pair_outcome_with_snapshot` accepts a pair only
when all of the following hold.

- A feature snapshot is present and validates against the current schema.
- The snapshot names the requested logical request and attempt.
- The outcome names the same logical request.
- The outcome names the same attempt number.
- The outcome carries a usable `success` or `failure` label.

Any other case raises `PairingRejected` with the named reasons. The function
never backfills a timestamp, never re-timestamps an outcome, and never repairs
a value it did not receive. `tests/test_dataset_quarantine_reasons.py` proves
the snapshot-less, wrong-request, wrong-attempt and unlabelled cases are
rejected, and that a missing timestamp stays missing.

## The repair tool

`scripts/repair_phase13_pairing.py` re-pairs a stored dataset from the
authoritative snapshots and reports what it could not repair.

```
PYTHONPATH=src ./.venv/bin/python scripts/repair_phase13_pairing.py \
    --output /tmp/phase13-pairs.json
```

It reads the usage table, pairs each attempt through the guard above, writes
the accepted pairs to the output file, and prints a report with the count of
accepted pairs, the count of unrepairable pairs, and a per-reason breakdown.
It exits 4 when any pair is unrepairable, so a scheduled run fails loudly
instead of reporting a clean pairing over a partial one. The artifact is
marked `training_authorized: false`.

## What was and was not run

The guard and its tests were run here. The repair tool was also exercised
end-to-end against a disposable PostgreSQL instance seeded with one sound pair
and one outcome naming a different request. It reported `pairs_accepted: 1`,
`pairs_unrepairable: 1` with reasons `feature_request_id_mismatch` and
`outcome_request_id_mismatch`, and exited 4. The mismatched row was reported,
not paired.

The tool was not run against the live Phase 13 store: no database holding the
Phase 13 rows is reachable from this leg. Running it there is the step that
converts the two quarantined rows into either a repaired pair or a named
unrepairable row.
