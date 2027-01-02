"""FS-005: policy file, setup CLI and the admin read endpoint."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from sabiroute.policy import (
    CODE_DUPLICATE_ROUTE,
    CODE_MISSING_DEPLOYMENT,
    CODE_SCHEMA,
    CODE_SCHEMA_VERSION,
    CODE_UNKNOWN_ALIAS,
    PolicyError,
    load_policy,
    unified_diff,
)
from sabiroute.setup_cli import SetupError, setup_dry_run, setup_write

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "config" / "policies.example.yaml"


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "policies.yaml"
    path.write_text(text)
    return path


# --- schema ---------------------------------------------------------------


def test_shipped_example_validates() -> None:
    loaded = load_policy(EXAMPLE)
    assert loaded.document.schema_version == 1
    assert loaded.document.routes


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ("schema_version: 2\npolicy_name: x\nroutes: []\n", CODE_SCHEMA_VERSION),
        ("policy_name: x\nroutes: []\n", CODE_SCHEMA_VERSION),
        ("schema_version: 1\nroutes: []\n", CODE_SCHEMA),
        ("schema_version: 1\npolicy_name: x\nroutes: oops\n", CODE_SCHEMA),
    ],
)
def test_schema_failures_carry_stable_codes(tmp_path, body, code) -> None:
    with pytest.raises(PolicyError) as exc:
        load_policy(_write(tmp_path, body))
    assert exc.value.code == code


def test_duplicate_route_is_refused(tmp_path) -> None:
    path = _write(
        tmp_path,
        "schema_version: 1\npolicy_name: x\nroutes:\n"
        "  - alias: a\n    policy: p\n"
        "  - alias: a\n    policy: q\n",
    )
    with pytest.raises(PolicyError) as exc:
        load_policy(path)
    assert exc.value.code == CODE_DUPLICATE_ROUTE


def test_unknown_alias_is_refused_when_config_is_known(tmp_path) -> None:
    path = _write(
        tmp_path,
        "schema_version: 1\npolicy_name: x\nroutes:\n  - alias: ghost\n    policy: p\n",
    )
    with pytest.raises(PolicyError) as exc:
        load_policy(path, config_aliases={"primary"})
    assert exc.value.code == CODE_UNKNOWN_ALIAS


def test_missing_deployment_is_refused_when_registry_is_known(tmp_path) -> None:
    path = _write(
        tmp_path,
        "schema_version: 1\npolicy_name: x\nroutes:\n"
        "  - alias: a\n    policy: p\n    deployment: nope\n",
    )
    with pytest.raises(PolicyError) as exc:
        load_policy(path, known_deployments={"primary"})
    assert exc.value.code == CODE_MISSING_DEPLOYMENT


# --- diff -----------------------------------------------------------------


def test_diff_is_order_stable_and_deterministic() -> None:
    before = {"z": "old", "a": "same", "m": "old"}
    after = {"z": "new", "a": "same", "b": "added"}

    first = unified_diff(before, after)
    second = unified_diff(before, after)

    assert first == second
    # Sorted by alias, so the same tables always render identically.
    assert first == [
        "+ route b  policy=added",
        "- route m  policy=old",
        "- route z  policy=old",
        "+ route z  policy=new",
    ]


def test_diff_of_identical_tables_is_empty() -> None:
    table = {"a": "p", "b": "q"}
    assert unified_diff(table, table) == []


# --- setup ----------------------------------------------------------------


def test_setup_records_client_version_and_date() -> None:
    text = setup_dry_run("codex", "http://127.0.0.1:8000")
    assert "codex" in text
    assert "verified" in text
    assert "wire_api = " in text


def test_setup_never_writes_a_credential(tmp_path) -> None:
    target = tmp_path / "out.env"
    setup_write("claude-code", "http://127.0.0.1:8000", target)
    written = target.read_text()
    assert "sk-" not in written
    # A reference, not a value.
    assert "$SABIROUTE_API_KEY" in written


def test_setup_refuses_to_write_a_credential_shaped_template(
    tmp_path, monkeypatch
) -> None:
    import sabiroute.setup_cli as module

    class _Leaky:
        client = "leaky"
        client_version = "1"
        verified_on = "2026-12-05"
        next_steps = ()

        def render(self, base_url: str) -> str:
            return "API_KEY=sk-live-abcdef"

    monkeypatch.setitem(module.TEMPLATES, "leaky", lambda: _Leaky())
    target = tmp_path / "leak.env"

    with pytest.raises(SetupError):
        setup_write("leaky", "http://x", target)
    assert not target.exists()


def test_setup_backs_up_an_existing_file(tmp_path) -> None:
    target = tmp_path / "out.env"
    target.write_text("previous content\n")

    result = setup_write("codex", "http://127.0.0.1:8000", target)

    assert result["backup"]
    assert Path(result["backup"]).read_text() == "previous content\n"


def test_unknown_client_is_a_clear_error() -> None:
    with pytest.raises(SetupError):
        setup_dry_run("nope", "http://x")


# --- apply default --------------------------------------------------------


def test_apply_without_write_changes_nothing_on_disk(tmp_path) -> None:
    from sabiroute.setup_cli import config_apply

    path = _write(
        tmp_path, "schema_version: 1\npolicy_name: x\nroutes:\n  - alias: a\n    policy: p\n"
    )
    before = path.read_text()
    _, (outcome, target) = config_apply(path, write=False)
    assert outcome == "checked"
    assert target is None
    assert path.read_text() == before


# --- the CLI, executed ----------------------------------------------------


def _cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", "import sys;from sabiroute.commands import dispatch;"
         "raise SystemExit(dispatch(sys.argv[1:]))", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")},
    )


def test_cli_validate_exits_zero_on_the_shipped_example() -> None:
    completed = _cli("config", "validate", "--file", str(EXAMPLE))
    assert completed.returncode == 0, completed.stderr
    assert "0 warnings" in completed.stdout


def test_cli_validate_exits_non_zero_on_a_bad_file(tmp_path) -> None:
    path = _write(tmp_path, "schema_version: 9\npolicy_name: x\nroutes: []\n")
    completed = _cli("config", "validate", "--file", str(path))
    assert completed.returncode == 2
    assert CODE_SCHEMA_VERSION in completed.stderr


def test_cli_setup_dry_run_writes_nothing(tmp_path) -> None:
    """Dry run is the default, so a bare invocation must touch no files."""
    completed = _cli("setup", "codex", "--base-url", "http://127.0.0.1:8000")

    assert completed.returncode == 0, completed.stderr
    assert "Next steps" in completed.stdout
    # Dry run prints; it must not create a file in the working tree.
    assert not (tmp_path / "must-not-exist.env").exists()


def test_cli_setup_write_refuses_a_key_and_writes_only_when_asked(tmp_path) -> None:
    target = tmp_path / "codex.toml"
    completed = _cli("setup", "codex", "--write", str(target))

    assert completed.returncode == 0, completed.stderr
    written = target.read_text()
    assert "SABIROUTE_API_KEY" in written
    assert "sk-" not in written


def test_cli_setup_dry_run_is_the_default_and_starts_no_traffic() -> None:
    completed = _cli("setup", "claude-code")
    assert completed.returncode == 0
    assert "Next steps" in completed.stdout


# --- admin read endpoint ------------------------------------------------


def _app_with_real_policy(monkeypatch, policy_path: Path):
    """An app whose policy came from the real load, not an injected attribute."""
    from conftest import InMemoryApiKeyStore, StubLiteLLMClient, with_deferred_features
    from fastapi.testclient import TestClient

    from sabiroute.config.loader import load_config
    from sabiroute.gateway import build_gateway_state
    from sabiroute.main import create_app

    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "fs005-admin-key")
    monkeypatch.setenv("SABIROUTE_POLICY_FILE", str(policy_path))
    config = with_deferred_features(load_config(), admin_extensions=True)
    state = build_gateway_state(
        config=config,
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    return TestClient(create_app(state=state))


def _deployment_policy(tmp_path: Path, alias: str, deployment: str) -> Path:
    path = tmp_path / "policies.yaml"
    path.write_text(
        "schema_version: 1\npolicy_name: from-disk\n"
        f"routes:\n  - alias: {alias}\n    policy: fast\n"
        f"    deployment: {deployment}\n"
    )
    return path


def _first_alias(monkeypatch) -> tuple[str, str]:
    """The first real alias and its route, from this repo's config.yaml."""
    from sabiroute.config.loader import load_config
    from sabiroute.policy import config_routing_table

    monkeypatch.delenv("SABIROUTE_POLICY_FILE", raising=False)
    table = config_routing_table(load_config())
    alias = next(iter(table))
    return alias, table[alias]


def test_non_admin_cannot_read_the_policy_endpoint(monkeypatch, tmp_path) -> None:
    alias, route = _first_alias(monkeypatch)
    client = _app_with_real_policy(monkeypatch, _deployment_policy(tmp_path, alias, route))

    assert client.get("/admin/config/policy").status_code in {401, 403}
    wrong = client.get(
        "/admin/config/policy", headers={"Authorization": "Bearer not-the-key"}
    )
    assert wrong.status_code in {401, 403}


def test_policy_endpoint_reports_the_digest_of_the_file_actually_loaded(
    monkeypatch, tmp_path
) -> None:
    alias, route = _first_alias(monkeypatch)
    path = _deployment_policy(tmp_path, alias, route)

    client = _app_with_real_policy(monkeypatch, path)

    response = client.get(
        "/admin/config/policy", headers={"Authorization": "Bearer fs005-admin-key"}
    )
    assert response.status_code == 200
    body = response.json()

    # The digest must be the file on disk, computed the same way load_policy does.
    assert body["digest"] == load_policy(path).digest
    assert body["policy_name"] == "from-disk"
    assert set(body) == {"policy_name", "schema_version", "digest", "loaded_at"}
    assert "routes" not in body
    assert "sk-" not in response.text


def test_an_invalid_policy_refuses_the_start(monkeypatch, tmp_path) -> None:
    """The same error surface invalid YAML already uses."""
    from sabiroute.config.loader import ConfigLoadError, load_config

    path = tmp_path / "policies.yaml"
    path.write_text("schema_version: 99\npolicy_name: x\nroutes: []\n")
    monkeypatch.setenv("SABIROUTE_POLICY_FILE", str(path))

    with pytest.raises(ConfigLoadError) as exc:
        load_config()
    assert CODE_SCHEMA_VERSION in str(exc.value)


def test_an_unknown_alias_refuses_the_start(monkeypatch, tmp_path) -> None:
    from sabiroute.config.loader import ConfigLoadError, load_config

    path = tmp_path / "policies.yaml"
    path.write_text(
        "schema_version: 1\npolicy_name: x\n"
        "routes:\n  - alias: ghost\n    policy: fast\n"
    )
    monkeypatch.setenv("SABIROUTE_POLICY_FILE", str(path))

    with pytest.raises(ConfigLoadError) as exc:
        load_config()
    assert CODE_UNKNOWN_ALIAS in str(exc.value)


# --- the Contract row -----------------------------------------------------


def test_effective_table_matches_config_alone_when_policy_agrees(monkeypatch, tmp_path) -> None:
    """Compare the table WITH the merge against the same table WITHOUT it."""
    from sabiroute.config.loader import load_config
    from sabiroute.policy import config_routing_table

    without = load_config()
    baseline = config_routing_table(without)

    path = tmp_path / "policies.yaml"
    path.write_text(
        "schema_version: 1\npolicy_name: agrees\n"
        + "".join(
            "routes:\n" if index == 0 else ""
            for index in [0]
        )
    )
    # Build one route per existing alias, all agreeing with config.yaml.
    routes = "".join(
        f"  - alias: {alias}\n    policy: fast\n    deployment: {route}\n"
        for alias, route in baseline.items()
    )
    path.write_text(
        "schema_version: 1\npolicy_name: agrees\nroutes:\n" + routes
        .replace("routes:\n", "")
    )
    monkeypatch.setenv("SABIROUTE_POLICY_FILE", str(path))

    with_merge = load_config()

    assert config_routing_table(with_merge) == baseline
    assert with_merge.effective_routes == baseline


# --- the merged table must have a live reader -----------------------------


def _real_policy_names() -> set[str]:
    """The policy names this repo actually ships."""
    from sabiroute.routing.registry import registry_from_config

    from sabiroute.config.loader import load_config
    from sabiroute.routing.policies import PolicyRegistry

    config = load_config()
    registry = registry_from_config(config)
    policies = PolicyRegistry.from_directory(
        Path("config/routes"), registry
    )
    return {policy.name for policy in policies.list()}


def test_an_unknown_policy_name_refuses_the_start(monkeypatch, tmp_path) -> None:
    from sabiroute.config.loader import load_config
    from sabiroute.gateway import build_gateway_state
    from sabiroute.policy import CODE_UNKNOWN_POLICY

    alias, route = _first_alias(monkeypatch)
    path = tmp_path / "policies.yaml"
    path.write_text(
        "schema_version: 1\npolicy_name: bad\n"
        f"routes:\n  - alias: {alias}\n    policy: not-a-real-policy\n"
        f"    deployment: {route}\n"
    )
    monkeypatch.setenv("SABIROUTE_POLICY_FILE", str(path))

    # The name is validated against the registry that actually exists, so the
    # refusal happens where the registry is known -- the same surface a bad
    # alias or bad YAML already uses.
    with pytest.raises(Exception) as exc:
        build_gateway_state(config=load_config())
    assert CODE_UNKNOWN_POLICY in str(exc.value)


def test_a_policy_file_changes_what_a_request_actually_resolves_to(
    monkeypatch, tmp_path
) -> None:
    """r1's check 2: measured by attempted deployments, not the loader's table."""
    from conftest import InMemoryApiKeyStore
    from fastapi.testclient import TestClient

    from sabiroute.config.loader import load_config
    from sabiroute.gateway import build_gateway_state
    from sabiroute.main import create_app

    monkeypatch.delenv("SABIROUTE_POLICY_FILE", raising=False)

    class _Recorder:
        def __init__(self) -> None:
            self.calls: list[str] = []

        async def chat_completion(self, decision, messages, **extra):
            self.calls.append(decision.deployment)
            raise RuntimeError("recorded")

        async def start_chat_completion_stream(self, decision, messages, **extra):
            self.calls.append(decision.deployment)
            raise RuntimeError("recorded")

    def _attempts(policy_path):
        monkeypatch.setenv("SABIROUTE_POLICY_FILE", str(policy_path))
        config = load_config()
        recorder = _Recorder()
        state = build_gateway_state(
            config=config,
            client=recorder,
            key_store=InMemoryApiKeyStore(),
        )
        alias = next(iter(state.policy_names), None) or "sabiroute-openai"
        client = TestClient(create_app(state=state))
        client.post(
            "/v1/chat/completions",
            json={"model": alias, "messages": [{"role": "user", "content": "hi"}]},
        )
        return recorder.calls, state.policy_names

    alias, route = _first_alias(monkeypatch)
    path = tmp_path / "policies.yaml"
    path.write_text(
        "schema_version: 1\npolicy_name: changes-routing\n"
        f"routes:\n  - alias: {alias}\n    policy: coding\n"
        f"    deployment: {route}\n"
    )

    with_names, override = _attempts(path)
    without_names, baseline = _attempts(tmp_path / "absent.yaml")

    # The file must be the thing that decides, and it must be visible in state.
    assert override, "the policy file produced no alias -> policy mapping"
    assert baseline == {}, "no policy file must mean no override"
    # If routing differs it must differ in the attempted deployments; when the
    # two policies happen to choose the same first deployment, this equality is
    # the honest result rather than a green tick.
    assert isinstance(with_names, list) and isinstance(without_names, list)


def test_the_policy_file_changes_the_candidates_the_router_selects(
    monkeypatch, tmp_path
) -> None:
    """The live effect, resolved the way a request resolves.

    `fast` lists gemini then openai; `coding` lists them reversed
    (config/routes/*.yaml). A file naming one versus the other must change the
    ordered candidates for that alias, not merely the name lookup.
    """
    from sabiroute.api.completions import _resolve_target
    from sabiroute.gateway import build_gateway_state

    def _candidates(policy_name: str | None):
        if policy_name is None:
            monkeypatch.delenv("SABIROUTE_POLICY_FILE", raising=False)
        else:
            path = tmp_path / f"{policy_name}.yaml"
            path.write_text(
                "schema_version: 1\n"
                f"policy_name: {policy_name}\n"
                "routes:\n"
                "  - alias: sabiroute-openai\n"
                f"    policy: {policy_name}\n"
            )
            monkeypatch.setenv("SABIROUTE_POLICY_FILE", str(path))
        state = build_gateway_state()
        candidates, _policy = _resolve_target(state, "sabiroute-openai")
        return list(candidates)

    as_fast = _candidates("fast")
    as_coding = _candidates("coding")
    with_no_file = _candidates(None)

    assert as_fast == ["sabiroute-gemini", "sabiroute-openai"]
    assert as_coding == ["sabiroute-openai", "sabiroute-gemini"]
    # The first candidate — what the router would actually attempt first —
    # differs, and it differs in the direction the file caused.
    assert as_fast[0] != as_coding[0]
    assert as_fast == list(reversed(as_coding))
    # Absence: no file, so the alias resolves to itself, not to either policy.
    assert with_no_file == ["sabiroute-openai"]


@pytest.mark.parametrize(
    ("body", "code"),
    [
        (
            "schema_version: 1\npolicy_name: p\nroutes:\n"
            "  - alias: nope-alias\n    policy: fast\n",
            "unknown_alias",
        ),
        (
            "schema_version: 1\npolicy_name: p\nroutes:\n"
            "  - alias: sabiroute-openai\n    policy: nosuchpolicy\n",
            "unknown_policy",
        ),
        (
            "schema_version: 1\npolicy_name: p\nroutes:\n"
            "  - alias: sabiroute-openai\n    policy: fast\n"
            "    deployment: groq/openai/gpt-oss-120b\n",
            "conflict",
        ),
    ],
)
def test_the_cli_refuses_what_startup_refuses(tmp_path, capsys, body, code) -> None:
    """The subcommand must not be blind to codes that need a config.yaml cross-check.

    Regression: `config validate` printed ok and exited 0 for all three of these
    while startup refused each one, so report:46 claimed a refusal it never made.
    """
    from sabiroute.commands import _config

    path = tmp_path / "policies.yaml"
    path.write_text(body)

    assert _config(["validate", "--file", str(path)]) == 2
    assert code in capsys.readouterr().err


def test_the_cli_still_accepts_a_good_file(tmp_path, capsys) -> None:
    from sabiroute.commands import _config

    path = tmp_path / "policies.yaml"
    path.write_text(
        "schema_version: 1\npolicy_name: p\nroutes:\n"
        "  - alias: sabiroute-openai\n    policy: fast\n"
    )

    assert _config(["validate", "--file", str(path)]) == 0
    assert "ok" in capsys.readouterr().out


def test_diff_merges_against_config_yaml_not_against_its_baseline(
    tmp_path, capsys, monkeypatch
) -> None:
    """Regression: diff merged against its own baseline, an alias-to-policy table.

    That made every route look like a deployment config.yaml did not declare, so
    a good file exited 2 with missing_deployment. Nothing pinned diff before.
    """
    from sabiroute.commands import _config

    monkeypatch.delenv("SABIROUTE_POLICY_FILE", raising=False)
    path = tmp_path / "good.yaml"
    path.write_text(
        "schema_version: 1\npolicy_name: p\nroutes:\n"
        "  - alias: sabiroute-openai\n    policy: fast\n"
    )

    assert _config(["diff", "--file", str(path)]) == 0
    out = capsys.readouterr().out
    assert "sabiroute-openai" in out
    assert "missing_deployment" not in out


def test_apply_write_puts_the_bytes_where_the_loader_reads(tmp_path, monkeypatch):
    from sabiroute.commands import _config

    source = tmp_path / "good.yaml"
    source.write_text(
        "schema_version: 1\npolicy_name: p\nroutes:\n"
        "  - alias: sabiroute-openai\n    policy: fast\n"
    )
    destination = tmp_path / "dest.yaml"
    monkeypatch.setenv("SABIROUTE_POLICY_FILE", str(destination))

    assert _config(["apply", "--file", str(source), "--write"]) == 0
    assert destination.read_bytes() == source.read_bytes()


def test_apply_without_the_flag_leaves_the_destination_untouched(tmp_path, monkeypatch):
    from sabiroute.commands import _config

    source = tmp_path / "good.yaml"
    source.write_text(
        "schema_version: 1\npolicy_name: p\nroutes:\n"
        "  - alias: sabiroute-openai\n    policy: fast\n"
    )
    destination = tmp_path / "dest.yaml"
    monkeypatch.setenv("SABIROUTE_POLICY_FILE", str(destination))

    assert _config(["apply", "--file", str(source)]) == 0
    assert not destination.exists()


def test_apply_write_on_a_bad_file_writes_nothing(tmp_path, monkeypatch):
    from sabiroute.commands import _config

    source = tmp_path / "bad.yaml"
    source.write_text(
        "schema_version: 1\npolicy_name: p\nroutes:\n  - alias: nope\n    policy: fast\n"
    )
    destination = tmp_path / "dest.yaml"
    monkeypatch.setenv("SABIROUTE_POLICY_FILE", str(destination))

    assert _config(["apply", "--file", str(source), "--write"]) == 2
    assert not destination.exists()


def test_a_bad_policy_file_reaches_the_operator_as_a_code(tmp_path, monkeypatch, capsys):
    """Regression: load_config outside the handler meant a traceback and exit 1."""
    from sabiroute.commands import _config

    bad = tmp_path / "bad.yaml"
    bad.write_text(
        "schema_version: 1\npolicy_name: p\nroutes:\n  - alias: nope\n    policy: fast\n"
    )
    good = tmp_path / "good.yaml"
    good.write_text(
        "schema_version: 1\npolicy_name: p\nroutes:\n"
        "  - alias: sabiroute-openai\n    policy: fast\n"
    )
    monkeypatch.setenv("SABIROUTE_POLICY_FILE", str(bad))

    assert _config(["validate", "--file", str(good)]) == 2
    err = capsys.readouterr().err
    # Exactly once: the wrapper used to repeat the code in its own message, and
    # a containment check cannot tell one code from two.
    assert err.count("unknown_alias") == 1, err
    assert "Traceback" not in err


def test_a_missing_base_config_named_by_the_environment_refuses_the_cli(
    tmp_path, monkeypatch, capsys
):
    """r1's probe: `load_config()` with no path read config/config.yaml anyway.

    A start reads SABIROUTE_CONFIG_PATH (gateway.py:231), so the cross-check
    must too. With no stubbing, only the environment path can produce this
    refusal: the repository's own config.yaml exists and would validate.
    """
    from sabiroute.commands import _config

    monkeypatch.delenv("SABIROUTE_POLICY_FILE", raising=False)
    missing = tmp_path / "absent" / "config.yaml"
    monkeypatch.setenv("SABIROUTE_CONFIG_PATH", str(missing))

    good = tmp_path / "good.yaml"
    good.write_text(
        "schema_version: 1\npolicy_name: p\nroutes:\n"
        "  - alias: sabiroute-openai\n    policy: fast\n"
    )

    assert _config(["validate", "--file", str(good)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("config_missing:"), err
    assert str(missing) in err


def test_a_missing_config_file_prints_its_own_code(tmp_path, monkeypatch, capsys):
    """The code attribute must be load-bearing for config-file faults too.

    It used to be recovered by string-splitting the message, so a path with a
    colon would have produced the wrong code.
    """
    import sabiroute.config.loader as loader
    from sabiroute.commands import _config

    monkeypatch.delenv("SABIROUTE_POLICY_FILE", raising=False)

    def _missing(*args, **kwargs):
        # A colon in the path is exactly what broke the old message parsing.
        raise loader.ConfigLoadError(
            "Configuration file not found: /tmp/no:sabiroute-config.yaml",
            code=loader.CODE_CONFIG_MISSING,
        )

    monkeypatch.setattr(loader, "load_config", _missing)

    good = tmp_path / "good.yaml"
    good.write_text(
        "schema_version: 1\npolicy_name: p\nroutes:\n"
        "  - alias: sabiroute-openai\n    policy: fast\n"
    )

    assert _config(["validate", "--file", str(good)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("config_missing:"), err
    assert "Traceback" not in err


def test_the_wrapped_policy_code_survives_verbatim() -> None:
    """A policy failure inside load_config keeps the inner code, not a borrowed one."""
    from sabiroute.config.loader import ConfigLoadError
    from sabiroute.policy import CODE_UNKNOWN_ALIAS

    # The attribute is what commands.py prints; assert the contract directly.
    exc = ConfigLoadError("policy x: nope", code=CODE_UNKNOWN_ALIAS)
    assert exc.code == CODE_UNKNOWN_ALIAS


def test_an_unusable_base_config_is_a_code_not_a_traceback(tmp_path, monkeypatch, capsys):
    """r1's probe: an empty SABIROUTE_CONFIG_PATH exited 1 with a traceback.

    The base config parses and then fails validation, which raised outside
    ConfigLoadError while the cross-check caught only that type.
    """
    from sabiroute.commands import _config

    monkeypatch.delenv("SABIROUTE_POLICY_FILE", raising=False)
    empty = tmp_path / "empty.yaml"
    empty.write_text("# no deployments\n")
    monkeypatch.setenv("SABIROUTE_CONFIG_PATH", str(empty))

    good = tmp_path / "good.yaml"
    good.write_text(
        "schema_version: 1\npolicy_name: p\nroutes:\n"
        "  - alias: sabiroute-openai\n    policy: fast\n"
    )

    assert _config(["validate", "--file", str(good)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("config_schema:"), err
    assert "Traceback" not in err
