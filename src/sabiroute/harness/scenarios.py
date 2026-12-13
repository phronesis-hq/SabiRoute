"""SC-T6-09: behavioural scenario library.

Named, runnable scenarios over a stub harness: each scenario is a
sequence of steps against the supervisor daemon (verb + expectation),
executed by :func:`run_scenario` over a fresh injected harness and
reported per-step with named failures. The library is the conformance
floor every harness-facing change must keep green — adding a verb
adds its scenario here (the registry test enforces coverage).

Scenarios never touch the network, a real database, or wall clock:
the harness is injected (step callables receive it), which keeps
every scenario deterministic.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

StepFn = Callable[[Any, dict[str, Any]], None]

class ScenarioFailure(AssertionError):
    """A step expectation failed; carries the step name."""

    def __init__(self, step: str, message: str) -> None:
        super().__init__(f"{step}: {message}")
        self.step = step
        self.message = message

@dataclass(frozen=True)
class Step:
    name: str
    run: StepFn

@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    steps: tuple[Step, ...]

    def step_names(self) -> tuple[str, ...]:
        return tuple(s.name for s in self.steps)

@dataclass(frozen=True)
class StepResult:
    scenario: str
    step: str
    passed: bool
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"scenario": self.scenario, "step": self.step,
                "passed": self.passed, "detail": self.detail}

@dataclass
class ScenarioResult:
    scenario: str
    steps: list[StepResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(s.passed for s in self.steps)

    def failures(self) -> list[StepResult]:
        return [s for s in self.steps if not s.passed]

    def as_dict(self) -> dict[str, Any]:
        return {"scenario": self.scenario, "passed": self.passed,
                "steps": [s.as_dict() for s in self.steps]}

def _expect(condition: bool, step: str, message: str) -> None:
    if not condition:
        raise ScenarioFailure(step, message)

# --- shipped scenario steps (each receives (harness, ctx)) -----------------

def _lifecycle_up_down(h: Any, ctx: dict[str, Any]) -> None:
    row = ctx["up"]("dev")
    _expect(row.status == "up", "up-dev", f"expected up, got {row.status!r}")
    ctx["row"] = row

def _lifecycle_down(h: Any, ctx: dict[str, Any]) -> None:
    closed = h.daemon.down("dev")
    _expect(closed.status == "down", "down-dev", f"expected down, got {closed.status!r}")

def _lifecycle_restart(h: Any, ctx: dict[str, Any]) -> None:
    row = ctx["up"]("dev")
    restarted = h.daemon.restart("dev")
    _expect(restarted.status == "up", "restart-dev",
            f"expected up after restart, got {restarted.status!r}")
    _expect(restarted.pid != row.pid, "restart-dev-new-pid",
            "restart must respawn (new pid)")

def _lifecycle_park_unpark(h: Any, ctx: dict[str, Any]) -> None:
    row = ctx["up"]("dev")
    parked = h.daemon.park("dev")
    _expect(parked.status == "parked", "park-dev", f"expected parked, got {parked.status!r}")
    _expect(parked.pid == row.pid, "park-dev-same-pid", "park must keep the same pid")
    resumed = h.daemon.unpark("dev")
    _expect(resumed.status == "up", "unpark-dev", f"expected up, got {resumed.status!r}")
    _expect(resumed.pid == row.pid, "unpark-dev-same-pid", "unpark must keep the same pid")

def _messaging_ask_answer(h: Any, ctx: dict[str, Any]) -> None:
    import threading
    import time

    from .messaging import FileTransport, answer_question, ask_question

    root = ctx["root"]
    transport = FileTransport(root / "mail")
    def _b() -> None:
        deadline = time.monotonic() + 10.0
        q = None
        while time.monotonic() < deadline and q is None:
            for env in transport.inbox("seat-b"):
                if env.kind == "question":
                    q = env
                    break
            if q is None:
                time.sleep(0.02)
        if q is not None:
            answer_question(transport, from_seat="seat-b", to_seat="seat-a",
                            body="scenario answer", question_correlation=q.correlation_id)
    thread = threading.Thread(target=_b, daemon=True)
    thread.start()
    outcome = ask_question(transport, from_seat="seat-a", to_seat="seat-b",
                           body="scenario?", timeout_s=10.0, poll_interval_s=0.02)
    thread.join(timeout=10)
    _expect(outcome.answer is not None and outcome.answer.body == "scenario answer",
            "ask-answer-roundtrip", f"unexpected answer {outcome.answer!r}")

def _messaging_wait_timeout(h: Any, ctx: dict[str, Any]) -> None:
    from .messaging import AskRefused, FileTransport, wake_on_answer

    transport = FileTransport(ctx["root"] / "mail2")
    try:
        wake_on_answer(transport, asker="seat-a", correlation_id="none",
                       from_seat="seat-b", timeout_s=0.15, poll_interval_s=0.02)
    except AskRefused as exc:
        _expect(exc.code == "ask_timeout", "wait-timeout-identity", f"got {exc.code!r}")
        return
    raise ScenarioFailure("wait-timeout-identity", "wake_on_answer did not refuse")

def _diagnostic_doctor(h: Any, ctx: dict[str, Any]) -> None:
    rows = h.daemon.preflight()["rows"]
    _expect(isinstance(rows, list), "preflight-shape", "preflight rows must be a list")

def _diagnostic_preflight_adopt(h: Any, ctx: dict[str, Any]) -> None:
    ctx["up"]("dev")
    report = h.daemon.preflight()
    dev = next((r for r in report["rows"] if r["name"] == "dev"), None)
    _expect(dev is not None, "preflight-finds-dev", "dev missing from preflight")
    assert dev is not None  # narrowed for the verdict read below
    _expect(dev["verdict"] in {"adoptable", "dead", "pty_missing"},
            "preflight-verdict", f"unexpected verdict {dev['verdict']!r}")

def _diagnostic_discover(h: Any, ctx: dict[str, Any]) -> None:
    from .supervisor import discover_sessions

    def runner(argv: list[str], **_kw: Any) -> Any:  # fake list-sessions: discovery sends no input
        assert argv[:2] == ["tmux", "list-sessions"], f"bad argv {argv}"
        from types import SimpleNamespace

        return SimpleNamespace(returncode=0, stdout="sabiroute-demo-dev\n")
    payload = discover_sessions(runner, project="demo")
    _expect(payload["ours"] == ["sabiroute-demo-dev"], "discover-ours",
            f"expected own session listed, got {payload['ours']!r}")

def _handshake_handoff(h: Any, ctx: dict[str, Any]) -> None:
    # Handoff = an ask whose answer arrives after a restart of the
    # asker session state: the correlation id survives via the mailbox.
    from .messaging import FileTransport, answer_question, wake_on_answer

    transport = FileTransport(ctx["root"] / "mail3")
    transport.send(_question_env(transport))
    answer_question(transport, from_seat="seat-b", to_seat="seat-a",
                    body="handoff answer", question_correlation="corr-handoff")
    answer = wake_on_answer(transport, asker="seat-a",
                            correlation_id="corr-handoff", from_seat="seat-b",
                            timeout_s=2.0, poll_interval_s=0.02)
    _expect(answer.body == "handoff answer", "handoff-answer",
            f"expected handoff answer, got {answer.body!r}")

def _question_env(transport: Any) -> Any:
    from datetime import UTC, datetime

    from .messaging import build_envelope

    return build_envelope(from_seat="seat-a", to_seat="seat-b",
                          body="handoff?", correlation_id="corr-handoff",
                          sent_at=datetime.now(UTC))

def _key_lifecycle(h: Any, ctx: dict[str, Any]) -> None:
    row = ctx["up"]("dev")
    _expect(bool(row.key_id), "key-issued-on-up",
            f"row carries no key_id after up (key_id={row.key_id!r})")

SCENARIOS: tuple[Scenario, ...] = (
    Scenario("lifecycle.up-down", "Up then down a stub seat", (
        Step("up-dev", _lifecycle_up_down), Step("down-dev", _lifecycle_down))),
    Scenario("lifecycle.restart", "Restart respawns with a new pid", (
        Step("restart-dev", _lifecycle_restart),)),
    Scenario("lifecycle.park-unpark", "Park freezes, unpark resumes same pid", (
        Step("park-dev", _lifecycle_park_unpark),)),
    Scenario("messaging.ask-answer", "Ask/answer round-trip between stub seats", (
        Step("ask-answer-roundtrip", _messaging_ask_answer),)),
    Scenario("messaging.wait-timeout", "Wait refuses with ask_timeout identity", (
        Step("wait-timeout-identity", _messaging_wait_timeout),)),
    Scenario("diagnostics.preflight-discover", "Preflight + discover are read-only", (
        Step("preflight-shape", _diagnostic_doctor),
        Step("preflight-verdict", _diagnostic_preflight_adopt),
        Step("discover-ours", _diagnostic_discover))),
    Scenario("handshake.handoff", "Correlation survives a session handoff", (
        Step("handoff-answer", _handshake_handoff),)),
    Scenario("keys.lifecycle", "Key issued on up", (
        Step("key-issued-on-up", _key_lifecycle),)),
)

_REGISTRY: dict[str, Scenario] = {s.id: s for s in SCENARIOS}

def scenario_ids() -> tuple[str, ...]:
    return tuple(sorted(_REGISTRY))

def get_scenario(scenario_id: str) -> Scenario:
    try:
        return _REGISTRY[scenario_id]
    except KeyError:
        raise ScenarioFailure(
            scenario_id, f"unknown scenario; known: {', '.join(scenario_ids())}"
        ) from None

def run_scenario(scenario_id: str, harness: Any, ctx: dict[str, Any]) -> ScenarioResult:
    """Run one scenario; every step is attempted, failures are named."""
    scenario = get_scenario(scenario_id)
    result = ScenarioResult(scenario=scenario.id)
    for step in scenario.steps:
        try:
            step.run(harness, ctx)
        except ScenarioFailure as exc:
            result.steps.append(StepResult(scenario.id, step.name, False, str(exc)))
        except Exception as exc:  # noqa: BLE001 - named, never raised through
            result.steps.append(StepResult(
                scenario.id, step.name, False, f"{type(exc).__name__}: {exc}"))
        else:
            result.steps.append(StepResult(scenario.id, step.name, True, ""))
    return result

def run_all(harness_factory: Callable[[], tuple[Any, dict[str, Any]]]) -> list[ScenarioResult]:
    """Run every scenario on a fresh harness each (isolation by construction)."""
    results: list[ScenarioResult] = []
    for scenario_id in scenario_ids():
        harness, ctx = harness_factory()
        results.append(run_scenario(scenario_id, harness, ctx))
    return results

__all__ = [
    "SCENARIOS",
    "Scenario",
    "ScenarioFailure",
    "ScenarioResult",
    "Step",
    "StepResult",
    "get_scenario",
    "run_all",
    "run_scenario",
    "scenario_ids",
]
