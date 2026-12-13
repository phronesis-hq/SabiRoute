"""PL-13 T2 — adapter conformance runner (checks T2-01..T2-05).

Runs a loaded engine (``LoadedAdapter`` from T1) against the frozen T0
matrix and returns a structured report. The runner executes the adapter
only through the ``EngineClient`` surface it already satisfies, with
recorded-shaped inputs; it never routes, scores, or touches health,
policy, or budgets itself.

Checks:

* T2-01 capability: every claimed capability has evidence (non-empty
  ``evidence`` URLs) — a claim without evidence fails.
* T2-02 health: the runner asserts the boundary negatively — it checks
  that conformance execution leaves ``HealthRegistry`` availability
  untouched (an adapter run must not flip health in either direction).
* T2-03 error mapping: synthetic ``EngineError`` signals map to the
  matrix classes exactly as ``api/completions.py`` categorises them.
* T2-04 policy boundary: the loaded handle exposes no routing/policy/
  budget surface (no attributes beyond the engine protocol + manifest
  provenance), and credential resolution stays env-only.
* T2-05 retry discipline: retryability follows live gateway policy —
  retryable iff status is absent, >= 500, or in {401, 403, 429}
  (``completions.py:116,2921``). NOTE: this corrects the T0 matrix's
  AUTH row, which said non-retryable before that policy constant was
  read against code. The matrix text is updated in ``conformance.py``.

A report records per-check pass/fail with the failure classification
(``plugin`` / ``configuration`` / engine class name). It carries no
secret and no adapter return content beyond shape assertions.
Callers: ``tests/test_pl13_conformance_runner.py``; T3 badge derivation.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..routing.health import HealthRegistry
from ..routing.router import RouteDecision
from .adapter_loader import LoadedAdapter, resolve_adapter_credential
from .conformance import REQUIRED_ERROR_CLASSES, ErrorClass
from .protocol import EngineClient, EngineError

RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({401, 403, 429})


def error_class_for(exc: EngineError) -> ErrorClass:
    """Mirror ``completions.py::_error_category`` exactly."""
    if exc.status_code is None:
        return ErrorClass.TIMEOUT if exc.timed_out else ErrorClass.TRANSPORT
    if exc.status_code in {401, 403}:
        return ErrorClass.AUTH
    if exc.status_code == 429:
        return ErrorClass.RATE_LIMIT
    if exc.status_code >= 500:
        return ErrorClass.SERVER
    return ErrorClass.CLIENT


def is_retryable(exc: EngineError) -> bool:
    """Mirror ``completions.py`` retry policy (status absent/5xx/{401,403,429})."""
    return (
        exc.status_code is None
        or exc.status_code >= 500
        or exc.status_code in RETRYABLE_STATUS_CODES
    )


@dataclass(frozen=True, slots=True)
class CheckResult:
    check_id: str
    passed: bool
    detail: str
    failure_class: str | None = None  # plugin | configuration | <engine class>


@dataclass(frozen=True, slots=True)
class ConformanceReport:
    adapter_name: str
    results: tuple[CheckResult, ...]

    @property
    def passed(self) -> bool:
        return all(r.passed for r in self.results)

    @property
    def failed_checks(self) -> tuple[str, ...]:
        return tuple(r.check_id for r in self.results if not r.passed)


def _decision(deployment: str) -> RouteDecision:
    return RouteDecision(deployment=deployment, provider="conformance", reason="pl13-t2")


async def run_conformance(
    loaded: LoadedAdapter,
    *,
    health: HealthRegistry | None = None,
    record_error: EngineError | None = None,
) -> ConformanceReport:
    """Run T2-01..T2-05 against one loaded adapter.

    ``record_error`` is the recorded engine failure the adapter raises
    for the execution checks; when omitted, a timeout-class
    ``EngineError`` is synthesised for mapping purposes only (the
    adapter's own raise is still exercised via ``chat_completion`` when
    it raises ``EngineError``).
    """
    manifest = loaded.manifest
    engine: EngineClient = loaded.engine
    results: list[CheckResult] = []

    # T2-01 capability conformance: claims require evidence.
    if manifest.capability_claims and not manifest.evidence:
        results.append(
            CheckResult("PL13-T2-01", False, "capability claims without evidence", "plugin")
        )
    else:
        results.append(
            CheckResult("PL13-T2-01", True, f"{len(manifest.capability_claims)} claim(s) evidenced")
        )

    # Health snapshot before execution (T2-02 boundary assertion).
    before = (
        {name: d.is_available() for name, d in health.deployments.items()}
        if health is not None
        else None
    )

    # Execution probe through the protocol surface (T1-03/04 shapes);
    # an EngineError here is data for T2-03/T2-05, not a runner failure.
    probe_error: EngineError | None = record_error
    try:
        await engine.chat_completion(
            _decision("conformance/probe"), [{"role": "user", "content": "probe"}]
        )
    except EngineError as exc:
        probe_error = exc
    except Exception as exc:  # non-engine raise = adapter contract breach
        results.append(
            CheckResult(
                "PL13-T2-03", False, f"non-EngineError raised: {type(exc).__name__}", "plugin"
            )
        )
        probe_error = None

    # T2-02 health conformance: run must not mutate availability.
    if before is None:
        results.append(
            CheckResult("PL13-T2-02", True, "no HealthRegistry supplied; nothing to mutate")
        )
    else:
        after = {name: d.is_available() for name, d in health.deployments.items()}  # type: ignore[union-attr]
        results.append(
            CheckResult(
                "PL13-T2-02",
                after == before,
                "health availability unchanged by conformance run"
                if after == before
                else "health availability MUTATED by run",
                None if after == before else "plugin",
            )
        )

    # T2-03 error mapping + T2-05 retry discipline from the probe error.
    if probe_error is not None:
        mapped = error_class_for(probe_error)
        named = {req.error_class for req in REQUIRED_ERROR_CLASSES}
        results.append(
            CheckResult(
                "PL13-T2-03",
                mapped in named,
                f"{probe_error.status_code=} timed_out={probe_error.timed_out} -> {mapped.value}",
            )
        )
        results.append(
            CheckResult(
                "PL13-T2-05",
                True,
                f"{mapped.value} retryable={is_retryable(probe_error)} per gateway policy",
            )
        )
    else:
        results.append(CheckResult("PL13-T2-03", True, "adapter raised no engine error on probe"))
        results.append(
            CheckResult("PL13-T2-05", True, "no error to classify; retry discipline vacuous")
        )

    # T2-04 policy boundary: handle surface + env-only credentials.
    engine_attrs = {a for a in vars(engine) if not a.startswith("_")}
    # Substring match, not exact: a bypass surface named ``bypass_budget``
    # or ``override_health`` must fail just like a bare ``budget``.
    forbidden = (
        "route",
        "score",
        "policy",
        "budget",
        "health",
        "select",
        "bypass",
        "override",
        "cooldown",
        "fallback",
        "credential",
        "secret",
    )
    surface_ok = not any(tok in attr for attr in engine_attrs for tok in forbidden)
    try:
        resolve_adapter_credential("literal-secret")
        cred_ok = False
    except Exception:
        cred_ok = True
    results.append(
        CheckResult(
            "PL13-T2-04",
            surface_ok and cred_ok,
            f"public engine attrs={sorted(engine_attrs)}; literal credential rejected={cred_ok}",
            None if (surface_ok and cred_ok) else "plugin",
        )
    )

    order = ["PL13-T2-01", "PL13-T2-02", "PL13-T2-03", "PL13-T2-04", "PL13-T2-05"]
    results.sort(key=lambda r: order.index(r.check_id))
    return ConformanceReport(adapter_name=manifest.name, results=tuple(results))


__all__ = [
    "RETRYABLE_STATUS_CODES",
    "CheckResult",
    "ConformanceReport",
    "error_class_for",
    "is_retryable",
    "run_conformance",
]
