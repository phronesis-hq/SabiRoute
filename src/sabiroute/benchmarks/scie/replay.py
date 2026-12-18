"""Baseline replay runner (spec §9 SCIE-02, §12).

Replays dataset entries locally — no credentials, no provider calls — and
reports latency and task quality alongside token counts. An estimate that
cannot be made (multimodal and other fail-closed shapes) is recorded as
``None``, never as a number.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ...context_intelligence.token_accounting import TokenEstimator
from .dataset import DatasetEntry


@dataclass(frozen=True)
class ReplayRow:
    entry_id: str
    estimated_input_tokens: int | None
    estimate_error: str | None
    baseline_latency_ms: float | None
    baseline_task_quality: float | None
    baseline_prompt_tokens: int | None
    baseline_cached_tokens: int | None


@dataclass(frozen=True)
class ReplayReport:
    rows: tuple[ReplayRow, ...]

    def as_dict(self) -> dict[str, Any]:
        latency = [r.baseline_latency_ms for r in self.rows if r.baseline_latency_ms is not None]
        quality = [
            r.baseline_task_quality
            for r in self.rows
            if r.baseline_task_quality is not None
        ]
        tokens = [
            r.estimated_input_tokens
            for r in self.rows
            if r.estimated_input_tokens is not None
        ]
        return {
            "entries": len(self.rows),
            "estimated_input_tokens_total": sum(tokens) if tokens else None,
            "baseline_latency_ms_avg": (sum(latency) / len(latency)) if latency else None,
            "baseline_task_quality_avg": (sum(quality) / len(quality)) if quality else None,
            "rows": [
                {
                    "id": r.entry_id,
                    "estimated_input_tokens": r.estimated_input_tokens,
                    "estimate_error": r.estimate_error,
                    "baseline_latency_ms": r.baseline_latency_ms,
                    "baseline_task_quality": r.baseline_task_quality,
                    "baseline_prompt_tokens": r.baseline_prompt_tokens,
                    "baseline_cached_tokens": r.baseline_cached_tokens,
                }
                for r in self.rows
            ],
        }


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def replay_dataset(
    entries: list[DatasetEntry], estimator: TokenEstimator
) -> ReplayReport:
    """Estimate each entry's input tokens and pair it with its baseline.

    Fail-closed estimates are kept as errors: the report says which entries
    could not be estimated instead of dropping or zeroing them.
    """

    rows: list[ReplayRow] = []
    for entry in entries:
        estimate: int | None = None
        error: str | None = None
        try:
            estimate = estimator.estimate(entry.messages)
        except Exception as exc:  # noqa: BLE001 — recorded, never raised
            error = type(exc).__name__
        baseline = entry.baseline
        rows.append(
            ReplayRow(
                entry_id=entry.id,
                estimated_input_tokens=estimate,
                estimate_error=error,
                baseline_latency_ms=_number(baseline.get("latency_ms")),
                baseline_task_quality=_number(baseline.get("task_quality")),
                baseline_prompt_tokens=(
                    int(baseline["prompt_tokens"])
                    if isinstance(baseline.get("prompt_tokens"), int)
                    else None
                ),
                baseline_cached_tokens=(
                    int(baseline["cached_tokens"])
                    if isinstance(baseline.get("cached_tokens"), int)
                    else None
                ),
            )
        )
    return ReplayReport(rows=tuple(rows))
