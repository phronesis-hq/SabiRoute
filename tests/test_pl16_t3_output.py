"""PL-16 T3: dry-run plan, text+JSON parity, exit codes 0/2/64."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sabiroute.commands import dispatch
from sabiroute.setup_cli import (
    DoctorFinding,
    DoctorReport,
    migration_plan,
    render_doctor_json,
    render_doctor_text,
)

BLOCKING = DoctorReport(
    "config.yaml",
    "config",
    findings=(
        DoctorFinding("conflict", "error", "routes[0]", "alias redefined"),
        DoctorFinding("digest_drift", "warning", "$", "moved"),
        DoctorFinding("capability_unknown", "info", "capabilities.chat", "stays unknown"),
    ),
)
CLEAN = DoctorReport("config.yaml", "config")


def test_plan_is_complete_deterministic_and_nowrite() -> None:
    plan = migration_plan(BLOCKING)
    assert plan[0].startswith("fix conflict at routes[0]")
    assert any(s.startswith("review digest_drift") for s in plan)
    assert plan[-1].endswith("doctor never writes")
    assert migration_plan(BLOCKING) == plan  # deterministic
    assert all("write" not in s.split("never")[0] or "never writes" in s for s in plan)
    assert migration_plan(CLEAN) == (
        "re-run `sabiroute doctor` until no errors remain",
        "apply changes by hand under Git review; doctor never writes",
    )


def test_text_and_json_agree() -> None:
    text = render_doctor_text(BLOCKING)
    assert "blocking: 1 finding(s) must be fixed first" in text
    assert "plan (dry run, nothing written):" in text
    payload = json.loads(render_doctor_json(BLOCKING))
    assert payload["plan"] == list(migration_plan(BLOCKING))
    assert payload["summary"] == {"status": "fail", "errors": 1, "warnings": 1, "infos": 1}
    for line_code in ("conflict", "digest_drift", "capability_unknown"):
        assert line_code in text
        assert line_code in {f["code"] for f in payload["findings"]}


VALID = "model_list:\n  - model_name: a\n    litellm_params: {model: m1}\n"
INVALID = "schema_version: 9\npolicy_name: x\nroutes: []\n"


def test_dispatch_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = tmp_path / "ok.yaml"
    good.write_text(VALID)
    assert dispatch(["doctor", "--file", str(good)]) == 0
    out = capsys.readouterr().out
    assert "doctor: pass" in out
    assert "plan (dry run, nothing written):" in out

    bad = tmp_path / "bad.yaml"
    bad.write_text(INVALID)
    assert dispatch(["doctor", "--file", str(bad), "--kind", "policy"]) == 2
    capsys.readouterr()  # drain text output before the JSON call
    assert dispatch(["doctor", "--file", str(bad), "--kind", "policy", "--json"]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["status"] == "fail"
    assert payload["plan"]

    assert dispatch(["doctor"]) == 64  # usage: --file required
    assert dispatch(["doctor", "--file", str(good), "--kind", "nope"]) == 64


def test_dispatch_json_clean(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = tmp_path / "ok.yaml"
    good.write_text(VALID)
    assert dispatch(["doctor", "--file", str(good), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["status"] == "pass"
    assert payload["doctor_report_version"] == 1
