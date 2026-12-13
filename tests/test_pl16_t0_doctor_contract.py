"""PL-16 T0-01..03: doctor contract only (matrix, severities, report).

No analysis engine is under test here: these tests pin the contract the
future engine must emit, plus the read-only invariants (no writes, no
credential values in findings).
"""

from __future__ import annotations

import json

import pytest

from sabiroute.policy import CODE_CONFLICT, CODE_SCHEMA, CODE_SCHEMA_VERSION
from sabiroute.setup_cli import (
    DOCTOR_REPORT_VERSION,
    SOURCE_FORMAT_MATRIX,
    DoctorFinding,
    DoctorReport,
    severity_for,
)


def test_matrix_covers_supported_and_unsupported_formats() -> None:
    assert SOURCE_FORMAT_MATRIX["sabiroute-config-yaml"] == "supported"
    assert SOURCE_FORMAT_MATRIX["sabiroute-policy-yaml-v1"] == "supported"
    assert SOURCE_FORMAT_MATRIX["litellm-deployment-fields"] == "partial"
    for unsupported in (
        "standalone-litellm-yaml",
        "json-toml-env",
        "db-redis-resident",
        "live-provider-probe",
    ):
        assert SOURCE_FORMAT_MATRIX[unsupported] == "unsupported"


@pytest.mark.parametrize(
    "code",
    [CODE_SCHEMA, CODE_SCHEMA_VERSION, CODE_CONFLICT, "config_schema"],
)
def test_refusal_codes_are_errors(code: str) -> None:
    assert severity_for(code) == "error"


def test_unknown_code_fails_closed() -> None:
    assert severity_for("never_seen_before") == "error"


def test_degraded_codes_are_warnings() -> None:
    assert severity_for("extra_allowed_field") == "warning"
    assert severity_for("digest_drift") == "warning"


def _report() -> DoctorReport:
    return DoctorReport(
        target_path="config/policies.yaml",
        target_kind="policy",
        digest="abc123",
        findings=(
            DoctorFinding("extra_allowed_field", "warning", "routes[0]", "extra field"),
            DoctorFinding("conflict", "error", "routes[1]", "alias redefined"),
            DoctorFinding("route_diff", "info", "routes[2]", "policy changed"),
        ),
    )


def test_report_json_is_stable_and_sorted() -> None:
    payload = _report().as_dict()
    assert payload["doctor_report_version"] == DOCTOR_REPORT_VERSION
    assert payload["target"] == {
        "path": "config/policies.yaml",
        "kind": "policy",
        "digest": "abc123",
    }
    assert payload["summary"] == {
        "status": "fail",
        "errors": 1,
        "warnings": 1,
        "infos": 1,
        "exit": 2,
    }
    findings = payload["findings"]
    assert isinstance(findings, list)
    keys = [(f["severity"], f["code"], f["loc"]) for f in findings]  # type: ignore[index]
    assert keys == sorted(keys)
    assert json.loads(json.dumps(payload)) == payload


def test_report_text_and_exit_codes() -> None:
    report = _report()
    text = report.render_text()
    assert "error conflict routes[1]: alias redefined" in text
    assert text.startswith("error ")
    assert "doctor: fail 1 errors 1 warnings 1 infos" in text
    assert report.exit_code == 2

    clean = DoctorReport(target_path="x", target_kind="config")
    assert clean.status == "pass"
    assert clean.exit_code == 0
    assert clean.render_text().endswith("doctor: pass 0 errors 0 warnings 0 infos\n")

    warn_only = DoctorReport(
        target_path="x",
        target_kind="config",
        findings=(DoctorFinding("digest_drift", "warning", "$", "digest moved"),),
    )
    assert warn_only.status == "warn"
    assert warn_only.exit_code == 1
    assert warn_only.as_dict()["summary"]["exit"] == 1


def test_finding_rejects_credential_shaped_values_and_bad_severity() -> None:
    with pytest.raises(ValueError):
        DoctorFinding("conflict", "error", "routes[0]", "token sk-live-123 leaked")
    with pytest.raises(ValueError):
        DoctorFinding("conflict", "fatal", "routes[0]", "nope")
