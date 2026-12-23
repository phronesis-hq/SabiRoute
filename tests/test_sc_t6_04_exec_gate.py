"""SC-T6-04 (gate slice): ``seat connect --exec`` requires approval.

Proof bar: without a live allow-once/allow-session approval row
for the seat+action, ``connect --exec`` refuses
``approval_required`` before any key is issued or home written;
a pending or denied or expired row does not open the gate; an
allowed row opens it (the run proceeds to the runner).
"""

from __future__ import annotations

from datetime import UTC, timedelta

import pytest

import sabiroute.seat_cli as seat_cli
from sabiroute.harness.approvals import expire_stale, plan_answer, plan_request
from sabiroute.seat_cli import CliError, _check_exec_approval, _fingerprint

ACTION = "connect.exec"

class _FakeStore:
    """In-memory stand-in for the supervisor state payload store."""

    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def transaction(self):  # context manager yielding the payload dict
        store = self

        class _Tx:
            def __enter__(self_inner):
                return store.payload

            def __exit__(self_inner, *exc):
                return False

        return _Tx()

class _Deps:
    def __init__(self, store: _FakeStore | None, *, now=None) -> None:
        self.store = store
        self._now = now

    def now(self):  # matches the deps.now() callable shape
        return self._now

NOW = seat_cli.datetime(2026, 12, 13, 12, 0, tzinfo=seat_cli.UTC) \
    if hasattr(seat_cli, "UTC") else None

def _now():
    from datetime import datetime

    return datetime(2026, 12, 13, 12, 0, tzinfo=UTC)

def _allowed_payload(*, answer: str = "allow-once", seat: str = "dev",
                     action: str = ACTION, age_s: float = 60.0) -> dict:
    request = plan_request(
        seat=seat, project="proj", action=action,
        now=_now() - timedelta(seconds=age_s), ttl_s=900.0)
    answered = plan_answer(
        request, answer=answer,
        now=_now() - timedelta(seconds=age_s / 2))
    return {"pending_approvals": [answered.as_dict()]}

def _deps(payload: dict | None) -> _Deps:
    store = _FakeStore(payload) if payload is not None else None
    return _Deps(store, now=_now())

# --- gate unit tests ----------------------------------------------------------

def test_no_store_refuses_fail_closed() -> None:
    with pytest.raises(CliError) as refused:
        _check_exec_approval(_deps(None), seat_name="dev", action=ACTION)
    assert refused.value.code == "approval_required"

def test_no_row_refuses() -> None:
    with pytest.raises(CliError) as refused:
        _check_exec_approval(
            _deps({"pending_approvals": []}), seat_name="dev", action=ACTION)
    assert refused.value.code == "approval_required"

def test_pending_row_does_not_open_gate() -> None:
    request = plan_request(
        seat="dev", project="proj", action=ACTION,
        now=_now(), ttl_s=900.0)
    payload = {"pending_approvals": [request.as_dict()]}
    with pytest.raises(CliError) as refused:
        _check_exec_approval(_deps(payload), seat_name="dev", action=ACTION)
    assert refused.value.code == "approval_required"

def test_denied_row_does_not_open_gate() -> None:
    payload = _allowed_payload(answer="deny")
    with pytest.raises(CliError) as refused:
        _check_exec_approval(_deps(payload), seat_name="dev", action=ACTION)
    assert refused.value.code == "approval_required"

def test_expired_allow_row_does_not_open_gate() -> None:
    # plan_answer refuses past-TTL requests, so forge the stored row
    # shape directly: an allow answer whose expires_at has passed.
    payload = _allowed_payload(age_s=60.0)
    row = dict(payload["pending_approvals"][0])
    row["expires_at"] = (_now() - timedelta(seconds=1)).isoformat()
    payload = {"pending_approvals": [row]}
    with pytest.raises(CliError) as refused:
        _check_exec_approval(_deps(payload), seat_name="dev", action=ACTION)
    assert refused.value.code == "approval_required"

def test_wrong_seat_or_action_does_not_open_gate() -> None:
    payload = _allowed_payload(seat="qa")
    with pytest.raises(CliError):
        _check_exec_approval(_deps(payload), seat_name="dev", action=ACTION)
    payload = _allowed_payload(action="other.action")
    with pytest.raises(CliError):
        _check_exec_approval(_deps(payload), seat_name="dev", action=ACTION)

def test_live_allow_opens_gate() -> None:
    payload = _allowed_payload(answer="allow-once")
    _check_exec_approval(_deps(payload), seat_name="dev", action=ACTION)
    payload = _allowed_payload(answer="allow-session")
    _check_exec_approval(_deps(payload), seat_name="dev", action=ACTION)

# --- _connect refuses before issuance -----------------------------------------

def test_connect_source_calls_gate_before_home_write() -> None:
    """Wiring proof: _connect calls the gate before _seat_home."""
    import inspect

    src = inspect.getsource(seat_cli._connect)
    assert "_check_exec_approval" in src
    assert src.index("_check_exec_approval") < src.index("_seat_home(")
    assert _fingerprint("x")  # keep import used
    assert expire_stale([], now=_now()) == ([], [])

def test_approval_store_reads_the_file_the_daemon_writes(tmp_path) -> None:
    """The gate's store and the supervisor daemon share one payload file."""
    from sabiroute.harness.supervisor import SupervisorStore

    request = plan_request(
        seat="dev", project="proj", action=ACTION, now=_now(), ttl_s=900.0
    )
    decided = plan_answer(request, "allow-once", answered_by="owner", now=_now())
    daemon_store = SupervisorStore(tmp_path / "supervisor" / "supervisor.json")
    with daemon_store.transaction() as payload:
        payload["pending_approvals"] = [decided.as_dict()]

    store = seat_cli._build_approval_store(tmp_path)
    assert store is not None
    assert store.path == daemon_store.path

    class _DepsWithStore:
        def __init__(self) -> None:
            self.store = store

        def now(self):
            return _now()

    _check_exec_approval(_DepsWithStore(), seat_name="dev", action=ACTION)
