"""SC-T7-05: plugin trust and revocation (gates SC-T7-06 ACP listings).

Proof bar: a recorded publisher+digest+compatibility record
trusts; unknown plugins refuse ``no_trust_record`` (stay ungated,
never trusted); publisher/digest mismatches and incompatible
host versions refuse by name; revocation (plugin, version, or
publisher) wins over perfect evidence; every decision ledgered.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fs008_support import make_harness, up_default

import sabiroute.seat_supervisor_cli as cli_mod
from sabiroute.harness.plugin_trust import (
    TrustRefused,
    judge_trust,
    plan_revocation,
    plan_trust_record,
)
from sabiroute.seat_supervisor_cli import (
    SupervisorCliDependencies,
    run_supervisor_verb,
)

SHA = "a" * 64

def _record(**kw):
    base = dict(
        plugin_id="acp-claude", version="1.2.0", publisher_id="anthropic",
        artifact_sha256=SHA, compat_min="1.0", compat_max="2.0",
        granted_at="2026-12-13T00:00:00+00:00")
    base.update(kw)
    return plan_trust_record(**base)

def _judge(**kw):
    base = dict(
        plugin_id="acp-claude", version="1.2.0", publisher_id="anthropic",
        artifact_sha256=SHA, host_version="1.9",
        records=[_record()], revocations=[])
    base.update(kw)
    return judge_trust(**base)

# --- core ---------------------------------------------------------------------

def test_record_refusals() -> None:
    with pytest.raises(TrustRefused) as no_digest:
        _record(artifact_sha256="")
    assert no_digest.value.code == "integrity_unknown"
    with pytest.raises(TrustRefused) as no_publisher:
        _record(publisher_id="")
    assert no_publisher.value.code == "usage"
    with pytest.raises(TrustRefused) as bad_scope:
        plan_revocation(scope="galaxy", target="x")
    assert bad_scope.value.code == "unknown_scope"
    with pytest.raises(TrustRefused) as no_version:
        plan_revocation(scope="version", target="x")
    assert no_version.value.code == "usage"

def test_unknown_plugin_stays_ungated_never_trusted() -> None:
    verdict = _judge(plugin_id="mystery", records=[])
    assert not verdict.ok
    assert verdict.code == "no_trust_record"

def test_publisher_and_integrity_mismatches_refuse() -> None:
    assert _judge(publisher_id="mallory").code == "publisher_mismatch"
    assert _judge(artifact_sha256="b" * 64).code == "integrity_mismatch"

def test_compatibility_window_refuses_outside_host() -> None:
    assert _judge(host_version="0.9").code == "incompatible"
    assert _judge(host_version="2.1").code == "incompatible"
    assert _judge(host_version="2.0").ok
    assert _judge(host_version="1.0").ok

def test_revocation_wins_over_perfect_evidence() -> None:
    rev = plan_revocation(scope="publisher", target="anthropic",
                          reason="key compromised")
    verdict = _judge(revocations=[rev])
    assert not verdict.ok and verdict.code == "revoked"
    assert "key compromised" in verdict.reason
    other_version = plan_revocation(
        scope="version", target="acp-claude", version="9.9")
    assert _judge(revocations=[other_version]).ok
    plugin_rev = plan_revocation(scope="plugin", target="acp-claude")
    assert _judge(revocations=[plugin_rev]).code == "revoked"

def test_happy_path_ok() -> None:
    verdict = _judge()
    assert verdict.ok and verdict.code == "ok"

# --- CLI ----------------------------------------------------------------------

def _cli(h, tmp_path: Path, lines: list[str]) -> SupervisorCliDependencies:
    from test_sc_t3_08_elastic import _cli_deps

    return SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon)

def _run(h, tmp_path: Path, argv: list[str]) -> tuple[int, dict, list[str]]:
    lines: list[str] = []
    code = run_supervisor_verb(argv, _cli(h, tmp_path, lines))
    payload = json.loads(lines[-1]) if lines and lines[-1].startswith("{") else {}
    return code, payload, lines

GRANT = [
    "trust", "grant", "acp-claude", "--version", "1.2.0",
    "--publisher", "anthropic", "--sha256", SHA,
    "--compat-min", "1.0", "--compat-max", "2.0", "--json",
]

CHECK = [
    "trust", "check", "acp-claude", "--version", "1.2.0",
    "--publisher", "anthropic", "--sha256", SHA,
    "--host-version", "1.9",
]

def test_cli_grant_check_revoke_flow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    code, record, _lines = _run(h, tmp_path, GRANT)
    assert code == 0, record
    assert record["publisher_id"] == "anthropic"

    code, verdict, _lines = _run(h, tmp_path, CHECK + ["--json"])
    assert code == 0, verdict
    assert verdict["ok"] is True

    code, _rev, _lines = _run(h, tmp_path, [
        "trust", "revoke", "--scope", "publisher",
        "--target", "anthropic", "--reason", "key compromised", "--json"])
    assert code == 0, _rev

    code, _verdict, lines = _run(h, tmp_path, CHECK)
    assert code == 2
    assert lines[-1].startswith("revoked:")

    code, listed, _lines = _run(h, tmp_path, ["trust", "list", "--json"])
    assert code == 0
    assert len(listed["trust_records"]) == 1
    assert len(listed["revocations"]) == 1

def test_cli_unknown_plugin_check_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    code, _verdict, lines = _run(h, tmp_path, CHECK)
    assert code == 2
    assert lines[-1].startswith("no_trust_record:")

def test_cli_grant_without_digest_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    argv = [a for a in GRANT if a not in {"--sha256", SHA}]
    code, _record, lines = _run(h, tmp_path, argv)
    assert code == 2
    assert lines[-1].startswith("integrity_unknown:")
