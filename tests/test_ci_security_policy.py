from __future__ import annotations

import ast
import hashlib
import json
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
EXPECTED_GLOBAL_ALLOWLIST_FINGERPRINTS = {
    "0b997509d906e0eb5e4399c9fc8ecd7d73279f9731b53f3af94b4b2e0ee560a3",
    "107e21d6fed96c0d5c8c97ecc0331f79d007fa870a8bbbf8f44b592b1a086e68",
    "1185c93c80f6378ce97d23ed6c468a5d048598e046fa53b994ecd26a0d2f9469",
    "240d1984f5982b14737d2a4fbc10250d7fad87fe0ea7b26048e900a99f166231",
    "253e614acf709d2ad16dbf78aff56719cdc0cc3c1655adcf6d841bf77a600030",
    "2e1a94d7078f7902a17e0b316eb0d64200fbcdd618bc5ffcfd59394663195c01",
    "3332447b1164656db8a8f808468b5e259b616420286bdd94cdcefd62d3af5975",
    "3c9430456b54ea317cfd4f0e0258ca568c1a52275fd81433f49a06b19edc6fb9",
    "3f0a28df7e191aa0d7505aea841a203f758fa48021262079495eabb88fb509aa",
    "4dfb42f64584fe622df436a03b7a7f1686165b5a1f2d840bdcb39201bf643b6e",
    "5c19359ca9f04787375bc21a01a39fc11153c451f698b248fb3b82505f9ab163",
    "5c67e07517de1561a51f8acff56e7feb70c295d0be133c55e42e725fc1d02eb8",
    "5f133c103caaf97b0ca0924cf7c4b1a322ecdfe7f0aae3ec42d4a8eeffa725e5",
    "6ce487de13c9fdbf48370564f90768eb24d2c764606c49c680118b1b63e3feb1",
    "8aeab596997910e5fffc24b8231f6f651c202e482cbd546089ed160e949d06ab",
    "8c0c93833ff3d118e862884e963cfacabd32ed1cb89884c673f4d84054c0fefe",
    "8d1fd2f718417981d1d3ce8e2906e7a55bbc7df6686aec3bba9397bf49145660",
    "8d7ec65b2817bfd95e6c452ab138f35f79f141833a00bc025328011e45bc55c5",
    "8de785666385a1fbd7fcbe0734d878c7d61c170dc1b4380caf3e16d8374334cf",
    "aa1e2a30cc4c6512e4d7d3b6bac648e20fd8225f1e2a3c4490e78fd19f1d9633",
    "aee861e1c221c46fc2493621f7e762242a814ed454d34f2be4b7af87de8e55f3",
    "b236063e89a168d1c6ce54e157350e581f21a77e7f5cddf43aa16ef685bd2982",
    "c79a653099892915057a364e7c49db24f0d2136586fce48107521391a6df0e9c",
    "ce7a764fdafebb4c4b81a813b84182f7631889b9b16d00b4557ed55c058df974",
    "d8bb9e52154514a6414412ecbc8324659560da895f83d25fc0e31ea0b37d4466",
    "f731791c1ea6c169f0a7ab8dde56be37b5b3c3dcd86f265c2ebe3b6a94bce3e5",
    "ff45f1ae19cdfb754121867617a390a49cd41cacb18e46e59f08381d2c7f5ef8",
}
EXPECTED_LEGACY_ALLOWLIST_FINGERPRINTS = {
    "118ca114df5f3baf3f50d25fdbd9c264c4d6a50ce620425221fc6b4795ea0ac8",
    "2a589905d6b1686432f21b37b9203d49a98152711bf6fb0659c4303aec632aa4",
    "5fbd400a719afe69a3128358c8d7dadbc6b9b417054bc5acc30f9fb381975bd7",
    "60e5e212df7396463e6469634cdd65c0babcb596dd88bc2a0b8afff1fad7cb68",
    "6955c2349f0c5c3ee80b2930e89b6bf39c18abb5e6adf838ab69313628a21961",
    "99758a6717d9dc1aca49b8572729f7cbf746c005c1375bef9e608daf774023b5",
    "a94eab6dda89b31a1a76dec09227485a7918612a6243e6db1f95596ae3682876",
    "ba70fb42730b7aaa053c28de06f3192b90ad3fbfb2f604434dd697574adfb830",
    "bc135339bb94c769868c2142ae38364f4b221d02cf77637f71fc315a17e763cc",
    "c4433d0c3054b5038de5e578e12d0f7bd28c3af64cb2c6d3e52ddda4790e0fb7",
    "de4282d5d001cd10aad1d8f7ad47f135b0391856372d59cba97f0c042ce31dfa",
    "f4f17d8ab981b7e4a033d743a5c27d9fa4b2bda043645fd5fd86f57bcbbcb07f",
    "f9bb4dbca721621f6a2482eeed98c3ebee4f04c0150d32a66fc5d36344223626",
}


def _allowlist_fingerprint(item: dict[str, object]) -> str:
    payload = {
        "condition": item.get("condition"),
        "paths": item.get("paths"),
        "regexTarget": item.get("regexTarget"),
        "regexes": sorted(item.get("regexes", [])),
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode("utf-8")
    ).hexdigest()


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
        "artifacts/operation-compass-cwp02-2026-12-22/full_suite_excl_pindrift.log",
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
    pre_post_hashes_allowlist = next(
        item
        for item in path_allowlists
        if "pre_post_hashes.json" in re.sub(r"\\(.)", r"\1", item["paths"][0])
    )
    for item in (pre_hashes_allowlist, pre_post_hashes_allowlist):
        assert item["condition"] == "AND"
        assert item["regexTarget"] == "secret"
        assert all(
            re.fullmatch(r"\^[0-9a-f]{64}\$", pattern)
            for pattern in item["regexes"]
        )
    assert len(pre_post_hashes_allowlist["regexes"]) == 1

    log_allowlist = next(
        item
        for item in path_allowlists
        if "full_suite_excl_pindrift.log"
        in re.sub(r"\\(.)", r"\1", item["paths"][0])
    )
    assert log_allowlist["condition"] == "AND"
    assert log_allowlist["regexTarget"] == "secret"
    assert len(log_allowlist["regexes"]) == 6
    assert all(
        re.fullmatch(r"\^sr_live_[A-Za-z0-9_-]+\$", pattern)
        for pattern in log_allowlist["regexes"]
    )

    unchanged_paths = {
        "artifacts/operation-compass-cwp01-2026-12-22/pre_hashes.json",
        "artifacts/operation-compass-cwp05-2026-12-23/pre_post_hashes.json",
        "artifacts/operation-compass-cwp02-2026-12-22/full_suite_excl_pindrift.log",
    }
    legacy_allowlists = [
        item
        for item in path_allowlists
        if not any(
            path in re.sub(r"\\(.)", r"\1", item["paths"][0])
            for path in unchanged_paths
        )
    ]
    assert len(legacy_allowlists) == 13
    assert sum(len(item["regexes"]) for item in legacy_allowlists) == 14
    assert {
        _allowlist_fingerprint(item) for item in legacy_allowlists
    } == EXPECTED_LEGACY_ALLOWLIST_FINGERPRINTS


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
    assert len(regexes) == 27
    assert {
        hashlib.sha256(pattern.encode("utf-8")).hexdigest()
        for pattern in regexes
    } == EXPECTED_GLOBAL_ALLOWLIST_FINGERPRINTS
