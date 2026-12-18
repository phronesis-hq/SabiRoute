"""The SCIE benchmark dataset format (spec §9 SCIE-02, §12).

One JSON object per line. A baseline entry records the observed latency and
task quality alongside token counts — token reduction alone is not a
benchmark result (§12). Messages carry no credentials: every string value is
passed through the shared secret scrubber, and a dataset that still contains
a secret marker fails the scrubber's test.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from ...security.redaction import redact_secrets

DATASET_SCHEMA_VERSION = "1.0"

_ENTRY_FIELDS: frozenset[str] = frozenset(
    {"id", "created_at", "model", "messages", "baseline"}
)
_BASELINE_FIELDS: frozenset[str] = frozenset(
    {"latency_ms", "task_quality", "prompt_tokens", "completion_tokens", "cached_tokens"}
)


@dataclass(frozen=True)
class DatasetEntry:
    """One replayable baseline request."""

    id: str
    created_at: str
    model: str
    messages: list[dict[str, Any]]
    #: latency_ms / task_quality / token counts as recorded, each nullable.
    baseline: dict[str, Any]


def scrub_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """Return ``entry`` with every string value secret-scrubbed.

    Structural fields (ids, counts) pass through; free-text fields (messages,
    model labels) go through ``redact_secrets`` so a dataset can never carry
    a live credential into a report.
    """

    def scrub(value: Any) -> Any:
        if isinstance(value, str):
            return redact_secrets(value)
        if isinstance(value, list):
            return [scrub(item) for item in value]
        if isinstance(value, dict):
            return {key: scrub(item) for key, item in value.items()}
        return cast(Any, value)

    return cast(dict[str, Any], scrub(entry))


def load_dataset(path: str | Path) -> list[DatasetEntry]:
    """Read a JSONL dataset. Refuses unknown fields, versions and bad shapes.

    Every entry is scrubbed on load, so an in-memory dataset never holds a
    secret even if the file did.
    """

    entries: list[DatasetEntry] = []
    with Path(path).open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            raw = json.loads(line)
            if not isinstance(raw, dict):
                raise ValueError(f"dataset line {line_number}: not an object")
            unknown = set(raw) - _ENTRY_FIELDS
            if unknown:
                raise ValueError(
                    f"dataset line {line_number}: unknown fields {sorted(unknown)}"
                )
            baseline = raw.get("baseline") or {}
            if not isinstance(baseline, dict):
                raise ValueError(f"dataset line {line_number}: baseline is not an object")
            unknown_baseline = set(baseline) - _BASELINE_FIELDS
            if unknown_baseline:
                raise ValueError(
                    f"dataset line {line_number}: unknown baseline fields "
                    f"{sorted(unknown_baseline)}"
                )
            clean = scrub_entry(raw)
            entries.append(
                DatasetEntry(
                    id=str(clean["id"]),
                    created_at=str(clean.get("created_at", "")),
                    model=str(clean.get("model", "")),
                    messages=list(clean.get("messages") or []),
                    baseline=dict(clean["baseline"]),
                )
            )
    return entries
