"""Re-pair Phase 13 outcomes with their authoritative feature snapshots.

The Phase 13 aggregate integrity check found one feature/outcome mismatch and
one outcome with no snapshot. This tool rebuilds the pairing from the stored
snapshots instead of pairing by position. A pair is accepted only when the
outcome names the same logical request and the same attempt as the snapshot it
is placed beside. Everything else is reported as unrepairable, with the reason,
and is never given a timestamp it did not carry.

The output is a diagnostic pairing artifact for human review. It is not a
training dataset and it never authorizes training.
"""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

from sabiroute.intelligence.dataset import (
    PairingRejected,
    pair_outcome_with_snapshot,
    read_usage_events,
)


def _repair(events: list[dict[str, Any]]) -> dict[str, Any]:
    accepted: list[dict[str, Any]] = []
    unrepairable: list[dict[str, Any]] = []
    reason_counts: Counter[str] = Counter()
    for event in events:
        request_id = str(event.get("request_id", ""))
        features = event.get("pre_routing_features") or []
        outcomes = event.get("routing_decisions") or []
        for index in range(max(len(features), len(outcomes))):
            attempt_index = index + 1
            raw_feature = features[index] if index < len(features) else None
            raw_outcome = outcomes[index] if index < len(outcomes) else None
            try:
                feature, outcome = pair_outcome_with_snapshot(
                    request_id, attempt_index, raw_feature, raw_outcome
                )
            except PairingRejected as rejected:
                reason_counts.update(rejected.reasons)
                unrepairable.append(
                    {
                        "request_id": request_id,
                        "attempt_index": attempt_index,
                        "reasons": list(rejected.reasons),
                        "has_snapshot": raw_feature is not None,
                        "has_outcome": raw_outcome is not None,
                    }
                )
                continue
            accepted.append(
                {
                    "request_id": request_id,
                    "attempt_index": attempt_index,
                    "feature": feature.model_dump(mode="json"),
                    "outcome": outcome,
                }
            )
    return {
        "pairing_source": "authoritative stored feature snapshots",
        "events_read": len(events),
        "pairs_accepted": len(accepted),
        "pairs_unrepairable": len(unrepairable),
        "unrepairable_reason_counts": dict(sorted(reason_counts.items())),
        "unrepairable": unrepairable,
        "pairs": accepted,
        "training_authorized": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url",
        help="connection string; defaults to DATABASE_URL from .env or the environment",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="write the repaired pairing artifact here; omit to print the report only",
    )
    args = parser.parse_args()
    database_url = args.database_url or {
        **dotenv_values(".env"),
        **os.environ,
    }.get("DATABASE_URL")
    if not database_url:
        parser.error("DATABASE_URL is required; no connection value will be displayed")

    report = _repair(read_usage_events(str(database_url)))
    if args.output is not None:
        args.output.write_text(
            json.dumps(report, indent=2, sort_keys=True, default=str) + "\n",
            encoding="utf-8",
        )
        report = {key: value for key, value in report.items() if key != "pairs"}
        report["output"] = str(args.output)
    print(json.dumps(report, indent=2, sort_keys=True, default=str))
    if report["pairs_unrepairable"]:
        raise SystemExit(4)


if __name__ == "__main__":
    main()
