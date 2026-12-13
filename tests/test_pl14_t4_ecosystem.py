"""PL-14 T4-01..03: ecosystem integration.

Proof gates (spec section 8):
- T4-01 CI pack execution: a regression fail blocks merge.
- T4-02 Community pack validator: unknown pack fields fail.
- T4-03 Integration with route packs: policy fixture and benchmark
  baseline coexist.

No provider execution anywhere: the CI script replays through the real
Router with the in-memory ``make_config`` registry.
"""

from __future__ import annotations

import copy
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from conftest import REPO_ROOT, make_config

from sabiroute.benchmarks.routing_pack_validator import (
    validate_community_pack,
    validate_pack_deployments,
)
from sabiroute.benchmarks.routing_packs import (
    CODE_COST,
    CODE_SCHEMA,
    PackError,
    content_digest,
    load_pack,
    load_pack_document,
)
from sabiroute.providers.registry import registry_from_config
from sabiroute.routing.policies import PolicyRegistry

PACK_PATH = REPO_ROOT / "benchmarks" / "routing" / "routing-regression-v1.yaml"
SCRIPT = REPO_ROOT / "scripts" / "run_routing_pack.py"
PIN = "sha256:" + "a" * 64


@pytest.fixture
def registry():
    return registry_from_config(make_config())


def _doc() -> dict:
    return {
        "schema_version": 1,
        "name": "community-pack",
        "version": "1.0.0",
        "source": "synthetic",
        "baselines": {"deterministic-v1": PIN},
        "scenarios": [
            {
                "id": "clean",
                "source": "synthetic",
                "candidate_deployments": ["primary"],
                "expected_outcome": "selected",
                "expected_deployment": "primary",
            }
        ],
    }


# --- T4-01: CI pack execution ----------------------------------------------

def test_committed_pack_is_pinned_and_loads() -> None:
    pack = load_pack(PACK_PATH)
    assert pack.content_sha256 is not None
    assert pack.content_sha256 == content_digest(pack)
    assert pack.baselines["deterministic-v1"] == PIN


def test_ci_script_passes_on_committed_pack() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert "pass (5/5)" in result.stdout


def test_ci_script_blocks_on_regression(tmp_path: Path) -> None:
    """A wrong expectation (repinned so the gate passes) exits nonzero."""
    doc = yaml.safe_load(PACK_PATH.read_text(encoding="utf-8"))
    doc["scenarios"][1]["expected_deployment"] = "primary"
    doc["scenarios"][1]["eligible_deployments"] = ["primary", "secondary"]
    doc["content_sha256"] = content_digest(load_pack_document(doc))
    broken = tmp_path / "routing-regression-v1.yaml"
    broken.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")

    # Drive the same code path the CI step uses, against the broken pack.
    code = (
        "import sys; sys.path.insert(0, 'src'); sys.path.insert(0, 'tests')\n"
        "from conftest import make_config\n"
        "from sabiroute.benchmarks.routing_pack_report import run_and_report\n"
        "from sabiroute.benchmarks.routing_packs import load_pack\n"
        "from sabiroute.providers.registry import registry_from_config\n"
        f"pack = load_pack({str(broken)!r})\n"
        "report, _, _ = run_and_report(\n"
        "    pack, registry_from_config(make_config()),\n"
        "    baseline_policy_version='deterministic-v1',\n"
        "    computed_baseline_sha256_hex='a' * 64,\n"
        ")\n"
        "raise SystemExit(0 if report['status'] == 'pass' else 1)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=120,
    )
    assert result.returncode == 1, result.stdout + result.stderr


def test_ci_script_blocks_on_stale_pin(tmp_path: Path) -> None:
    doc = yaml.safe_load(PACK_PATH.read_text(encoding="utf-8"))
    doc["scenarios"][0]["expected_outcome"] = "route_unavailable"
    stale = tmp_path / "routing-regression-v1.yaml"
    stale.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    code = (
        "import sys; sys.path.insert(0, 'src'); sys.path.insert(0, 'tests')\n"
        "from conftest import make_config\n"
        "from sabiroute.benchmarks.routing_pack_report import run_and_report\n"
        "from sabiroute.benchmarks.routing_packs import load_pack\n"
        "from sabiroute.providers.registry import registry_from_config\n"
        f"pack = load_pack({str(stale)!r})\n"
        "run_and_report(\n"
        "    pack, registry_from_config(make_config()),\n"
        "    baseline_policy_version='deterministic-v1',\n"
        "    computed_baseline_sha256_hex='a' * 64,\n"
        ")\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=120,
    )
    assert result.returncode != 0
    assert "content digest mismatch" in result.stderr


def test_ci_workflow_runs_the_pack() -> None:
    workflow = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "scripts/run_routing_pack.py" in workflow


# --- T4-02: community pack validator ---------------------------------------

def test_clean_community_pack_admitted(registry) -> None:
    manifest = validate_community_pack(_doc(), registry)
    assert manifest.name == "community-pack"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda doc: doc.update(bogus_field=1),
        lambda doc: doc["scenarios"][0].update(bogus_field=1),
        lambda doc: doc["scenarios"][0].update(
            health=[{"deployment": "primary", "bogus": 1}]
        ),
        lambda doc: doc["scenarios"][0].update(
            cost={"cost_usd": 1.0, "cost_source": "declared", "bogus": 1}
        ),
    ],
    ids=["pack", "scenario", "health", "cost"],
)
def test_unknown_fields_fail(mutate) -> None:
    doc = copy.deepcopy(_doc())
    mutate(doc)
    with pytest.raises(PackError) as exc:
        validate_community_pack(doc)
    # T0 maps cost-block errors to CODE_COST; every other level to
    # CODE_SCHEMA. Either stable code is a refusal -- never admission.
    assert exc.value.code in (CODE_SCHEMA, CODE_COST)


def test_unknown_deployment_reference_fails(registry) -> None:
    doc = _doc()
    doc["scenarios"][0]["candidate_deployments"] = ["primary", "ghost"]
    with pytest.raises(PackError) as exc:
        validate_community_pack(doc, registry)
    assert exc.value.code == CODE_SCHEMA
    assert "ghost" in exc.value.message


def test_unknown_health_deployment_fails(registry) -> None:
    doc = _doc()
    doc["scenarios"][0]["health"] = [{"deployment": "ghost", "healthy": True}]
    with pytest.raises(PackError) as exc:
        validate_pack_deployments(load_pack_document(doc), registry)
    assert exc.value.code == CODE_SCHEMA


def test_validator_does_not_repair(registry) -> None:
    doc = _doc()
    doc["scenarios"][0]["bogus"] = "dropped?"
    with pytest.raises(PackError):
        validate_community_pack(doc, registry)
    assert "bogus" in doc["scenarios"][0]  # input untouched


# --- T4-03: route packs and benchmark baseline coexist ---------------------

def _config_registry():
    from sabiroute.config.loader import DEFAULT_CONFIG_PATH, load_config

    return registry_from_config(load_config(DEFAULT_CONFIG_PATH))


def test_route_policies_and_benchmark_pack_coexist(registry) -> None:
    policies = PolicyRegistry.from_directory(
        REPO_ROOT / "config" / "routes", _config_registry()
    )
    pack = load_pack(PACK_PATH)
    # The policy fixture and the benchmark baseline are independent pins:
    # loading one never mutates or invalidates the other.
    assert policies.get("ultimate").deployments
    assert pack.content_sha256 == content_digest(pack)
    assert pack.baselines["deterministic-v1"] == PIN


def test_benchmark_pack_deployments_resolve_against_runner_registry(registry) -> None:
    pack = load_pack(PACK_PATH)
    validate_pack_deployments(pack, registry)  # no raise


def test_route_policy_does_not_alter_pack_verdict(registry) -> None:
    from sabiroute.benchmarks.routing_pack_report import run_and_report

    before = run_and_report(
        load_pack(PACK_PATH),
        registry,
        baseline_policy_version="deterministic-v1",
        computed_baseline_sha256_hex="a" * 64,
    )[0]
    PolicyRegistry.from_directory(REPO_ROOT / "config" / "routes", _config_registry())
    after = run_and_report(
        load_pack(PACK_PATH),
        registry,
        baseline_policy_version="deterministic-v1",
        computed_baseline_sha256_hex="a" * 64,
    )[0]
    assert before == after
