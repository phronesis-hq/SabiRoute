"""QA-03: the Phase 14 benchmark must not be a single-alias tautology.

The audit found the measured benchmark degenerate: ``sabiroute-groq`` was both
the first healthy deployment and the top scorer, so ``priority`` and
``measured`` could not differ, and ``cost`` could not rank at all because no
deployment declared a price. These tests pin the two conditions that make the
comparison meaningful: every configured deployment declares both prices, and a
workload with more than one healthy alias produces different first selections
under different strategies.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

from sabiroute.config.loader import load_config
from sabiroute.providers.registry import registry_from_config

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "benchmark.py"


def _module():
    spec = importlib.util.spec_from_file_location("phase14_benchmark", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["phase14_benchmark"] = module
    spec.loader.exec_module(module)
    return module


def _probe(tmp_path: Path) -> Path:
    path = tmp_path / "probe.json"
    path.write_text(
        json.dumps(
            {
                "results": [
                    {"alias": "sabiroute-groq", "outcome": "OK", "latency_ms": 791.0},
                    {"alias": "sabiroute-nvidia", "outcome": "OK", "latency_ms": 684.0},
                    {"alias": "sabiroute-openai", "outcome": "ERROR", "latency_ms": 960.0},
                ]
            }
        ),
        encoding="utf-8",
    )
    return path


def test_every_configured_deployment_declares_both_prices() -> None:
    registry = registry_from_config(load_config())

    undeclared = [
        deployment.name
        for deployment in registry.list_deployments()
        if deployment.input_cost_per_million_tokens is None
        or deployment.output_cost_per_million_tokens is None
    ]

    assert undeclared == []


def test_priority_and_cost_do_not_select_the_same_single_alias(tmp_path: Path) -> None:
    bench = _module()
    config = load_config()
    registry = registry_from_config(config)
    settings = bench._settings_from_config(config)
    known = frozenset(deployment.name for deployment in registry.list_deployments())
    workload = bench._measured_workload(
        _probe(tmp_path), 50, settings.minimum_samples, known
    )

    results = {
        strategy: bench._run_strategy(
            strategy=strategy,
            registry=registry,
            settings=settings,
            workload=workload,
            requests=50,
            warmup=settings.minimum_samples,
            max_attempts=2,
        )
        for strategy in ("priority", "cost")
    }

    priority_first = [
        row["deployment"] for row in results["priority"]["first_selection_distribution"]
    ]
    cost_first = [
        row["deployment"] for row in results["cost"]["first_selection_distribution"]
    ]

    assert priority_first == ["sabiroute-groq"]
    assert cost_first == ["sabiroute-nvidia"]
