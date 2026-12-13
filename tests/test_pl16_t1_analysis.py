"""PL-16 T1: read-only analysis (parse, unsupported fields, alias diff,
unknown-capability preservation)."""

from __future__ import annotations

from pathlib import Path

from sabiroute.setup_cli import alias_diff, analyze_source

CONFIG = """\
model_list:
  - model_name: sabiroute-openai
    litellm_params:
      model: openai/gpt-4o-mini
      api_key: os.environ/OPENAI_API_KEY
      bogus_param: 1
    capabilities:
      chat: unknown
      vision: true
    mystery_field: yes
"""

POLICY = """\
schema_version: 1
policy_name: demo
routes:
  - alias: coding
    policy: balanced
    surprise: true
"""

POLICY_V2 = POLICY.replace("schema_version: 1", "schema_version: 2")


def test_valid_config_produces_findings_not_errors(tmp_path: Path) -> None:
    src = tmp_path / "config.yaml"
    src.write_text(CONFIG)
    report = analyze_source(src, kind="config")
    assert report.status == "warn"
    codes = {f.code for f in report.findings}
    assert "extra_allowed_field" in codes
    assert "capability_unknown" in codes


def test_unsupported_fields_are_named(tmp_path: Path) -> None:
    src = tmp_path / "config.yaml"
    src.write_text(CONFIG)
    report = analyze_source(src, kind="config")
    locs = {f.loc for f in report.findings}
    assert "model_list[0].mystery_field" in locs
    assert "model_list[0].litellm_params.bogus_param" in locs
    named = [f for f in report.findings if f.loc == "model_list[0].mystery_field"]
    assert named and named[0].supported is False


def test_policy_unsupported_route_field_named(tmp_path: Path) -> None:
    src = tmp_path / "policies.yaml"
    src.write_text(POLICY)
    report = analyze_source(src, kind="policy")
    assert any(f.loc == "routes[0].surprise" for f in report.findings)
    assert report.digest == ""  # no digest for a schema-invalid document
    clean = tmp_path / "clean.yaml"
    clean.write_text(POLICY.replace("    surprise: true\n", ""))
    assert analyze_source(clean, kind="policy").digest


def test_unsupported_schema_version_is_single_error(tmp_path: Path) -> None:
    src = tmp_path / "policies.yaml"
    src.write_text(POLICY_V2)
    report = analyze_source(src, kind="policy")
    assert report.status == "fail"
    assert [f.code for f in report.findings] == ["schema_version"]


def test_unknown_capability_stays_unknown(tmp_path: Path) -> None:
    src = tmp_path / "config.yaml"
    src.write_text(CONFIG)
    report = analyze_source(src, kind="config")
    unknown = [f for f in report.findings if f.code == "capability_unknown"]
    assert len(unknown) == 1
    assert unknown[0].loc.endswith("capabilities.chat")
    assert unknown[0].severity == "info"
    assert "stays unknown" in unknown[0].message
    assert not any("vision" in f.loc for f in report.findings)


def test_alias_diff_is_deterministic() -> None:
    before = {"a": "m1", "b": "m2", "c": "m3"}
    after = {"b": "m2", "c": "m9", "d": "m4"}
    added, removed, renamed = alias_diff(before, after)
    assert added == ("d",)
    assert removed == ("a",)
    assert renamed == (("c", "m3", "m9"),)
    assert alias_diff(before, before) == ((), (), ())


def test_analyze_with_against_reports_alias_changes(tmp_path: Path) -> None:
    before = tmp_path / "before.yaml"
    after = tmp_path / "after.yaml"
    before.write_text(
        "model_list:\n  - model_name: a\n    litellm_params: {model: m1}\n"
        "  - model_name: b\n    litellm_params: {model: m2}\n"
    )
    after.write_text(
        "model_list:\n  - model_name: b\n    litellm_params: {model: m9}\n"
        "  - model_name: c\n    litellm_params: {model: m3}\n"
    )
    report = analyze_source(after, kind="config", against=before)
    by_code: dict[str, list[str]] = {}
    for f in report.findings:
        by_code.setdefault(f.code, []).append(f.loc)
    assert by_code.get("alias_added") == ["$.c"]
    assert by_code.get("alias_removed") == ["$.a"]
    assert by_code.get("alias_renamed") == ["$.b"]
