from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Metrics:
    requests_total: int = 0
    requests_successful: int = 0
    requests_failed: int = 0
    requests_rate_limited: int = 0
    decision_record_write_failures: int = 0
    cost_currency_mismatch: int = 0
    exporter_dropped_total: int = 0
    _by_model: dict[str, int] = field(default_factory=dict)

    def record_request(self, model: str) -> None:
        self.requests_total += 1
        self._by_model[model] = self._by_model.get(model, 0) + 1

    def record_decision_record_write_failure(self) -> None:
        """Count a decision record the fail-soft writer could not store.

        FS-002 requires the gap to increment a metric instead of vanishing:
        the request still succeeds, but the queryable projection is missing.
        """
        self.decision_record_write_failures += 1

    def record_cost_currency_mismatch(self) -> None:
        """Count a request whose cost could not be stated in one unit.

        FS-003 catspec line 132: when a deployment's currency disagrees with
        the config default the row's cost is unknown and the mismatch is
        counted, so the reconciliation work has a size.
        """
        self.cost_currency_mismatch += 1

    def record_exporter_drop(self) -> None:
        """PL3-T3-02: a span the exporter could not emit, counted."""
        self.exporter_dropped_total += 1

    def record_success(self) -> None:
        self.requests_successful += 1

    def record_failure(self) -> None:
        self.requests_failed += 1

    def record_rate_limited(self) -> None:
        """Count one authenticated client request rejected before provider routing."""
        self.requests_rate_limited += 1

    def snapshot(self) -> dict[str, int | dict[str, int]]:
        return {
            "requests_total": self.requests_total,
            "requests_successful": self.requests_successful,
            "requests_failed": self.requests_failed,
            "requests_rate_limited": self.requests_rate_limited,
            # FS-002: a counter no surface reports is the same silent gap the
            # fail-soft writer was rejected for. /admin/metrics serves this.
            "decision_record_write_failures": self.decision_record_write_failures,
            "cost_currency_mismatch": self.cost_currency_mismatch,
            "exporter_dropped_total": self.exporter_dropped_total,
            "requests_by_model": dict(self._by_model),
        }
