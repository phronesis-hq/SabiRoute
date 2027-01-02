from __future__ import annotations

import ast
import re
import tomllib
from datetime import date, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_DIR = ROOT / ".github" / "workflows"
ACTION_PIN = re.compile(
    r"^\s*-?\s*uses:\s*([^\s#]+)\s+#\s*(v\d+\.\d+(?:\.\d+)?)\s*$"
)


def _is_exact_anchored_literal(pattern: str) -> bool:
    """Return True when a regex is exactly one literal value anchored with ^ and $."""
    if not (pattern.startswith("^") and pattern.endswith("$")):
        return False
    escaped = False
    for character in pattern[1:-1]:
        if escaped:
            escaped = False
        elif character == "\\":
            escaped = True
        elif character in ".*+?[](){}|":
            return False
    return not escaped


EXPECTED_GLOBAL_GITLEAKS_ALLOWLIST = frozenset(
    {
        "^000000000000000000000000_$",
        "^0123456789abcdef01234567$",
        "^AKIAABCDEFGHIJKLMNOP$",
        r"^\*{3}$",
        "^abc123secret$",
        "^abcdef0123456789$",
        "^admin-namespace-secret$",
        "^api-key$",
        "^client-secret-must-not-be-forwarded$",
        "^conformance_must_not_leak$",
        "^f6client9f2c$",
        "^not_admin$",
        "^r2b_must_not_leak$",
        "^r3_canary_shape$",
        "^sk-abcdef1234567890$",
        "^sr_live_000000000000000000000000_$",
        "^sr_live_0123456789abcdef01234567$",
        "^sr_live_abc123secret$",
        "^sr_live_abcdef0123456789$",
        "^sr_live_admin-namespace-secret$",
        "^sr_live_api-key$",
        "^sr_live_client-secret-must-not-be-forwarded$",
        "^sr_live_conformance_must_not_leak$",
        "^sr_live_f6client9f2c$",
        "^sr_live_not_admin$",
        "^sr_live_r2b_must_not_leak$",
        "^sr_live_r3_canary_shape$",
    }
)


def _workflow_files() -> list[Path]:
    return sorted((*WORKFLOW_DIR.glob("*.yml"), *WORKFLOW_DIR.glob("*.yaml")))


def _read_workflow(path: Path) -> dict[str, object]:
    document = yaml.safe_load(path.read_text())
    assert isinstance(document, dict)
    return document


def test_workflow_actions_use_immutable_sha_pins_with_release_comments() -> None:
    workflow_files = _workflow_files()
    assert workflow_files

    action_count = 0
    for path in workflow_files:
        for line_number, line in enumerate(path.read_text().splitlines(), start=1):
            if re.match(r"^\s*-?\s*uses:", line):
                match = ACTION_PIN.fullmatch(line)
                assert match is not None, f"{path.name}:{line_number} lacks SHA and version comment"
                reference = match.group(1)
                assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", reference), (
                    f"{path.name}:{line_number} action is not pinned to a full commit SHA"
                )
                action_count += 1
    assert action_count > 0


def test_workflows_reject_privileged_pull_request_target_and_limit_permissions() -> None:
    expected_permissions = {
        "ci.yml": {"contents": "read"},
        "claude.yml": {"contents": "read"},
        "plugin-publish.yml": {"contents": "read"},
        "security.yml": {"contents": "read"},
    }
    job_permissions = {
        "claude.yml": {
            "claude": {
                "contents": "write",
                "issues": "write",
                "pull-requests": "write",
            }
        },
        "plugin-publish.yml": {"publish": {"contents": "write"}},
    }

    for path in _workflow_files():
        text = path.read_text()
        assert "pull_request_target" not in text
        document = _read_workflow(path)
        assert document.get("permissions") == expected_permissions[path.name]
        jobs = document.get("jobs")
        assert isinstance(jobs, dict)
        expected_job_scopes = job_permissions.get(path.name, {})
        for job_name, job in jobs.items():
            assert isinstance(job, dict)
            assert job.get("permissions") == expected_job_scopes.get(job_name)
    claude_text = (WORKFLOW_DIR / "claude.yml").read_text()
    for required_rationale in (
        "create branches and commit code changes",
        "reply to issue comments",
        "reply to pull-request review comments",
    ):
        assert required_rationale in claude_text
    assert "id-token:" not in claude_text


def test_security_workflow_contains_required_gates_and_commit_bound_sbom() -> None:
    security_path = WORKFLOW_DIR / "security.yml"
    text = security_path.read_text()
    document = _read_workflow(security_path)
    assert re.search(r"(?m)^on:\s*$", text)
    assert re.search(r"(?m)^\s+push:\s*$", text)
    assert re.search(r"(?m)^\s+pull_request:\s*$", text)
    jobs = document.get("jobs")
    assert isinstance(jobs, dict)
    assert {
        "dependency-scan",
        "secret-scan",
        "container-scan",
        "workflow-lint",
    } <= jobs.keys()

    steps = [
        step
        for job in jobs.values()
        if isinstance(job, dict)
        for step in job.get("steps", [])
        if isinstance(step, dict)
    ]
    names = [str(step.get("name", "")).lower() for step in steps]
    assert any("cyclonedx sbom" in name for name in names)
    assert any("upload commit-bound sbom" in name for name in names)

    trivy_steps = [
        step for step in steps if str(step.get("uses", "")).startswith("aquasecurity/trivy-action@")
    ]
    assert len(trivy_steps) >= 2
    image_scan = next(
        step
        for step in trivy_steps
        if step.get("name") == "Scan built image for fixed HIGH and CRITICAL vulnerabilities"
    )
    assert image_scan.get("with", {}).get("trivyignores") == ".github/security-exceptions.yaml"
    assert any(
        step.get("with", {}).get("severity") == "HIGH,CRITICAL"
        and step.get("with", {}).get("ignore-unfixed") is True
        for step in trivy_steps
    )
    sbom_steps = [
        step for step in trivy_steps if step.get("with", {}).get("format") == "cyclonedx"
    ]
    assert len(sbom_steps) == 1
    assert sbom_steps[0]["with"]["image-ref"] == "sabiroute-ci:${{ github.sha }}"
    assert sbom_steps[0]["with"]["output"] == "sabiroute-sbom.cdx.json"
    sbom_uploads = [
        step
        for step in steps
        if step.get("name") == "Upload commit-bound SBOM"
    ]
    assert len(sbom_uploads) == 1
    assert "${{ github.sha }}" in sbom_uploads[0]["with"]["name"]
    assert sbom_uploads[0].get("if") == "always()"

    assert re.search(r"pip-audit==\d+\.\d+\.\d+", text)
    assert re.search(
        r"github\.com/zricethezav/gitleaks/v8@[0-9a-f]{40}", text
    )
    assert re.search(r"version:\s+v\d+\.\d+\.\d+", text)
    assert re.search(r"--rev [0-9a-f]{40}", text)
    secret_job = jobs["secret-scan"]
    assert isinstance(secret_job, dict)
    secret_steps = secret_job.get("steps")
    assert isinstance(secret_steps, list)
    secret_checkout = secret_steps[0]
    assert isinstance(secret_checkout, dict)
    assert secret_checkout.get("with", {}).get("fetch-depth") == 0
    secret_scan = next(
        step
        for step in secret_steps
        if step.get("name") == "Scan tracked files and commit history with pinned Gitleaks"
    )
    secret_script = secret_scan.get("run", "")
    assert "git archive --format=tar HEAD" in secret_script
    assert re.search(r"\bdir\s+--config\b", secret_script)
    assert re.search(r"\bgit\s+--config\b", secret_script)
    assert "--log-opts=\"$log_opts\"" in secret_script
    assert "GITLEAKS_PR_BASE" in secret_script
    assert "pull request base SHA is required for history scan" in secret_script
    assert "GITLEAKS_EVENT_BEFORE" in secret_script
    assert "gitleaks git" in secret_script
    assert "gitleaks-current-tree.json" in secret_script
    assert "gitleaks-history.json" in secret_script
    assert 'if [[ "$tree_status" -ne 0 || "$history_status" -ne 0 ]]' in secret_script
    audit_step = next(
        step
        for step in steps
        if step.get("name") == "Audit locked Python environment"
    )
    audit_script = audit_step["run"].split("<<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]
    ast.parse(audit_script)
    assert '"pip-audit-report.json"' in audit_script
    assert "sys.exit(result.returncode)" in audit_script
    assert 'scope = item.get("scope", "python-dependency")' in audit_script
    assert 'if scope == "container-base":' in audit_script
    assert 'ignore_ids.extend(["--ignore-vuln", identifier])' in audit_script
    workflow_lint_step = next(
        step for step in steps if step.get("name") == "Analyze workflow security"
    )
    assert workflow_lint_step.get("env", {}).get("GH_TOKEN") == "${{ github.token }}"
    assert "--format sarif" in workflow_lint_step.get("run", "")
    assert "zizmor.sarif" in workflow_lint_step.get("run", "")


def test_security_exception_file_has_valid_nonexpired_entries() -> None:
    data = yaml.safe_load((ROOT / ".github" / "security-exceptions.yaml").read_text())
    assert isinstance(data, dict)
    exceptions = data.get("exceptions")
    assert isinstance(exceptions, list)

    identifier_pattern = re.compile(
        r"^(?:CVE-\d{4}-\d+|GHSA-[A-Za-z0-9]{4}-[A-Za-z0-9]{4}-[A-Za-z0-9]{4})$"
    )
    container_exceptions = []
    for item in exceptions:
        assert isinstance(item, dict)
        identifier = item.get("id")
        reason = item.get("reason")
        expiry = item.get("expires")
        assert isinstance(identifier, str) and identifier_pattern.fullmatch(identifier)
        assert isinstance(reason, str) and len(reason.strip()) >= 12
        if isinstance(expiry, datetime):
            expiry = expiry.date()
        elif isinstance(expiry, str):
            expiry = date.fromisoformat(expiry)
        assert isinstance(expiry, date) and expiry > date.today()
        scope = item.get("scope", "python-dependency")
        assert scope in {"python-dependency", "container-base"}
        if scope == "container-base":
            assert isinstance(item.get("package"), str) and item["package"].strip()
            purl = item.get("purl")
            assert isinstance(purl, str) and purl.startswith("pkg:pypi/")
            container_exceptions.append(item)

    trivy_exceptions = data.get("vulnerabilities")
    assert isinstance(trivy_exceptions, list)
    assert {item["id"] for item in trivy_exceptions} == {
        item["id"] for item in container_exceptions
    }
    for exception in container_exceptions:
        matching = next(item for item in trivy_exceptions if item["id"] == exception["id"])
        assert matching.get("purls") == [exception["purl"]]
        assert matching.get("expired_at") == exception["expires"]


def test_gitleaks_allowlist_is_exact_or_path_and_pattern_scoped() -> None:
    config = tomllib.loads((ROOT / ".gitleaks.toml").read_text())
    assert config["extend"]["useDefault"] is True
    allowlist = config.get("allowlist")
    assert isinstance(allowlist, dict)
    assert allowlist.get("regexTarget") == "secret"
    assert "paths" not in allowlist
    regexes = allowlist.get("regexes")
    assert isinstance(regexes, list) and regexes
    assert all(
        pattern.startswith("^")
        and pattern.endswith("$")
        and (
            re.fullmatch(r"\^[A-Za-z0-9_-]+\$", pattern)
            or pattern == r"^\*{3}$"
        )
        for pattern in regexes
    )
    expected_live_fixtures = {
        "sr_live_000000000000000000000000_",
        "sr_live_0123456789abcdef01234567",
        "sr_live_abc123secret",
        "sr_live_abcdef0123456789",
        "sr_live_admin-namespace-secret",
        "sr_live_api-key",
        "sr_live_client-secret-must-not-be-forwarded",
        "sr_live_conformance_must_not_leak",
        "sr_live_f6client9f2c",
        "sr_live_not_admin",
        "sr_live_r2b_must_not_leak",
        "sr_live_r3_canary_shape",
    }
    assert {pattern[1:-1] for pattern in regexes if pattern.startswith("^sr_live_")} == (
        expected_live_fixtures
    )

    rules = config.get("rules")
    assert isinstance(rules, list)
    generic_rules = [rule for rule in rules if rule.get("id") == "generic-api-key"]
    assert len(generic_rules) == 1
    path_allowlists = generic_rules[0].get("allowlists")
    assert isinstance(path_allowlists, list) and path_allowlists
    allowed_paths = set()
    for item in path_allowlists:
        assert item.get("condition") == "AND"
        assert item.get("regexTarget") == "secret"
        paths = item.get("paths")
        patterns = item.get("regexes")
        assert isinstance(paths, list) and len(paths) == 1
        assert isinstance(patterns, list) and patterns
        path_pattern = paths[0]
        assert path_pattern.startswith("^.*") and path_pattern.endswith("$")
        relative_path = re.sub(r"^\^\.\*", "", path_pattern)[:-1]
        allowed_paths.add(re.sub(r"\\(.)", r"\1", relative_path))
        assert all(pattern.startswith("^") and pattern.endswith("$") for pattern in patterns)
        assert all(pattern != "^.*$" for pattern in patterns)
        assert all(_is_exact_anchored_literal(pattern) for pattern in patterns)
        broad_hex_probes = (
            "0" * 64,
            "f" * 64,
            "0123456789abcdef" * 4,
            "fedcba9876543210" * 4,
        )
        assert not any(
            re.fullmatch(pattern, probe)
            for pattern in patterns
            for probe in broad_hex_probes
        )
    assert allowed_paths == {
        "artifacts/operation-compass-cwp01-2026-12-22/pre_hashes.json",
        "artifacts/operation-compass-cwp05-2026-12-23/pre_post_hashes.json",
        "artifacts/plugins-pl1-pl16-2026-12-23/pl1-mcp-server/live/run_live_proof.sh",
        "docs/benchmarks/scie-06-rtk-comparison.json",
        "security-reports/bandit.json",
        "security-reports/baseline/bandit.json",
        "security-reports/baseline/osv.json",
        "security-reports/osv.json",
        "src/sabiroute/context_intelligence/developer_output/benchmark.py",
        "docs/r6-t9-capability-recovery-review.md",
        "tests/test_adr001_memory_trust.py",
        "tests/test_phase17_redaction.py",
        "tests/test_r3_byok_boundary.py",
        "tests/test_scie_11_semantic_backend.py",
        "tests/test_tbr13_conversations.py",
    }
    pre_hashes_allowlist = next(
        item
        for item in path_allowlists
        if "pre_hashes.json" in re.sub(r"\\(.)", r"\1", item["paths"][0])
    )
    assert len(pre_hashes_allowlist["regexes"]) == 28
    assert all(
        re.fullmatch(r"\^[0-9a-f]{64}\$", pattern)
        for pattern in pre_hashes_allowlist["regexes"]
    )


def test_scan_gates_fail_closed() -> None:
    document = _read_workflow(WORKFLOW_DIR / "security.yml")
    jobs = document["jobs"]
    gate_step_names = {
        "Audit locked Python environment",
        "Scan tracked files and commit history with pinned Gitleaks",
        "Scan built image for fixed HIGH and CRITICAL vulnerabilities",
        "Write Trivy JSON report for fixed HIGH and CRITICAL vulnerabilities",
        "Analyze workflow security",
    }
    found = set()
    for job in jobs.values():
        assert isinstance(job, dict)
        for step in job.get("steps", []):
            if not isinstance(step, dict) or step.get("name") not in gate_step_names:
                continue
            found.add(step["name"])
            assert str(step.get("continue-on-error", "false")).lower() != "true"
            assert "|| true" not in str(step.get("run", ""))
            step_inputs = step.get("with", {})
            if "exit-code" in step_inputs:
                assert str(step_inputs["exit-code"]).strip('"') != "0"
            if step.get("name") in {
                "Scan built image for fixed HIGH and CRITICAL vulnerabilities",
                "Write Trivy JSON report for fixed HIGH and CRITICAL vulnerabilities",
            }:
                assert step_inputs.get("exit-code") == "1"
    assert found == gate_step_names


def test_security_reports_are_verified_and_uploaded_even_after_failures() -> None:
    document = _read_workflow(WORKFLOW_DIR / "security.yml")
    jobs = document["jobs"]
    required_reports = {
        "dependency-scan": {"pip-audit-report.json"},
        "secret-scan": {"gitleaks-current-tree.json", "gitleaks-history.json"},
        "container-scan": {"trivy-report.json", "sabiroute-sbom.cdx.json"},
        "workflow-lint": {"zizmor.sarif"},
    }
    for job_name, report_paths in required_reports.items():
        job = jobs[job_name]
        assert isinstance(job, dict)
        steps = job.get("steps")
        assert isinstance(steps, list)
        upload_steps = [
            step
            for step in steps
            if isinstance(step, dict)
            and str(step.get("uses", "")).startswith("actions/upload-artifact@")
        ]
        assert upload_steps
        for step in upload_steps:
            assert step.get("if") == "always()"
            assert step.get("with", {}).get("if-no-files-found") == "error"
        uploaded_paths = "\n".join(
            str(step.get("with", {}).get("path", "")) for step in upload_steps
        )
        verified_paths = "\n".join(
            str(step.get("run", ""))
            for step in steps
            if isinstance(step, dict) and step.get("if") == "always()"
        )
        for report_path in report_paths:
            assert report_path in uploaded_paths
            assert f"test -s {report_path}" in verified_paths
    image_report = next(
        step
        for step in jobs["container-scan"]["steps"]
        if isinstance(step, dict)
        and step.get("name")
        == "Write Trivy JSON report for fixed HIGH and CRITICAL vulnerabilities"
    )
    assert image_report.get("with", {}).get("format") == "json"
    assert image_report.get("with", {}).get("output") == "trivy-report.json"


def test_global_gitleaks_allowlist_has_no_new_exact_words() -> None:
    config = tomllib.loads((ROOT / ".gitleaks.toml").read_text())
    regexes = config["allowlist"]["regexes"]
    assert len(regexes) == len(EXPECTED_GLOBAL_GITLEAKS_ALLOWLIST)
    assert set(regexes) == EXPECTED_GLOBAL_GITLEAKS_ALLOWLIST
