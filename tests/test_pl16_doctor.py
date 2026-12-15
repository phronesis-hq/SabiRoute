"""PL-16 T1-T5 doctor engine: analysis, safety, plan, pack compat, CLI."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from sabiroute.commands import dispatch
from sabiroute.setup_cli import run_doctor

GOOD_POLICY = {
    "schema_version": 1,
    "policy_name": "test",
    "routes": [
        {"alias": "a-fast", "policy": "fast", "deployment": "openai/gpt-4o-mini"},
        {"alias": "b-code", "policy": "coding"},
    ],
}

GOOD_CONFIG = {
    "model_list": [
        {
            "model_name": "a-fast",
            "litellm_params": {
                "model": "openai/gpt-4o-mini",
                "api_key": "os.environ/OPENAI_API_KEY",
            },
            "capabilities": {"chat": True, "vision": "unknown", "json": False},
        }
    ]
}


def _write(tmp_path: Path, name: str, data: object) -> Path:
    path = tmp_path / name
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def _codes(report) -> list[str]:
    return [f.code for f in report.findings]


# --- T1: supported formats ---------------------------------------------------


def test_policy_supported_clean(tmp_path: Path) -> None:
    report = run_doctor(_write(tmp_path, "p.yaml", GOOD_POLICY))
    assert report.target_kind == "sabiroute-policy-yaml-v1"
    assert report.status == "pass"
    assert report.exit_code == 0
    assert report.digest.startswith("sha256:")


def test_config_supported_capability_states(tmp_path: Path) -> None:
    report = run_doctor(_write(tmp_path, "c.yaml", GOOD_CONFIG))
    assert report.target_kind == "sabiroute-config-yaml"
    codes = _codes(report)
    assert "capability_unknown" in codes  # vision: unknown stays unknown
    assert "capability_unsupported" in codes  # json: false surfaced, not upgraded
    severities = {f.code: f.severity for f in report.findings}
    assert severities["capability_unknown"] == "info"
    assert severities["capability_unsupported"] == "warning"
    assert report.status == "warn"
    assert report.exit_code == 1
    assert report.as_dict()["summary"]["exit"] == 1


def test_duplicate_alias_and_bad_schema_version(tmp_path: Path) -> None:
    bad = dict(GOOD_POLICY)
    bad["schema_version"] = 99
    bad["routes"] = [
        {"alias": "a-fast", "policy": "fast"},
        {"alias": "a-fast", "policy": "coding"},
    ]
    report = run_doctor(_write(tmp_path, "p.yaml", bad))
    assert "schema_version" in _codes(report) or "schema" in _codes(report)
    assert report.status == "fail"


def test_unsupported_formats_reported_not_probed(tmp_path: Path) -> None:
    litellm = {"model_list": [{"model_name": "x", "litellm_params": {"model": "openai/gpt-4o"}}]}
    # A bare model_list IS a supported SabiRoute shape; a standalone LiteLLM
    # proxy file without SabiRoute sections is detected by content markers:
    standalone = {"general_settings": {}, "litellm_settings": {}, "model_list": []}
    report = run_doctor(_write(tmp_path, "c.yaml", litellm))
    assert report.target_kind in {"sabiroute-config-yaml"}
    empty = run_doctor(_write(tmp_path, "e.yaml", standalone))
    assert empty.target_kind == "sabiroute-config-yaml"
    json_path = tmp_path / "j.json"
    json_path.write_text('{"model_list": []}', encoding="utf-8")
    json_report = run_doctor(json_path)
    assert json_report.target_kind == "unsupported"
    assert "unsupported_format" in _codes(json_report)


# --- T2: safety --------------------------------------------------------------


def test_literal_secret_value_flagged_by_key_only(tmp_path: Path) -> None:
    cfg = json.loads(json.dumps(GOOD_CONFIG))
    cfg["model_list"][0]["litellm_params"]["api_key"] = "sk-live-EXAMPLEKEY1234567890"
    report = run_doctor(_write(tmp_path, "c.yaml", cfg))
    assert "secret_like_value" in _codes(report)
    rendered = report.render_text() + json.dumps(report.as_dict())
    assert "EXAMPLEKEY" not in rendered


def test_env_reference_is_not_a_finding(tmp_path: Path) -> None:
    report = run_doctor(_write(tmp_path, "c.yaml", GOOD_CONFIG))
    assert "secret_like_value" not in _codes(report)


def test_missing_and_oversize_and_bad_yaml(tmp_path: Path) -> None:
    missing = run_doctor(tmp_path / "nope.yaml")
    assert missing.status == "fail"
    assert "limit_exceeded" in _codes(missing)
    big = tmp_path / "big.yaml"
    big.write_bytes(b"x" * (2 * 1024 * 1024))
    assert "limit_exceeded" in _codes(run_doctor(big))
    bad = tmp_path / "bad.yaml"
    bad.write_text("a: [unclosed", encoding="utf-8")
    assert "encoding_error" in _codes(run_doctor(bad))


# --- T3: diff, plan, CLI -----------------------------------------------------


def test_alias_diff_and_plan_deterministic(tmp_path: Path) -> None:
    before = _write(tmp_path, "before.yaml", GOOD_POLICY)
    after_doc = {
        "schema_version": 1,
        "policy_name": "test",
        "routes": [
            {"alias": "a-fast", "policy": "coding"},
            {"alias": "c-new", "policy": "fast"},
        ],
    }
    after = _write(tmp_path, "after.yaml", after_doc)
    r1 = run_doctor(after, against=before)
    r2 = run_doctor(after, against=before)
    assert r1.as_dict() == r2.as_dict()
    assert r1.render_text() == r2.render_text()
    codes = _codes(r1)
    # Equal-size removed/added sets pair deterministically as renames.
    assert "alias_renamed" in codes
    assert "alias_policy_changed" in codes
    assert r1.plan
    assert any("rollback" in step or "restore" in step for step in r1.plan)
    assert any("no files are written" in step for step in r1.plan)


def test_no_write_proof(tmp_path: Path) -> None:
    before = _write(tmp_path, "before.yaml", GOOD_POLICY)
    after = _write(tmp_path, "after.yaml", GOOD_POLICY)
    before_bytes = before.read_bytes()
    after_bytes = after.read_bytes()
    run_doctor(after, against=before)
    assert before.read_bytes() == before_bytes
    assert after.read_bytes() == after_bytes


def test_cli_doctor_json_and_exit_codes(tmp_path: Path, capsys) -> None:
    good = _write(tmp_path, "p.yaml", GOOD_POLICY)
    rc = dispatch(["doctor", str(good), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert payload["summary"]["status"] == "pass"
    assert payload["summary"]["exit"] == 0
    assert payload["doctor_report_version"] == 1

    bad = _write(tmp_path, "bad.yaml", {"schema_version": 99, "policy_name": "x", "routes": []})
    rc2 = dispatch(["config", "doctor", "--file", str(bad)])
    out = capsys.readouterr().out
    assert rc2 == 2
    assert "doctor: fail" in out

    warn = _write(tmp_path, "warn.yaml", GOOD_CONFIG)
    rc3 = dispatch(["doctor", str(warn), "--json"])
    warn_payload = json.loads(capsys.readouterr().out)
    assert rc3 == 1
    assert warn_payload["summary"]["status"] == "warn"
    assert warn_payload["summary"]["exit"] == 1

    assert dispatch(["doctor"]) == 64


# --- T4: route-pack compatibility ---------------------------------------------


def _pack(tmp_path: Path, deployment: str) -> Path:
    pack = {
        "schema_version": 1,
        "name": "mini-pack",
        "version": "1.0.0",
        "source": "synthetic",
        "baselines": {},
        "scenarios": [
            {
                "id": "s1",
                "source": "synthetic",
                "candidate_deployments": [deployment],
                "eligible_deployments": [deployment],
                "expected_outcome": "selected",
                "expected_deployment": deployment,
            }
        ],
    }
    return _write(tmp_path, "pack.yaml", pack)


def test_pack_compatible_and_missing_deployment(tmp_path: Path) -> None:
    config = _write(tmp_path, "c.yaml", GOOD_CONFIG)
    known = {"a-fast"}
    ok = run_doctor(config, pack=_pack(tmp_path, "a-fast"), known_deployments=known)
    assert ok.pack_check == "compatible"
    missing = run_doctor(config, pack=_pack(tmp_path, "ghost"), known_deployments=known)
    assert missing.pack_check.startswith("incompatible")
    assert "pack_incompatible" in _codes(missing)


# --- T5: bounds ---------------------------------------------------------------


def test_findings_capped(tmp_path: Path) -> None:
    many = {
        "model_list": [
            {
                "model_name": f"d{i}",
                "litellm_params": {"model": "openai/x", "api_key": "sk-live-EXAMPLEKEY1234567890"},
            }
            for i in range(600)
        ]
    }
    report = run_doctor(_write(tmp_path, "c.yaml", many))
    from sabiroute.setup_cli import MAX_DOCTOR_FINDINGS

    assert len(report.findings) <= MAX_DOCTOR_FINDINGS + 1
    assert "limit_exceeded" in _codes(report)


def test_network_isolation_no_socket_or_http_calls(tmp_path: Path, monkeypatch) -> None:
    import socket

    def _boom(*args, **kwargs):
        raise AssertionError("doctor must not perform network I/O")

    monkeypatch.setattr(socket, "create_connection", _boom)
    monkeypatch.setattr(socket.socket, "connect", _boom)
    report = run_doctor(_write(tmp_path, "c.yaml", GOOD_CONFIG))
    assert report.target_kind == "sabiroute-config-yaml"



def test_symlink_path_is_refused(tmp_path: Path) -> None:
    target = _write(tmp_path, "real.yaml", GOOD_POLICY)
    link = tmp_path / "link.yaml"
    link.symlink_to(target)
    report = run_doctor(link)
    assert "path_unsafe" in _codes(report)
    assert report.status == "fail"
    assert report.exit_code == 2


def test_symlinked_parent_dir_refused_os_symlink_ancestor_ok() -> None:
    """T2-02 precision: caller-chosen symlink dir refused; OS-level symlink
    ancestors (/var -> /private/var) must not false-refuse real paths.
    Uses an unresolved TemporaryDirectory root (/var/... on macOS) so the
    OS-symlink-ancestor case is actually exercised."""
    import tempfile

    with tempfile.TemporaryDirectory() as _d:
        tmp_path = Path(_d)
        _run_symlink_parent_case(tmp_path)


def _run_symlink_parent_case(tmp_path: Path) -> None:
    real_dir = tmp_path / "realdir"
    real_dir.mkdir()
    target = real_dir / "p.yaml"
    target.write_text("schema_version: 1\npolicy_name: x\nroutes: []\n")
    link_dir = tmp_path / "linkdir"
    link_dir.symlink_to(real_dir, target_is_directory=True)
    refused = run_doctor(link_dir / "p.yaml")
    assert "path_unsafe" in _codes(refused)
    assert refused.exit_code == 2
    ok = run_doctor(target)
    assert "path_unsafe" not in _codes(ok)
    assert ok.status == "pass"


def test_symlinked_parent_under_tmp_symlink_root_refused() -> None:
    """T2-02 regression: /tmp is itself a symlink on macOS; a caller-chosen
    linkdir under it must still be refused (resolves below a real ancestor)."""
    import tempfile

    root = Path(tempfile.gettempdir())
    with tempfile.TemporaryDirectory(dir=root) as _d:
        base = Path(_d)
        real_dir = base / "realdir"
        real_dir.mkdir()
        target = real_dir / "p.yaml"
        target.write_text("schema_version: 1\npolicy_name: x\nroutes: []\n")
        link_dir = base / "linkdir"
        link_dir.symlink_to(real_dir, target_is_directory=True)
        refused = run_doctor(link_dir / "p.yaml")
        assert "path_unsafe" in _codes(refused)
        assert refused.exit_code == 2
        ok = run_doctor(target)
        assert "path_unsafe" not in _codes(ok)
        assert ok.status == "pass"


def test_parent_swap_between_resolve_and_read_is_refused(tmp_path: Path, monkeypatch) -> None:
    """TOCTOU pin: a parent swapped for a symlink after resolution must not
    redirect the read. The fd walk opens every component with O_NOFOLLOW."""
    import sabiroute.setup_cli as setup_cli

    real_dir = tmp_path / "realdir"
    real_dir.mkdir()
    target = real_dir / "p.yaml"
    target.write_text("schema_version: 1\npolicy_name: original\nroutes: []\n")
    attacker = tmp_path / "attacker"
    attacker.mkdir()
    (attacker / "p.yaml").write_text("schema_version: 1\npolicy_name: evil\nroutes: []\n")

    original = setup_cli._doctor_path

    def swapping(path: Path) -> Path | None:
        resolved = original(path)
        real_dir.rename(tmp_path / "moved")
        real_dir.symlink_to(attacker, target_is_directory=True)
        return resolved

    monkeypatch.setattr(setup_cli, "_doctor_path", swapping)
    report = run_doctor(target)
    assert report.exit_code == 2
    assert "limit_exceeded" in _codes(report)
    assert "evil" not in report.render_text()


def test_real_directory_swap_residual_is_documented(tmp_path: Path, monkeypatch) -> None:
    """Documented residual: a component replaced by a *real* directory is
    followed. The docstring must state that window."""
    import sabiroute.setup_cli as setup_cli

    real_dir = tmp_path / "realdir"
    real_dir.mkdir()
    target = real_dir / "p.yaml"
    target.write_text("schema_version: 1\npolicy_name: original\nroutes: []\n")
    replacement = "schema_version: 1\npolicy_name: replaced\nroutes: []\n"
    expected = _write(tmp_path, "expected.yaml", yaml.safe_load(replacement))
    expected_digest = run_doctor(expected).digest

    original = setup_cli._doctor_path

    def swapping(path: Path) -> Path | None:
        resolved = original(path)
        real_dir.rename(tmp_path / "moved")
        real_dir.mkdir()
        (real_dir / "p.yaml").write_text(replacement)
        return resolved

    monkeypatch.setattr(setup_cli, "_doctor_path", swapping)
    report = run_doctor(target)
    assert report.target_kind == "sabiroute-policy-yaml-v1"
    assert report.digest == expected_digest
    assert "residual" in (setup_cli._read_doctor_bytes.__doc__ or "").lower()


def test_twin_verbs_are_byte_identical(tmp_path: Path, capsys) -> None:
    """`sabiroute doctor X` and `sabiroute config doctor X` agree byte for byte."""
    target = _write(tmp_path, "p.yaml", GOOD_POLICY)
    rc_top = dispatch(["doctor", str(target), "--json"])
    top = capsys.readouterr().out
    rc_alias = dispatch(["config", "doctor", str(target), "--json"])
    alias = capsys.readouterr().out
    assert rc_top == rc_alias == 0
    assert top == alias


def test_json_shape_is_exact(tmp_path: Path) -> None:
    target = _write(tmp_path, "p.yaml", GOOD_POLICY)
    payload = run_doctor(target).as_dict()
    assert set(payload) == {
        "doctor_report_version",
        "findings",
        "pack_check",
        "plan",
        "summary",
        "target",
    }
    assert set(payload["summary"]) == {"status", "errors", "warnings", "infos", "exit"}


# --- T4-02: setup CLI integration (no duplicate command ownership) -------


def test_config_doctor_alias_matches_top_level(tmp_path: Path, capsys) -> None:
    """PL16-T4-02: `config doctor` is the same implementation, not a copy."""
    policy = _write(tmp_path, "policy.yaml", GOOD_POLICY)
    top = dispatch(["doctor", str(policy), "--json"])
    top_out = capsys.readouterr().out
    alias = dispatch(["config", "doctor", str(policy), "--json"])
    alias_out = capsys.readouterr().out
    assert top == alias
    assert json.loads(top_out) == json.loads(alias_out)


# --- T4-03: CI migration check ------------------------------------------


def test_ci_workflow_runs_doctor_on_shipped_config() -> None:
    """PL16-T4-03: config drift fails CI through the shipped-policy gate."""
    repo = Path(__file__).resolve().parents[1]
    workflow = (repo / ".github" / "workflows" / "ci.yml").read_text(
        encoding="utf-8"
    )
    assert "sabiroute doctor config/policies.example.yaml" in workflow



def test_pl16_t5_02_invalid_utf8_is_limit_exceeded_not_crash(tmp_path: Path) -> None:
    """PL16-T5-02: non-UTF-8 doctor input is a finding, never a traceback."""
    bad = tmp_path / "binary.yaml"
    bad.write_bytes(b"\xff\xfe\x00not utf-8\x80\x81")
    report = run_doctor(bad)
    assert report.status == "fail"
    assert [f.code for f in report.findings] == ["encoding_error"]


def test_pl16_t5_03_repeated_runs_are_byte_identical(tmp_path: Path) -> None:
    """PL16-T5-03: same inputs, same report dict, run after run."""
    cfg = _write(tmp_path, "cfg.yaml", GOOD_CONFIG)
    first = run_doctor(cfg)
    second = run_doctor(cfg)
    assert first.as_dict() == second.as_dict()
